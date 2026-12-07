#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""THE SECOND KEY'S VERDICTS (1283, 6 December 2026). bhs_build.py now takes a closer's stored result when the function, its arguments and
the content of every object it reads are the ones the result was computed from (the second key), and for every result it takes that way
a copy of the build computes the function the old way beside the build and writes its verdict ($RUNNER_TEMP/bhs_k2_verify/v_*.json).
This step, after the publish and before the commit, waits for those verdicts (at most --wait seconds) and reads them:

  every one "the same"   the count goes into ops/state/k2_verdict.json; nothing else happens;
  one "different"        the checking copy has already put the computed result in the store and removed the note. This step switches
                         reuse off (ops/state/k2_off: bhs_build.py computes everything again until a person removes the file), tells
                         the phone and starts a build, which publishes the computed result. On a test branch it only says so.
  some not back in time  counted as unchecked; nothing else happens (the next build that recomputes them compares them, as since 1270).

Never fails the run. No AI.   python3 ops/k2_verdict.py [--wait 240]"""
import glob, json, os, subprocess, sys, time, urllib.request
OPS = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(OPS)
D = os.path.join(os.environ.get('RUNNER_TEMP') or '/tmp', 'bhs_k2_verify')
STATE = os.path.join(OPS, 'state', 'k2_verdict.json'); OFF = os.path.join(OPS, 'state', 'k2_off')
TEST = os.environ.get('OPS_TEST') == '1' or os.environ.get('GITHUB_REF_NAME', 'main') != 'main'


def main():
    wait = int(sys.argv[sys.argv.index('--wait') + 1]) if '--wait' in sys.argv else 240
    try: exp = json.load(open(os.path.join(D, 'expected.json')))
    except Exception:
        print('second key: nothing was returned by it in this run'); return
    t0 = time.time()
    while time.time() - t0 < wait and len(glob.glob(os.path.join(D, 'v_*.json'))) < exp.get('checking', 0): time.sleep(2)
    V = []
    for f in sorted(glob.glob(os.path.join(D, 'v_*.json'))):
        try: V.append(json.load(open(f)))
        except Exception: pass
    same = [v for v in V if v.get('same') is True]; wrong = [v for v in V if v.get('same') is False]; err = [v for v in V if 'same' not in v]
    unchecked = max(0, exp.get('checking', 0) - len(V)) + len(err) + max(0, exp.get('reused', 0) - exp.get('checking', 0))
    line = 'second key: %d returned by it; checked beside the build: %d the same, %d DIFFERENT, %d not checked (waited %d s; the checks took %.0f s of computing)' % (
        exp.get('reused', 0), len(same), len(wrong), unchecked, time.time() - t0, sum(v.get('seconds') or 0 for v in V))
    print(line)
    for v in err[:5]: print('   not checked:', v.get('fn'), v.get('args'), v.get('error'))
    try: S = json.load(open(STATE))
    except Exception: S = {'since': time.strftime('%Y-%m-%d'), 'runs': 0, 'reused': 0, 'same': 0, 'different': 0, 'unchecked': 0}
    S['runs'] += 1; S['reused'] += exp.get('reused', 0); S['same'] += len(same); S['different'] += len(wrong); S['unchecked'] += unchecked
    S['last'] = dict(at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), run=os.environ.get('GITHUB_RUN_ID'), reused=exp.get('reused', 0), same=len(same),
                     different=[(v.get('fn'), v.get('args')) for v in wrong], unchecked=unchecked, test=TEST)
    os.makedirs(os.path.dirname(STATE), exist_ok=True); json.dump(S, open(STATE, 'w'), indent=1)
    if not wrong: return
    names = ', '.join('%s%s' % (v.get('fn'), v.get('args')) for v in wrong[:4])
    msg = ('The second key returned %d stored closer result(s) that the check computed differently: %s. The computed results are in the store, '
           'reuse is switched off (ops/state/k2_off) and a build has been started; the site carries the returned results until it publishes.' % (len(wrong), names))
    print('second key: DIFFERENT. ' + msg)
    open(OFF, 'w').write('%s run %s: %s\nRemove this file to let the second key return results again.\n' % (time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), os.environ.get('GITHUB_RUN_ID'), names))
    if TEST:
        print('second key: [TEST] the phone is not told and no build is started from a test branch'); return
    topic = os.environ.get('NTFY_TOPIC', '')
    if topic:
        try:
            rq = urllib.request.Request('https://ntfy.sh/' + topic, data=msg.encode('utf-8'),
                                        headers={'Title': 'CHECK: a reused result was wrong; rebuilding (second key)', 'Priority': '5',
                                                 'Click': 'https://github.com/%s/actions/runs/%s' % (os.environ.get('GITHUB_REPOSITORY', ''), os.environ.get('GITHUB_RUN_ID', ''))})
            urllib.request.urlopen(rq, timeout=20).read(); print('second key: the phone was told')
        except Exception as e: print('second key: the phone was NOT told (%s)' % type(e).__name__)
    try:
        r = subprocess.run(['gh', 'workflow', 'run', 'update.yml', '--ref', 'main', '-f', 'mode=build'], capture_output=True, text=True, timeout=60)
        print('second key: a build was started' if r.returncode == 0 else 'second key: a build could NOT be started (%s)' % (r.stderr.strip()[:200]))
    except Exception as e: print('second key: a build could NOT be started (%s)' % type(e).__name__)


if __name__ == '__main__':
    try: main()
    except Exception as e: print('second key: the verdicts were not read (%s: %s)' % (type(e).__name__, e))
    sys.exit(0)
