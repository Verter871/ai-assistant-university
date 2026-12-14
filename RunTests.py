r"""Run without touching production requests, profiles, activity or hash-chain DBs.
Usage: .venv\Scripts\python.exe -B <package>\RunTests.py --project <project>
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
import time
import types
import unittest
from unittest.mock import Mock

sys.dont_write_bytecode = True


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--project', type=Path, default=Path(__file__).resolve().parent)
    cli.add_argument('--baseline', action='store_true', help='Evaluate original classifier only')
    cli.add_argument('--report', type=Path, help='Save the final quality report')
    args = cli.parse_args()
    package = Path(__file__).resolve().parent
    project = args.project.resolve()
    sys.path[:0] = [str(project if args.baseline else package), str(project)]
    os.environ['MAGIC_TEST_SOURCE_ROOT'] = str(project)
    for name, attrs in {
        'requests': {'register_request': Mock(return_value=1), 'get_requests': Mock(return_value=[])},
        'activity': {'log_event': Mock(), 'generate_report': Mock(return_value='')},
    }.items():
        stub = types.ModuleType(name)
        stub.__dict__.update(attrs)
        sys.modules[name] = stub
    import database
    database.DB_PATH = project / 'data/university.db'
    import classifier
    classifier.KB_PATH = project / 'data/knowledge_base.json'
    import agent
    datasets = {name: json.loads((package / 'tests' / name).read_text('utf-8'))
                for name in ['student_queries.json', 'challenge_queries.json']}
    cases = [case for values in datasets.values() for case in values]
    start = time.perf_counter()
    correct, wrong_answers, errors = 0, 0, []
    for case in cases:
        result = agent.CLASSIFIER.classify(case['text'])
        observed = result.get('id') or result.get('intent')
        correct += observed == case['expected']
        if case['expected'] == 'unknown' and result.get('type') in {'database', 'static', 'escalation'}:
            wrong_answers += 1
        if observed != case['expected']:
            errors.append(dict(text=case['text'], expected=case['expected'], observed=observed))
    report = dict(mode='baseline' if args.baseline else 'updated', queries=len(cases),
                  correct=correct, false_answers_on_unknown=wrong_answers,
                  unknown_queries=sum(c['expected'] == 'unknown' for c in cases),
                  seconds=round(time.perf_counter()-start, 3), errors=errors)
    print(json.dumps({k: v for k, v in report.items() if k != 'errors'}, ensure_ascii=False))
    if errors:
        print(json.dumps(errors[:20], ensure_ascii=False))
    if args.baseline:
        if args.report:
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        return 0
    suite = unittest.TestSuite()
    for path in [package/'tests/test_quality.py', package/'tests/test_student_profile.py',
                 project/'tests/test_agent.py', package/'tests/test_dialogue.py',
                 project/'tests/test_parser.py', project/'tests/test_classifier.py',
                 project/'tests/test_database.py']:
        if not path.exists():
            raise FileNotFoundError(path)
        spec = importlib.util.spec_from_file_location('quality_' + path.stem, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(module))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    report.update(test_methods=result.testsRun, failures=len(result.failures), errors_in_tests=len(result.errors),
                  passed=result.wasSuccessful() and not errors,
                  formatting_variants=3*sum(c['expected'].startswith('Q') for c in datasets['student_queries.json']),
                  note='Curated regression suite, not an independent general language benchmark.')
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return 0 if result.wasSuccessful() and not errors else 1


if __name__ == '__main__':
    raise SystemExit(main())
