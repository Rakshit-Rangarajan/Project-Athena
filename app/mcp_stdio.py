"""Bounded, sequential MCP stdio client for the 2025-06-18 handshake protocol."""
import json
import queue
import subprocess
import threading
import time
from app.mcp_config import decode_json

MAX_MESSAGE=2*1024*1024

class MCPError(ValueError):
    pass

class StdioClient:
    def __init__(self,server,client_name,timeout=10):
        if not 0<timeout<=30:
            raise ValueError('MCP timeout must be greater than zero and at most 30 seconds.')
        self.server,self.client_name,self.timeout=server,client_name,timeout
        self.process=None;self.reader=None;self.writer=None
        self.inbox=queue.Queue(maxsize=64);self.outbox=queue.Queue(maxsize=8)
        self.stop=threading.Event();self.failure=None;self.sequence=0
        self.deadline=time.monotonic()+300

    def __enter__(self):
        try:
            self.process=subprocess.Popen(self.server['command'],cwd=self.server['cwd'],env=self.server['env'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0,shell=False)
            self.reader=threading.Thread(target=self.read_loop,daemon=True)
            self.writer=threading.Thread(target=self.write_loop,daemon=True)
            self.reader.start();self.writer.start()
            result=self.request('initialize',{'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':self.client_name,'version':'0.1.0'}})
            capabilities=result.get('capabilities')
            if result.get('protocolVersion')!='2025-06-18' or not isinstance(capabilities,dict) or not isinstance(capabilities.get('tools'),dict):
                raise MCPError('Unsupported MCP protocol version or tools capability.')
            self.send({'jsonrpc':'2.0','method':'notifications/initialized'})
            return self
        except Exception:
            self.close()
            raise

    def __exit__(self,*args):
        self.close()

    def read_loop(self):
        try:
            while not self.stop.is_set():
                line=self.process.stdout.readline(MAX_MESSAGE+1)
                if not line:
                    raise MCPError('MCP server disconnected.')
                if len(line)>MAX_MESSAGE or not line.endswith(b'\n'):
                    raise MCPError('MCP response exceeds its framing or size limit.')
                message=decode_json(line.decode('utf-8'))
                if not isinstance(message,dict) or message.get('jsonrpc')!='2.0':
                    raise MCPError('Invalid MCP response envelope.')
                self.inbox.put_nowait(message)
        except (ValueError,OSError,queue.Full):
            self.failure=MCPError('MCP server disconnected, sent invalid data or exceeded its response limit.')
            try:self.inbox.put_nowait(None)
            except queue.Full:pass

    def write_loop(self):
        while not self.stop.is_set():
            try:item=self.outbox.get(timeout=0.1)
            except queue.Empty:continue
            data,done=item
            try:
                while data:
                    sent=self.process.stdin.write(data)
                    if not sent:raise OSError('closed')
                    data=data[sent:]
                self.process.stdin.flush()
            except (ValueError,OSError):
                self.failure=MCPError('MCP request could not be written.')
            finally:done.set()

    def send(self,message):
        data=(json.dumps(message,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode()
        if len(data)>MAX_MESSAGE:
            raise MCPError('MCP request exceeds 2 MiB.')
        done=threading.Event()
        try:self.outbox.put_nowait((data,done))
        except queue.Full:raise MCPError('Too many pending MCP writes.') from None
        if not done.wait(min(self.timeout,max(0,self.deadline-time.monotonic()))):
            raise MCPError('MCP request write timed out.')
        if self.failure:raise self.failure

    def request(self,method,params):
        self.sequence+=1;identifier=self.sequence
        self.send({'jsonrpc':'2.0','id':identifier,'method':method,'params':params})
        deadline=min(time.monotonic()+self.timeout,self.deadline)
        for _ in range(128):
            if self.failure:raise self.failure
            remaining=deadline-time.monotonic()
            if remaining<=0:raise MCPError('MCP response timed out.')
            try:message=self.inbox.get(timeout=remaining)
            except queue.Empty:raise MCPError('MCP response timed out.') from None
            if message is None:raise self.failure or MCPError('MCP server disconnected.')
            if 'method' in message:
                if 'id' in message:
                    response={'jsonrpc':'2.0','id':message['id']}
                    response.update({'result':{}} if message['method']=='ping' else {'error':{'code':-32601,'message':'Client capability is not enabled'}})
                    self.send(response)
                continue
            if type(message.get('id')) is not int or message['id']!=identifier:
                raise MCPError('MCP response ID does not match the active request.')
            if 'error' in message or not isinstance(message.get('result'),dict):
                raise MCPError('MCP server returned an error or invalid result.')
            return message['result']
        raise MCPError('MCP server exceeded the per-request message limit.')

    def list_tools(self):
        tools=[];names=set();cursors=set();cursor=None
        for _ in range(10):
            result=self.request('tools/list',{'cursor':cursor} if cursor is not None else {})
            if not isinstance(result.get('tools'),list):raise MCPError('Invalid MCP tool listing.')
            for tool in result['tools']:
                if not isinstance(tool,dict) or not isinstance(tool.get('name'),str) or not 1<=len(tool['name'])<=128 or tool['name'] in names or not isinstance(tool.get('inputSchema'),dict):
                    raise MCPError('Invalid or duplicate MCP tool definition.')
                names.add(tool['name']);tools.append(tool)
                if len(tools)>1000:raise MCPError('MCP tool count exceeds 1000.')
            cursor=result.get('nextCursor')
            if cursor is None:return tools
            if not isinstance(cursor,str) or not cursor or cursor in cursors:raise MCPError('Invalid MCP tool-list cursor.')
            cursors.add(cursor)
        raise MCPError('MCP tool listing exceeds ten pages.')

    def call_read_tool(self,name,arguments,approved):
        if name not in approved or not isinstance(arguments,dict):
            raise MCPError('Tool is not explicitly approved for read-only sync or arguments are invalid.')
        if name not in {tool['name'] for tool in self.list_tools()}:
            raise MCPError('Approved tool was not advertised by this MCP server.')
        result=self.request('tools/call',{'name':name,'arguments':arguments})
        if result.get('isError'):raise MCPError('MCP read tool failed; no evidence was saved.')
        return result

    def close(self):
        self.stop.set()
        if self.process is None:return
        try:self.process.stdin.close()
        except OSError:pass
        try:self.process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=1)
        self.process.stdout.close()
        for thread in (self.reader,self.writer):
            if thread is not None:thread.join(timeout=1)
        self.process=None
