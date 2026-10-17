import os
from pathlib import Path
import platform
import sys
import tempfile
import unittest
from app import claude_bridge

class ClaudeProcessIntegrationTest(unittest.TestCase):
    @unittest.skipIf(platform.system()=='Windows','Unix executable harness; actual native Windows CLI is a pilot check.')
    def test_real_child_process_runs_fail_closed_hooks_and_preserves_raw_tool_output(self):
        with tempfile.TemporaryDirectory() as directory:
            executable=Path(directory)/'claude-harness'
            executable.write_text('#!'+sys.executable+'\n'+(Path(__file__).parents[1]/'fixtures/claude_harness.py').read_text())
            executable.chmod(0o700)
            config={'claude':str(executable),'project':'test','region':'test','model':'pinned'}
            result=claude_bridge.invoke(config,'Read one item',{'work':{'type':'http','url':'https://not-contacted.example'}},'mcp__work__read',{})
            self.assertEqual(result['structuredContent']['items'][0]['body'],'Please send report')
            self.assertNotIn('Model text',str(result))
            self.assertIn('Model text',claude_bridge.invoke(config,'Reason only'))
