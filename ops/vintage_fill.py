#!/usr/bin/env python3
"""1277 (4 December 2026). Brings a vintage table (data/onset-detector-new-2026-08-23/27_realtime_vintages/alfred_all_vintages/
<SERIES>_all_vintages.csv) up to date from ALFRED, without a key: every vintage day ALFRED lists after the table's last column is
appended under its own day. Run by hand before a replay that reads a table the daily update does not keep (W875RX1, CMRMTSPL).
The last column in hand is read again first and must equal ALFRED's; if it does not, nothing is written.
    python3 ops/vintage_fill.py W875RX1 CMRMTSPL
"""
import io, os, re, subprocess, sys, time
import pandas as pd
AL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'onset-detector-new-2026-08-23', '27_realtime_vintages', 'alfred_all_vintages')
def get(url):
    for i in range(3):
        r = subprocess.run(['curl', '-sSL', '-m', '40', url], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout: return r.stdout
        time.sleep(2)
    raise RuntimeError('not read: ' + url)
def vintage(s, d):
    t = pd.read_csv(io.StringIO(get('https://alfred.stlouisfed.org/graph/alfredgraph.csv?id=%s&vintage_date=%s' % (s, d))))
    v = pd.Series(pd.to_numeric(t.iloc[:, 1], errors='coerce').values, index=pd.to_datetime(t.iloc[:, 0])).dropna()
    if not len(v): raise RuntimeError('%s %s: empty' % (s, d))
    return v
def fill(s):
    path = os.path.join(AL, s + '_all_vintages.csv')
    tab = pd.read_csv(path, index_col=0); tab.index = pd.to_datetime(tab.index)
    lastcol = tab.columns[-1]; last = pd.Timestamp(lastcol.split('_')[-1])
    days = sorted(set(re.findall(r'\d{4}-\d{2}-\d{2}', get('https://alfred.stlouisfed.org/series/downloaddata?seid=' + s))))
    if last.strftime('%Y-%m-%d') not in days: raise RuntimeError('%s: ALFRED does not list the last vintage in hand (%s)' % (s, last.date()))
    held = pd.to_numeric(tab[lastcol], errors='coerce').dropna(); again = vintage(s, last.strftime('%Y-%m-%d'))
    if not (len(held) == len(again) and (held.index == again.index).all() and (abs(held.values - again.values) < 1e-6).all()):
        raise RuntimeError('%s: the last vintage in hand (%s) does not equal ALFRED\'s; nothing written' % (s, lastcol))
    new = [d for d in days if pd.Timestamp(d) > last and pd.Timestamp(d) <= pd.Timestamp.today()]
    for d in new:
        cur = vintage(s, d); col = '%s_%s' % (s, d.replace('-', ''))
        tab = tab.reindex(tab.index.union(cur.index)).sort_index(); tab = pd.concat([tab, cur.reindex(tab.index).rename(col)], axis=1)
    if new: tab.index.name = 'date'; tab.to_csv(path, na_rep='')
    print('%s: last vintage in hand %s equals ALFRED; %d vintage(s) appended%s; data through %s' % (s, lastcol, len(new), (' (' + ', '.join(new) + ')') if new else '', tab.index[-1].strftime('%Y-%m')))
if __name__ == '__main__':
    bad = 0
    for s in sys.argv[1:]:
        try: fill(s)
        except Exception as e: print('%s: NOT filled (%s)' % (s, e)); bad += 1
    sys.exit(1 if bad else 0)
