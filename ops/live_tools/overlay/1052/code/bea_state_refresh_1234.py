#!/usr/bin/env python3
"""BEA real GDP by State, refreshed from the publisher (1234, 28 Nov 2026). No AI.

Anthony 28 Nov 2026: the State GDP box on the stress map; "close all still open issues". The box reads
1032 data/bea/SQGDP1__ALL_AREAS_2005_2026.csv, a held file. Without a refresh the source gate would call it stale after BEA's
next State release and hold the site. This step, run with the other input refreshes of the live tools, downloads BEA's own zip
(https://apps.bea.gov/regional/zip/SQGDP.zip), takes the SQGDP1 "ALL_AREAS" table from it and replaces the held file ONLY when
the table passes every check below and holds the same or a newer quarter. Anything else: the held file is kept and the step
says so (exit 1; the run goes on with the held file).

Checks: line 1 (all industry total) present for the United States and every one of the 50 States and DC; quarter columns from
2005:Q1 with none missing in between; the newest quarter not older than the held file's; every State's newest value a positive
number; no State's newest-quarter value more than 20% away from its value a quarter earlier.
usage: bea_state_refresh_1234.py [HELD_FILE] [ZIP_URL or local zip]"""
import sys, os, io, re, csv, zipfile, shutil, datetime as dt, urllib.request
HOME = os.path.expanduser('~'); HELD = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HOME, 'Projects/Onset Detector Data/1032_state_recession_indicator_all_states_dc_2026-11-09/data/bea/SQGDP1__ALL_AREAS_2005_2026.csv')
SRC = sys.argv[2] if len(sys.argv) > 2 else 'https://apps.bea.gov/regional/zip/SQGDP.zip'
QRE = re.compile(r'^\d{4}:Q[1-4]$')
def table(raw):
    R = list(csv.reader(io.StringIO(raw.decode('latin1')))); hdr = R[0]; q = [i for i, c in enumerate(hdr) if QRE.match(c)]
    rows = {r[0].replace('"', '').strip()[:2]: r for r in R[1:] if len(r) > q[-1] and r[4].strip() == '1'}
    return hdr, q, rows
def newest(hdr, q, r):
    j = max(i for i in q if r[i].strip() not in ('', '(NA)', '(D)', '(L)')); return hdr[j], float(r[j]), float(r[j - 1])
def main():
    if not os.path.exists(HELD): print('held file not found:', HELD); return 1
    h_hdr, h_q, h_rows = table(open(HELD, 'rb').read()); h_new = max(newest(h_hdr, h_q, r)[0] for r in h_rows.values())
    if os.path.exists(SRC): z = open(SRC, 'rb').read()
    else:
        req = urllib.request.Request(SRC, headers={'User-Agent': 'Mozilla/5.0 (bristow-hall live tools; research)'})
        with urllib.request.urlopen(req, timeout=120) as u: z = u.read()
    Z = zipfile.ZipFile(io.BytesIO(z)); names = [n for n in Z.namelist() if re.match(r'^SQGDP1__ALL_AREAS_\d{4}_\d{4}\.csv$', os.path.basename(n))]
    if len(names) != 1: print('BEA zip: expected one SQGDP1 ALL_AREAS table, found', names); return 1
    raw = Z.read(names[0]); hdr, q, rows = table(raw); bad = []
    fips = ['00'] + ['%02d' % i for i in range(1, 57) if i not in (3, 7, 14, 43, 52)]
    miss = [f for f in fips if f not in rows]
    if miss: bad.append('areas missing: %s' % miss)
    qs = [hdr[i] for i in q]; want = []; y, k = 2005, 1
    while '%d:Q%d' % (y, k) <= qs[-1]:
        want.append('%d:Q%d' % (y, k)); k += 1
        if k == 5: y, k = y + 1, 1
    if qs != want: bad.append('quarter columns are not 2005:Q1 on without a gap')
    if not miss:
        nq = {f: newest(hdr, q, rows[f]) for f in fips}; n_new = max(v[0] for v in nq.values())
        if n_new < h_new: bad.append('newest quarter %s is older than the held %s' % (n_new, h_new))
        for f, (qq, v, p) in nq.items():
            if not (v > 0 and p > 0) or abs(v / p - 1) > 0.20: bad.append('area %s: %s = %s after %s' % (f, qq, v, p))
    if bad: print('BEA State GDP NOT taken (held file kept):', '; '.join(bad[:6])); return 1
    if raw == open(HELD, 'rb').read(): print('BEA State GDP: unchanged, through', h_new); return 0
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%MZ'); shutil.copy2(HELD, HELD + '.before_' + stamp)       # the copy it replaces is kept, dated
    tmp = HELD + '.tmp'; open(tmp, 'wb').write(raw); os.replace(tmp, HELD)
    print('BEA State GDP: refreshed from %s (%s), through %s (held was through %s)' % (os.path.basename(names[0]), SRC, n_new, h_new)); return 0
if __name__ == '__main__':
    try: sys.exit(main())
    except Exception as e: print('BEA State GDP refresh failed (held file kept):', repr(e)[:200]); sys.exit(1)
