"""Single delivery verification entry for the runtime checklist.

Runs the preserved full unittest regression via check_project.py, then the
packaged takeover business scenarios. In particular ``takeover_fixture.py v2``
proves that filling beat 5 settles the waiting sixth beat for exactly six
played seconds and that takeover/closeout receipts survive a reopen and are
reclaimed by their original numbers.

Every step is sequential; the first failure is reported and exits non-zero.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run_step(argv, title):
    print(f'[verify] == {title} ==', flush=True)
    completed = subprocess.run(
        [sys.executable, '-B', *argv], cwd=ROOT,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding='utf-8', errors='replace',
    )
    output = completed.stdout or ''
    if completed.returncode != 0:
        print(output)
        print(f'[verify] FAIL {title} exit={completed.returncode}', flush=True)
        return completed.returncode or 1
    # Keep successful output focused: surface summary and scenario evidence.
    for line in output.splitlines():
        if line.startswith('TEST SUMMARY') or line.startswith('POINTWISE_SCENARIO'):
            print(line)
    print(f'[verify] PASS {title}', flush=True)
    return 0


def main():
    steps = (
        (['check_project.py'], 'original regression + takeover business tests'),
        (['takeover_fixture.py', 'v1'], 'ordinary microphone handoff (seven seconds)'),
        (['takeover_fixture.py', 'v1-gap'], 'gap closeout (four seconds) and reopen refusal'),
        (['takeover_fixture.py', 'v2'], 'takeover, beat-5 fill to six seconds, reopen reclaim'),
    )
    for argv, title in steps:
        failure = run_step(argv, title)
        if failure:
            return failure
    print('[verify] ALL CHECKS PASSED', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
