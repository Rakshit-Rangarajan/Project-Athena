import contextlib
import io
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
from app import mcp_setup as cli

class SetupCLITest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'config.json'
        self.path.write_text(json.dumps({'mcpServers':{'mail':{'command':'approved-server','env':{'SECRET':'private'}},'remote':{'url':'https://example.com/mcp'}}}))
        data=patch.object(cli.tracker,'DATA',Path(self.temp.name)/'data');data.start();self.addCleanup(data.stop)

    def invoke(self,args):
        with patch.object(sys,'argv',['mcp_setup']+args+['--config',str(self.path)]),contextlib.redirect_stdout(io.StringIO()) as output,contextlib.redirect_stderr(io.StringIO()) as error:
            try:cli.main()
            except SystemExit as exc:return exc.code,output.getvalue(),error.getvalue()
            return 0,output.getvalue(),error.getvalue()

    def test_inventory_does_not_start_process_or_print_credentials(self):
        with patch.object(cli,'StdioClient') as client:
            code,output,_=self.invoke(['inventory'])
            self.assertEqual(code,0);self.assertNotIn('private',output);self.assertNotIn('approved-server',output)
            self.assertEqual(json.loads(output)[1]['transport'],'http');client.assert_not_called()

    def test_discovery_and_configuration_errors_are_redacted(self):
        with patch.object(cli,'StdioClient') as client:
            client.return_value.__enter__.return_value.list_tools.return_value=[{'name':'read'}]
            self.assertEqual(json.loads(self.invoke(['discover','--server','mail'])[1])['tools'],[{'name':'read'}])
        for args in (['discover'],['discover','--server','missing'],['discover','--server','remote'],['sync','--server','mail']):
            code,output,error=self.invoke(args)
            self.assertEqual(code,1);self.assertEqual(output,'');self.assertNotIn('private',error)

    def test_sync_outputs_counts_only(self):
        path=Path(self.temp.name)/'profile.json';path.write_text('{}')
        with patch.object(cli,'sync_once',return_value={'added':2,'changed':0,'unchanged':1}) as sync:
            code,output,_=self.invoke(['sync','--server','mail','--profile',str(path)])
            self.assertEqual(code,0);self.assertEqual(json.loads(output)['counts']['added'],2)
            sync.assert_called_once()

    def test_entrypoint_inventory(self):
        with patch.object(sys,'argv',['mcp_setup','inventory','--config',str(self.path)]),contextlib.redirect_stdout(io.StringIO()) as output:
            runpy.run_path(str(Path(cli.__file__)),run_name='__main__')
        self.assertNotIn('private',output.getvalue())
