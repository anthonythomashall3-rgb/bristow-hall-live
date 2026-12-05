#!/usr/bin/env python3
"""THE FRESHNESS GUARD: NOTHING ON THE SITE FALLS BEHIND ITS RELEASE SCHEDULE UNSEEN (ops/freshness_check.py; 5 December 2026,
collection 1281). Anthony, 5 December 2026: "it seems our job openings is outdated on the current readings page. Fix this and
ensure this NEVER happens with any other of our processes and any other data".

What happened: the figure was current (October 2026, released 1 December), but its "next release" had gone blank, because FRED's
calendar listed no later JOLTS day, and nothing checked that a reading still says when it is next published. The checks in place
each look at one thing: the source gate at the numbers, the pending watch (ops/calendar_build.py) at a release FRED lists whose
row did not move, and only for a week. None of them asks the plain question of every row, tile and process: is this as new as its
own schedule says it should be? This does, from the published pages alone, with no AI and no key.

  A. EVERY ROW OF THE DATA PAGE (every series and layer of every tool)
     1. it carries a next-published time, and at least one that is still ahead;
     2. it is not behind its schedule. With N the first of its listed times still ahead and T the first day of the period it
        shows, N - T reaches the same height in every period the row keeps up with and goes one release higher when a release
        passes without a new period. The highest value in each of the row's last six periods is kept (ops/state/freshness.json,
        learned at every update run, committed with the run). A row is behind when N - T is more than the lowest of those
        plus the room its own cadence needs (below), once the release that passed is six hours old (eight days for a day the
        calendar only projects). A row seen for the first time is taken as it stands and given one period more.
  B. EVERY READING ON THE FRONT PAGE: it carries a next release day, and it shows the same period as its row on the data page.
  C. EVERY INPUT OF THE RULE (bhs_state.json feeds): a through-date and a next day.
  D. EVERY SCHEDULED PROCESS (--processes; the GitHub workflows with a schedule): its last successful run is no older than its
     schedule allows.
  E. THE LIVE SITE (--live): it carries the build the repository last committed.

A finding never holds the site (a hold makes it staler). --alert opens one GitHub issue "[BEHIND SCHEDULE]" (GitHub emails it),
sends one phone message when the findings are new, rewrites the issue when they change, and closes it when everything is current.
The standing check (.github/workflows/freshness-check.yml) fails once for each new set of findings.

  python3 ops/freshness_check.py            report; exit 1 on a finding
  python3 ops/freshness_check.py --learn    the same, and keep each row's smallest N - T (the update run; never fails it)
  --now 2027-01-06T12:00:00Z   another moment (tests)      --site DIR   another copy of the site      --state FILE
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import urllib.request

OPS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(OPS)
UTC = dt.timezone.utc
GRACE_H = 6             # after a listed time passes, the hours the update has to bring it in before the next one is the yardstick
GRACE_EXPECTED_D = 8    # a day the calendar projected (the publisher has not listed it): it may be days off
PERIOD = {'daily': 1, 'weekly': 7, 'monthly': 31, 'quarterly': 92, 'annual': 366, 'yearly': 366}
# the scheduled processes: workflow file -> the most hours its last success may be old (its schedule plus room for a retry)
PROCESSES = {'update.yml': 30, 'live-tools.yml': 30, 'time-machine.yml': 36, 'series-check.yml': 8.5 * 24,
             'calendar-drill.yml': 8.5 * 24, 'clock-drill.yml': 8.5 * 24, 'rebuild-check.yml': 33 * 24, 'revision-drill.yml': 33 * 24}
ROW_RE = re.compile(r'<tr\b([^>]*\bdata-ids="[^"]*"[^>]*)>', re.I)
ATTR_RE = re.compile(r'data-([a-z]+)="([^"]*)"', re.I)
MON = {m: i + 1 for i, m in enumerate('jan feb mar apr may jun jul aug sep oct nov dec'.split())}


def jload(p, default=None):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def tool():
    return jload(os.path.join(OPS, 'tool.json'), {}) or {}


def pdate(s):
    try:
        return dt.date(int(s[0:4]), int(s[5:7]), int(s[8:10]))
    except Exception:
        return None


def ptime(s):
    try:
        return dt.datetime.strptime(s[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=UTC)
    except Exception:
        return None


def data_rows(text):
    rows = []
    for m in ROW_RE.finditer(text or ''):
        a = {k.lower(): html.unescape(v) for k, v in ATTR_RE.findall(m.group(1))}
        a['key'] = '|'.join((a.get('tool', ''), a.get('name', ''), a.get('ids', ''))).lower()
        rows.append(a)
    return rows


def home_tiles(text):
    """the front page's readings, from its inline data (a decoder, not a pattern: a tile carries lists of its own)"""
    m = re.search(r'"tiles":\s*(?=\[)', text or '')
    try:
        return json.JSONDecoder().raw_decode(text, m.end())[0] if m else []
    except Exception:
        return []


def tile_period(sub):
    """the period a front-page reading prints: ('m', year, month) or ('d', date), or None"""
    s = str(sub or '').lower()
    m = re.search(r'\b([a-z]{3})[a-z]* (\d{1,2}), ((?:19|20)\d\d)\s*$', s)
    if m and m.group(1) in MON:
        return ('d', dt.date(int(m.group(3)), MON[m.group(1)], int(m.group(2))))
    m = re.search(r'\b([a-z]{3})[a-z]* ((?:19|20)\d\d)\s*$', s)
    if m and m.group(1) in MON:
        return ('m', int(m.group(2)), MON[m.group(1)])
    return None


def cadence(freq, nexts):
    """(p, s): the days the row's period advances by, and the days between its listed times (s = p for a monthly release; s = 1
    for a monthly file re-read daily; s = 30 for GDP, released monthly, a new quarter every third time)"""
    p = PERIOD.get(str(freq or '').strip().lower())
    gaps = sorted((b - a).total_seconds() / 86400.0 for a, b in zip(nexts, nexts[1:]))
    s = gaps[len(gaps) // 2] if gaps else None
    if p is None:
        p = s or 10.0
    return float(p), float(min(s or p, p))


def room(freq, nexts):
    """the days N - T may exceed its usual highest value before the row is behind: a release that passes without a new period
    adds s; the day a file re-read daily moves on varies by up to a quarter of its period"""
    p, s = cadence(freq, nexts)
    if p == 1:
        return 4.0                               # a weekend and a holiday; two trading days missed are behind
    return max(0.75 * s, 0.25 * p) + 1.0


def period_start(d, freq):
    """the through-date as the first day of its period, so a month written as its first day or its last is the same month"""
    f = str(freq or '').strip().lower()
    if f == 'monthly':
        return d.replace(day=1)
    if f == 'quarterly':
        return dt.date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)
    if f in ('annual', 'yearly'):
        return dt.date(d.year, 1, 1)
    return d


def check_rows(rows, cal, state, now, learn):
    finds, seen = [], state.setdefault('rows', {})
    expected = set()
    for r in (cal or {}).get('rows', []):
        for x in r.get('times', []):
            if x.get('expected'):
                expected.add((re.sub(r'\s+', ' ', str(r.get('ids', '')).lower()).strip(), x.get('utc', '')[:16]))
    stamp = lambda t: t.strftime('%Y-%m-%dT%H:%M')
    for a in rows:
        key, name = a['key'], (a.get('name') or a.get('ids') or '?')
        label = '%s (%s)' % (name, a.get('tool', '').split(' ', 1)[-1]) if a.get('tool') else name
        ids = re.sub(r'\s+', ' ', (a.get('ids') or '').lower()).strip()
        nexts = sorted(t for t in (ptime(x) for x in (a.get('nexts') or '').split()) if t)
        st = seen.get(key)
        # the release that last passed: on the page still, or the next one the last update run saw (a build drops a passed time)
        passed = [(t, (ids, stamp(t)) in expected) for t in nexts if t <= now]
        for kn, ke in (('n', 'n_expected'), ('p', 'p_expected')):
            if st and st.get(kn) and ptime(st[kn] + ':00') and ptime(st[kn] + ':00') <= now:
                passed.append((ptime(st[kn] + ':00'), bool(st.get(ke))))
        last_p = max(passed) if passed else None
        in_grace = bool(last_p and now - last_p[0] < (dt.timedelta(days=GRACE_EXPECTED_D) if last_p[1] else dt.timedelta(hours=GRACE_H)))
        ahead = [t for t in nexts if t > now]
        if not a.get('next') or not nexts:
            if not in_grace:
                finds.append({'kind': 'no_next', 'key': key, 'text': '%s: no next-published time on the data page' % label})
            continue
        if not ahead:
            if not in_grace:
                finds.append({'kind': 'next_passed', 'key': key,
                              'text': '%s: every next-published time it lists has passed (the last %s UTC)' % (label, nexts[-1].strftime('%Y-%m-%d %H:%M'))})
            continue
        thr = pdate(a.get('through', ''))
        if not thr:
            continue
        n = ahead[0]
        lag = (n.date() - period_start(thr, a.get('freq'))).days
        if st is None:                           # seen for the first time: taken as it stands
            if learn:
                seen[key] = {'first': lag, 'cur': lag, 'peaks': [], 'through': a['through'], 'since': now.strftime('%Y-%m-%d'),
                             'n': stamp(n), 'n_expected': (ids, stamp(n)) in expected}
            continue
        pp, ss = cadence(a.get('freq'), ahead)
        # its usual highest N - T: the lowest of its last six periods' highest; in its first period, what it showed when first
        # seen plus one period (it may have been seen before its own release time had passed)
        base = min(st['peaks']) if st.get('peaks') else st.get('first', lag) + pp
        allow = base + room(a.get('freq'), ahead)
        if lag > allow and not in_grace:
            finds.append({'kind': 'behind', 'key': key, 'through': a['through'],
                          'text': '%s: through %s; behind its schedule%s (its next listed release, %s, is %d days after the start of the period it shows; at most %d when current)' % (
                              label, a['through'], (': the release of %s UTC has not come in' % last_p[0].strftime('%Y-%m-%d %H:%M')) if last_p else '',
                              n.strftime('%Y-%m-%d'), lag, int(allow))})
        if learn:
            if a['through'] > (st.get('through') or ''):          # a new period came in: the last one's highest is kept
                st['peaks'] = (st.get('peaks') or [])[-5:] + [st.get('cur', lag)]
                st['cur'] = lag
            else:
                st['cur'] = max(st.get('cur', lag), lag)
            st['through'] = a['through']
            if st.get('n') and ptime(st['n'] + ':00') and ptime(st['n'] + ':00') <= now:      # the release that last passed
                st['p'], st['p_expected'] = st['n'], bool(st.get('n_expected'))
            st['n'], st['n_expected'] = stamp(n), (ids, stamp(n)) in expected
    if learn:                                    # a row that left the page is forgotten after a month
        live = {a['key'] for a in rows}
        for k in list(seen):
            if k in live:
                seen[k]['last'] = now.strftime('%Y-%m-%d')
            elif (seen[k].get('last') or seen[k].get('since') or '') < (now - dt.timedelta(days=31)).strftime('%Y-%m-%d'):
                del seen[k]
    return finds


def check_tiles(tiles, rows):
    finds = []
    by_sid = {}
    for a in rows:
        for tok in re.split(r'[,\s/]+', (a.get('ids') or '').lower()):
            if tok and a.get('through'):
                by_sid.setdefault(tok, []).append(a)
    for t in tiles:
        lab, sid = t.get('lab', '?'), str(t.get('sid') or '').lower()
        if not t.get('next'):
            finds.append({'kind': 'tile_no_next', 'key': 'tile|' + lab, 'text': 'front page, %s: no next release day' % lab})
        per = tile_period(t.get('sub'))
        if not per:
            finds.append({'kind': 'tile_no_period', 'key': 'tile|' + lab, 'text': 'front page, %s: no period under the figure (%r)' % (lab, t.get('sub'))})
            continue
        # the row of the same series alone on the data page (a tile's own row); a row of several series is another object
        own = [a for a in by_sid.get(sid, []) if (a.get('ids') or '').lower().strip() == sid] or by_sid.get(sid, [])
        ds = [pdate(a['through']) for a in own if pdate(a['through'])]
        if not ds:
            continue
        if per[0] == 'm':
            ok = any((d.year, d.month) == (per[1], per[2]) for d in ds)
        else:
            ok = any(abs((d - per[1]).days) <= 7 for d in ds)       # the insured rate is a week behind the claims on one row
        if not ok:
            finds.append({'kind': 'tile_period', 'key': 'tile|' + lab,
                          'text': 'front page, %s shows %s; the data page has %s through %s' % (lab, t.get('sub'), sid.upper(), max(ds).isoformat())})
    return finds


def check_feeds(state):
    finds = []
    for f in (state or {}).get('feeds', []):
        if not f.get('through') or not f.get('next'):
            finds.append({'kind': 'feed', 'key': 'feed|' + str(f.get('ids')),
                          'text': 'the rule\'s input %s: %s' % (f.get('ids') or f.get('name'), 'no through-date' if not f.get('through') else 'no next day')})
    return finds


def gh(path):
    r = subprocess.run(['gh', 'api', path], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:200])
    return json.loads(r.stdout)


def check_processes(repo, now):
    finds, notes = [], []
    for wf, hours in PROCESSES.items():
        if not os.path.exists(os.path.join(ROOT, '.github', 'workflows', wf)):
            continue
        try:
            runs = gh('repos/%s/actions/workflows/%s/runs?branch=main&status=success&per_page=1' % (repo, wf)).get('workflow_runs', [])
        except Exception as e:
            notes.append('%s: not asked (%s)' % (wf, e))
            continue
        last = ptime(runs[0]['updated_at']) if runs else None
        if last is None or (now - last).total_seconds() > hours * 3600:
            finds.append({'kind': 'process', 'key': 'process|' + wf,
                          'text': 'the process %s: %s (its schedule allows %d hours)' % (
                              wf, ('last succeeded %s UTC' % last.strftime('%Y-%m-%d %H:%M')) if last else 'no successful run found', hours)})
    return finds, notes


def check_live(url, built_at, now):
    """the live site carries the committed build (three quarters of an hour for the publish to land)"""
    try:
        req = urllib.request.Request(url.rstrip('/') + '/bhs_state.json?t=%d' % now.timestamp(), headers={'User-Agent': 'bhr-ops-freshness', 'Cache-Control': 'no-cache'})
        with urllib.request.urlopen(req, timeout=30) as r:
            live = json.loads(r.read().decode('utf-8')).get('built_at')
    except Exception as e:
        return [], ['the live site was not read (%s)' % type(e).__name__]
    try:
        from zoneinfo import ZoneInfo
        age = (now - dt.datetime.strptime(built_at[:16], '%Y-%m-%d %H:%M').replace(tzinfo=ZoneInfo('America/New_York'))).total_seconds()
    except Exception:
        return [], ['the build time was not read']
    if live and live < built_at and age > 2700:
        return [{'kind': 'live', 'key': 'live', 'text': 'the live site carries the build of %s ET; the repository has %s ET' % (live, built_at)}], []
    return [], []


def alert(finds, repo, topic, site):
    """one open issue; the phone once per new set of findings; closed when clear"""
    mark = lambda keys: '<!-- freshness:%s -->' % json.dumps(sorted(keys))      # a list: a row's key may hold a comma
    try:
        opened = [i for i in gh('repos/%s/issues?state=open&per_page=100' % repo) if i.get('title', '').startswith('[BEHIND SCHEDULE]') and 'pull_request' not in i]
    except Exception as e:
        print('freshness: the issues were not read (%s)' % e)
        opened = []
    def api(args):
        return subprocess.run(['gh', 'api'] + args, capture_output=True, text=True, timeout=60)
    if not finds:
        for i in opened:
            api(['-X', 'POST', 'repos/%s/issues/%d/comments' % (repo, i['number']), '-f', 'body=Everything is current again.'])
            api(['-X', 'PATCH', 'repos/%s/issues/%d' % (repo, i['number']), '-f', 'state=closed'])
        return False
    keys = {f['key'] for f in finds}
    body = '\n'.join('- ' + f['text'] for f in finds)
    run = ('%s/%s/actions/runs/%s' % (os.environ.get('GITHUB_SERVER_URL', 'https://github.com'), repo, os.environ['GITHUB_RUN_ID'])) if os.environ.get('GITHUB_RUN_ID') else ''
    full = 'ops/freshness_check.py found:\n\n%s\n\n%s\n%s' % (body, run, mark(keys))
    title = '[BEHIND SCHEDULE] %d finding%s' % (len(finds), '' if len(finds) == 1 else 's')
    if opened:
        told = set()
        m = re.search(r'<!-- freshness:(.*?) -->', opened[0].get('body') or '')
        if m:
            try: told = set(json.loads(m.group(1)))
            except ValueError: told = set(x for x in m.group(1).split(',') if x)
        if keys <= told:
            return False                         # told already: nothing again
        api(['-X', 'PATCH', 'repos/%s/issues/%d' % (repo, opened[0]['number']), '-f', 'title=' + title, '-f', 'body=' + full.replace(mark(keys), mark(keys | told))])
    else:
        api(['-X', 'POST', 'repos/%s/issues' % repo, '-f', 'title=' + title, '-f', 'body=' + full])
    if topic:
        doc = {'topic': topic, 'title': 'Bristow-Hall: BEHIND SCHEDULE · ' + finds[0]['text'][:70], 'message': '\n'.join(f['text'] for f in finds)[:3900],
               'priority': 4, 'tags': ['warning'], 'click': site}
        try:
            req = urllib.request.Request('https://ntfy.sh/', data=json.dumps(doc).encode('utf-8'), headers={'Content-Type': 'application/json', 'User-Agent': 'bhr-ops-freshness'})
            urllib.request.urlopen(req, timeout=20).read()
        except Exception as e:
            print('freshness: the phone message was not sent (%s)' % type(e).__name__)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--learn', action='store_true')
    ap.add_argument('--now')
    ap.add_argument('--site')
    ap.add_argument('--state', default=os.path.join(OPS, 'state', 'freshness.json'))
    ap.add_argument('--processes', action='store_true')
    ap.add_argument('--live', action='store_true')
    ap.add_argument('--alert', action='store_true')
    ap.add_argument('--out')
    a = ap.parse_args()
    T = tool()
    site = a.site or os.path.join(ROOT, T.get('site_public', ''))
    now = ptime(a.now) if a.now else dt.datetime.now(UTC)
    state = jload(a.state, {}) or {}
    try:
        page = open(os.path.join(site, 'data', 'index.html'), encoding='utf-8').read()
        home = open(os.path.join(site, 'index.html'), encoding='utf-8').read()
    except OSError as e:
        print('freshness: the site was not read (%s)' % e)
        return 0 if a.learn else 2
    rows = data_rows(page)
    st = jload(os.path.join(site, 'bhs_state.json'), {}) or {}
    cal = jload(os.path.join(site, 'ops', 'release_calendar.json'), {}) or {}
    if len(rows) < 10:
        finds = [{'kind': 'page', 'key': 'page', 'text': 'the data page carries %d rows (fewer than 10): it was not read as a data page' % len(rows)}]
    else:
        finds = check_rows(rows, cal, state, now, a.learn)
    tiles = home_tiles(home)
    finds += check_tiles(tiles, rows) if tiles else [{'kind': 'page', 'key': 'tiles', 'text': 'the front page carries no readings'}]
    finds += check_feeds(st)
    notes = []
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    if a.processes and repo:
        f, n = check_processes(repo, now)
        finds += f
        notes += n
    if a.live and T.get('site_url') and st.get('built_at'):
        f, n = check_live(T['site_url'], st['built_at'], now)
        finds += f
        notes += n
    if a.learn:
        state.setdefault('what', 'each data-page row: the highest days from the start of its period to its next listed release, per period (ops/freshness_check.py)')
        os.makedirs(os.path.dirname(a.state), exist_ok=True)
        with open(a.state, 'w', encoding='utf-8') as f:
            json.dump(state, f, indent=1, sort_keys=True)
            f.write('\n')
    print('freshness: %d data-page rows, %d front-page readings, %d inputs of the rule; %d finding%s%s' % (
        len(rows), len(tiles), len(st.get('feeds', [])), len(finds), '' if len(finds) == 1 else 's', ('; ' + '; '.join(notes)) if notes else ''))
    for f in finds:
        print('BEHIND: ' + f['text'])
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump({'at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'findings': finds, 'notes': notes}, f, indent=1)
    if a.alert and repo:                         # the run fails once per new set of findings, not every three hours
        new = alert(finds, repo, os.environ.get('NTFY_TOPIC', ''), T.get('site_url', ''))
        print('freshness: %s' % ('told now (issue, phone)' if new else 'nothing new to tell' if finds else 'everything is current'))
        return 1 if new else 0
    return 1 if finds else 0


if __name__ == '__main__':
    rc = main()
    sys.exit(0 if '--learn' in sys.argv else rc)
