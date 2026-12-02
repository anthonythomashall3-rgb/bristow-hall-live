"""A HOLD STOPS ONLY THE PAGES THAT READ THE FAILING INPUT (1264, 2 December 2026; Anthony, 1 December: "holds limited to the pages that
use the failing input"; 2 December: "do ALL of this"). Until now one figure the source gate could not confirm held every page: on
1 December one row of the data page kept JOLTS off the whole site for hours. Now, when the gate holds:

  1. the failing pages are read from the gate's report (out/source_gate_report.json) and widened to the pages that show the same
     reading: the detector's reading is on the front page and the data page, so the three hold together; the State chronology and
     the stress map agree by construction, so they hold together; the front page, the data page and the forecaster hold alone;
  2. each held page is put back exactly as the LIVE SITE serves it now (fetched from the site itself, every file of the page), so a
     held page is the last version that passed the gate, never a page this run built;
  3. everything else is published. The phone is told which pages were held and why (ops/notify.py), and every later run tries again.

A whole hold, as before, when: every page would be held; a failure is not on a page (a source not reached, the gate itself); or any
held file cannot be fetched from the live site. The pictures of the pages are made again after the pages are put back.

    python3 ops/partial_hold.py --report R.json --site PUBLIC [--live https://...] [--pretend forecaster]     exit 0 = publish the rest, 10 = hold all
No AI."""
import os, re, sys, json, shutil, argparse, subprocess, urllib.request
GROUP = {'home': 'home', 'data': 'data', 'detector': 'detector', 'state-onset': 'state', 'stress-map': 'stress', 'forecaster': 'forecaster'}
WITH = {'detector': {'detector', 'home', 'data'}, 'home': {'home'}, 'data': {'data'}, 'state': {'state', 'stress'}, 'stress': {'state', 'stress'}, 'forecaster': {'forecaster'}}
PATHS = {'home': ['index.html'], 'data': ['data'], 'detector': ['detector'], 'state': ['state-onset'], 'stress': ['stress-map'], 'forecaster': ['forecaster']}
NAME = {'home': 'the front page', 'data': 'the data page', 'detector': 'the recession indicator', 'state': 'the State chronology', 'stress': 'the stress map', 'forecaster': 'the forecaster'}
ALL = set(WITH)


def plan(failures):
    """(held groups, None) or (None, why the whole build is held)"""
    held = set()
    for r in failures:
        g = GROUP.get(str(r.get('page', '')).split('/')[0])
        if g is None: return None, 'a failure is not on a page (%s: %s)' % (r.get('page'), str(r.get('label'))[:60])
        held |= WITH[g]
    if not held: return None, 'no failure to place'
    if held == ALL: return None, 'every page reads a failing input'
    return held, None


def files_of(site, rel):
    p = os.path.join(site, rel)
    if os.path.isfile(p): return [rel]
    return sorted(os.path.relpath(os.path.join(d, f), site) for d, _, fs in os.walk(p) for f in fs)


def fetch(url, dst):
    req = urllib.request.Request(url, headers={'User-Agent': 'bhr-dispatch-gate', 'Cache-Control': 'no-cache'})
    b = urllib.request.urlopen(req, timeout=60).read()
    if not b: raise ValueError('empty')
    os.makedirs(os.path.dirname(dst), exist_ok=True); open(dst, 'wb').write(b)
    return len(b)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--report'); ap.add_argument('--site'); ap.add_argument('--live', default='https://bristowhallsystem.pages.dev')
    ap.add_argument('--pretend'); ap.add_argument('--out', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out', 'partial_hold.json'))
    a = ap.parse_args()
    try: fails = json.load(open(a.report)).get('failures') or []
    except Exception as e:
        if not a.pretend: print('partial hold: the gate\'s report was not read (%s): the whole build is held' % e); return 10
        fails = []
    if a.pretend: fails = [{'page': a.pretend, 'label': 'a pretended failure (a test off main)', 'detail': 'simulate=partial_hold'}]
    held, why = plan(fails)
    if held is None: print('partial hold: %s: the whole build is held' % why); return 10
    tmp = a.site.rstrip('/') + '.held'; shutil.rmtree(tmp, ignore_errors=True); n = size = 0
    try:
        # the stress map is about 3,200 county files: fetched 48 at a time, and the whole fetch may take 4 minutes at most
        import time, concurrent.futures as cf
        todo = [f for g in sorted(held) for rel in PATHS[g] for f in files_of(a.site, rel)]
        def one(f):
            url = a.live.rstrip('/') + '/' + (re.sub(r'(^|/)index\.html$', r'\1', f)) + ('?t=%d' % os.getpid())
            for k in range(3):
                try: return fetch(url, os.path.join(tmp, f))
                except Exception:
                    if k == 2: raise
                    time.sleep(1 + k)
        t0 = time.time()
        with cf.ThreadPoolExecutor(48) as ex:
            for b in ex.map(one, todo):
                size += b; n += 1
                if time.time() - t0 > 240: raise TimeoutError('more than 4 minutes')
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        print('partial hold: a held page could not be fetched from the live site (%s: %s): the whole build is held' % (type(e).__name__, str(e)[:100])); return 10
    for d, _, fs in os.walk(tmp):
        for f in fs:
            src = os.path.join(d, f); dst = os.path.join(a.site, os.path.relpath(src, tmp)); shutil.copyfile(src, dst)
    shutil.rmtree(tmp, ignore_errors=True)
    # the pictures: the camera may have photographed a page this run built; stop it, and the cards step makes them again from the pages as they stand
    rt = os.environ.get('RUNNER_TEMP')
    if rt:
        subprocess.run(['pkill', '-f', 'card_shots.py'], capture_output=True)
        try: open(os.path.join(rt, 'cards.rc'), 'w').write('held\n')
        except OSError: pass
        if 'home' in held:
            try: os.remove(os.path.join(rt, 'precard', 'ok'))       # no early publish of a front page this run built
            except OSError: pass
    why_ = '; '.join(sorted({'%s: %s' % (str(r.get('label'))[:50], str(r.get('detail') or '')[:110]) for r in fails}))[:600]
    doc = dict(held=sorted(held), names=[NAME[g] for g in sorted(held)], published=[NAME[g] for g in sorted(ALL - held)], files=n, bytes=size, why=why_, failures=len(fails))
    os.makedirs(os.path.dirname(a.out), exist_ok=True); json.dump(doc, open(a.out, 'w'), indent=1)
    print('PARTIAL HOLD: %s kept as the live site has %s (%d files); %s published. Cause: %s' % (
        ', '.join(doc['names']), 'it' if len(held) == 1 else 'them', n, ', '.join(doc['published']), why_))
    return 0


if __name__ == '__main__':
    try: sys.exit(main())
    except Exception as e:
        print('partial hold: failed (%s: %s): the whole build is held' % (type(e).__name__, str(e)[:160])); sys.exit(10)
