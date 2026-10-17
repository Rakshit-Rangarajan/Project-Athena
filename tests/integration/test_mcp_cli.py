import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unit.test_mcp_sync import profile

class RealSetupCLITest(unittest.TestCase):
    def test_inventory_discovery_and_sync_end_to_end(self):
        root=Path(__file__).parents[2]
        with tempfile.TemporaryDirectory() as folder:
            config=Path(folder)/'config.json';mapping=Path(folder)/'profile.json'
            config.write_text(json.dumps({'mcpServers':{'fixture':{'command':sys.executable,'args':[str(root/'tests/fixtures/mcp_server.py')]}}}))
            mapping.write_text(json.dumps(profile()))
            environment=dict(os.environ,ASSISTANT_DATA_DIR=str(Path(folder)/'data'))
            def run(action,extra=()):
                result=subprocess.run([sys.executable,'-m','app.mcp_setup',action,'--config',str(config),*extra],cwd=root,env=environment,capture_output=True,text=True,timeout=10)
                self.assertEqual(result.returncode,0,result.stderr)
                return json.loads(result.stdout)
            self.assertEqual(run('inventory')[0]['name'],'fixture')
            self.assertEqual(run('discover',['--server','fixture'])['tools'][0]['name'],'read_records')
            arguments=['--server','fixture','--profile',str(mapping)]
            self.assertEqual(run('sync',arguments)['counts']['added'],1)
            self.assertEqual(run('sync',arguments)['counts']['unchanged'],1)
