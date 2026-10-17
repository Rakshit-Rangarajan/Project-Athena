import io
import json
import queue
import subprocess
import unittest
from unittest.mock import Mock,patch
from app.mcp_stdio import StdioClient,MCPError,MAX_MESSAGE

def client():
    return StdioClient({'command':['unused'],'env':{},'cwd':'.'},'Test',timeout=0.01)

class StdioProtocolTest(unittest.TestCase):
    def test_invalid_timeout(self):
        for value in (0,31):
            with self.assertRaises(ValueError):StdioClient({},'Test',value)

    def test_server_requests_are_handled_without_model_calls(self):
        c=client();c.send=Mock()
        c.inbox.put({'jsonrpc':'2.0','method':'notifications/progress'})
        c.inbox.put({'jsonrpc':'2.0','id':'ping','method':'ping'})
        c.inbox.put({'jsonrpc':'2.0','id':'sample','method':'sampling/createMessage'})
        c.inbox.put({'jsonrpc':'2.0','id':1,'result':{'ok':True}})
        self.assertEqual(c.request('tools/list',{}),{'ok':True})
        self.assertEqual(c.send.call_args_list[1].args[0]['result'],{})
        self.assertEqual(c.send.call_args_list[2].args[0]['error']['code'],-32601)

    def test_response_failures_are_bounded_and_redacted(self):
        for message in (None,{'id':True,'result':{}},{'id':2,'result':{}},{'id':1,'error':{'message':'private secret'}},{'id':1,'result':[]}):
            c=client();c.send=Mock();c.inbox.put(message)
            with self.assertRaises(MCPError) as error:c.request('tools/list',{})
            self.assertNotIn('private secret',str(error.exception))
        c=client();c.send=Mock();c.failure=MCPError('disconnected')
        with self.assertRaises(MCPError):c.request('tools/list',{})
        c=client();c.send=Mock()
        with self.assertRaises(MCPError):c.request('tools/list',{})
        c=client();c.send=Mock();c.deadline=0
        with self.assertRaises(MCPError):c.request('tools/list',{})
        c=client();c.send=Mock();c.inbox=Mock()
        c.timeout=30
        c.inbox.get.return_value={'method':'notifications/progress'}
        with self.assertRaisesRegex(MCPError,'message limit'):c.request('tools/list',{})

    def test_tool_listing_pagination_and_validation(self):
        tool={'name':'read','inputSchema':{}}
        c=client();c.request=Mock(side_effect=[{'tools':[tool],'nextCursor':'next'},{'tools':[]}])
        self.assertEqual(c.list_tools(),[tool])
        self.assertEqual(c.request.call_args.args,('tools/list',{'cursor':'next'}))
        for pages in ([{}],[{'tools':['bad']}],[{'tools':[tool,tool]}],[{'tools':[],'nextCursor':''}],[{'tools':[],'nextCursor':'same'}]*2,[{'tools':[{'name':str(i),'inputSchema':{}} for i in range(1001)]}]):
            c=client();c.request=Mock(side_effect=pages)
            with self.assertRaises(MCPError):c.list_tools()
        c=client();c.request=Mock(side_effect=[{'tools':[],'nextCursor':str(i)} for i in range(10)])
        with self.assertRaisesRegex(MCPError,'ten pages'):c.list_tools()

    def test_approval_and_tool_failure(self):
        c=client();c.list_tools=Mock(return_value=[{'name':'read'}]);c.request=Mock(return_value={'structuredContent':{}})
        for name,args,approved in [('send',{},['read']),('read',[],['read'])]:
            with self.assertRaises(MCPError):c.call_read_tool(name,args,approved)
        c.list_tools.assert_not_called()
        with self.assertRaises(MCPError):c.call_read_tool('absent',{},['absent'])
        self.assertEqual(c.call_read_tool('read',{},['read']),{'structuredContent':{}})
        c.request.return_value={'isError':True}
        with self.assertRaises(MCPError):c.call_read_tool('read',{},['read'])

class StdioIOTest(unittest.TestCase):
    def test_reader_rejects_invalid_frames_and_floods(self):
        for raw in (b'',b'not-json\n',b'[]\n',b'{}\n',b'\xff\n',b'['*1100+b'0'+b']'*1100+b'\n',b'x'*(MAX_MESSAGE+1)):
            c=client();c.process=Mock();c.process.stdout=io.BytesIO(raw);c.read_loop()
            self.assertIsInstance(c.failure,MCPError)
        c=client();c.process=Mock();c.process.stdout=io.BytesIO(b'{"jsonrpc":"2.0","method":"notifications/message"}\n'*65)
        c.read_loop();self.assertIsInstance(c.failure,MCPError);self.assertEqual(c.inbox.qsize(),64)
        c=client();c.process=Mock();c.process.stdout.readline.side_effect=OSError('failed')
        c.read_loop();self.assertIsInstance(c.failure,MCPError)

    def test_writer_handles_partial_writes_and_errors(self):
        c=client();c.process=Mock();c.stop=Mock();c.stop.is_set.side_effect=[False,False,True]
        done=Mock();c.outbox=Mock();c.outbox.get.side_effect=[queue.Empty(),(b'abc',done)]
        c.process.stdin.write.side_effect=[2,1]
        c.write_loop();done.set.assert_called_once();self.assertIsNone(c.failure)
        self.assertEqual([call.args[0] for call in c.process.stdin.write.call_args_list],[b'abc',b'c'])
        for outcome in (0,OSError('failed'),ValueError('closed')):
            c=client();c.process=Mock();c.stop=Mock();c.stop.is_set.side_effect=[False,True]
            c.outbox.put((b'a',Mock()))
            if isinstance(outcome,Exception):c.process.stdin.write.side_effect=outcome
            else:c.process.stdin.write.return_value=outcome
            c.write_loop();self.assertIsInstance(c.failure,MCPError)

    def test_send_limits_timeout_queue_and_transport_failure(self):
        c=client()
        with self.assertRaises(MCPError):c.send({'payload':'x'*MAX_MESSAGE})
        c.outbox=Mock();c.outbox.put_nowait.side_effect=queue.Full()
        with self.assertRaises(MCPError):c.send({})
        c=client()
        with self.assertRaises(MCPError):c.send({})
        c=client();c.failure=MCPError('write failed')
        with patch('app.mcp_stdio.threading.Event') as event:
            event.return_value.wait.return_value=True
            with self.assertRaises(MCPError):c.send({})

    def test_startup_failure_and_unsupported_capabilities_cleanup(self):
        c=client()
        with patch('app.mcp_stdio.subprocess.Popen',side_effect=FileNotFoundError('private command')):
            with self.assertRaises(OSError):c.__enter__()
        for result in ({'protocolVersion':'other','capabilities':{}},{'protocolVersion':'2025-06-18','capabilities':[]}):
            c=client();c.request=Mock(return_value=result)
            with patch('app.mcp_stdio.subprocess.Popen') as process,patch('app.mcp_stdio.threading.Thread'):
                with self.assertRaises(MCPError):c.__enter__()
                process.return_value.stdin.close.assert_called_once()

    def test_close_escalates_and_is_idempotent(self):
        c=client();c.process=Mock();process=c.process
        process.stdin.close.side_effect=OSError('closed')
        process.wait.side_effect=[subprocess.TimeoutExpired('server',1),subprocess.TimeoutExpired('server',1),0]
        c.reader=Mock();c.writer=Mock();c.close();c.close()
        process.terminate.assert_called_once();process.kill.assert_called_once()
        c.reader.join.assert_called_once_with(timeout=1)
