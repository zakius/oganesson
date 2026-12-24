#!/usr/bin/env python3
"""The WebExtensions climb's test score (dubna's webextensions/README.md,
"Test score"): Firefox's own WebExtensions tests, ported to this harness, run
in oganesson.

  firefox_tests.py [--only PORT[,PORT...]] [--dubna DIR] [--jobs N]

It runs the port (`port` in dubna's webextensions/firefox-tests.json, a file
in firefox/ made with extension_test_utils.py) of each test file whose state
is `ported`, each port in a process and a browser of its own, --jobs of
them at a time (by default half the CPUs, at most 16). A port passes when all its tests pass.

A test that fails in the committed score waits for something not built yet,
most of them until a timeout, so a full run leaves it out until its API may
have changed: until the code or the port changed since that score in a line or
a file with a word of the port's file name in it ("cookies" or "partition" for
test_ext_cookies_partitionKey.py), or the browser moved to another Chromium
milestone. In the 66 scores until 2026-12-23, that rule runs all 115 ports with
a test that began to pass.

A full run writes <dubna>/webextensions/score/oganesson-firefox-tests.json:
the date, the browser's version, the commits it was built from, how many
ported files pass, how many are ported, how many files there are that aren't
`n/a`, and each ported file's result with its first failure and the tests that
pass. --only (ports' file names, such as firefox/test_ext_scripting_mv2.py)
runs all the tests of those and writes nothing. Either way it prints each
port's result next to the committed score's (HEAD of the --dubna tree, so a
rerun compares with the same score), then each of its tests: pass, FAIL, or
known for one left out. It exits 3 when a test that passed then and still
exists doesn't pass now (DOWN), and keeps the profiles and logs of that port's
failed tests (OGANESSON_E2E_KEEP=1 keeps every port's); any other exit status
but 0 means the run itself failed.

A port that the list sets `ported` only in a dubna worktree runs with
--dubna pointing there.

The run holds the builds lock, the file $BUILDS_LOCK names, and runs the
browser from OGANESSON_BINARY, by default the release build in work/.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
os.environ.setdefault('OGANESSON_BINARY',
                      str(ROOT / 'work/helium-linux/build/src/out/Release/oganesson'))
os.environ.setdefault('TMPDIR', str(ROOT / 'work/tmp'))
# pylint: disable=wrong-import-position
from corpus import hold_builds_lock, version  # noqa: E402
from harness import BINARY, KEEP  # noqa: E402
from run import TIMES  # noqa: E402

# A port's slowest run, with its browser's start and stop.
TIMEOUT = 600
# The longest failure a score keeps.
ERROR_LENGTH = 300
# The exit status for a drop; 1 is any other failure of the run.
DOWN = 3
# The ports' processes that run now, for an interrupt to stop, and the
# interrupt's flag, for a port that starts while it stops the others.
RUNNING = set()
STOP = threading.Event()
# The repositories that the browser is built from.
REPOSITORIES = {'oganesson': ROOT, 'dubna': ROOT / 'dubna'}


def first_failure(output):
    """The first failure's message in unittest's output: the line after the
    traceback that the first FAIL or ERROR block ends with."""
    blocks = re.split(r'^={70}$', output, flags=re.M)[1:]
    for block in blocks:
        lines = [line for line in block.splitlines() if line.strip()]
        trace = next((i for i, line in enumerate(lines) if line.startswith('Traceback')), None)
        if trace is not None:
            message = next((line for line in lines[trace + 1:] if not line.startswith(' ')), '')
            return f'{lines[0].strip()}: {message.strip()}'[:ERROR_LENGTH]
    return output.strip().splitlines()[-1][:ERROR_LENGTH] if output.strip() else 'no output'


def failed_tests(output):
    """The tests that failed or errored, from the headers of unittest's
    failure blocks: a test's own "... FAIL" line may have other output in it."""
    return sorted(set(re.findall(r'^(?:FAIL|ERROR): (test_\w+) \(', output, re.M)))


def test_names(module):
    """The names of the module's tests, without running them."""
    names = []
    pending = [unittest.defaultTestLoader.loadTestsFromName(module)]
    while pending:
        for test in pending.pop():
            if isinstance(test, unittest.TestSuite):
                pending.append(test)
            else:
                names.append(test.id().rsplit('.', 1)[-1])
    return sorted(names)


def committed_score(dubna, score_path):
    """The score committed in the dubna tree (its HEAD), which no run
    overwrites; the file itself when the tree isn't a Git checkout."""
    relative = score_path.relative_to(dubna).as_posix()
    # Git's messages in English, which the check below reads.
    shown = subprocess.run(['git', '-C', str(dubna), 'show', f'HEAD:{relative}'],
                           capture_output=True, text=True, check=False,
                           env=dict(os.environ, LC_ALL='C', LANGUAGE='C'))
    if shown.returncode == 0:
        return json.loads(shown.stdout)
    if not (dubna / '.git').exists():
        return json.loads(score_path.read_text()) if score_path.is_file() else {}
    # Not committed yet: nothing to compare with. Any other failure (an
    # unsafe owner, a broken worktree) would hide every drop, so it stops.
    if re.search(r"does not exist in 'HEAD'|but not in 'HEAD'|invalid object name 'HEAD'",
                 shown.stderr):
        return {}
    sys.exit(f'firefox_tests.py: no committed score in {dubna}: {shown.stderr.strip()}')


def words(text):
    """The words in the text's names, in lower case and the singular:
    contextMenus and context_menu both have context and menu."""
    return {word.lower().rstrip('s')
            for word in re.findall(r'[A-Z]?[a-z][a-z0-9]*|[A-Z]+(?![a-z])', text)}


def port_words(port):
    """The words that say what a port tests, from its file name. Words of two
    letters, such as "on", say nothing."""
    return {word for word in words(Path(port).stem)
            if len(word) > 2} - {'test', 'ext', 'browser'}


def changed_words(old):
    """The words of what changed since the old score's run: the changed lines
    and file names of the browser's source, and the changed ports' names. None
    when anything may have changed: a new Chromium milestone, or a score
    without its commits here."""
    def milestone(browser):
        return re.search(r'\d+', browser).group()

    if 'commits' not in old or milestone(old['browser']) != milestone(version()):
        return None
    changed = []
    for name, *diff in (
            ('oganesson', '-U0', 'src', 'patches', 'late', 'linux/late',
             'tools/e2e/extension_test_utils.py'),
            ('oganesson', '--name-only', 'tools/e2e/firefox'),
            ('dubna', '-U0', 'src', 'patches')):
        shown = subprocess.run(['git', '-C', str(REPOSITORIES[name]), 'diff', diff[0],
                                old['commits'][name], '--', *diff[1:]],
                               capture_output=True, text=True, errors='replace', check=False)
        if shown.returncode != 0:
            return None
        # Not the unchanged function names in the @@ lines.
        changed += [line for line in shown.stdout.splitlines() if not line.startswith('@@')]
    return words('\n'.join(changed))


def module_of(port):
    return port.removesuffix('.py').replace('/', '.')


def run_port(port, names):
    """Whether the port's tests `names` pass, its first failure, those that
    pass, and the folders its browsers kept (harness.py's "kept <root>" lines:
    a failed test's profile and log)."""
    if not names:
        return True, None, [], []
    with subprocess.Popen([sys.executable, '-m', 'unittest', '-v',
                           *(f'-k*.{name}' for name in names), module_of(port)], cwd=HERE,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as child:
        RUNNING.add(child)
        if STOP.is_set():
            child.terminate()
        try:
            output = child.communicate(timeout=TIMEOUT)[0]
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            # Killed: its browsers' folders stay in TMPDIR, unnamed.
            return False, f'timed out after {TIMEOUT}s', [], []
        finally:
            RUNNING.discard(child)
    kept = [Path(root) for root in re.findall(r'^ +kept (\S+) \(log: ', output, re.M)]
    if child.returncode == 0:
        return True, None, names, kept
    failed = failed_tests(output)
    # A failure outside the tests (a setUpClass of any of the port's
    # classes, whose tests then don't run) fails them all.
    outside = re.search(r'^(?:FAIL|ERROR): (?!test_)\w+ \(', output, re.M)
    passing = ([name for name in names if name not in failed]
               if failed and not outside else [])
    return False, first_failure(output), passing, kept


def timed_port(port, names):
    """run_port(), and how many seconds it took."""
    start = time.monotonic()
    return run_port(port, names), round(time.monotonic() - start, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', help='the ports to run, comma-separated')
    parser.add_argument('--dubna', type=Path, default=ROOT / 'dubna',
                        help='the dubna checkout: its firefox-tests.json, and the score it gets')
    parser.add_argument('-j', '--jobs', type=int, default=max(1, min(16, os.cpu_count() // 2)),
                        help='how many ports run at once')
    args = parser.parse_args()
    if not BINARY.is_file():
        sys.exit(f'no browser binary at {BINARY}; run ./oganesson.py build --release')
    tests = json.loads((args.dubna / 'webextensions/firefox-tests.json').read_text())['tests']
    ported = [t for t in tests if t['state'] == 'ported']
    if args.only:
        only = set(args.only.split(','))
        ported = [t for t in ported if t['port'] in only]
        # One port may stand for two of Firefox's files.
        if unknown := only - {t['port'] for t in ported}:
            sys.exit(f"not ported: {unknown}")
    missing = [t['port'] for t in ported if not (HERE / t['port']).is_file()]
    if missing:
        sys.exit(f'ports missing from {HERE}: {missing}')
    score_path = args.dubna / 'webextensions/score/oganesson-firefox-tests.json'
    # Read first: a run that can't compare stops before it starts.
    old = committed_score(args.dubna, score_path)
    lock = hold_builds_lock()  # noqa: F841 (held until exit)
    results = {}
    # The folders that failed tests kept go unless their port has a drop (or
    # OGANESSON_E2E_KEEP=1): most failures are known gaps.
    kept = {}
    try:
        return compare(ported, results, kept, old, args, tests, score_path)
    except BaseException:
        for roots in kept.values():
            for root in roots:
                if root.exists():
                    print(f'  left {root}', file=sys.stderr)
        raise


def compare(ported, results, kept, score, args, tests, score_path):
    """Runs the ports, prints each one's result next to the committed
    score's, and writes the score unless --only; the exit status."""
    # Each port's tests, and those of them that a full run leaves out.
    names = {test['path']: test_names(module_of(test['port'])) for test in ported}
    old = score.get('tests', {})
    changed = None if args.only else changed_words(score)
    known = {test['path']: set() for test in ported}
    if changed is not None:
        for test in ported:
            path = test['path']
            if path in old and not port_words(test['port']) & changed:
                known[path] = set(names[path]) - set(old[path]['passing'])
        print(f'{sum(map(len, known.values()))} known failures left out: nothing they test changed')
    with ThreadPoolExecutor(args.jobs) as pool:
        try:
            # The longest ports first, as run.py does, so none starts last; one
            # not timed yet may be long.
            times = json.loads(TIMES.read_text()) if TIMES.exists() else {}
            runs = {test['path']: pool.submit(
                        timed_port, test['port'],
                        [name for name in names[test['path']] if name not in known[test['path']]])
                    for test in sorted(ported, key=lambda test: -times.get(test['port'], TIMEOUT))}
            for number, test in enumerate(ported, 1):
                path = test['path']
                run, took = runs[path].result()
                if not known[path]:
                    times[test['port']] = took
                passed, error, passing, kept[path] = run
                if known[path]:
                    passed, error = False, error or old[path]['error']
                results[path] = {'port': test['port'], 'passed': passed, 'error': error,
                                 'passing': passing}
                print(f"{number}/{len(ported)} {'pass' if passed else 'FAIL'} {test['port']}"
                      f" ({took} s){'  ' + error if error else ''}", flush=True)
        except BaseException:
            # An interrupt (harness.py makes SIGTERM one) reaches this thread
            # alone: stop the running ports, or the pool waits for them with
            # the builds lock held.
            STOP.set()
            pool.shutdown(wait=False, cancel_futures=True)
            for child in list(RUNNING):
                child.terminate()
            raise
    TIMES.write_text(json.dumps(times, indent=0, sort_keys=True))
    down = False
    for path, result in results.items():
        before = old.get(path)
        # A test that passed in the score before this run, still exists, and
        # doesn't pass now: a renamed or removed test isn't a drop.
        new = sorted((set(before.get('passing', [])) & set(names[path])) - set(result['passing'])
                     if before else [])
        down = down or bool(new)
        print(f"{result['port']}: {before['passed'] if before else '-'} -> {result['passed']}"
              f"{'  DOWN: ' + ', '.join(new) if new else ''}")
        for root in kept[path]:
            if new or KEEP:
                print(f'  kept {root}')
            else:
                shutil.rmtree(root, ignore_errors=True)
                if root.exists():  # A browser that outlived its port wrote on.
                    print(f'  could not remove {root}')
        for name in names[path]:
            print('  pass' if name in result['passing'] else
                  '  known' if name in known[path] else '  FAIL', name)
    if args.only:
        return DOWN if down else 0
    score = {
        'date': datetime.date.today().isoformat(),
        'browser': version(),
        'commits': {name: subprocess.run(['git', '-C', str(tree), 'rev-parse', 'HEAD'], check=True,
                                         capture_output=True, text=True).stdout.strip()
                    for name, tree in REPOSITORIES.items()},
        'passing': sum(1 for r in results.values() if r['passed']),
        'ported': len(results),
        'total': sum(1 for t in tests if t['state'] != 'n/a'),
        'tests': results,
    }
    score_path.parent.mkdir(exist_ok=True)
    score_path.write_text(json.dumps(score, indent=1, ensure_ascii=False) + '\n')
    print(f"{score_path}: {score['passing']} of {score['ported']} ported files pass, "
          f"of {score['total']}")
    return DOWN if down else 0


if __name__ == '__main__':
    sys.exit(main())
