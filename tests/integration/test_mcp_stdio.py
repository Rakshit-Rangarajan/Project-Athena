import sys
import unittest
from pathlib import Path
from app.mcp_stdio import StdioClient,MCPError

def fixture_client(mode='normal',timeout=2):
    return StdioClient({'command':[sys.executable,str(Path(__file__).parents[1]/'fixtures/mcp_server.py'),mode],'env':{},'cwd':str(Path(__file__).parents[2])},'Test',timeout)

class RealStdioTest(unittest.TestCase):
    def test_handshake_discovery_and_call_with_real_local_process(self):
        c=fixture_client()
        with c:
            self.assertEqual(c.list_tools()[0]['name'],'read_records')
            result=c.call_read_tool('read_records',{},['read_records'])
            self.assertEqual(result['structuredContent']['items'][0]['id'],'mail-1')
        self.assertIsNone(c.process)

    def test_failure_modes_cleanup_without_live_services(self):
        for mode in ('bad-json','unsupported','hang'):
            c=fixture_client(mode,timeout=0.2)
            with self.subTest(mode=mode),self.assertRaises(MCPError):
                with c:pass
            self.assertIsNone(c.process)
        c=fixture_client('tool-error')
        with c:
            with self.assertRaises(MCPError) as error:c.call_read_tool('read_records',{},['read_records'])
            self.assertNotIn('private server detail',str(error.exception))
