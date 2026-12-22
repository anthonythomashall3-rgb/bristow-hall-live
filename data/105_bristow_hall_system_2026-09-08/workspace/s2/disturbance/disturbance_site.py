"""THE NATIONAL DISTURBANCE CHRONOLOGY on the live site (/disturbance/). Added 9 Nov 2026 (Anthony: "make the disturbance
indicator autoupdating forever"; the retrospective chronology replaces the real-time disturbance indicator, which is retired).
Research home: ~/Projects/Disturbance Indicator Data/10_chronology_site (definition, rulings, records).

Each run of the live system: download the six FRED series (fredgraph CSV, no key), re-date every episode with the fixed rule
(disturbance_chronology.py), and write ../site/public/disturbance/index.html with the site's own masthead and footer (taken
from the home page bhs_site.py has just written). The page that was built is kept as last_good_index.html. Any change to the
episodes since the last run (the open episode closing, a new episode, a status or start that moved) is sent to the phone
through s2/alert.sh, the same path as the rule's own calls. If anything
fails, the last good page is put back in place of the stub bhs_site.py writes, and the run goes on: this step never fails
the run. Run from the workspace directory, after bhs_site.py:  python3 s2/disturbance/disturbance_site.py"""
import json, os, re, shutil, subprocess, sys, traceback
H = os.path.dirname(os.path.abspath(__file__))
WS = os.path.abspath(os.path.join(H, '..', '..'))
SITE = os.path.abspath(os.path.join(WS, '..', 'site', 'public'))
PAGE = os.path.join(SITE, 'disturbance', 'index.html')
LAST = os.path.join(H, 'last_good_index.html')
OUT = os.path.join(H, 'out')


KIND = {'disturbance_class1': 'disturbance', 'disturbance_class2': 'jobless-recovery disturbance', 'recession': 'recession window',
        'labor_bar_crossed_no_recession': 'labor bar crossed, no recession', 'fails_DD': 'too shallow', 'runup': 'run-up',
        'open_unsettled': 'open, not yet a disturbance'}


def changes(old, new):
    """What changed in the episode list since the last run, in plain words; the open episode first."""
    o = {e['peak']: e for e in old}; n = {e['peak']: e for e in new}; msgs = []; closed = False
    for e in new:
        if e['open']:
            prev = [x for x in old if x['open']]
            if not prev: msgs.append('A new open episode since %s (%s).' % (e['peak'], KIND.get(e['status'], e['status'])))
            elif prev[0]['peak'] != e['peak']: msgs.append('The open episode now starts %s (was %s), %s.' % (e['peak'], prev[0]['peak'], KIND.get(e['status'], e['status'])))
            elif prev[0]['status'] != e['status']: msgs.append('The open episode since %s is now a %s (was %s).' % (e['peak'], KIND.get(e['status'], e['status']), KIND.get(prev[0]['status'], prev[0]['status'])))
    for k, e in n.items():
        if k in o and o[k]['open'] and not e['open']:
            closed = True; msgs.append('The episode open since %s CLOSED: trough %s, %s, grade %.2f.' % (k, e['trough'], KIND.get(e['status'], e['status']), e['grade']))
        elif k in o and not e['open'] and (o[k]['trough'], o[k]['status']) != (e['trough'], e['status']):
            msgs.append('%s..%s is now %s..%s, %s (was %s).' % (k, o[k]['trough'], k, e['trough'], KIND.get(e['status'], e['status']), KIND.get(o[k]['status'], o[k]['status'])))
        elif k not in o and not e['open']:
            msgs.append('New episode %s..%s, %s.' % (k, e['trough'], KIND.get(e['status'], e['status'])))
    for k, e in o.items():
        if k not in n and not e['open']: msgs.append('Episode %s..%s is no longer dated.' % (k, e['trough']))
    return closed, msgs


def thumb(J, W=420, Hh=150, pad=5):
    """The home page card's picture: the composite against trend since 1948, recessions in gray, disturbances as
    dashed bars, the open aftermath hatched, in the page's own colors. Written beside the page each run."""
    dv = J['deviation']; xi = lambda s: int(s[:4]) + (int(s[5:7]) - 1) / 12
    x0, x1 = xi(dv['date'][0]), xi(dv['date'][-1]) + 1 / 12
    lo, hi = min(dv['dev']), max(dv['dev'])
    X = lambda v: pad + (v - x0) / (x1 - x0) * (W - 2 * pad); Y = lambda v: pad + (hi - v) / (hi - lo) * (Hh - 2 * pad)
    g = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" preserveAspectRatio="none">' % (W, Hh),
         '<defs><pattern id="h" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
         '<rect width="2.5" height="5" fill="#9aa3ad" fill-opacity=".6"/></pattern></defs>', '<rect width="%d" height="%d" fill="#fff"/>' % (W, Hh)]
    band = lambda a, b, extra: '<rect x="%.1f" y="0" width="%.1f" height="%d" %s/>' % (X(a), max(1, X(b) - X(a)), Hh, extra)
    for r in [r for r in J['recessions'] if r.get('source') == 'NBER']: g.append(band(xi(r['peak']) + 1 / 12, xi(r['trough']) + 1 / 12, 'fill="#e9edf2"'))   # month after the peak through the trough (1163)
    for e in J['episodes']:
        if e['open'] and e['status'] == 'recession' and e.get('aftermath_from'): g.append(band(xi(e['aftermath_from']), x1, 'fill="url(#h)"'))
        if e['status'].startswith('disturbance'):
            b = xi(e['trough']) + 1 / 12 if e['trough'] else x1
            g.append('<rect x="%.1f" y="1" width="%.1f" height="%d" fill="#1f4e79" fill-opacity=".07" stroke="#1f4e79" stroke-width="1" '
                     'stroke-dasharray="3 2" vector-effect="non-scaling-stroke"/>' % (X(xi(e['peak']) + 1 / 12), max(1, X(b) - X(xi(e['peak']) + 1 / 12)), Hh - 2))
    g.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#c9ced4" stroke-width="1" vector-effect="non-scaling-stroke"/>' % (pad, W - pad, Y(0), Y(0)))
    d = ' '.join(('L' if i else 'M') + '%.1f %.1f' % (X(xi(t) + 0.5 / 12), Y(v)) for i, (t, v) in enumerate(zip(dv['date'], dv['dev'])))
    g.append('<path d="%s" fill="none" stroke="#990000" stroke-width="1.1" vector-effect="non-scaling-stroke"/></svg>' % d)
    return ''.join(g)


AP = os.path.join(H, 'as_published_1167.json')
CLASSED = ('recession', 'disturbance_class1', 'disturbance_class2')


def as_published(J):
    """1167 (24 Nov 2026; Anthony: fix Paper 3's limits on the live site). Each episode gets `first_seen`: the first month it stood in the
    record as first published (the register replayed on the data vintages of each month-end, 1962-01 to 2026-11: as_published_1167.json),
    and from now on the first run that holds it (the ledger in the same file, kept by this function). A provisional episode gets `band`:
    the 90th percentile of the revision of a grade first published 6 to 24 months after its trough."""
    A = json.load(open(AP)); fs = A['first_seen']; led = A.setdefault('ledger', {}); run = J['built'][:7]
    mo = lambda s: int(s[:4]) * 12 + int(s[5:7])
    def near(k, d):
        c = [x for x in d if abs(mo(x) - mo(k)) <= 6]
        return d[min(c, key=lambda x: abs(mo(x) - mo(k)))] if c else None
    changed = False
    for e in J['episodes']:
        k = e['peak']; seen = fs.get(k) or near(k, fs) or led.get(k) or near(k, led)
        if seen is None and e['status'] in CLASSED and k >= A['replay_from']: led[k] = run; seen = run; changed = True   # before 1962 no vintages: none
        e['first_seen'] = seen
        if e.get('provisional') and e['status'] in CLASSED:
            e['band'] = round(A['band_damage_p90'] * 0.5, 2)   # one number (1167): the band is on the grade itself; 1198: a disturbance's grade is the damage x 0.5
    if changed: json.dump(A, open(AP, 'w'), indent=1)


def build():
    prevf = os.path.join(OUT, 'chronology.json')
    prev = json.load(open(prevf))['episodes'] if os.path.exists(prevf) else None
    # 1141 (17 Nov 2026): when run_cloud.sh has just downloaded the six series (fred_refresh.py, before the site build), date from those
    # same files, so the data page and the chronology show one read; otherwise download here, as before
    src = ['--data', os.path.join(OUT, 'fred_latest')] if os.environ.get('BHS_DIST_FRED_READY') == '1' else ['--fred', '--fred-dir', os.path.join(OUT, 'fred_latest')]
    r = subprocess.run([sys.executable, os.path.join(H, 'disturbance_chronology.py')] + src + ['--out', OUT],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0 and src[0] == '--fred':
        # 1289f (22 Dec 2026): FRED not read (its keyless download refuses the runners since 19 December, and the clock drill has no key and
        # is meant to read no network): date from the six files held from the last read instead of failing. The drill of 21 December called
        # this network failure "a coming day would break the build" for all nine days.
        held = os.path.join(OUT, 'fred_latest')
        if all(os.path.getsize(os.path.join(held, f)) > 1000 for f in os.listdir(held) if f.endswith('.csv')) and len([f for f in os.listdir(held) if f.endswith('.csv')]) >= 6:
            print('disturbance chronology: FRED was not read (%s); dated from the six files held from the last read' % (r.stderr.strip().splitlines() or ['?'])[-1][:120])
            r = subprocess.run([sys.executable, os.path.join(H, 'disturbance_chronology.py'), '--data', held, '--out', OUT], capture_output=True, text=True, timeout=600)
    if r.returncode != 0: raise RuntimeError('chronology failed: ' + r.stderr[-800:])
    J = json.load(open(os.path.join(OUT, 'chronology.json')))
    J.pop('data', None)
    n_dist = sum(e['status'].startswith('disturbance') for e in J['episodes'])
    if n_dist < 5 or len(J['deviation']['date']) < 900: raise RuntimeError('chronology output fails its sanity check')
    try: as_published(J)
    except Exception as e: print('disturbance chronology: first-published columns not added (%s)' % e)
    # 1282 (6 Dec 2026): the daily log of the real-time caller (shadow.py, collection 1276) on the page: its rows to the page's data and the
    # whole file beside the page. A reading only; a failure here leaves the page as it was without the section.
    try:
        import csv
        lp = os.path.join(OUT, 'shadow_log.csv')
        with open(lp, newline='') as fh: rows = list(csv.DictReader(fh))
        if rows:
            J['daily_log'] = rows[-60:]
            os.makedirs(os.path.dirname(PAGE), exist_ok=True); shutil.copyfile(lp, os.path.join(os.path.dirname(PAGE), 'daily_log.csv'))
    except Exception as e: print('disturbance chronology: daily log not added (%s)' % e)
    # 1283 (6 Dec 2026; Anthony: "do all"): the caller's standing beside the page (/disturbance/state.json), read by the front page's tile.
    # A reading only; a failure here leaves the front page's tile with its link and nothing else.
    try:
        ist = (J.get('indicator') or {}).get('state') or {}
        op = next((e for e in J['episodes'] if e.get('open')), None)
        os.makedirs(os.path.dirname(PAGE), exist_ok=True)
        json.dump(dict(built=J.get('built'), data_through=J.get('composite_last_month'), on=bool(ist.get('on')),
                       start_confirmed=ist.get('start_confirmed'), end_confirmed=ist.get('end_confirmed'),
                       open_peak=op and op.get('peak'), open_grade=op and op.get('grade')),
                  open(os.path.join(os.path.dirname(PAGE), 'state.json'), 'w'), indent=1)
    except Exception as e: print('disturbance chronology: state.json not written (%s)' % e)
    t = open(os.path.join(H, 'page_template.html'), encoding='utf-8').read()
    home = os.path.join(SITE, 'index.html')
    if os.path.exists(home):            # one masthead and footer across the site
        h = open(home, encoding='utf-8').read()
        hd = re.search(r'<header class="bh">.*?</header>', h, re.S); ft = re.search(r'<div class="foot">.*?</div></div>', h, re.S)
        if hd:
            nav = hd.group(0).replace(' aria-current="page"', '').replace('href="/disturbance/"', 'href="/disturbance/" aria-current="page"')
            t = re.sub(r'<header class="bh">.*?</header>', lambda m: nav, t, count=1, flags=re.S)
        if ft: t = re.sub(r'<div class="foot">.*?</div></div>', lambda m: ft.group(0), t, count=1, flags=re.S)
    html = t.replace('__DATA__', json.dumps(J, separators=(',', ':')).replace('</', '<\\/'))
    os.makedirs(os.path.dirname(PAGE), exist_ok=True)
    open(PAGE, 'w', encoding='utf-8').write(html)
    shutil.copyfile(PAGE, LAST)
    open(os.path.join(os.path.dirname(PAGE), 'thumb.svg'), 'w', encoding='utf-8').write(thumb(J))
    print('disturbance chronology: built, data through %s, %d disturbances' % (J['composite_last_month'], n_dist))
    if prev is not None:
        closed, msgs = changes(prev, J['episodes'])
        if msgs:
            msg = ' '.join(msgs) + ' Data through %s. https://bristowhallsystem.pages.dev/disturbance/' % J['composite_last_month']
            print('disturbance chronology: CHANGED:', msg)
            subprocess.run(['bash', os.path.join(WS, 's2', 'alert.sh'), 'DISTURBANCE EPISODE CLOSED' if closed else 'DISTURBANCE CHRONOLOGY CHANGED', msg], timeout=90)


if __name__ == '__main__':
    try:
        build()
    except Exception as e:
        traceback.print_exc()
        if os.path.exists(LAST):
            os.makedirs(os.path.dirname(PAGE), exist_ok=True); shutil.copyfile(LAST, PAGE)
            print('disturbance chronology: NOT rebuilt (%s); last good page kept' % e)
        else:
            print('disturbance chronology: NOT rebuilt (%s); no last good page, the stub stands' % e)
    sys.exit(0)
