#!/usr/bin/env python3
"""Portable, model-free test suites. Native/model verification is explicit and separate."""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITES = ('unit', 'integration', 'tools', 'frontend')


def suite_command(suite, node):
    if suite == 'frontend':
        tests = sorted((ROOT / 'tests/frontend').glob('test_*.mjs'))
        return [node, '--test', *map(str, tests)]
    return [sys.executable, '-X', 'utf8', '-m', 'unittest', 'discover',
            '-s', f'tests/{suite}', '-t', '.', '-v']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite', nargs='?', choices=(*SUITES, 'all'), default='all')
    args = parser.parse_args()
    selected = SUITES if args.suite == 'all' else (args.suite,)
    node = shutil.which('node') if 'frontend' in selected else None
    results = {}
    for suite in selected:
        print(f'\n{suite}', flush=True)
        if suite == 'frontend' and not node:
            print('Node.js is required for frontend development tests.', file=sys.stderr)
            results[suite] = 1
        else:
            results[suite] = subprocess.run(suite_command(suite, node), cwd=ROOT).returncode

    print('\nTest results', flush=True)
    for suite, code in results.items():
        print(f'{suite}: {"PASS" if code == 0 else f"FAIL (exit {code})"}', flush=True)
    return int(any(results.values()))


if __name__ == '__main__':
    sys.exit(main())
