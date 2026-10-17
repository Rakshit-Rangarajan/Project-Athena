import json
from pathlib import Path
import sys
import unittest
from integration import test_auth_http as auth_http
from unit.test_mcp_sync import profile
from app import host,evidence
from test_tracker import m

class NativeHostTransportTest(unittest.TestCase):
    setUp=auth_http.AuthHTTPTest.setUp
    tearDown=auth_http.AuthHTTPTest.tearDown

    def test_real_stdio_server_maps_and_uploads_two_batches_to_owner_backend(self):
        token=m.DATA/'host.token';token.write_text('h'*43)
        config=m.DATA/'mcp.json'
        fixture=Path(__file__).parents[1]/'fixtures/mcp_server.py'
        config.write_text(json.dumps({'mcpServers':{'work':{'command':sys.executable,'args':[str(fixture)]}}}))
        settings={'url':self.origin,'token_file':str(token),'mcp_config':str(config),'server':'work','transport':'stdio'}
        self.assertEqual(host.sync(settings,profile())['added'],1)
        self.assertEqual(host.checkpoint(settings,'outlook-mail'),'cursor-2')
        self.assertEqual(host.sync(settings,profile())['unchanged'],1)
        self.assertEqual(evidence.records(m.connect,'outlook-mail')[0]['text'],'Please follow up on the report.')
        self.assertEqual(len(m.tasks()),1)
