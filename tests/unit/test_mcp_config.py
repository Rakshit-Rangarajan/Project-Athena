import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import mcp_config as c

class MCPConfigTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'config.json'

    def config(self,entry):
        self.path.write_text(json.dumps({'mcpServers':{'outlook':entry}}))
        return self.path

    def test_explicit_stdio_config_and_minimal_environment(self):
        path=self.config({'command':'${PYTHON}','args':['${SCRIPT:-server.py}'],'env':{'TOKEN':'${WORK_TOKEN}'},'cwd':'runtime'})
        server=c.load_server(path,'outlook',environment={'PYTHON':'python','PATH':'bin','WORK_TOKEN':'private','UNRELATED_SECRET':'never'})
        self.assertEqual(server['command'],['python','server.py'])
        self.assertEqual(server['env'],{'PATH':'bin','TOKEN':'private'})
        self.assertEqual(server['cwd'],str(path.parent/'runtime'))
        self.config({'command':'python'})
        self.assertEqual(c.load_server(path,'outlook',environment={})['cwd'],str(path.parent))

    def test_project_scope_is_explicit(self):
        self.path.write_text(json.dumps({'projects':{'C:/work':{'mcpServers':{'outlook':{'command':'python'}}}}}))
        self.assertEqual(c.load_server(self.path,'outlook',project='C:/work',environment={})['command'],['python'])
        self.assertEqual(c.server_entries(self.path),{})

    def test_rejects_unsupported_or_invalid_entries(self):
        for entry in ({'type':'http','url':'https://example.com/mcp'},{'command':'python','headersHelper':'not executed'},{'command':''},{'command':'python','args':'bad'},{'command':'python','env':{'bad=key':'value'}},{'command':'python','env':{'x':None}},{'command':'python','args':[None]}):
            with self.subTest(entry=entry),self.assertRaises(ValueError):c.load_server(self.config(entry),'outlook',environment={})
        with self.assertRaises(ValueError):c.load_server(self.config({'command':'python'}),'unknown')

    def test_invalid_json_shape_and_size(self):
        for value in ([],{'mcpServers':[]},{'mcpServers':{'bad':'not object'}}):
            self.path.write_text(json.dumps(value))
            with self.assertRaises(ValueError):c.server_entries(self.path)
        self.path.write_bytes(b' '* (c.MAX_CONFIG+1))
        with self.assertRaises(ValueError):c.read_json(self.path)

    def test_environment_expansion_validation(self):
        for value,env in [(None,{}),('bad\x00value',{}),('${MISSING}',{}),('${EMPTY}',{'EMPTY':''})]:
            with self.assertRaises(ValueError):c.expand(value,env)
        self.assertEqual(c.expand('${OPTION:-default}',{}),'default')

    def test_malformed_project_container_is_rejected(self):
        self.path.write_text(json.dumps({'projects':[]}))
        with self.assertRaises(ValueError):c.server_entries(self.path,project='C:/work')

    def test_strict_json_depth_and_nonfinite_numbers_issue_22(self):
        for value in ('['*1100+'0'+']'*1100,'{"value":NaN}','{"value":Infinity}'):
            with self.assertRaises(ValueError):c.decode_json(value)
        self.assertEqual(c.decode_json('{"value":1.5}'),{'value':1.5})
        original={'text':'quote " backslash \\ [ { ] }'}
        self.assertEqual(c.decode_json(json.dumps(original)),original)
        with patch.object(c.json,'loads',side_effect=RecursionError('decoder limit')):
            with self.assertRaises(ValueError):c.decode_json('{}')
