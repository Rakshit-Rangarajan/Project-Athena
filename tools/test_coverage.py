"""Standard-library line coverage. No branch or native desktop coverage claimed."""
import argparse
from pathlib import Path
import sys
import threading
import trace
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
parser=argparse.ArgumentParser()
parser.add_argument('--baseline',action='store_true',help='Exclude the new companion and worker tests.')
parser.add_argument('--output',default='coverage-report')
parser.add_argument('--fail-under',type=float,default=100.0)

def run(args):
    suite=unittest.TestSuite()
    for path in sorted((ROOT/'tests').rglob('test_*.py')):
        if args.baseline and path.name in ('test_companion.py','test_scheduler_worker.py','test_runtime.py','test_coverage_tool.py'):
            continue
        suite.addTests(unittest.defaultTestLoader.loadTestsFromName('.'.join(path.relative_to(ROOT/'tests').with_suffix('').parts)))
    return unittest.TextTestRunner(verbosity=1).run(suite)

def executable_lines(path):
    return {line for line in trace._find_executable_linenos(path) if isinstance(line,int) and line>0}

def main():
    args=parser.parse_args()
    tracer=trace.Trace(count=True,trace=False,ignoredirs=[sys.prefix,sys.base_prefix])
    previous_thread_trace=threading.gettrace()
    threading.settrace(tracer.globaltrace)
    try:
        result=tracer.runfunc(run,args)
    finally:
        threading.settrace(previous_thread_trace)
    counts=tracer.results().counts
    targets={str(path) for folder in ('app','companion') for path in (ROOT/folder).rglob('*.py')}
    filtered={key:value for key,value in counts.items() if key[0] in targets}
    trace.CoverageResults(counts=filtered).write_results(show_missing=True,summary=True,coverdir=args.output)
    coverage_passed=True
    for path in sorted(targets):
        # Use the same executable-line definition as the standard-library trace report.
        # Bytecode may include synthetic None/0 metadata, which is not a source line.
        executable=executable_lines(path)
        covered={line for (filename,line),count in filtered.items() if filename==path and count>0}
        missing=sorted(executable-covered)
        percentage=100.0*len(executable & covered)/len(executable) if executable else 100.0
        print(Path(path).relative_to(ROOT),f'{percentage:.2f}%', 'missing lines:',missing)
        coverage_passed=coverage_passed and percentage>=args.fail_under
    return 0 if result.wasSuccessful() and coverage_passed else 1

if __name__=='__main__':
    raise SystemExit(main())

