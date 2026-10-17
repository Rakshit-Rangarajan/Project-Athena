import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('coverage_tool',Path(__file__).parents[1]/'tools/test_coverage.py')
tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(tool)

class CoverageMetadataTest(unittest.TestCase):
    def test_python_313_synthetic_markers_are_not_source_lines_issue_17(self):
        with patch.object(tool.trace,'_find_executable_linenos',return_value={None,0,-1,1,12}) as find:
            self.assertEqual(tool.executable_lines('sample.py'),{1,12})
            find.assert_called_once_with('sample.py')
