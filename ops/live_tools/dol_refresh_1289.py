#!/usr/bin/env python3
"""LIVE TOOLS ON GITHUB (1289, 19 Dec 2026; no AI): the 1052 refresh of the Department of Labor's State claims files (1032 data/dol/ar539.csv,
ar5159.csv), with the download repaired. Since about 17 December 2026 the Department answers a browser or custom User-Agent with a short
page or 403; code/dol_refresh_1052.py sent "Mozilla/5.0 (research data collector)", caught the error and returned 0, so the live tools
kept the held file and the State pages stayed a week behind without any step failing. Here the file is fetched with plain curl (what
s2/state539_live.py and the source gate use), a short answer is not a file, and a download that fails makes the step return non-zero so
the log says so. Every other rule is the 1052 script's: the held file is replaced only when the new one parses with the same columns, its
newest report date is no earlier than the held one's, and it differs; the held file is first copied unchanged to
_dated_copies/dol_asof_<its modified date>/ (nothing is deleted). Writes $LT_OUT/dol_refresh_1052.json."""
import os, io, sys, json, time, shutil, subprocess
import pandas as pd
ROOT = os.path.expanduser('~/Projects/Onset Detector Data'); DOL = os.path.join(ROOT, '1032_state_recession_indicator_all_states_dc_2026-11-09', 'data', 'dol')
OUTD = os.environ.get('LT_OUT') or '/tmp'
def log(*a): print(time.strftime('%H:%M:%S'), *a, flush=True)
MIN = {'ar539.csv': 5_000_000, 'ar5159.csv': 500_000}   # a refusal page is a few hundred bytes; never above half the held file's size
def fetch(name):
    """the file's bytes by plain curl (no agent first, then a browser's), or (None, why)"""
    url = 'https://oui.doleta.gov/unemploy/csv/' + name; tmp = os.path.join(OUTD, name + '.dl'); why = []
    floor = min(MIN.get(name, 100_000), os.path.getsize(os.path.join(DOL, name)) // 2)
    for extra in ([], ['-A', 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36']):
        for k in range(2):
            try:
                if os.path.exists(tmp): os.remove(tmp)
                r = subprocess.run(['curl', '-sSL', '--fail', '--max-time', '300', '-o', tmp] + extra + [url], capture_output=True, text=True, timeout=330)
                n = os.path.getsize(tmp) if os.path.exists(tmp) else 0
                if r.returncode == 0 and n >= floor:
                    b = open(tmp, 'rb').read(); os.remove(tmp); return b, ''
                why.append(f'curl {r.returncode} {n} bytes {(r.stderr or "").strip()[:80]}')
            except Exception as e: why.append(f'{type(e).__name__} {e}'[:100])
            time.sleep(5)
    return None, 'not downloaded: ' + '; '.join(why)
def one(name):
    p = os.path.join(DOL, name); old = pd.read_csv(p, low_memory=False, usecols=['st', 'rptdate']); held_last = str(old.rptdate.max())
    b, err = fetch(name)
    if b is None: return dict(file=name, before=held_last, after=held_last, changed=False, failed=True, note=err[:200])
    if b == open(p, 'rb').read(): return dict(file=name, before=held_last, after=held_last, changed=False, note='identical to the held file')
    try:
        n = pd.read_csv(io.BytesIO(b), low_memory=False); oc = list(pd.read_csv(p, nrows=0).columns)
        assert list(n.columns) == oc, f'columns differ: {list(n.columns)[:6]}'; new_last = str(n.rptdate.max()); assert n.st.nunique() >= 50
    except Exception as e: return dict(file=name, before=held_last, after=held_last, changed=False, note=f'new file does not parse: {e}'[:200])
    if new_last < held_last: return dict(file=name, before=held_last, after=held_last, changed=False, note=f'new file ends {new_last}; held kept')
    dst = os.path.join(os.path.dirname(DOL), '_dated_copies', 'dol_asof_' + time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(p)))); os.makedirs(dst, exist_ok=True)
    if not os.path.exists(os.path.join(dst, name)): shutil.copy2(p, os.path.join(dst, name))
    open(p + '.tmp1052', 'wb').write(b); os.replace(p + '.tmp1052', p)
    return dict(file=name, before=held_last, after=new_last, changed=True, note='oui.doleta.gov', copy=dst)
if __name__ == '__main__':
    os.makedirs(OUTD, exist_ok=True); R = dict(run=time.strftime('%Y-%m-%dT%H:%M:%S%z'), files=[one('ar539.csv'), one('ar5159.csv')]); R['changed'] = any(f['changed'] for f in R['files'])
    log(json.dumps(R)); json.dump(R, open(os.path.join(OUTD, 'dol_refresh_1052.json'), 'w'), indent=1)
    if any(f.get('failed') for f in R['files']): sys.exit(3)
