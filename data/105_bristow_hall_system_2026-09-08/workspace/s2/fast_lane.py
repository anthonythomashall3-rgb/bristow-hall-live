"""THE FAST LANE (1259, 1 December 2026; Anthony: "as close to the minute as possible"; "Yes, provisional"; DESIGN-1230 stage 4).
The full build puts a release on the site about 74 s after the publisher posts it. This puts the release's own headline figures on the
front page within seconds: the run that waited for the release (s2/publisher_first.py wait) reads the figures from the publisher the
moment the wait finds them, checks them, and writes one small file, fast.json, to the branch fast-lane of this repository. The pages
read it through the starter (worker/src/index.js, /fast.json) and show each figure marked provisional until the full build is live.

A figure goes out only if (1) it comes from the publisher itself (the BLS API, the Department's release), (2) its period is later than
the period the front page carries, (3) it is inside the units' range and has not moved from the figure before it by more than the bound
given below. Anything else: no figure, and the page shows what it was built with. The text of each figure is made by the same formats
as the front page's tiles (s2/home_tiles.py), so the full build replaces it with the same words unless the figure itself differs.

    python3 s2/fast_lane.py bls_empsit dol_claims bls_jolts      the groups the wait found
    --dry      print the file, write nothing        --test     the branch fast-lane-test, the period rule off (a run off main)
    --clear    write an empty list
    --confirm  after the full build: every figure this run wrote against the tile the build made (1260)
No AI. Never raises: every failure prints one line and exits 0 (the build follows either way)."""
import os, re, sys, json, time, base64, datetime, subprocess, tempfile, urllib.request
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); WS = os.path.dirname(HERE); COL = os.path.dirname(WS)
sys.path.insert(0, HERE); sys.path.insert(0, WS)
REPO = os.environ.get('GITHUB_REPOSITORY') or 'anthonythomashall3-rgb/bristow-hall-live'
SITE = 'https://bristowhallsystem.pages.dev'
TTL_S = 15 * 60          # a figure the full build has not confirmed within this long is shown no more
def mon(d): return pd.Timestamp(d).strftime('%b %Y')
def day(d): d = pd.Timestamp(d); return d.strftime('%b') + ' ' + str(d.day) + ', ' + str(d.year)


def tiles_now():
    """the front page's tiles as the last build wrote them: label -> (value text, period text)"""
    try:
        import glob
        T = json.load(open(glob.glob(os.path.join(os.path.dirname(COL), '109*', 'home_tiles.json'))[0]))['tiles']
    except Exception:
        T = json.load(open(os.path.join(os.environ.get('BHS_T9', ''), 'home_tiles.json')))['tiles']
    return {t['lab']: (str(t['val']), str(t['sub'])) for t in T}


def _num(s): return float(re.sub(r'[^0-9.+-]', '', s.split(' ')[0]) or 'nan')


def empsit():
    import publisher_first as pf
    s = pf.publisher(['UNRATE', 'PAYEMS'], full=False)
    U, P = s['UNRATE'].dropna(), s['PAYEMS'].dropna()
    if len(P) < 4 or U.index[-1] != P.index[-1]: raise ValueError('the BLS answer is short or its two series end in different months')
    g3 = (P.iloc[-1] - P.iloc[-4]) / 3.0
    src = 'Bureau of Labor Statistics, Employment Situation'
    return [dict(lab='Unemployment rate', val=f'{U.iloc[-1]:.1f}%', sub=mon(U.index[-1]), period=str(U.index[-1])[:10], x=float(U.iloc[-1]), lo=1, hi=40, step=3.0, source=src),
            dict(lab='Nonfarm payrolls', val=f'{P.iloc[-1] / 1000:,.1f} million', sub=mon(P.index[-1]), period=str(P.index[-1])[:10], x=float(P.iloc[-1]) / 1000, lo=80, hi=300, step=5.0, source=src),
            dict(lab='Payroll growth', val=f'{round(g3) * 1000:+,.0f} a month', sub='3-month average, ' + mon(P.index[-1]), period=str(P.index[-1])[:10], x=float(g3), lo=-8000, hi=3000, step=None, source=src)]


def _held(sid):
    """a series as the last build fetched it (collection 109, fred/<id>.csv)"""
    import glob
    return pd.read_csv(glob.glob(os.path.join(os.path.dirname(COL), '109*', 'fred', sid + '.csv'))[0], index_col=0, parse_dates=True).iloc[:, 0].dropna()


def jolts():
    """1260: job openings, the quits rate, and the unemployed per opening (the unemployed count of the SAME month, as held: the jobs
    report gave it weeks earlier). One BLS request for the two JOLTS series."""
    import publisher_first as pf
    y = datetime.date.today().year
    got = pf._bls(['JTS000000000000000JOL', 'JTS000000000000000QUR'], y - 1, y)
    J = pd.Series(got['JTS000000000000000JOL'], dtype=float).sort_index().dropna(); src = 'Bureau of Labor Statistics, JOLTS'
    out = [dict(lab='Job openings', val=f'{J.iloc[-1] / 1000:,.1f} million', sub=mon(J.index[-1]), period=str(J.index[-1])[:10], x=float(J.iloc[-1]) / 1000, lo=1, hi=25, step=3.0, source=src)]
    try:
        Q = pd.Series(got['JTS000000000000000QUR'], dtype=float).sort_index().dropna()
        if Q.index[-1] == J.index[-1]:
            out.append(dict(lab='Quits rate', val=f'{Q.iloc[-1]:.1f}%', sub=mon(Q.index[-1]), period=str(Q.index[-1])[:10], x=float(Q.iloc[-1]), lo=0.5, hi=6, step=1.5, source=src))
    except Exception as e: print('fast lane: the quits rate was not read (%s)' % e)
    try:
        UE = _held('UNEMPLOY')
        if J.index[-1] in UE.index:
            upo = float(UE.loc[J.index[-1]] / J.iloc[-1])
            out.append(dict(lab='Unemployed per opening', val=f'{upo:.2f}', sub=mon(J.index[-1]), period=str(J.index[-1])[:10], x=upo, lo=0.1, hi=10, step=1.0, source=src + '; the unemployed count as held'))
    except Exception as e: print('fast lane: the unemployed per opening was not worked out (%s)' % e)
    return out


def cpi():
    """1260: the 12-month change of the CPI, by the front page's own rule (s2/home_tiles.py): the newest month whose month a year
    earlier was published; nothing estimated."""
    import publisher_first as pf
    y = datetime.date.today().year
    C = pd.Series(pf._bls(['CUSR0000SA0'], y - 2, y)['CUSR0000SA0'], dtype=float).sort_index().dropna()
    m = next(d for d in reversed(list(C.index)) if (d - pd.DateOffset(years=1)) in C.index)
    v = float((C.loc[m] / C.loc[m - pd.DateOffset(years=1)] - 1) * 100)
    return [dict(lab='CPI inflation', val=f'{v:.1f}%', sub='year over year, ' + mon(m), period=str(m)[:10], x=v, lo=-5, hi=25, step=2.0, source='Bureau of Labor Statistics, Consumer Price Index')]


def claims():
    import bhs_dol_press as dp
    tmp = os.path.join(tempfile.gettempdir(), 'bhr_fast_dol.pdf')
    r = subprocess.run(['curl', '-sSL', '-m', '25', '--retry', '2', '--retry-delay', '1', '--retry-all-errors', '-o', tmp, dp.URL], capture_output=True, text=True)
    if r.returncode or open(tmp, 'rb').read(5) != b'%PDF-': raise ValueError('the Department\'s release was not fetched')
    row = dp.parse(dp._text(tmp), pd.Timestamp(datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5))).date()))
    src = 'Department of Labor, weekly claims release'
    out = [dict(lab='Initial claims (week)', val=f"{row['icsa']:,.0f}", sub='week ending ' + day(row['ic_week_ended']), period=row['ic_week_ended'], x=float(row['icsa']), lo=5e4, hi=2e7, step=None, ratio=3.0, source=src)]
    if row.get('iur_sa') != '':
        out.append(dict(lab='Insured unemployment rate', val=f"{row['iur_sa']:.1f}%", sub='week ending ' + day(row['iu_week_ended']), period=row['iu_week_ended'], x=float(row['iur_sa']), lo=0.2, hi=30, step=2.0, source=src))
    return out


READERS = {'bls_empsit': empsit, 'bls_jolts': jolts, 'dol_claims': claims, 'bls_cpi': cpi}


def _period_of(sub):
    """the period a tile's text names, as a day: 'Oct 2026' -> 2026-10-01; 'week ending Nov 21, 2026' -> 2026-11-21"""
    m = re.search(r'([A-Z][a-z]{2}) (\d{1,2}), (\d{4})$', sub)
    if m: return pd.Timestamp('%s %s %s' % (m.group(1), m.group(2), m.group(3))).strftime('%Y-%m-%d')
    m = re.search(r'([A-Z][a-z]{2}) (\d{4})$', sub)
    return pd.Timestamp('1 %s %s' % (m.group(1), m.group(2))).strftime('%Y-%m-%d') if m else None


def check(it, now_tiles, test=False):
    """None when the figure may go out, else the reason it may not"""
    if not (it['lo'] <= it['x'] <= it['hi']): return 'outside the range %s to %s' % (it['lo'], it['hi'])
    cur = now_tiles.get(it['lab'])
    if not cur: return 'the front page has no such tile'
    cp = _period_of(cur[1])
    if cp is None: return 'the front page tile\'s period was not read'
    if not test and not it['period'] > cp: return 'not later than the front page (%s)' % cur[1]
    try: was = _num(cur[0])
    except Exception: return 'the front page tile\'s figure was not read'
    if it.get('step') is not None and abs(it['x'] - was) > it['step']: return 'moved %.2f from %s, more than %s' % (it['x'] - was, cur[0], it['step'])
    if it.get('ratio') and was > 0 and not (1 / it['ratio'] <= it['x'] / was <= it['ratio']): return 'moved by a factor of %.2f from %s' % (it['x'] / was, cur[0])
    return None


def live_built():
    try:
        req = urllib.request.Request('%s/run_slots.json?t=%d' % (SITE, time.time()), headers={'User-Agent': 'bhr-dispatch-gate'})
        return json.load(urllib.request.urlopen(req, timeout=8)).get('built_at')
    except Exception: return None


def put(doc, branch):
    """write fast.json on the branch with the run's token (the contents API: one read for the file's sha, one write)"""
    tok = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    if not tok: raise RuntimeError('no token')
    url = 'https://api.github.com/repos/%s/contents/fast.json' % REPO
    hdr = {'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'bhr-fast-lane'}
    sha = None
    try: sha = json.load(urllib.request.urlopen(urllib.request.Request(url + '?ref=' + branch, headers=hdr), timeout=10)).get('sha')
    except Exception: sha = None
    body = dict(message='fast lane: %s' % (', '.join(i['lab'] for i in doc['items']) or 'cleared'), branch=branch,
                content=base64.b64encode(json.dumps(doc, indent=1).encode()).decode())
    if sha: body['sha'] = sha
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=hdr, method='PUT')
    urllib.request.urlopen(req, timeout=15).read()


def confirm(test=False):
    """1260: AFTER THE FULL BUILD. Each figure the fast lane wrote is compared with the tile the build has just made. Equal: said, with the
    seconds between the two. Different: an alert (s2/alert.sh) and the fast lane's file is emptied at once, so no page shows the
    provisional figure a second longer; the build's figure is the one published."""
    tok = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN'); br = 'fast-lane-test' if test else 'fast-lane'
    req = urllib.request.Request('https://api.github.com/repos/%s/contents/fast.json?ref=%s' % (REPO, br),
                                 headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github.raw+json', 'User-Agent': 'bhr-fast-lane'})
    doc = json.load(urllib.request.urlopen(req, timeout=10))
    if not doc.get('items') or str(doc.get('run')) != str(os.environ.get('GITHUB_RUN_ID')): print('fast lane: nothing of this run to confirm'); return
    T = tiles_now(); secs = time.time() - datetime.datetime.strptime(doc['made'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc).timestamp()
    bad = [(i['lab'], i['val'], i['sub'], T.get(i['lab'])) for i in doc['items'] if T.get(i['lab']) != (i['val'], i['sub'])]
    if not bad:
        print('fast lane: CONFIRMED by the full build %.0f s after it wrote: %s' % (secs, '; '.join('%s %s' % (i['lab'], i['val']) for i in doc['items']))); return
    msg = '; '.join('%s: fast lane %s (%s), the build %s' % (l, v, s_, b) for l, v, s_, b in bad)
    print('fast lane: DIFFERS from the full build: ' + msg)
    try: put(dict(v=1, made=doc['made'], items=[], withdrawn=msg[:500]), br)
    except Exception as e: print('fast lane: the file was not emptied (%s); it expires by itself' % e)
    if not test:
        try: subprocess.run(['bash', os.path.join(HERE, 'alert.sh'), 'FAST LANE DIFFERS', 'A provisional figure was not the one the full build made: %s. The fast lane was emptied; the site shows the build.' % msg[:600]], timeout=40)
        except Exception as e: print('fast lane: the alert was not sent (%s)' % e)


def main(a):
    dry, test, clear = '--dry' in a, '--test' in a, '--clear' in a
    if '--confirm' in a: confirm(test); return
    groups = [g for g in a if g in READERS]
    t0 = time.time(); items = []; now_tiles = {}
    if not clear:
        if not groups: print('fast lane: none of this slot\'s releases has a front-page figure (%s)' % (' '.join(x for x in a if not x.startswith('--')) or 'no group')); return
        try: now_tiles = tiles_now()
        except Exception as e: print('fast lane: the front page\'s tiles were not read (%s); nothing written' % e); return
        for g in groups:
            try: got = READERS[g]()
            except Exception as e: print('fast lane: %s not read from the publisher (%s: %s)' % (g, type(e).__name__, str(e)[:120])); continue
            for it in got:
                why = check(it, now_tiles, test)
                if why: print('fast lane: %s %s (%s) held back: %s' % (it['lab'], it['val'], it['sub'], why)); continue
                items.append(dict(lab=it['lab'], val=it['val'], sub=it['sub'], period=it['period'], source=it['source']))
        if not items: print('fast lane: no figure to show'); return
    now = datetime.datetime.now(datetime.timezone.utc)
    doc = dict(v=1, made=now.strftime('%Y-%m-%dT%H:%M:%SZ'), expires=(now + datetime.timedelta(seconds=TTL_S)).strftime('%Y-%m-%dT%H:%M:%SZ'),
               base_built=live_built(), run=os.environ.get('GITHUB_RUN_ID'), items=items)
    if dry: print(json.dumps(doc, indent=1)); return
    put(doc, 'fast-lane-test' if test else 'fast-lane')
    print('fast lane: %s written %.1f s after the release was found: %s' % ('cleared' if clear else '%d figure(s)' % len(items),
          time.time() - t0, '; '.join('%s %s (%s)' % (i['lab'], i['val'], i['sub']) for i in items)))


if __name__ == '__main__':
    try: main(sys.argv[1:])
    except Exception as e: print('fast lane: failed (%s: %s); the build follows as always' % (type(e).__name__, str(e)[:160]))
    sys.exit(0)
