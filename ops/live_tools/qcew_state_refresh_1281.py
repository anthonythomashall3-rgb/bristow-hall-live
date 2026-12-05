#!/usr/bin/env python3
"""QCEW STATE TOTALS AND RELEASE DATES, KEPT CURRENT ON GITHUB (ops/live_tools/qcew_state_refresh_1281.py; 5 December 2026,
collection 1281; Anthony: "ensure this NEVER happens with any other of our processes and any other data"). No AI.

The State page's two QCEW files (1032 data/qcew/qcew_state_total_monthly.csv and qcew_release_dates.csv) were refreshed only by a
Mac rebuild (code/fetch_qcew_state_totals_1032.py, qcew_release_dates_1032.py). The BLS released the second quarter of 2026 on
2 December; the county QCEW files, refreshed at every live-tools run, took it, and these two stayed at the first quarter.

Each live-tools run, from the BLS QCEW open-data API (https://data.bls.gov/cew/data/api/<year>/<qtr>/industry/10.csv, the source the
Mac script uses for a year with no annual file), with the Mac script's own row filter (the 50 States and DC, ownership 0, industry 10):
  - every quarter the BLS serves of the file's newest year, and of the year after it, replaces that year's NAICS rows (a new quarter
    comes with the revised earlier quarters of its year, as the BLS publishes them);
  - a quarter the release-dates file lacks is added with its release day: the BLS's scheduled day (s2/tool_inputs.py CAL
    'bls_qcew'), the newest one not after today, or today where the schedule has none within 10 days.
The held file stands unless the new one passes: 51 areas in every month of every quarter read, every level above zero, no State's
level more than 30 per cent from the month before it (April 2020 moved 23), and no row of another year touched. A dated copy of each replaced file is kept
(data/qcew/dated_copies). The research outputs built from these files on the Mac (the frozen real-time chronology of 1032) are NOT
rebuilt here: only the two input files move. Exit 0 when nothing is new or the files were replaced; 1 when a check held them."""
import os, sys, io, csv, glob, re, shutil, datetime as dt, urllib.request, urllib.error
HOME = os.path.expanduser('~')
D32 = (glob.glob(os.path.join(HOME, 'Projects/Onset Detector Data/1032_*')) or [''])[0]
QD = os.path.join(D32, 'data', 'qcew'); TOT = os.path.join(QD, 'qcew_state_total_monthly.csv'); REL = os.path.join(QD, 'qcew_release_dates.csv')
UA = {'User-Agent': 'Mozilla/5.0 (research; Bristow-Hall)'}
F = {'01':'AL','02':'AK','04':'AZ','05':'AR','06':'CA','08':'CO','09':'CT','10':'DE','11':'DC','12':'FL','13':'GA','15':'HI','16':'ID','17':'IL','18':'IN','19':'IA','20':'KS','21':'KY','22':'LA','23':'ME','24':'MD','25':'MA','26':'MI','27':'MN','28':'MS','29':'MO','30':'MT','31':'NE','32':'NV','33':'NH','34':'NJ','35':'NM','36':'NY','37':'NC','38':'ND','39':'OH','40':'OK','41':'OR','42':'PA','44':'RI','45':'SC','46':'SD','47':'TN','48':'TX','49':'UT','50':'VT','51':'VA','53':'WA','54':'WV','55':'WI','56':'WY'}
HEAD = ['st', 'system', 'year', 'qtr', 'month', 'emplvl', 'disclosure', 'qtr_wages']


def api(y, q, fetch=None):
    """the quarter's rows in the monthly file's own form, or None where the BLS serves none"""
    url = 'https://data.bls.gov/cew/data/api/%d/%d/industry/10.csv' % (y, q)
    try:
        d = fetch(url) if fetch else urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read()
    except urllib.error.HTTPError:
        return None
    if not d:
        return None
    out = []
    for r in csv.DictReader(io.TextIOWrapper(io.BytesIO(d), encoding='latin-1')):
        a = (r.get('area_fips') or '').strip('"')
        if len(a) != 5 or not a.endswith('000') or a[:2] not in F: continue
        if (r.get('own_code') or '').strip('"') != '0' or (r.get('industry_code') or '').strip('"') != '10': continue
        if int(r['year']) != y or int(r['qtr']) != q: continue
        for k in (1, 2, 3):
            e, w = r['month%d_emplvl' % k], r.get('total_qtrly_wages', '')
            out.append([F[a[:2]], 'naics', str(y), str(q), '%d-%02d' % (y, (q - 1) * 3 + k), repr(float(e)) if e not in ('', None) else '',
                        (r.get('disclosure_code') or '').strip('"'), repr(float(w)) if w else ''])
    return out or None


def scheduled_day(today):
    """the BLS's scheduled QCEW release day: the newest one not after today, within 10 days; else today"""
    try:
        src = open(os.path.join(os.environ.get('GITHUB_WORKSPACE', ''), 'data', '105_bristow_hall_system_2026-09-08', 'workspace', 's2', 'tool_inputs.py')).read()
        m = re.search(r"'bls_qcew':\s*\(\[[^\]]*\],\s*'[^']*',\s*\[([^\]]*)\]", src)
        ds = sorted(d for d in re.findall(r'\d{4}-\d{2}-\d{2}', m.group(1)) if d <= today.isoformat())
        if ds and (today - dt.date.fromisoformat(ds[-1])).days <= 10: return ds[-1]
    except Exception:
        pass
    return today.isoformat()


def refresh(rows, rel, today, fetch=None):
    """(new rows, new release rows, what changed, why held) from the held rows [HEAD order] and release rows [year, qtr, released]"""
    na = [r for r in rows if r[1] == 'naics']
    y0 = max(int(r[2]) for r in na)
    got = {}
    for y in (y0, y0 + 1):
        for q in (1, 2, 3, 4):
            x = api(y, q, fetch)
            if x is None: break                            # quarters come in order
            got[(y, q)] = x
    held_q = {(int(r[2]), int(r[3])) for r in na}
    if not got or not (set(got) - held_q or any(sorted(got[k]) != sorted(r for r in na if (int(r[2]), int(r[3])) == k) for k in got)):
        return rows, rel, [], ''
    for (y, q), x in sorted(got.items()):
        for k in (1, 2, 3):
            mth = '%d-%02d' % (y, (q - 1) * 3 + k); sts = {r[0] for r in x if r[4] == mth}
            if len(sts) != 51: return rows, rel, [], '%s: %d areas, not 51' % (mth, len(sts))
        for r in x:
            if not r[5] or float(r[5]) <= 0: return rows, rel, [], '%s %s: no level' % (r[0], r[4])
    first = min('%d-%02d' % (y, (q - 1) * 3 + 1) for (y, q) in got)
    for st in sorted(F.values()):                         # month to month, from the last held month before the quarters read
        seq = sorted((r[4], float(r[5])) for r in na if r[0] == st and r[4] < first and r[5])[-1:] + \
              sorted((r[4], float(r[5])) for x in got.values() for r in x if r[0] == st)
        for (ma, va), (mb, vb) in zip(seq, seq[1:]):
            if abs(vb / va - 1) > 0.30: return rows, rel, [], '%s %s: %.0f against %.0f in %s' % (st, mb, vb, va, ma)
    yrs = {str(y) for (y, _q) in got}
    keep = [r for r in rows if not (r[1] == 'naics' and r[2] in yrs and (int(r[2]), int(r[3])) in got)]
    new = sorted(keep + [r for x in got.values() for r in x], key=lambda r: (r[0], r[1], r[4]))
    if [r for r in new if r[2] not in yrs or r[1] != 'naics'] != [r for r in rows if r[2] not in yrs or r[1] != 'naics']:
        return rows, rel, [], 'a row of another year would move'
    have = {(int(r[0]), int(r[1])) for r in rel}
    add = [[str(y), str(q), scheduled_day(today)] for (y, q) in sorted(set(got) - have)]
    what = ['quarters read: ' + ', '.join('%dQ%d' % k for k in sorted(got)), 'new: ' + (', '.join('%dQ%d' % k for k in sorted(set(got) - held_q)) or 'none (revisions)')]
    return new, sorted(rel + add, key=lambda r: (int(r[0]), int(r[1]))), what, ''


def main():
    if not os.path.exists(TOT) or not os.path.exists(REL):
        print('QCEW State totals: the held files are not here (%s)' % QD); return 1
    rows = list(csv.reader(open(TOT))); relr = list(csv.reader(open(REL)))
    if rows[0] != HEAD or relr[0] != ['year', 'qtr', 'released']:
        print('QCEW State totals: a held file has another header; nothing changed'); return 1
    today = dt.date.today()
    new, rel, what, held = refresh(rows[1:], relr[1:], today)
    if held:
        print('QCEW State totals: HELD, the files stand (%s)' % held); return 1
    if not what:
        print('QCEW State totals: nothing new (through %s)' % max(r[4] for r in rows[1:] if r[1] == 'naics')); return 0
    os.makedirs(os.path.join(QD, 'dated_copies'), exist_ok=True)
    for p, head, body in ((TOT, HEAD, new), (REL, ['year', 'qtr', 'released'], rel)):
        if [head] + body == list(csv.reader(open(p))): continue
        shutil.copy2(p, os.path.join(QD, 'dated_copies', os.path.basename(p)[:-4] + '_before_%s.csv' % today.isoformat()))
        with open(p + '.tmp1281', 'w', newline='') as fh: csv.writer(fh, lineterminator='\n').writerows([head] + body)
        os.replace(p + '.tmp1281', p)
    print('QCEW State totals: replaced (%s); through %s; release dates through %sQ%s' % ('; '.join(what), max(r[4] for r in new if r[1] == 'naics'), rel[-1][0], rel[-1][1]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
