"""Standard-library line coverage. No branch or native desktop coverage claimed."""
import argparse
from pathlib import Path
import sys
import threading
import trace
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests'))
parser=argparse.ArgumentParser()
parser.add_argument('--baseline',action='store_true',help='Exclude the new companion and worker tests.')
parser.add_argument('--output',default='coverage-report')
parser.add_argument('--fail-under',type=float,default=100.0)
args=parser.parse_args()

def run():
    suite=unittest.TestSuite()
    for path in sorted((ROOT/'tests').glob('test_*.py')):
        if args.baseline and path.name in ('test_companion.py','test_scheduler_worker.py','test_runtime.py'):
            continue
        suite.addTests(unittest.defaultTestLoader.loadTestsFromName(path.stem))
    return unittest.TextTestRunner(verbosity=1).run(suite)

tracer=trace.Trace(count=True,trace=False,ignoredirs=[sys.prefix,sys.base_prefix])
previous_thread_trace=threading.gettrace()
threading.settrace(tracer.globaltrace)
try:
    result=tracer.runfunc(run)
finally:
    threading.settrace(previous_thread_trace)
counts=tracer.results().counts
targets={str(ROOT/'app/main.py'),str(ROOT/'companion/windows_alerts.py')}
filtered={key:value for key,value in counts.items() if key[0] in targets}
trace.CoverageResults(counts=filtered).write_results(show_missing=True,summary=True,coverdir=args.output)
coverage_passed=True
for path in sorted(targets):
    # Use the same executable-line definition as the standard-library trace report.
    # Bytecode may include synthetic None/0 metadata, which is not a source line.
    executable={line for line in trace._find_executable_linenos(path) if isinstance(line,int) and line>0}
    covered={line for (filename,line),count in filtered.items() if filename==path and count>0}
    missing=sorted(executable-covered)
    percentage=100.0*len(executable & covered)/len(executable) if executable else 100.0
    print(Path(path).relative_to(ROOT),f'{percentage:.2f}%', 'missing lines:',missing)
    coverage_passed=coverage_passed and percentage>=args.fail_under
raise SystemExit(0 if result.wasSuccessful() and coverage_passed else 1)
