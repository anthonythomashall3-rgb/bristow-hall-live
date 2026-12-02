"""NEXT PUBLISHED, WITH ITS TIME, FOR EVERY DATA-PAGE ROW (15 November 2026, collection 1052; Anthony 12:34 PT: "EVERY SINGLE NEXT
PUBLISHED ROW NEEDS THE EXACT TIME IT IS NEXT PUBLISHED AND THERE SHOULD BE NO GAPS"). Called by bhs_site.py at every build.
  A publisher's series : the publisher's next release day (FRED's release calendar, ops/cache/fred_release_dates.json, refreshed at
                         every update run; or the publisher's own schedule page, s2/tool_inputs.py CAL) at the publisher's clock
                         (ops/release_times_measured.json: the stated hour, or where none is stated the measured one).
  A history layer      : the next release of the live series it continues in.
  A static file        : the next scheduled live-tools run, which restores and re-checks it.
  A Bristow-Hall layer : the first scheduled run that rebuilds it after the next release of its inputs (live-tools.yml crons, UTC;
                         update.yml at the release slots of site/public/run_slots.json).
upcoming(spec) -> sorted aware datetimes (New York), the first after now first. No AI, nothing typed but the keys."""
import os, re, json, datetime as dt
from zoneinfo import ZoneInfo
ET = ZoneInfo('America/New_York'); UTC = dt.timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__)); COL = os.path.dirname(os.path.dirname(HERE)); REPO = os.path.dirname(os.path.dirname(COL))
def _j(p, d):
    try: return json.load(open(p))
    except Exception: return d
TIMES = (_j(os.path.join(REPO, 'ops', 'release_times_measured.json'), {}) or {}).get('publishers', {})
FRD = _j(os.path.join(REPO, 'ops', 'cache', 'fred_release_dates.json'), {})
SER = _j(os.path.join(REPO, 'ops', 'cache', 'fred_series_release.json'), {})
CALR = {re.sub(r'\s+', ' ', str(r.get('ids', '')).lower()).strip(): r for r in (_j(os.path.join(COL, 'site', 'public', 'ops', 'release_calendar.json'), {}) or {}).get('rows', [])}
SLOTS = (_j(os.path.join(COL, 'site', 'public', 'run_slots.json'), {}) or {}).get('slots', [])
RID_PUB = {50: 'bls_empsit', 10: 'bls_cpi', 192: 'bls_jolts', 112: 'bls_state', 180: 'dol_claims', 53: 'bea', 54: 'bea', 282: 'bea', 110: 'bea',
           13: 'fed_g17', 18: 'fed_h15', 219: 'cfnai', 465: 'dallas_wei', 386: 'gdpnow', 456: 'sahm', 109: 'philly_state', 148: 'census_bps'}
# the tool_inputs keys -> (publisher clock, FRED release whose days it follows or None for the CAL list)
KEY = {'bls_state': ('bls_state', 112), 'bls_cpi': ('bls_cpi', 10), 'bls_metro': ('bls_metro', None), 'bls_qcew': ('bls_qcew', None), 'bea_spi': ('bea', 110),
       'census_bps': ('census_bps', None), 'census_cps': ('census_cps', None), 'eta539': ('eta539', 180), 'fred:109': ('philly_state', 109), 'fred:50': ('bls_empsit', 50)}


def _cron_lines(wf):
    try: return re.findall(r"cron:\s*'([^']+)'", open(os.path.join(REPO, '.github', 'workflows', wf)).read())
    except Exception: return []


def _dows(f):
    out = set()
    for part in f.split(','):
        if part == '*': return set(range(7))
        if '-' in part: a, b = part.split('-'); out |= set(range(int(a), int(b) + 1))
        else: out.add(int(part))
    return out


def cron_times(wf, after, n=6):
    """the next n firings of a workflow's cron lines after `after` (aware), in New York time"""
    res = []
    for ln in _cron_lines(wf):
        mi, hh, _dm, _mo, dw = ln.split()
        ds = _dows(dw); a = after.astimezone(UTC)
        for k in range(0, 15):
            d = (a + dt.timedelta(days=k)).replace(hour=int(hh), minute=int(mi), second=0, microsecond=0)
            if d > a and ((d.weekday() + 1) % 7) in ds: res.append(d.astimezone(ET))
    return sorted(set(res))[:n]


def _at(day, hm):
    y, m, d = map(int, day[:10].split('-')); h, mi = map(int, hm.split(':'))
    return dt.datetime(y, m, d, h, mi, tzinfo=ET)


# 1116i (17 Nov 2026; Anthony: "close the thing still open"): THE G.17 ANNUAL REVISION IS ISSUED AT NOON (the Board's G.17 page: "The monthly releases are issued at 9:15 a.m. The annual revision is issued at noon"). A G.17 day FRED lists that the Board's monthly schedule (ops/cache/agency_calendars.json) does not, in a year that schedule covers, is the annual revision: 12:00, not 9:15.
_AG17 = set(((_j(os.path.join(REPO, 'ops', 'cache', 'agency_calendars.json'), {}) or {}).get('g17') or {}).get('dates') or [])
def _hm(rid, day):
    if rid == 13 and _AG17 and day[:4] in {x[:4] for x in _AG17} and day[:10] not in _AG17: return '12:00'
    return TIMES[RID_PUB[rid]]['hm']


def _days(rid, extra=()):
    return sorted(set(((FRD.get(str(rid)) or {}).get('dates') or []) if rid else []) | set(extra))


def publisher(key, now, cal_days=()):
    """upcoming release times of a tool_inputs key or a publisher key with its days"""
    if key == 'eta5159':                                   # the Department rewrites the file every day at its measured clock
        return [_at((now + dt.timedelta(days=k)).date().isoformat(), TIMES['eta5159']['hm']) for k in range(0, 4)]
    pub, rid = KEY.get(key, (key, None))
    return [_at(d, TIMES[pub]['hm']) for d in _days(rid, cal_days)]


def from_calendar(ids):
    """a detector or disturbance row: its release (or rule) as ops/calendar_build.py resolves its ids; the clock is the publisher's"""
    r = CALR.get(re.sub(r'\s+', ' ', str(ids).lower()).strip())
    if r is None:
        first = re.split(r'[,/ ]+', str(ids).strip())[0].upper()
        rid = (SER.get(first) or {}).get('release_id')
        return [_at(d, _hm(rid, d)) for d in _days(rid)] if rid in RID_PUB else []
    rid = r.get('release_id')
    if rid in RID_PUB:
        return [_at(d, _hm(rid, d)) for d in _days(rid, [t['ny'][:10] for t in r.get('times', []) if not t.get('expected')])]
    src = str(r.get('source', ''))
    if 'rule_day7' in src:   # Baa: FRED posts the month's average the first business day of the next month (measured clock), the days of the H.15 monthly post
        days = [t['ny'][:10] for t in (CALR.get('fedfunds') or {}).get('times', [])]
        return [_at(d, TIMES['fred_baa']['hm']) for d in days]
    return [dt.datetime.strptime(t['ny'], '%Y-%m-%d %H:%M').replace(tzinfo=ET) for t in r.get('times', [])]   # the market close, the H.15 month


def lt_runs(after, n=6):
    """1167b (25 Nov 2026): the live-tools runs from `after` on, New York: the workflow's crons, and the release slots that start it
    (site/public/run_slots.json live_tools; a release-time slot at its release minute, when the tools find the release). Until 25 Nov only
    the crons were counted, so a row rebuilt at the 539 or the BLS State release showed the evening cron as its next time."""
    sl = []
    for s in SLOTS:
        if not s.get('live_tools'): continue
        try: sl.append(dt.datetime.strptime(s.get('release_ny') or s['ny'], '%Y-%m-%d %H:%M').replace(tzinfo=ET))
        except Exception: pass
    return sorted(set(cron_times('live-tools.yml', after, n) + [t for t in sl if t >= after]))[:n]


def upcoming(spec, now=None, inputs=()):
    """spec: ('pub', key) | ('cal', ids) | ('static',) | ('derived_state',) | ('derived_detector',) | ('inputs', [rids])"""
    now = now or dt.datetime.now(ET); k = spec[0]
    if k == 'pub': ts = publisher(spec[1], now, spec[2] if len(spec) > 2 else ())
    elif k == 'cal': ts = from_calendar(spec[1])
    elif k == 'inputs': ts = sorted(t for rid in spec[1] if rid in RID_PUB for t in [_at(d, _hm(rid, d)) for d in _days(rid)])
    elif k == 'static': ts = lt_runs(now)
    elif k == 'derived_state':   # the first live-tools run at or after the next release of any input of the State chain
        nxt = min([t for t in inputs if t > now] or [now]); ts = lt_runs(nxt)
    elif k == 'derived_detector':  # the detector is rebuilt at the release slots; the stress map's copy at the next live-tools run after
        sl = sorted(dt.datetime.strptime(s['ny'], '%Y-%m-%d %H:%M').replace(tzinfo=ET) for s in SLOTS if s.get('ny'))
        nxt = next((t for t in sl if t > now), now); ts = lt_runs(nxt)
    else: ts = []
    out = sorted(t for t in set(ts) if t > now)
    if out: return out
    return _never_blank(spec, now)


# 1257 (1 Dec 2026; Anthony: "will work forever"): A ROW IS NEVER LEFT WITHOUT A NEXT TIME. On 1 December 2026 FRED's calendar for
# JOLTS ended at that day's release (FRED had not loaded the Bureau's 2027 schedule); once 10:00 passed the two JOLTS rows had no next
# time, the page printed a dash, and the checks held every build for the rest of the day. When the publisher's listed days run out the
# row takes (1) the calendar's own expected times (ops/calendar_build.py project(): the same week of the month as a year earlier), then
# (2) the release's usual gap carried forward from its last listed day, on a business day. The listed day replaces it as soon as the
# publisher's calendar carries one.
def _bday(d):
    while d.weekday() >= 5: d += dt.timedelta(days=1)
    return d


def _carry(days, hm, now, n=4):
    ds = sorted({dt.date.fromisoformat(x[:10]) for x in days})
    if not ds: return []
    gaps = sorted((b - a).days for a, b in zip(ds, ds[1:]))
    med = max(1, gaps[len(gaps) // 2]) if gaps else 30
    out, d = [], ds[-1]
    for _ in range(4000):
        if len(out) >= n: break
        if med >= 27:   # monthly or slower: the same day of the month, months on
            k = max(1, round(med / 30.4)); y, m = d.year, d.month + k
            y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
            d = dt.date(y, m, min(ds[-1].day, 28))
        else: d = d + dt.timedelta(days=med)
        t = _at(_bday(d).isoformat(), hm)
        if t > now: out.append(t)
    return out


def _expected(rid, now):
    """the calendar's own times (listed or expected) of a FRED release, after now"""
    ts = set()
    for r in CALR.values():
        if r.get('release_id') == rid:
            for x in r.get('times', []):
                try: ts.add(dt.datetime.strptime(x['ny'], '%Y-%m-%d %H:%M').replace(tzinfo=ET))
                except Exception: pass
    return sorted(t for t in ts if t > now)


def _never_blank(spec, now):
    k = spec[0]
    try:
        if k == 'cal':
            r = CALR.get(re.sub(r'\s+', ' ', str(spec[1]).lower()).strip()) or {}
            ts = sorted(t for t in (dt.datetime.strptime(x['ny'], '%Y-%m-%d %H:%M').replace(tzinfo=ET) for x in r.get('times', [])) if t > now)
            if ts: return ts
            rid = r.get('release_id')
            if rid is None:
                first = re.split(r'[,/ ]+', str(spec[1]).strip())[0].upper(); rid = (SER.get(first) or {}).get('release_id')
            if rid in RID_PUB: return _carry(_days(rid), TIMES[RID_PUB[rid]]['hm'], now)
            past = [x['ny'] for x in r.get('times', [])]
            return _carry(past, past[-1][11:16], now) if past else []
        if k == 'pub':
            pub, rid = KEY.get(spec[1], (spec[1], None))
            if rid is None: rid = next((r for r, p_ in RID_PUB.items() if p_ == pub), None)
            if rid and _expected(rid, now): return [t.replace(hour=int(TIMES[pub]['hm'][:2]), minute=int(TIMES[pub]['hm'][3:])) for t in _expected(rid, now)]
            return _carry(_days(rid, spec[2] if len(spec) > 2 else ()), TIMES[pub]['hm'], now)
        if k == 'inputs':
            return sorted(t for rid in spec[1] if rid in RID_PUB for t in (_expected(rid, now)[:2] or _carry(_days(rid), TIMES[RID_PUB[rid]]['hm'], now, 2)))
    except Exception as e:
        print('NEXT PUBLISHED: no listed day and the carry-forward failed for', spec, e)
    return []


def fmt(t):
    """'Nov 19, 2026, 8:30 AM ET'"""
    return '%s %d, %d, %d:%02d %s ET' % (t.strftime('%b'), t.day, t.year, t.hour % 12 or 12, t.minute, 'AM' if t.hour < 12 else 'PM')
