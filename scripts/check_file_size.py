#!/usr/bin/env python3
"""File-size ratchet: code files should stay under LIMIT lines; the debt above it may only go down.

Score = sum over code files of max(0, lines - LIMIT). A score, not a count: splitting a long file always lowers it,
so a refactor can never fail the gate. The ceiling lives in .file-size-ceiling (one integer, the source of truth).

    python3 scripts/check_file_size.py            # gate: fails if score > ceiling
    python3 scripts/check_file_size.py --update   # lowers the ceiling to the current score
    python3 scripts/check_file_size.py --update --allow-raise   # raises it: a deliberate, reviewed commit
    python3 scripts/check_file_size.py --report   # the files over the limit
    python3 scripts/check_file_size.py --selftest

Fail-closed: if it cannot list the files, finds fewer than MIN_FILES, misses the canary or cannot read the
ceiling, it aborts (exit 2) instead of reporting zero. See CLAUDE.md, «Gates».
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CEILING = ROOT / '.file-size-ceiling'
LIMIT = 400
EXTENSIONS = {'.py', '.sh', '.js', '.html', '.css'}
MIN_FILES = 10
CANARY = 'web/app.py'


def abort(msg):
    print(f'file-size: ABORT: {msg}', file=sys.stderr)
    sys.exit(2)


def code_files(root):
    """Tracked and untracked-but-not-ignored files: a new file counts before it is committed."""
    r = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard'], cwd=root,
                       capture_output=True, text=True)
    if r.returncode != 0:
        abort(f'git ls-files failed: {r.stderr.strip()}')
    return sorted({p for p in r.stdout.splitlines() if Path(p).suffix in EXTENSIONS and (root / p).is_file()})


def excess(root, files):
    out = {}
    for p in files:
        n = len((root / p).read_text(encoding='utf-8', errors='replace').splitlines())
        if n > LIMIT:
            out[p] = n
    return out


def score(over):
    return sum(n - LIMIT for n in over.values())


def measure(root=ROOT):
    files = code_files(root)
    if len(files) < MIN_FILES:
        abort(f'only {len(files)} code files found (expected at least {MIN_FILES}): wrong directory?')
    if CANARY not in files:
        abort(f'canary {CANARY} not in the scan: the file list is wrong')
    over = excess(root, files)
    return files, over, score(over)


def read_ceiling():
    try:
        return int(CEILING.read_text().strip())
    except (OSError, ValueError) as e:
        abort(f'cannot read {CEILING.name}: {e}')


def check(ok, msg):
    """Not `assert`: it must also hold under python -O."""
    if not ok:
        print(f'file-size: SELFTEST FAILED: {msg}', file=sys.stderr)
        sys.exit(2)


def selftest():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / 'at_limit.py').write_text('x = 1\n' * LIMIT)
        (root / 'over.py').write_text('x = 1\n' * (LIMIT + 7))
        check(score(excess(root, ['at_limit.py', 'over.py'])) == 7, 'a file 7 lines over must score 7')
        (root / 'half1.py').write_text('x = 1\n' * ((LIMIT + 7) // 2))
        (root / 'half2.py').write_text('x = 1\n' * ((LIMIT + 7) - (LIMIT + 7) // 2))
        check(score(excess(root, ['half1.py', 'half2.py'])) == 0, 'a split must lower the score')
        # the real file list (git), on this repository: the canary must be there and the floor reached
        files = code_files(ROOT)
        check(CANARY in files and len(files) >= MIN_FILES, f'git file list is wrong ({len(files)} files)')
    print('file-size: selftest OK')


FLAGS = {'--selftest', '--report', '--update', '--allow-raise'}


def main(argv):
    unknown = [a for a in argv if a not in FLAGS]
    if unknown:
        abort(f'unknown option(s): {unknown}. Options: {sorted(FLAGS)}')
    if '--selftest' in argv:
        return selftest()
    files, over, current = measure()
    if '--report' in argv:
        for p, n in sorted(over.items(), key=lambda x: -x[1]):
            print(f'{n:6d}  {p}')
    if '--update' in argv:
        if CEILING.exists() and current > read_ceiling() and '--allow-raise' not in argv:
            abort(f'the score ({current}) is above the ceiling: raising it needs --allow-raise and a reviewed commit')
        CEILING.write_text(f'{current}\n')
        print(f'file-size: ceiling set to {current}')
        return
    ceiling = read_ceiling()
    print(f'file-size: scanned {len(files)} files, {len(over)} over {LIMIT} lines, score {current}, ceiling {ceiling}')
    if current > ceiling:
        print('file-size: FAIL: a file grew past the limit. Split it, or raise the ceiling in a reviewed commit.',
              file=sys.stderr)
        sys.exit(1)
    if current < ceiling:
        print(f'file-size: the score went down: lock it in with --update (ceiling {ceiling} -> {current})')


if __name__ == '__main__':
    main(sys.argv[1:])
