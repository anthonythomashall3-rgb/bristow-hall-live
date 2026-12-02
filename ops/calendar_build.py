#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""THE RELEASE CALENDAR AND THE UPDATE SCHEDULE, FOR WHATEVER VERSION OF THE TOOL IS LIVE (ops/; 22 September 2026, 306).

Anthony, 22 September 2026: "WE ARE ALWAYS CORRECT ON THE DAY AND TIME THAT THE NEW DATA COMES ... WE NEED TO ALWAYS KNOW
THE EXACT DAYS AND TIMES OF THE NEXT DATA RELEASES ALWAYS AND EXACTLY ... AND WE NEED UPDATES WHEN THERE IS ACTUALLY A
REQUIREMENT FOR AN UPDATE NOT AT RANDOM TIMES BUT AT SPECIFIC TIMES TO ACTUALLY UPDATE THE SITE".

What was wrong. The data page's "Next published" day was worked out once per build and by the day only, so a release day
that had passed kept showing until the next build. The run schedule (the tool's s2/run_slots.py) still carried slots for
sources the tool stopped reading when the leg tier was retired (v3.57/v3.59): every weekday at 12:45 (the OFR stress
index, the mortgage survey), Wednesday 10:50 (the EIA oil report), Saturday 10:05; a 5:05 PM run on market holidays; JOLTS
days read at 8:50 (JOLTS is out at 10:00); and a second fixed run after every release even when the first had the data.

What this does, after every build:
 1. THE CALENDAR. Every row of the data page and every front-page tile (what the site shows is what must be current): for
    each FRED series among its ids, the FRED release that carries it and that release's scheduled days (the agencies' own
    calendars as FRED lists them; fetched once a day; cached in ops/cache, so an outage costs nothing), with the agency's
    clock time (RELEASE_TIME). Inputs FRED does not schedule follow the rule tool.json names (the S&P 500 close on NYSE
    trading days, the H.15 week, the FOMC's decision days, the Google Trends morning, the ETA 539 month). Every row always
    knows at least its next three releases: past the last day an agency has published, the next ones are projected from
    the same month a year earlier (the same weekday, the same week of the month) and marked "expected", and they turn into
    the agency's own days the day FRED lists them. For each row it keeps the schedule that holds the day the build gave.
 2. WHAT IS STILL DUE. A release whose time has passed but whose row has not moved is "waiting" (ops/state/pending.json):
    it is looked for again 10, 30 and 90 minutes later and then at every scheduled run until it comes; the phone is told.
 3. THE SCHEDULE (site/public/run_slots.json, which the Cloudflare starter follows): one run 5 minutes after each timed
    release, or FRED's measured post plus 5 minutes where the tool reads FRED (releases that fall together are one run); one
    run at 4:20 PM on NYSE trading days for the S&P 500 close and the day's H.15 post, and one at FRED's SP500 post (about
    8:10 PM) for the official close (collection 411; until 25 September 2026 one run at 5:05 PM); a 9:05 AM run on
    a day a rule-dated month becomes public when nothing else runs that day; the look-agains of step 2; and, only while the
    S&P 500 is near the sudden stop's market line, a 9:05 AM run every day for that day's Google searches (tool.json
    conditional_slots). Nothing else. Slots closer than 15 minutes are one run.
 4. The site gets site/public/ops/release_calendar.json; the data page and the front page roll a passed "next" day forward in
    the reader's browser, with its time (ops/site/next_published.js).
Never fails the run: on any error it says so, and the tool's own slot list stands.

    python3 ops/calendar_build.py            (from the repository root; the workflow runs it after the checks)
    python3 ops/calendar_build.py --print    every row's next releases, readable
    python3 ops/calendar_build.py --slots    the schedule for the next seven days, readable (writes nothing)
"""
import datetime as dt
import html
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

ET = ZoneInfo('America/New_York')
UTC = dt.timezone.utc
OPS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(OPS)
DEFAULT_TOOL = {'data_page': 'data/105_bristow_hall_system_2026-09-08/site/public/data/index.html',
                'home_page': 'data/105_bristow_hall_system_2026-09-08/site/public/index.html',
                'state': 'data/105_bristow_hall_system_2026-09-08/site/public/bhs_state.json',
                'site_public': 'data/105_bristow_hall_system_2026-09-08/site/public',
                'run_slots': 'data/105_bristow_hall_system_2026-09-08/site/public/run_slots.json'}
try:
    TOOL = dict(DEFAULT_TOOL, **json.load(open(os.path.join(OPS, 'tool.json'))))
except Exception as _e:                      # a broken tool.json must not stop the calendar: the last known paths
    print('calendar: ops/tool.json could not be read (%s); using the built-in paths' % _e)
    TOOL = dict(DEFAULT_TOOL)
CACHE = os.path.join(OPS, 'cache')
SER_CACHE = os.path.join(CACHE, 'fred_series_release.json')
REL_CACHE = os.path.join(CACHE, 'fred_release_dates.json')
PENDING = os.path.join(OPS, 'state', 'pending.json')
HORIZON_DAYS = 400
# FASTER (audit-0925, 25 September 2026, collection 411; Anthony: "does it fetch fast? It better fetch fast"). Until today a
# release was read no sooner than 20 minutes after its time and the S&P 500 close at 5:05 PM, an hour after the market closed.
# Now: 5 minutes after a release the tool reads straight from its publisher (the Department's claims PDF at 8:35), FRED's own
# measured posting clock plus five minutes where the tool reads FRED (as before, 358), the close at 4:20 PM (the chart feed
# settles by 4:15 and FRED posts the day's H.15 at 4:16), and the official close, FRED SP500 (posted about 8:02 PM), read the
# same evening so a provisional close from the feed never stands overnight. A release not in at its run is looked for again
# 10 minutes later (then 30 and 90), not 30.
LAG_MIN = 5             # a release is read 5 minutes after its time (FRED-read releases: FRED's measured post plus 5 minutes)
CLOSE_HM = '16:20'      # the market-close run on NYSE trading days: the chart feed's settled close and the day's H.15 post
OFFICIAL_CLOSE_RID = 189    # FRED SP500 (S&P Dow Jones Indices' official close): its own run each trading evening
OFFICIAL_CLOSE_HM = '20:15' # used only while FRED's posting clock for SP500 is unknown
MARKET_CLOSE_HM = '16:00'   # the NYSE close: an SP500 post before it is not the day's official close
MERGE_MIN = 15          # slots closer than this are one run
# 1052 speed (15 Nov 2026): FRED release id -> the publisher group s2/publisher_first.py reads at release time (BLS API v2, the G.17 file)
PUBLISHER_FIRST = {'53': 'bea_gdp', '50': 'bls_empsit', '192': 'bls_jolts', '13': 'fed_g17', '10': 'bls_cpi', '180': 'dol_claims', '112': 'bls_state'}
LIVE_TOOLS_GROUPS = {'bls_state', 'bls_empsit', 'dol_539', 'bls_cpi'}   # 1167b: CPI too (the State page's CPI comes from the BLS at the release:
                                                                    # ops/live_tools/state_fast.py serves CPIAUCSL from CUSR0000SA0)
# 1167e (26 Nov 2026; Anthony: "the live updating function ALWAYS works"): THE LIVE TOOLS' ROUTINE RUNS ON THE WORKER'S CLOCK. GitHub ran
# live-tools.yml's 16:50 UTC cron of 25 Nov at 00:43 UTC and never ran its 02:20 UTC cron of 26 Nov. A slot 5 minutes before each of its
# crons (UTC, weekday: Monday 0, None every day) starts the live tools through update.yml; the Worker ticks every minute. A slot already
# within MERGE_MIN of it starts them instead, at its own time. A cron run after the routine run of its time rebuilds nothing (live-tools.yml).
LT_ROUTINE_UTC = (('16:45', None), ('02:15', None), ('10:40', 3))
# 1167b (25 Nov 2026; Anthony: "within minutes of the data release"): the State page's other inputs that FRED schedules (CPI, the State
# building permits, the Philadelphia Fed's State coincident indexes, BEA's State personal income) start the live tools at their FRED-read
# run (FRED's post plus 5 minutes). Until now they reached the State page only at the next twice-daily live-tools run: on 25 Nov the
# October permits FRED posted at 8:30 ET were still missing from the page at 4 PM. ops/tool.json live_tools_at_release lists them.
ETA539_AGAIN_MIN = (20, 40, 60)   # 19 Nov 2026: the file's Last-Modified said 3:50 PM ET, but the Department served the old file until after 4:23 PM (live-tools 21:13Z and 21:23Z read it unchanged); the 3:56 run looks again 20, 40 and 60 minutes later, each polling up to 12 minutes
ETA539_HM = '15:56'     # the Department's ETA 539 State file follows the claims release the same day at about 3:55 PM ET (measured)   # a slot waiting for these also starts live-tools.yml (State onset, stress map: State LAUS/CES, CES national)
FRED_POLL = {'219', '465', '456', '386'}   # CFNAI, WEI, the Sahm rule, GDPNow: run at release +1, polling FRED for the post (1052 speed)
PUBLISHER_FIRST_MIN = -3  # 1167 (24 Nov 2026; Anthony: "under 3 minutes of data releases"): the publisher-read run starts 3 minutes BEFORE the
                          # release (one minute after it until 24 Nov 2026), is set up and waiting at the release minute, and polls the publisher
                          # every 5 s from then (s2/publisher_first.py wait --not-before, update.yml); the slot carries the release minute
PUBLISHER_WARM_MIN = 20  # and a run this many minutes before it does the day's first (full) refresh, so the release run is incremental
MIN_FUTURE = 3          # every row always knows at least its next three releases
RETRY_MIN = (10, 30, 90)    # a release due and not in is looked for again 10, 30 and 90 minutes after it was found missing
SLOT_BACK, SLOT_AHEAD = 3, 21

# The clock time, Eastern, of each FRED release a tool reads. FRED's calendar gives the day; the agency gives the hour.
# Checked 22 September 2026 against the publishers' own pages. A release not in the table keeps its day, without a time.
RELEASE_TIME = {
    10: '08:30',    # Consumer Price Index (BLS)
    13: '09:15',    # G.17 Industrial Production and Capacity Utilization (Federal Reserve Board)
    18: '16:15',    # H.15 Selected Interest Rates (Federal Reserve Board)
    27: '08:30',    # New Residential Construction (Census)
    46: '08:30',    # Producer Price Index (BLS)
    50: '08:30',    # Employment Situation (BLS)
    53: '08:30',    # Gross Domestic Product (BEA)
    54: '08:30',    # Personal Income and Outlays (BEA)
    101: '14:00',   # FOMC Press Release
    112: '10:00',   # State Employment and Unemployment (BLS; the schedule page says 10:00 AM beside every date) - v3.72's state rates
    180: '08:30',   # Unemployment Insurance Weekly Claims Report (Department of Labor)
    192: '10:00',   # Job Openings and Labor Turnover Survey (BLS)
    219: '08:30',   # Chicago Fed National Activity Index ("released at 8:30 a.m. ET on scheduled days")
    456: '09:32',   # Sahm Rule Recession Indicators: a FRED series, posted after the Bureau's 8:30 jobs report - FRED's own clock is
                    # used (fred_clock; 8:58-11:45 AM ET since 2025, median of the last nine 9:32); this is only the fallback
    386: '12:01',   # GDPNow as the tool reads it (FRED GDPNOW, every update a vintage): FRED's clock is used (10:31 AM-12:41 PM ET,
                    # median 12:01, ten updates since 2025: nine archived, one seen live 17 September 2026); the Atlanta Fed publishes no hour. Was 17:05 (the close run) until
                    # 23 September 2026 (358): a time the page showed as "next published" that was ours, not the publisher's
    # 1167 (24 Nov 2026): the four rows the calendar printed every run as "a release day with no clock time" - each its publisher's hour, as
    # ops/release_times_measured.json (the data page's own times) has it. The three State rows are read by the live tools, which an update
    # run does not refresh, so they get no update slot of their own (NO_SLOT); CMRMTSPL is read by the disturbance chronology (an update run).
    282: '08:30',   # BEA underlying detail, with Personal Income and Outlays (CMRMTSPL: real manufacturing and trade sales)
    148: '08:05',   # Census Building Permits Survey, State monthly files (measured Last-Modified 8:00-8:05 AM; census_bps)
    109: '10:00',   # Philadelphia Fed State Coincident Indexes (philly_state)
    110: '08:30',   # BEA Personal Income by State (SQINC4)
    140: '08:30',   # 1263 (2 Dec 2026): BEA GDP by State (SQGDP1), released with Personal Income by State (the same news release, the same
                    # hour). The row came in with the map's boxes (1233) and had no hour: "a release day with no clock time" on every run,
                    # which raised a CHECK to the phone each time
    465: '11:30',   # Weekly Economic Index: the Dallas Fed publishes it "at or shortly after 10:30 a.m. CT" on Thursdays
                    # (11:30 AM ET; audit-0924). Was 11:45 until 25 Sep 2026. FRED posts it about nine minutes later (11:39 both
                    # Thursdays read), so the run reads it after that (ops/tool.json calendar_read_lag_min)
}
NO_SLOT = {148, 109, 110, 140}     # a release read at a run the day already has gets no slot of its own (GDPNow had none until 358); 1167: the State rows the live tools read
# where a time is not the publisher's own announced hour, the page and the message say whose it is (22 September 2026,
# collection 306; Anthony: "make sure that everything includes a release day and time ... and all the release days and
# times are 100% accurate")
TIME_NOTE = {456: "FRED's posting clock, the median of its last nine posts (the Bureau publishes the jobs report at 8:30)",
             386: "FRED's posting clock, the median of its last nine posts (the Atlanta Fed publishes no hour)"}
RULE_NOTE = {'nyse_close': 'the market close', 'daily_next_morning': 'no published hour; read next morning',
             'month_end_plus_21': "the rule's 21-day lag",
             'fred_every_day': "FRED's daily post, at its measured clock (every day, weekends included)",
             'utc_day_end': "the day's end in UTC, 8 PM ET in summer and 7 PM in winter (the tool reads Google's days in UTC); Google publishes no hour",
             'month_avg_next_bday': "the month's average is complete on the first business day after month end (FRED's H.15 monthly post, 4:15 PM ET)",
             'rule_day7': "the rule reads the month's Baa average on the 7th of the next month (the first business day on or after it); FRED posts it earlier",
             'eta539': "the Department's ETA 539 State file, posted on the national claims day at about 3:55 PM ET (measured; the Department publishes no hour)"}
# a slot is made only for a release with a publisher's clock: the S&P close is read at 4:20 PM (411; was 5:05 PM) with the day's searches,
# the ETA 539 month has its own 9:05 rule, and Google publishes no hour
RULE_SLOTS = {'nyse_close': False, 'daily_next_morning': False, 'month_end_plus_21': False, 'h15_week': True, 'fomc': True,
              'h15_daily': True, 'fred_every_day': False, 'utc_day_end': False, 'month_avg_next_bday': True, 'rule_day7': True,
              'eta539': False}   # 1167: its runs are the claims release's dol_539 waits (schedule())
FIRST_IN_MONTH = {27}          # New Residential Construction: the construction report (FRED also lists the sales day)
SHORT = {10: 'CPI', 13: 'industrial production (G.17)', 18: 'H.15 rates', 27: 'housing starts', 50: 'the jobs report', 53: 'GDP (BEA)', 386: 'GDPNow',
         101: 'the FOMC statement', 180: 'weekly claims', 192: 'JOLTS (job openings)', 219: 'the Chicago Fed index',
         456: 'the Sahm rule (FRED)'}
RULE_SHORT = {'h15_week': 'the H.15 week (paper and bill rates)', 'fomc': 'the FOMC statement', 'nyse_close': 'the S&P 500 close',
              'daily_next_morning': 'Google searches', 'month_end_plus_21': 'state breadth (the ETA 539 month)',
              'h15_daily': 'the H.15 rates (daily post)', 'fred_every_day': 'the fed funds target (FRED, daily)',
              'utc_day_end': 'Google searches', 'month_avg_next_bday': 'the month-end averages (funds rate, Treasury yields)', 'rule_day7': 'the Baa monthly average',
              'eta539': 'the State weekly claims (ETA 539)'}

# FRED'S OWN POSTING CLOCK (23 September 2026, collection 358; Anthony: "MAKE SURE THAT ALL THE NEXT RELEASE DAYS ARE ACCURATE AND
# EVERYTHING THAT HAS TO DO WITH THE DATA IS ACCURATE"). The live tool reads FRED, and FRED posts some releases well after the
# agency publishes them: the Employment Situation at 8:46-9:31 AM ET (median 9:12, twenty releases since January 2025) against the
# Bureau's 8:30, the CPI at 8:39-10:10 AM, the state rates at about 1:10 PM against 10:00, GDPNow at 10:31 AM-12:41 PM. Measured
# from FRED's "Updated" stamps on its own series pages as the Internet Archive captured them (358/code/wayback_updated.py), then
# kept current at each run from the release's representative series (its last_updated, on the release's own days; every day for
# a daily series). Two uses. Where FRED is the publisher the tool reads (its daily target range, the Sahm series, GDPNow), the
# page shows FRED's clock - the median of its last nine posts. And the run that reads a release is timed after FRED's usual post
# (the 75th percentile of the last nine, plus five minutes), with "waiting" dated from then, so a run is not spent before FRED has
# the data (a jobs-report run at 8:50 found nothing on FRED on most release days since January 2025).
FRED_POSTED = os.path.join(OPS, 'state', 'fred_posted.json')
FRED_SERIES = {10: 'CPIAUCSL', 13: 'INDPRO', 18: 'DCPN30', 27: 'HOUST', 50: 'UNRATE', 53: 'GDPC1', 101: 'DFEDTARU', 112: 'CAUR',
               180: 'ICSA', 189: 'SP500', 192: 'JTSJOL', 219: 'CFNAIMA3', 386: 'GDPNOW', 456: 'SAHMREALTIME',
               465: 'WEI'}                        # 366 (24 Sep 2026): the Weekly Economic Index, Thursdays (FRED's stamp 17 Sep: 11:39 ET)
FRED_PUBLISHES = {101, 386, 456}                   # FRED's post is the publication the tool reads: the page shows FRED's clock
                                                   # (the WEI left it 25 Sep 2026: the Dallas Fed publishes it at its own hour)
FRED_READ = {10, 13, 27, 50, 53, 112, 192, 219, 386, 456, 465}   # the tool takes these from FRED (claims: from the Department's PDF)
FRED_DAILY = {18, 101, 189}                   # a post every (business) day
POSTS_KEPT, POSTS_USED = 40, 9


def _mins(hm):
    h, m = map(int, hm[:5].split(':'))
    return 60 * h + m


def fred_clock(rid, q=0.5, after=None):
    """FRED's usual posting clock for a release (HH:MM New York): the q-quantile of its first post on each of its last nine
    posting days; None while fewer than three are known"""
    posts = sorted((((jload(FRED_POSTED, {}) or {}).get(str(rid)) or {}).get('posts') or []))
    first = {}
    for p in posts:
        if after and p[11:16] < after:
            continue                               # 12 November 2026: only posts at or after this clock (the official close)
        first.setdefault(p[:10], p)                # a day's first post is the release; a later one the same day is a touch
    mins = sorted(_mins(first[d][11:16]) for d in sorted(first)[-POSTS_USED:])
    if len(mins) < 3:
        return None
    v = mins[min(len(mins) - 1, int(round(q * (len(mins) - 1))))]
    return '%02d:%02d' % (v // 60, v % 60)


def observe_fred_posts(allow_fetch, rc, today):
    """each run: for a release due today or yesterday (every daily one), its representative series' last_updated, kept when new
    and on one of the release's own days. Never fails the run."""
    if not allow_fetch:
        return
    doc = jload(FRED_POSTED, {}) or {}
    changed, near = False, {today.isoformat(), (today - dt.timedelta(days=1)).isoformat()}
    ask = [(rid, sid) for rid, sid in FRED_SERIES.items()
           if rid in FRED_DAILY or (set((rc.get(str(rid)) or {}).get('dates') or []) & near)]
    def _lu(sid):
        lu = ((fred('series', series_id=sid).get('seriess') or [{}])[0]).get('last_updated', '')
        t = dt.datetime.strptime(lu[:19], '%Y-%m-%d %H:%M:%S').replace(tzinfo=dt.timezone(dt.timedelta(hours=int(lu[19:22]))))
        return t.astimezone(ET).strftime('%Y-%m-%d %H:%M')
    got = {}
    if ask:   # 1167: the representative series asked side by side (one after another they took a second and a half each)
        import concurrent.futures as cf
        with cf.ThreadPoolExecutor(max_workers=min(6, len(ask))) as ex:
            futs = {rid: ex.submit(_lu, sid) for rid, sid in ask}
            for rid, f in futs.items():
                try: got[rid] = f.result()
                except Exception: pass
    for rid, sid in FRED_SERIES.items():
        days_ = set((rc.get(str(rid)) or {}).get('dates') or [])
        if rid not in FRED_DAILY and not (days_ & near):
            continue
        if rid not in got:
            continue
        et = got[rid]
        if rid not in FRED_DAILY and et[:10] not in days_:
            continue                                   # a touch off the release's days is not a release post
        ent = doc.setdefault(str(rid), {'series': sid, 'posts': []})
        if et not in ent['posts']:
            ent['posts'] = sorted(ent['posts'] + [et])[-POSTS_KEPT:]
            changed = True
    if changed:
        doc['_what'] = ('FRED\'s posting clock (New York) per release: its representative series\' last_updated on the release\'s '
                        'own days, seeded 23 September 2026 from FRED\'s archived series pages (358/code/wayback_updated.py) and '
                        'extended at every run by ops/calendar_build.py')
        jsave(FRED_POSTED, doc)


def read_lag(rid, hm):
    """minutes from the agency's hour to FRED's usual post (its 75th percentile), for a release the tool reads from FRED"""
    if rid not in FRED_READ or not hm:
        return 0
    q = fred_clock(rid, 0.75)
    return max(0, _mins(q) - _mins(hm)) if q else 0


def official_close_hm():
    """the trading evening's run for the official close: FRED's usual SP500 post (its 75th percentile) plus eight minutes,
    on the next five-minute mark (collection 411); OFFICIAL_CLOSE_HM while the clock is unknown"""
    # 12 NOVEMBER 2026: from 26 October FRED also touched SP500 at midday (11:12 AM-2:58 PM); a day's first post was then the
    # touch, the clock fell from 8:02 PM to midday, the evening run moved to 2:35 PM - before the close - and, with no evening
    # run left to see the evening post, stayed there. The official close cannot be posted before the market closes: only
    # posts from 4:00 PM count.
    q = fred_clock(OFFICIAL_CLOSE_RID, 0.75, after=MARKET_CLOSE_HM)
    if not q:
        return OFFICIAL_CLOSE_HM
    m = _mins(q) + 8
    m = min(23 * 60 + 55, ((m + 4) // 5) * 5)
    return '%02d:%02d' % (m // 60, m % 60)


def fmt_hm(hm):
    """'20:02' -> '8:02 PM'"""
    h, m = map(int, hm[:5].split(':'))
    return '%d:%02d %s' % (h % 12 or 12, m, 'AM' if h < 12 else 'PM')


def now_et():
    return dt.datetime.now(ET)


def jload(p, default):
    try:
        with open(p) as f:
            return json.load(f)
    except Exception:
        return default


def jsave(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, indent=1, sort_keys=True)
    os.replace(tmp, p)


def fred_key():
    k = os.environ.get('FRED_API_KEY', '').strip()
    if k:
        return k
    for rel in (TOOL.get('keys_file') or 'data/onset-detector-new-2026-08-23/live_data/config/local.env',):
        try:
            for line in open(os.path.join(ROOT, rel)):
                if line.startswith('FRED_API_KEY='):
                    return line.split('=', 1)[1].strip().strip('"').strip("'")
        except OSError:
            pass
    return ''


def fred(path, **q):
    key = fred_key()
    if not key:
        raise RuntimeError('no FRED key')
    q.update(api_key=key, file_type='json')
    url = 'https://api.stlouisfed.org/fred/%s?%s' % (path, urllib.parse.urlencode(q))
    last = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'bhr-ops-calendar'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:  # never print the url: it carries the key
            last = 'HTTP %s' % e.code
            if 400 <= e.code < 500 and e.code != 429:
                break
            time.sleep(2 + 3 * i)
        except Exception as e:
            last = '%s' % type(e).__name__
            time.sleep(2 + 3 * i)
    raise RuntimeError('FRED %s failed (%s)' % (path, last))


# ------------------------------------------------------------------------------------------------ holidays and days
def nth_weekday(y, m, wd, n):
    d = dt.date(y, m, 1)
    d += dt.timedelta(days=(wd - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def last_weekday(y, m, wd):
    d = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - wd) % 7)


def easter(y):                       # the Anonymous Gregorian algorithm
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    return dt.date(y, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)


def federal_holidays(y):
    def obs(d):
        return d - dt.timedelta(days=1) if d.weekday() == 5 else (d + dt.timedelta(days=1) if d.weekday() == 6 else d)
    fixed = [dt.date(y, 1, 1), dt.date(y, 6, 19), dt.date(y, 7, 4), dt.date(y, 11, 11), dt.date(y, 12, 25), dt.date(y + 1, 1, 1)]
    return {d for d in (obs(x) for x in fixed) if d.year == y} | {nth_weekday(y, 1, 0, 3), nth_weekday(y, 2, 0, 3), last_weekday(y, 5, 0),
                                                                  nth_weekday(y, 9, 0, 1), nth_weekday(y, 10, 0, 2), nth_weekday(y, 11, 3, 4)}


def nyse_holidays(y):
    out = set()
    nyd = dt.date(y, 1, 1)
    if nyd.weekday() == 6:
        out.add(nyd + dt.timedelta(days=1))
    elif nyd.weekday() < 5:
        out.add(nyd)                  # a Saturday New Year's Day is not moved to the Friday (NYSE rule 7.2)
    for d in (dt.date(y, 6, 19), dt.date(y, 7, 4), dt.date(y, 12, 25)):
        out.add(d - dt.timedelta(days=1) if d.weekday() == 5 else (d + dt.timedelta(days=1) if d.weekday() == 6 else d))
    out |= {nth_weekday(y, 1, 0, 3), nth_weekday(y, 2, 0, 3), easter(y) - dt.timedelta(days=2), last_weekday(y, 5, 0),
            nth_weekday(y, 9, 0, 1), nth_weekday(y, 11, 3, 4)}
    return out


def trading_day(d):
    return d.weekday() < 5 and d not in nyse_holidays(d.year)


def nyse_early_close(d):
    """1166 (23 Nov 2026): the NYSE closes at 1:00 PM on the day after Thanksgiving, on Christmas Eve and on July 3 when either falls Monday to
    Thursday (NYSE holiday and early-closings calendar: 27 Nov and 24 Dec 2026, 26 Nov 2027, 3 Jul and 24 Nov 2028)"""
    if not trading_day(d): return False
    if d.month == 11 and d.weekday() == 4 and d - dt.timedelta(days=1) == nth_weekday(d.year, 11, 3, 4): return True
    return (d.month, d.day) in ((12, 24), (7, 3)) and d.weekday() <= 3


def close_hm(d):
    return '13:00' if nyse_early_close(d) else '16:00'


def business_day(d):
    return d.weekday() < 5 and d not in federal_holidays(d.year)


def at(day, hm):
    h, m = map(int, hm.split(':'))
    return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=ET)


def days(start, n):
    for i in range(n):
        yield start + dt.timedelta(days=i)


# ------------------------------------------------------------------------------------------------------ the rules
ALLOW_FETCH = [True]


def rule_times(rule, today):
    """(list of (aware datetime, expected), time known?, frequency) for the rows FRED does not schedule. Every rule now
    carries its clock: the NYSE close at 4:00 PM, the H.15 week at 4:15 PM, the FOMC statement at 2:00 PM, a day's Google
    searches the next morning, a rule-dated month on the morning it becomes public (RULE_NOTE says whose hour it is)."""
    if rule == 'nyse_close':
        return [(at(d, close_hm(d)), False) for d in days(today - dt.timedelta(days=7), 120) if trading_day(d)], True, 'daily'   # 1166: 1:00 PM on an early-close day
    if rule == 'h15_week':             # the week's rates are complete on the first business day of the next week, 4:15 PM
        out = []
        for d in days(today - dt.timedelta(days=7), HORIZON_DAYS):
            if business_day(d):
                prior = [d - dt.timedelta(days=i) for i in range(1, d.weekday() + 1)]
                if all(not business_day(p) for p in prior):
                    out.append((at(d, '16:15'), False))
        return out, True, 'weekly'
    if rule == 'fomc':
        listed = sorted({dt.date.fromisoformat(x) for x in TOOL.get('fomc_decision_days', []) + agency_dates('fomc', ALLOW_FETCH[0], today)})
        out = [(at(d, '14:00'), False) for d in listed]
        last = max(listed) if listed else today
        while len([t for t, _ in out if t.date() > today]) < MIN_FUTURE:       # past the Board's list: six weeks apart, expected
            last += dt.timedelta(days=42)
            while last.weekday() != 2:
                last += dt.timedelta(days=1)
            out.append((at(last, '14:00'), True))
        return out, True, 'irregular'
    if rule == 'daily_next_morning':   # a day's index is known the next morning
        return [(at(d, '09:00'), False) for d in days(today - dt.timedelta(days=2), 120)], True, 'daily'
    # 23 September 2026 (collection 358; Anthony on DFEDTARU: "THIS IS INACCURATE!!! IT UPDATES DAILY!!!"): three daily sources
    # given their real cadence. FRED posts the target range every day, weekends included, at 8:01 AM ET (51 archived stamps
    # since 2025: 8:01-8:30); an FOMC decision reaches it in the next morning's post (all seven changes since 2024). The Board
    # posts the H.15 every business day at 4:15 PM ET (FRED 4:16), with the prior business day's rates. Google's days, as the
    # tool reads them (tz=0), end at midnight UTC: 8 PM ET in summer, 7 PM in winter.
    if rule == 'fred_every_day':
        hm = fred_clock(101) or '08:01'
        return [(at(d, hm), False) for d in days(today - dt.timedelta(days=2), 120)], True, 'daily'
    if rule == 'h15_daily':
        return [(at(d, '16:15'), False) for d in days(today - dt.timedelta(days=7), 120) if business_day(d)], True, 'daily'
    if rule == 'utc_day_end':
        return [((dt.datetime(d.year, d.month, d.day, tzinfo=UTC) + dt.timedelta(days=1)).astimezone(ET), False)
                for d in days(today - dt.timedelta(days=2), 120)], True, 'daily'
    if rule in ('month_avg_next_bday', 'rule_day7'):   # C1021 (1022): monthly averages - FEDFUNDS, GS10, GS1 complete the first business day after month end; Baa read the 7th
        out, d = [], dt.date(today.year, today.month, 1) - dt.timedelta(days=62)
        for _ in range(16):
            end = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1) - dt.timedelta(days=1)
            x = end + dt.timedelta(days=1)     # 1265 (2 Dec 2026; Anthony: "go"): the Baa too is dated the day FRED posts it (was the 7th)
            while not business_day(x):
                x += dt.timedelta(days=1)
            out.append((at(x, '15:30' if rule == 'rule_day7' else '16:15'), False))   # 1265: FRED's measured hour for the Baa (ops/release_times_measured.json)
            d = end + dt.timedelta(days=1)
        return out, True, 'monthly'
    # 1167 (24 Nov 2026): THE ETA 539 STATE FILE. The State weekly claims rows read the Department's file, posted on the national claims day
    # (FRED release 180: Thursday, the Wednesday of Thanksgiving week) at about 3:55 PM ET (ETA539_HM, measured); the runs that read it are
    # the dol_539 waits of the claims release (schedule()), so this rule adds no slot of its own (RULE_SLOTS).
    if rule == 'eta539':
        ds = release_dates(180, jload(REL_CACHE, {}) or {}, False, today)
        hm = (dt.datetime.strptime(ETA539_HM, '%H:%M') - dt.timedelta(minutes=1)).strftime('%H:%M')
        return [(at(dt.date.fromisoformat(x), hm), False) for x in ds], True, 'weekly'
    if rule == 'month_end_plus_21':    # a month is read 21 days after it ends (the tool's own rule), by the 9:05 AM run at the latest
        out, d = [], dt.date(today.year, today.month, 1) - dt.timedelta(days=62)
        for _ in range(16):
            end = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1) - dt.timedelta(days=1)
            out.append((at(end + dt.timedelta(days=21), '09:05'), False))
            d = end + dt.timedelta(days=1)
        return out, True, 'monthly'
    return [], False, 'irregular'


# ------------------------------------------------------------------------------------------- the agencies' own pages
# Where an agency publishes further ahead than FRED lists, its own page is read too (once a day, cached): on 22 September
# 2026 the Board's G.17 page listed every 2027 date while FRED stopped at 16 December 2026, and the FOMC calendar runs a
# year ahead. BLS's pages refuse scripts; FRED carries BLS's days as soon as BLS publishes them.
AGENCY_CACHE = os.path.join(CACHE, 'agency_calendars.json')
G17_URL = 'https://www.federalreserve.gov/releases/g17/release_dates.htm'
FOMC_URL = 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'
MONTHS = {m: i + 1 for i, m in enumerate(['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
                                          'September', 'October', 'November', 'December'])}
MON3 = {k[:3]: v for k, v in MONTHS.items()}


def fetch_page(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (bhr-ops-calendar)'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', 'replace')


def parse_g17(t):
    txt = html.unescape(re.sub(r'<[^>]+>', ' ', t))
    out = set()
    for d, mon, y in re.findall(r'\b(\d{1,2})-([A-Z][a-z]+)-(\d{4})\b', txt):
        if mon in MONTHS:
            try:
                out.add(dt.date(int(y), MONTHS[mon], int(d)).isoformat())
            except ValueError:
                pass
    return sorted(out)


def parse_fomc(t):
    heads = [(m.start(), int(m.group(1))) for m in re.finditer(r'(\d{4}) FOMC Meetings', t)]
    out = set()
    for m in re.finditer(r'class="[^"]*fomc-meeting__month[^"]*"[^>]*>\s*<strong>([^<]+)</strong>.*?class="[^"]*fomc-meeting__date[^"]*"[^>]*>([^<]+)<', t, re.S):
        yrs = [y for pos, y in heads if pos < m.start()]
        if not yrs:
            continue
        year = max(((pos, y) for pos, y in heads if pos < m.start()))[1]
        mon, day = m.group(1).strip(), m.group(2).strip()
        if '(' in day:
            continue                                  # notation votes and unscheduled meetings are not decision days
        day = day.replace('*', '')
        parts = [x for x in re.split(r'[-/]', day) if x.strip().isdigit()]
        mons = [MON3.get(x.strip()[:3]) for x in mon.split('/')]
        if not parts or not mons or None in mons:
            continue
        last_day, last_mon = int(parts[-1]), mons[-1]
        try:
            out.add(dt.date(year, last_mon, last_day).isoformat())
        except ValueError:
            pass
    return sorted(out)


_AGENCY_ASKED = set()   # 1167: an agency page is read at most once a run (fred_times asks for the G.17 page once per G.17 row)


def agency_dates(kind, allow_fetch, today):
    c = jload(AGENCY_CACHE, {}) or {}
    ent = c.get(kind) or {}
    forced = FORCE[0] or (kind == 'g17' and '13' in FORCE_RIDS)   # 1167: forced only for a new version, or when the G.17 itself is overdue
    if allow_fetch and kind not in _AGENCY_ASKED and (ent.get('fetched') != today.isoformat() or forced):
        _AGENCY_ASKED.add(kind)
        try:
            t = fetch_page(G17_URL if kind == 'g17' else FOMC_URL)
            ds = parse_g17(t) if kind == 'g17' else parse_fomc(t)
            if len(ds) >= 8:
                ent = {'fetched': today.isoformat(), 'dates': ds, 'url': G17_URL if kind == 'g17' else FOMC_URL}
                c[kind] = ent
                jsave(AGENCY_CACHE, c)
        except Exception as e:
            print('calendar: the %s page was not read (%s); the cached days stand' % (kind, type(e).__name__))
    return ent.get('dates', [])


# --------------------------------------------------------------------------------------------------- FRED lookups
def release_of(series, cache, allow_fetch):
    ent = cache.get(series)
    if ent:                                  # found or not found, a lookup holds for 30 days
        age = (dt.date.today() - dt.date.fromisoformat(ent.get('fetched', '2000-01-01'))).days
        if age < 30 or not allow_fetch:
            return ent.get('release_id'), ent.get('name', '')
    if not allow_fetch:
        return (ent or {}).get('release_id'), (ent or {}).get('name', '')
    try:
        j = fred('series/release', series_id=series)
        rel = (j.get('releases') or [None])[0]
        cache[series] = {'release_id': rel['id'] if rel else None, 'name': rel['name'] if rel else '',
                         'fetched': dt.date.today().isoformat()}
    except Exception as e:
        # a 4xx for a series never found is "not a FRED series"; a mapping once found is never dropped by an error
        if 'HTTP 4' in str(e) and not (ent or {}).get('release_id'):
            cache[series] = {'release_id': None, 'name': '', 'fetched': dt.date.today().isoformat(), 'note': 'not a FRED series'}
        return (ent or {}).get('release_id'), (ent or {}).get('name', '')
    return cache[series]['release_id'], cache[series]['name']


FORCE = [False]
# 1167 (24 Nov 2026; Anthony: "under 3 minutes of data releases"): an overdue release re-asks ITS OWN calendar at every run (a postponement
# shows at once), not every calendar: with four rows waiting for days, every run re-asked all nineteen calendars and both agency pages
# (24-30 s, on the release's path before the source gate). FORCE[0] stays for a new version (every calendar and link checked again).
FORCE_RIDS = set()
# A NEW VERSION OF THE TOOL RE-CHECKS EVERYTHING (22 September 2026, collection 306; Anthony: "EVERYTIME I MENTION A NEW
# VERSION ON THE LIVE SITE ... ALWAYS RECHECK THE DATA SCHEDULES AND MAKE SURE THEYRE ACCURATE AND THE DATA PAGE ... AND
# OUR LIVE UPDATER"). A port can add a row, rename one, move a link or change what the page shows, so the run that
# publishes a new version asks every agency calendar again and checks every link again, whatever was cached today.
VERSION_CHANGED = [None]
LAST_VERSION = os.path.join(CACHE, 'last_version.json')
GLITCH = []          # releases whose FRED answer looked wrong this run (reported in the message)      # a release is overdue: every calendar is asked again at this run (a postponement shows at once)


def release_dates(rid, cache, allow_fetch, today):
    key = str(rid)
    ent = cache.get(key)
    # 1116g (17 Nov 2026; Anthony: "Check ntfy and fix the issue"): FRED's calendar is asked again at every run, not once a day (an
    # answer under 15 minutes old stands, for the Worker's retries). On 17 Nov FRED listed the G.17 annual revision (24 Nov) in the
    # afternoon; the cache of that morning still said 16 Dec, the source gate reads FRED live, and it held the 4:20 PM update twice.
    fresh = ent and ent.get('fetched') == today.isoformat() and ent.get('span', 0) >= 400 and not FORCE[0] and key not in FORCE_RIDS \
        and time.time() - float(ent.get('fetched_at') or 0) < 15 * 60
    if allow_fetch and not fresh:
        try:
            j = fred('release/dates', release_id=rid, include_release_dates_with_no_data='true',
                     realtime_start=(today - dt.timedelta(days=430)).isoformat(), realtime_end='9999-12-31',
                     sort_order='asc', limit=1000)
            ds = sorted({x['date'] for x in j.get('release_dates', [])})
            fut_new = [d for d in ds if d > today.isoformat()]
            fut_old = [d for d in (ent or {}).get('dates', []) if d > today.isoformat()]
            sus = (ent or {}).get('suspect') or {}
            if fut_old and len(fut_new) < max(1, len(fut_old) // 2) and not (sus.get('dates') == ds and sus.get('day') != today.isoformat()):
                # an agency moves a day or two; it does not drop half its calendar in one day. Keep what was known until a
                # second fetch on another day gives the same short answer (then it is real: a shutdown's postponements)
                print('calendar: FRED release %s answered %d future days where %d were known; kept the known ones for now' % (rid, len(fut_new), len(fut_old)))
                GLITCH.append('FRED release %s answered a short calendar; the known days were kept' % rid)
                ent = dict(ent, suspect={'dates': ds, 'day': today.isoformat()})
                cache[key] = ent
            else:
                cache[key] = {'fetched': today.isoformat(), 'fetched_at': int(time.time()), 'dates': ds, 'span': 430}
                ent = cache[key]
        except Exception as e:
            print('calendar: FRED release %s not refreshed (%s); the cached days stand' % (rid, e))
    return (ent or {}).get('dates', [])


def project(ds, rid, today, need):
    """(date, expected) days after the last day FRED lists, so the row knows at least `need` future releases.
    Weekly releases: the same weekday a week on, a holiday moving it to the business day before (the claims' Wednesday).
    Monthly releases: the same weekday in the same week of the month as a year earlier, moved off weekends and holidays."""
    if not ds:
        return []
    fut = [d for d in ds if d > today]
    if len(fut) >= need:
        return []
    gaps = sorted((b - a).days for a, b in zip(ds, ds[1:]))
    med = gaps[len(gaps) // 2] if gaps else 30
    out, last = [], ds[-1]
    if med <= 8:                                         # weekly
        d = last
        while len(fut) + len(out) < need:
            d += dt.timedelta(days=7)
            x = d
            while not business_day(x):
                x -= dt.timedelta(days=1)
            out.append((x, True))
        return out
    y, m = last.year, last.month
    recent = ds[-12:]
    wds = [d.weekday() for d in recent]
    modal = max(set(wds), key=wds.count)                 # the agency's usual weekday (Friday for the jobs report)
    while len(fut) + len(out) < need and len(out) < 24:
        y, m = (y + (m == 12), m % 12 + 1)
        prev = [d for d in ds if d.year == y - 1 and d.month == m]
        if prev:
            p = prev[0]
            cands = [nth_weekday(y - 1, m, modal, n) for n in range(1, 6)]
            cands = [c for c in cands if c.month == m]
            nth = min(range(len(cands)), key=lambda i: abs((cands[i] - p).days)) + 1   # the week of the month it fell in
            x = nth_weekday(y, m, modal, nth)
            if x.month != m:
                x = last_weekday(y, m, modal)
        else:
            doms = sorted(d.day for d in ds[-12:])
            x = dt.date(y, m, min(doms[len(doms) // 2], 28))
        while not business_day(x):
            x += dt.timedelta(days=1)
        if x > today:
            out.append((x, True))
    return out


G17_REVISION_HM = '12:00'
AGENCY_FOR = {13: 'g17'}      # FRED release -> the agency page that lists its days further ahead


def fred_times(rid, dates, today):
    """(list of (aware datetime, expected), time known?, frequency), or None for a daily data series (not a schedule)"""
    ds = [dt.date.fromisoformat(x) for x in dates]
    if rid in AGENCY_FOR:
        ag = [dt.date.fromisoformat(x) for x in agency_dates(AGENCY_FOR[rid], ALLOW_FETCH[0], today)]
        ag = [d for d in ag if d >= today - dt.timedelta(days=430)]
        if ag:
            months = {(d.year, d.month) for d in ag}
            # 1116g: a coming day FRED lists that the agency's page does not (the G.17 annual revision, 24 Nov 2026: the Board's
            # release-dates page lists only the monthly releases) is a release day too; the source gate checks against FRED's list
            # 1167 (24 Nov 2026): TODAY TOO (d >= today). With "d > today" the annual revision day dropped out of the calendar on its own
            # morning (the first build of 24 Nov), and with it the run slots at 11:40, 12:01 and 12:05 ET: the noon release had no run
            # until the 4:20 PM close. A day the agency page lacks stays a release day through its own day.
            ds = sorted(set(ag) | {d for d in ds if (d.year, d.month) not in months or d >= today})
    window = [d for d in ds if today - dt.timedelta(days=30) <= d <= today]
    if len(window) > 12:                         # a date every business day: not a release calendar
        return None
    if rid in FIRST_IN_MONTH:
        first = {}
        for d in ds:
            first.setdefault((d.year, d.month), d)
        ds = sorted(first.values())
    hm = RELEASE_TIME.get(rid)
    if rid in FRED_PUBLISHES:                    # FRED is the publisher the tool reads: its own measured clock (358)
        hm = fred_clock(rid) or hm
    gaps = sorted((b - a).days for a, b in zip(ds, ds[1:]))
    med = gaps[len(gaps) // 2] if gaps else 30
    freq = 'weekly' if med <= 8 else ('monthly' if med <= 45 else 'irregular')
    # 1116i (17 Nov 2026; Anthony: "close the thing still open"): THE G.17 ANNUAL REVISION IS ISSUED AT NOON. The Board's G.17 page: "The monthly releases are issued at 9:15 a.m. The annual revision is issued at noon" (24 November 2026; the 2025 one: "For release at 12:00 noon (EST) November 24, 2025"). A G.17 day FRED lists that the Board's monthly schedule (ops/cache/agency_calendars.json) does not, in a year that schedule covers, is the annual revision: 12:00, not 9:15.
    rev = set()
    if rid == 13:
        agl = set(agency_dates('g17', False, today)); yrs = {x[:4] for x in agl}
        rev = {d for d in ds if agl and d.isoformat()[:4] in yrs and d.isoformat() not in agl}
    out = [(at(d, G17_REVISION_HM if d in rev else (hm or '08:30')), False) for d in ds] + [(at(d, hm or '08:30'), True) for d, _ in project(ds, rid, today, MIN_FUTURE)]
    return out, hm is not None, freq, rid not in NO_SLOT, TIME_NOTE.get(rid)


# ------------------------------------------------------------------------------------------------------- the pages
ROW_RE = re.compile(r'<tr\b([^>]*\bdata-ids="[^"]*"[^>]*)>(.*?)</tr>', re.I | re.S)
LINK_RE = re.compile(r'<a [^>]*href="([^"]+)"', re.I)
ATTR_RE = re.compile(r'data-([a-z]+)="([^"]*)"', re.I)


def norm(s):
    return re.sub(r'\s+', ' ', html.unescape(s or '').strip().lower())


def parse_rows(text):
    rows = []
    for m in ROW_RE.finditer(text or ''):
        a = {k.lower(): html.unescape(v) for k, v in ATTR_RE.findall(m.group(1))}
        if a.get('ids'):
            link = LINK_RE.search(m.group(2) or '')
            rows.append({'ids': norm(a['ids']), 'name': a.get('name', ''), 'next': a.get('next', ''),
                         'through': a.get('through', ''), 'value': a.get('value', ''), 'legs': a.get('legs', ''),
                         'link': html.unescape(link.group(1)) if link else ''})
    return rows


def page_rows(path):
    try:
        return parse_rows(open(path, encoding='utf-8').read())
    except OSError:
        return []


def home_rows(path):
    """the front page's tiles: {sid, next} from its inline data"""
    try:
        t = open(path, encoding='utf-8').read()
        m = re.search(r'"tiles":(\[.*?\])\s*[,}]', t, re.S)
        return [{'ids': norm(x.get('sid', '')), 'name': x.get('lab', ''), 'next': x.get('next', ''), 'through': '', 'value': x.get('val', '')}
                for x in json.loads(m.group(1)) if x.get('sid')] if m else []
    except Exception:
        return []


def tm_rows():
    """THE TIME MACHINE'S SERIES (22 November 2026, collection 1162; Anthony: "automatically live updating with the most current vintage forever
    and always and as fast as it possibly can be"). Each gets the runs of its release like a data-page row (a FRED-read release: FRED's
    measured post plus five minutes; a publisher-read one: its publisher run as well), so /time-machine/ takes every new vintage within minutes.
    Housing starts had no run of their own: on 18 November 2026 the new month reached the page 3 h 37 min after FRED posted it. These rows
    carry no through-date, so they are never 'waiting' and never alert; the data page and the front page do not show them."""
    try:
        # each row's first series (the others are older names of the same release, GNP before December 1991, the adjusted CPI)
        ids = [r['ids'][0] for r in json.load(open(os.path.join(ROOT, TOOL['site_public'], 'time-machine', 'tm.json'), encoding='utf-8'))['rows'] if r.get('ids')]
    except Exception:
        return []
    return [{'ids': norm(s), 'name': 'Time Machine: ' + s, 'next': '', 'through': '', 'value': '', 'legs': '', 'link': ''} for s in dict.fromkeys(ids)]


def git_text(rel):
    sha = os.environ.get('OPS_BASE') or os.environ.get('GITHUB_SHA') or 'HEAD'
    try:
        r = subprocess.run(['git', 'show', '%s:%s' % (sha, rel)], cwd=ROOT, capture_output=True, timeout=60)
        return r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else ''
    except Exception:
        return ''


TOKEN_RE = re.compile(r'^[A-Z][A-Z0-9_]{1,29}$')


def tokens(ids):
    raw = re.split(r'[,/;]|\s+', ids.upper())
    return [t for t in (x.strip() for x in raw) if TOKEN_RE.match(t)]


def rule_for(ids):
    rules = {norm(k): v for k, v in (TOOL.get('calendar_rules') or {}).items()}
    if ids in rules:
        return rules[ids]
    for k, v in rules.items():
        if k.endswith('*') and ids.startswith(k[:-1]):
            return v
    return None


def rule_all(rule, today):
    """rule_times plus whether a run is scheduled for it and whose hour it is"""
    tt, known, freq = rule_times(rule, today)
    return tt, known, freq, RULE_SLOTS.get(rule, True), RULE_NOTE.get(rule)


GAPS = []        # anything the site shows without a release day, a time or a link (reported in the message)


def link_gaps(rows, cal_rows, allow_fetch, today, force=False):
    """every row of the data page must link to its source, and a FRED row's link must be that series' page. Reachability
    is checked once a day and only complains about a page that is gone (404/410) or a host that does not resolve: the
    Bureau, the Department and Google answer 403 or 429 to any script, which says nothing about the link."""
    out, to_check = [], []
    cache = jload(os.path.join(CACHE, 'link_check.json'), {}) or {}
    checked = cache.get('day') == today.isoformat() and not force
    bad = dict(cache.get('bad', {}))
    for r in rows:
        url = (r.get('link') or '').strip()
        if not url:
            out.append('%s has no link on the data page' % (r['ids'][:40]))
            continue
        toks = tokens(r['ids'])
        # a FRED or ALFRED series page (collection 411: the rows now link ALFRED where the tool reads first prints; the old
        # pattern read "alfred.stlouisfed.org/series?seid=UNRATE" as FRED series "seid")
        m = re.search(r'(?://|^)(?:al)?fred\.stlouisfed\.org/(?:series/|series\?seid=|graph/\?id=)([A-Z0-9_^]+)', url, re.I)
        if m and m.group(1) and toks and m.group(1).upper() not in [x.upper() for x in toks]:
            out.append('%s links to FRED series %s' % (r['ids'][:40], m.group(1)))
        if url.lower().startswith('http'):
            to_check.append((url, r['ids'][:30]))
    if allow_fetch and not checked and to_check:
        def look(job):
            url, ids = job
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (bhr-ops-link-check)'}, method='HEAD')
                with urllib.request.urlopen(req, timeout=12) as rr:
                    rr.read(0)
                return url, None
            except urllib.error.HTTPError as e:
                # 403/429/500 say the host refuses scripts (the Bureau, the Department and Google all do), not that the link is dead
                return url, ('%s (%s)' % (e.code, ids)) if e.code in (404, 410) else None
            except urllib.error.URLError as e:
                return url, ('the address does not resolve (%s)' % ids) if 'Name or service not known' in str(e) else None
            except Exception:
                return url, None
        try:
            import concurrent.futures as _cf
            with _cf.ThreadPoolExecutor(max_workers=8) as ex:
                results = list(ex.map(look, list({u: i for u, i in to_check}.items())))
        except Exception:
            results = []
        for url, why in results:
            if why:
                bad[url] = why
            else:
                bad.pop(url, None)
        if results:
            jsave(os.path.join(CACHE, 'link_check.json'), {'day': today.isoformat(), 'bad': bad})
    out += ['the link for %s is dead: %s' % (v.split('(')[-1].rstrip(')'), k) for k, v in bad.items()]
    return out


def prefetch_release_dates(rids, cache, allow_fetch, today, workers=6):
    """1167: every release calendar a build will ask, asked side by side (FRED answers in about 1.5 s; one after another they took 24-30 s).
    release_dates() then finds each one fresh. Each call writes only its own key of the cache. Never raises."""
    rids = sorted({int(r) for r in rids if r is not None})
    if not allow_fetch or not rids:
        return
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(max_workers=max(1, min(workers, len(rids)))) as ex:
        for f in [ex.submit(release_dates, r, cache, allow_fetch, today) for r in rids]:
            try: f.result()
            except Exception: pass


def build(allow_fetch=True):
    ALLOW_FETCH[0] = allow_fetch
    today = now_et().date()
    sc, rc = jload(SER_CACHE, {}), jload(REL_CACHE, {})
    rows = page_rows(os.path.join(ROOT, TOOL['data_page'])) + home_rows(os.path.join(ROOT, TOOL.get('home_page', ''))) + tm_rows()
    # 1167: the calendars of every row, asked side by side before the loop below reads them
    _want = set()
    for _r in rows:
        _rule = rule_for(_r['ids'])
        if _rule and _rule.startswith('fred:'):
            _want.add(int(_rule.split(':')[1]))
        elif not _rule:
            for _tok in tokens(_r['ids']):
                _rid = (sc.get(_tok) or {}).get('release_id')
                if _rid is not None: _want.add(_rid)
    prefetch_release_dates(_want, rc, allow_fetch, today)
    seen, out = set(), []
    for r in rows:
        if r['ids'] in seen:
            continue
        seen.add(r['ids'])
        cands = []                                   # (label, [(t, expected)], time_known, release id, freq, slots, note)
        rule = rule_for(r['ids'])
        if rule and rule.startswith('fred:'):
            rid = int(rule.split(':')[1])
            ft = fred_times(rid, release_dates(rid, rc, allow_fetch, today), today)
            if ft:
                cands.append(('FRED release %d' % rid, ft[0], ft[1], rid, ft[2], ft[3], ft[4]))
        elif rule == 'never':
            continue                                 # 1167: a history layer, refreshed never: no calendar, never 'waiting'
        elif rule:
            tt, known, freq, slots, note = rule_all(rule, today)
            if tt:
                cands.append(('rule: ' + rule, tt, known, None, freq, slots, note))
        else:
            for tok in tokens(r['ids']):
                rid, rname = release_of(tok, sc, allow_fetch)
                if rid is None:
                    continue
                ft = fred_times(rid, release_dates(rid, rc, allow_fetch, today), today)
                if ft:
                    cands.append(('FRED release %d (%s)' % (rid, rname), ft[0], ft[1], rid, ft[2], ft[3], ft[4]))
        if not cands:
            # NOTHING THE SITE SHOWS MAY BE WITHOUT A RELEASE DAY (22 September 2026, collection 306): a row a new version
            # adds whose inputs FRED does not schedule needs a line in tool.json calendar_rules; until it has one the
            # message says so at every run.
            GAPS.append('%s (%s) has no release calendar - add a rule in ops/tool.json calendar_rules' % (r['ids'][:40], (r.get('name') or '?')[:30]))
            continue
        bn = r.get('next', '')
        pick = [c for c in cands if bn and any(t.date().isoformat() == bn for t, _ in c[1])]
        if not pick:
            nowx = now_et()
            pick = sorted(cands, key=lambda c: min([t for t, _ in c[1] if t > nowx] or [dt.datetime.max.replace(tzinfo=ET)]))[:1]
        label, tt, known, rid, freq, slots, tnote = pick[0]
        lo, hi = now_et() - dt.timedelta(days=10), now_et() + dt.timedelta(days=HORIZON_DAYS)
        seen_t, clean = set(), []
        for t, exp in sorted(tt, key=lambda x: x[0]):
            if lo <= t <= hi and t not in seen_t:
                seen_t.add(t)
                clean.append((t, exp))
        nxt = next(((t, e) for t, e in clean if t > now_et()), None)
        rlag = read_lag(rid, nxt[0].strftime('%H:%M') if nxt else RELEASE_TIME.get(rid)) if rid else 0
        _rl = {norm(k): v for k, v in (TOOL.get('calendar_read_lag_min') or {}).items()}.get(r['ids'])
        if _rl is not None:                          # a row read from a later post than its release (tool.json; 24 Sep 2026)
            rlag = int(_rl)
        short = SHORT.get(rid) or RULE_SHORT.get(label.replace('rule: ', '')) or (r['name'][:40] if r['name'] else r['ids'])
        confirmed = [t for t, e in clean if t > now_et() and not e]
        if not nxt:
            GAPS.append('%s (%s) has no next release day' % (r['ids'][:40], short))
        elif not known:
            GAPS.append('%s (%s) has a release day with no clock time' % (r['ids'][:40], short))
        out.append({'ids': r['ids'], 'name': r['name'], 'source': label, 'release_id': rid, 'time_known': known,
                    'time_note': tnote, 'slots': bool(slots), 'link': r.get('link', ''), 'read_lag_min': rlag,
                    'fred_clock': fred_clock(rid) if rid in FRED_SERIES else None,
                    'freq': freq, 'short': short, 'build_next': bn, 'through': r.get('through', ''),
                    'agrees_with_build': (not bn) or any(t.date().isoformat() == bn for t, _ in clean),
                    'confirmed_through': confirmed[-1].strftime('%Y-%m-%d') if confirmed else None,
                    'times': [{'ny': t.strftime('%Y-%m-%d %H:%M'), 'utc': t.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),
                               'expected': bool(e)} for t, e in clean],
                    'next_ny': nxt[0].strftime('%Y-%m-%d %H:%M') if nxt else None, 'next_expected': bool(nxt and nxt[1])})
    if allow_fetch:
        jsave(SER_CACHE, sc)
        jsave(REL_CACHE, rc)
    try:
        observe_fred_posts(allow_fetch, rc, today)     # FRED's posting clock, kept current (358)
    except Exception as e:
        print('calendar: FRED posting clock not updated (%s)' % type(e).__name__)
    fomc = TOOL.get('fomc_decision_days', [])
    return {'generated_utc': dt.datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'), 'zone': 'America/New_York',
            'what': ('Every data-page and front-page row: its coming release times, New York and UTC. Days from FRED\'s '
                     'release calendars (the agencies\' own), refreshed daily; hours from the agencies, and FRED\'s own '
                     'measured posting clock where FRED is the publisher the tool reads (fred_clock; read_lag_min is how long '
                     'after the agency\'s hour FRED usually has a release, which times the run that reads it); rows FRED does '
                     'not schedule follow the rule named; past an agency\'s published days, the next ones are projected and '
                     'marked expected. Pages show the first time after the reader\'s clock.'),
            'fomc_list_ends': fomc[-1] if fomc else None, 'rows': out}


# ---------------------------------------------------------------------------------------------- what is still due
WATCHED = ('FRED release', 'rule: h15_week', 'rule: nyse_close')     # not the FOMC row: its data-through moves every day
EXPIRE_DAYS = 7
# A RELEASE THAT CAME EARLY (12 November 2026, collection 1053). The Department of Labor posted the state claims file on
# Wednesday 11 November 20:51 GMT, ahead of Thursday's 8:30; a run that evening read it, so at 8:30 the row had nothing left
# to move and was "waiting" all morning (three look-again runs and a wrong message). A row's through-date that moves forward
# when none of its releases is due is remembered, and a release due within EARLY_H hours after it is counted as in.
EARLY_H = 48


def pending_update(cal, new_rows, old_rows, prev_built):
    """ops/state/pending.json: releases whose time has passed and whose row has not moved. Returns (pending, came_in)."""
    st = jload(PENDING, {}) or {}
    nowx = now_et()
    last = st.get('last_check_ny') or prev_built or (nowx - dt.timedelta(hours=6)).strftime('%Y-%m-%d %H:%M')
    try:
        last_t = dt.datetime.strptime(last[:16], '%Y-%m-%d %H:%M').replace(tzinfo=ET)
    except Exception:
        last_t = nowx - dt.timedelta(hours=6)
    last_t = max(last_t, nowx - dt.timedelta(days=4))
    thr_new, thr_old, val_new, val_old = {}, {}, {}, {}
    for rows_, d_, v_ in ((new_rows, thr_new, val_new), (old_rows, thr_old, val_old)):
        for r in rows_:                          # the data page's rows: the first that carries a through-date (tiles carry none)
            if r.get('through') and r['ids'] not in d_:
                d_[r['ids']] = r['through']
                v_[r['ids']] = r.get('value', '')
    # collection 411: a release is in when its row's through-date OR its value moved - GDPNow revises the nowcast of the same
    # quarter, so its through-date stands still and every GDPNow day was left "waiting" for a week
    def _moved(ids, thr_before, val_before):
        cur = thr_new.get(ids)
        return cur is None or cur > (thr_before or '') or (val_before is not None and val_new.get(ids, '') != val_before)
    pend = {(p['ids'], p['due_ny']): p for p in st.get('pending', [])}
    came = []
    FM = '%Y-%m-%d %H:%M'
    early = {k: v for k, v in (st.get('early') or {}).items()
             if v.get('at', '') >= (nowx - dt.timedelta(hours=2 * EARLY_H)).strftime(FM)}
    credited, watched = set(), set()
    for k, p in list(pend.items()):
        cur = thr_new.get(p['ids'])
        if _moved(p['ids'], p.get('through_before', ''), p.get('value_before')):
            came.append(dict(p, came_in=nowx.strftime('%Y-%m-%d %H:%M'), through_now=cur))
            credited.add(p['ids'])
            del pend[k]
    for r in cal['rows']:
        if not r['source'].startswith(WATCHED) or r['ids'] not in thr_new:
            continue
        watched.add(r['ids'])
        for x in r['times']:
            if x.get('expected'):
                continue                         # a projected day is not a promise: only the agency's own days are waited for
            t = dt.datetime.strptime(x['ny'], '%Y-%m-%d %H:%M').replace(tzinfo=ET)
            eff = t + dt.timedelta(minutes=15) if r['source'].startswith('rule: nyse_close') else t
            eff += dt.timedelta(minutes=int(r.get('read_lag_min') or 0))   # due on FRED only after FRED's usual post (358)
            if not (last_t < eff <= nowx - dt.timedelta(minutes=5)):
                continue
            before = thr_old.get(r['ids'], thr_new[r['ids']])
            vbefore = val_old.get(r['ids'], val_new.get(r['ids'], ''))
            if _moved(r['ids'], before, vbefore if r['ids'] in val_old else None):
                came.append({'ids': r['ids'], 'short': r['short'], 'due_ny': x['ny'], 'came_in': nowx.strftime('%Y-%m-%d %H:%M')})
                credited.add(r['ids'])
                continue
            e = early.get(r['ids'])
            if e and e.get('through') == thr_new[r['ids']] and e.get('at', '') >= (t - dt.timedelta(hours=EARLY_H)).strftime(FM):
                came.append({'ids': r['ids'], 'short': r['short'], 'due_ny': x['ny'], 'came_in': e['at'], 'early': True})
                del early[r['ids']]
                continue
            key = (r['ids'], x['ny'])
            if key not in pend:
                pend[key] = {'ids': r['ids'], 'short': r['short'], 'due_ny': x['ny'], 'expected_day': x.get('expected', False),
                             'through_before': before, 'value_before': vbefore, 'since_ny': nowx.strftime('%Y-%m-%d %H:%M')}
    # 1167b (25 Nov 2026): an entry whose row no calendar row watches any more (a history layer ruled 'never' after it was entered,
    # a row taken off the data page) is dropped: on 25 Nov the stress map's pre-1979 payroll layer, refreshed never, was still
    # "not posted yet" five days after the rule, in every message
    for k in [k for k in pend if k[0] not in watched]:
        del pend[k]
    # a release the next one has overtaken is dropped (its row moved on, or a newer one is waited for); an entry older than
    # a week is set aside as expired (said in the message) so an agency's cancelled release cannot be waited for forever
    for ids in watched:                          # a through-date that moved forward with none of its releases due: early
        if ids not in credited and thr_old.get(ids) and thr_new[ids] > thr_old[ids] and not any(k[0] == ids for k in pend):
            early[ids] = {'through': thr_new[ids], 'at': nowx.strftime(FM)}
    keep, expired = {}, list(st.get('expired', []))[-20:]
    for (ids, due), p in sorted(pend.items(), key=lambda kv: kv[0][1]):
        try:
            age = (nowx - dt.datetime.strptime(p['due_ny'][:16], '%Y-%m-%d %H:%M').replace(tzinfo=ET)).days
        except Exception:
            age = 0
        if age > EXPIRE_DAYS:
            expired.append(dict(p, expired_ny=nowx.strftime('%Y-%m-%d %H:%M')))
            continue
        keep[ids] = p
    doc = {'last_check_ny': (nowx - dt.timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M'),
           'pending': sorted(keep.values(), key=lambda p: p['due_ny']), 'expired': expired[-20:],
           'came_in': came[-20:], 'early': early,
           'what': 'releases whose time passed without their row moving: looked for again 30 and 90 minutes after they '
                   'were found missing, then at every scheduled run (ops/calendar_build.py)'}
    jsave(PENDING, doc)
    return doc['pending'], came


# ------------------------------------------------------------------------------------------------- the schedule
def conditional_days(state):
    """the tool's conditional slots (tool.json): e.g. while the S&P 500 is near the sudden stop's market line.
    A rule whose reading no longer exists under that name is dead - a new version can rename it - so it is reported."""
    out = []
    for c in TOOL.get('conditional_slots') or []:
        found = False
        for rd in (state or {}).get('readings') or []:
            if c.get('reading_contains', '\0') in str(rd.get('object', '')):
                found = True
                try:
                    ratio = float(rd.get('ratio'))
                except Exception:
                    break
                if ratio >= float(c.get('ratio_at_least', 1)):
                    out.append((c, ratio))
                break
        if not found and (state or {}).get('readings'):
            GAPS.append('the conditional-run rule in ops/tool.json matches no reading any more ("%s") - the version may have '
                        'renamed it; that run is not being scheduled' % (c.get('reading_contains', '')[:60]))
    return out


def schedule(cal, state, pending):
    nowx = now_et()
    LT_AT_RELEASE = {norm(k) for k in (TOOL.get('live_tools_at_release') or [])}
    lo, hi = nowx - dt.timedelta(days=SLOT_BACK), nowx + dt.timedelta(days=SLOT_AHEAD)
    raw = []                                             # (aware time, why)
    for r in cal['rows']:
        if not (r.get('slots', r['time_known']) or (r['ids'] in LT_AT_RELEASE and r['time_known'])):
            continue                                     # 1167b: a NO_SLOT State row the live tools read gets its run (it starts them)
        for x in r['times']:
            t = dt.datetime.strptime(x['ny'], '%Y-%m-%d %H:%M').replace(tzinfo=ET)
            if not (lo - dt.timedelta(hours=2) <= t <= hi):
                continue
            lag = int(r.get('read_lag_min') or 0)        # FRED's usual post after the agency's hour (358); 0 where not read from FRED
            run_t = t + dt.timedelta(minutes=max(LAG_MIN, lag + 5))
            if trading_day(t.date()) and '14:00' <= t.strftime('%H:%M') and run_t.strftime('%H:%M') <= CLOSE_HM:
                continue                                 # an afternoon release read by the close run (the H.15 at 4:15, FRED 4:16)
            why = '%s (%s ET%s%s)' % (r['short'], t.strftime('%I:%M %p').lstrip('0'),
                                      ('; FRED by about %s' % (t + dt.timedelta(minutes=lag)).strftime('%I:%M %p').lstrip('0')) if lag > LAG_MIN else '',
                                      ', expected' if x.get('expected') else '')
            # 1052 speed (16 Nov 2026): a release read from FRED whose producer the update does not read itself (CFNAI, the WEI, the
            # Sahm rule, GDPNow) is no longer run at FRED's usual post plus 5 minutes: its run starts 1 minute after the release and
            # polls FRED until the series is posted (wait group fred:<SID>:<release time>), at most 12 minutes; the slot count is unchanged
            rid_ = str(r.get('release_id') or '')
            lt_ = r['ids'] in LT_AT_RELEASE                # 1167b: a State-page input the live tools read from FRED or its agency
            if rid_ in FRED_POLL:
                sid_ = re.split(r'[^A-Za-z0-9_]', r['ids'].strip())[0].upper()
                raw.append((t + dt.timedelta(minutes=PUBLISHER_FIRST_MIN), why + '; polled on FRED', 'fred:%s:%s' % (sid_, t.strftime('%Y%m%d%H%M')), t, lt_))
                continue
            raw.append((run_t, why, None, None, lt_))
            # 1052 SPEED (15 November 2026; Anthony: "the live page to update at MAXIMUM within 5 minutes"): a release the update reads
            # from its publisher (s2/publisher_first.py) gets a run one minute after the release, which polls the publisher until the
            # new month is out; the FRED run above stays for everything still read from FRED
            pfg = PUBLISHER_FIRST.get(str(r.get('release_id') or ''))
            if str(r.get('release_id') or '') == '180':   # 1052 speed: the ETA 539 State file the same afternoon (the live tools read it)
                raw.append((at(t.date(), ETA539_HM) + dt.timedelta(minutes=PUBLISHER_FIRST_MIN - 1), "the Department's ETA 539 State file (3:55 PM ET; read from the Department)", 'dol_539', at(t.date(), ETA539_HM) - dt.timedelta(minutes=1)))
                for mnt in ETA539_AGAIN_MIN:
                    raw.append((at(t.date(), ETA539_HM) + dt.timedelta(minutes=mnt), "look again: the Department's ETA 539 State file (due 3:55 PM ET)", 'dol_539'))
            if pfg:
                raw.append((t + dt.timedelta(minutes=PUBLISHER_FIRST_MIN), '%s (%s ET; read from the publisher)' % (r['short'], t.strftime('%I:%M %p').lstrip('0')), pfg, t))
                # the day's first run pulls every series (bhs_update.py FULL); it is done before the release, so the release run is quick
                raw.append((t - dt.timedelta(minutes=PUBLISHER_WARM_MIN), "the day's full refresh before %s (%s ET)" % (r['short'], t.strftime('%I:%M %p').lstrip('0'))))
    d = lo.date()
    oc = official_close_hm()
    while d <= hi.date():
        if trading_day(d):
            # 1167b (25 Nov 2026; Anthony: "within minutes of the data release"): THE CLOSE AT ITS RELEASE. A run 3 minutes before the close
            # waits for the chart feed's close to settle (s2/publisher_first.py spx_close: after the close, at least 150 s, unchanged 60 s;
            # 16:04:40 on 25 Nov) and takes it; the 4:20 PM run (the H.15) and FRED's official close correct it as before
            _c = at(d, close_hm(d))
            raw.append((_c + dt.timedelta(minutes=PUBLISHER_FIRST_MIN), 'the S&P 500 close (%s ET; read from the chart feed as it settles)' % fmt_hm(close_hm(d)), 'spx_close', _c))
            if nyse_early_close(d):   # 1166: the market closes at 1:00 PM; the chart feed settles by 1:15 PM (the update's own cut moves with it)
                raw.append((at(d, '13:20'), "the S&P 500 close (1:00 PM: an NYSE early close; the chart feed, settled by 1:15 PM)"))
            raw.append((at(d, CLOSE_HM), "the S&P 500 close (the chart feed, settled by 4:15 PM) and the day's H.15 post (FRED 4:16 PM)"))
            raw.append((at(d, oc), "the S&P 500 official close (FRED SP500, posted about %s)" % fmt_hm(fred_clock(OFFICIAL_CLOSE_RID, after=MARKET_CLOSE_HM) or oc)))
        d += dt.timedelta(days=1)
    # 1167b (25 Nov 2026; Anthony: "within minutes of the data release"): THE LIVE TOOLS' OWN RELEASES WITH NO FRED ROW - the county
    # unemployment file (BLS LAUS county data, with Metropolitan Area Employment and Unemployment), QCEW (County Employment and Wages) and
    # the Census CPS basic monthly files - reached the stress map and the State page only at the next live-tools cron, hours after. Each
    # release day (the publisher's own schedule page, s2/tool_inputs.py CAL) gets a run 5 minutes after the publisher's clock
    # (ops/release_times_measured.json) that starts the live tools; they ask the BLS API for the new county month themselves.
    try:
        _ti = importlib.util.spec_from_file_location('_bhs_tool_inputs', os.path.join(ROOT, TOOL['workspace'], 's2', 'tool_inputs.py'))
        _tim = importlib.util.module_from_spec(_ti); _ti.loader.exec_module(_tim)
        _rtm = (jload(os.path.join(OPS, 'release_times_measured.json'), {}) or {}).get('publishers', {})
        for _k, _what in (('bls_metro', 'county unemployment (BLS LAUS county data)'), ('bls_qcew', 'QCEW county employment (BLS)'),
                          ('census_cps', 'the CPS basic monthly files (Census)')):
            _hm = (_rtm.get(_k) or {}).get('hm')
            for _day in ((_tim.CAL.get(_k) or ((), '', []))[2] if _hm else []):
                _t = at(dt.date.fromisoformat(_day), _hm) + dt.timedelta(minutes=LAG_MIN)
                if lo <= _t <= hi:
                    raw.append((_t, '%s (%s ET; read by the live tools)' % (_what, fmt_hm(_hm)), None, None, True))
    except Exception as e:
        GAPS.append('the live tools\' own release days (county LAUS, QCEW, CPS) could not be read (%s): no run of their own' % type(e).__name__)
    # the rule-dated month is read by 9:05 AM on its day, whatever else runs that day (358: the page shows that time, so it
    # must be kept; until 23 September 2026 the run was added only when no other run was due that day, which could leave the
    # month to the 5:05 PM close)
    for r in cal['rows']:
        if r['source'] != 'rule: month_end_plus_21':
            continue
        for x in r['times']:
            t = dt.datetime.strptime(x['ny'], '%Y-%m-%d %H:%M').replace(tzinfo=ET)
            if lo <= t <= hi:
                raw.append((at(t.date(), '09:05'), '%s becomes public (the rule\'s 21-day lag)' % r['short']))
    for c, ratio in conditional_days(state):
        for k in range(0, 4):
            day = nowx.date() + dt.timedelta(days=k)
            for hm in c.get('every_day_at', ['09:05']):
                raw.append((at(day, hm), '%s (the reading stands at %.0f%% of its line)' % (c.get('why', 'a conditional run'), ratio * 100)))
    for p in pending:
        try:
            s0 = dt.datetime.strptime(p['since_ny'][:16], '%Y-%m-%d %H:%M').replace(tzinfo=ET)
        except Exception:
            continue
        for mnt in RETRY_MIN:
            t = s0 + dt.timedelta(minutes=mnt)
            if t > nowx and t.hour < 20:
                raw.append((t, 'look again: %s (due %s, not yet posted)' % (p['short'], p['due_ny'][11:])))
    raw = [(x[0], x[1], x[2] if len(x) > 2 else None, x[3] if len(x) > 3 else None, bool(x[4]) if len(x) > 4 else False) for x in raw if lo <= x[0] <= hi]
    raw.sort(key=lambda x: x[0])
    groups = []                                          # [first time, run time, reasons, publisher groups to wait for, release minute, live tools]
    for t, w, pfg, rel, lt in raw:
        t = t.replace(second=0, microsecond=0)            # to the minute (to 5 minutes until 23 October 2026: the Worker ticks every minute, 411)
        # a publisher-read run (1052 speed) is never merged with a FRED-read run: merging would hold it to the later time; 1167: two publisher-read
        # runs are one run only when their releases fall in the same minute (a later release must not hold an earlier one back)
        if (groups and (t - groups[-1][0]).total_seconds() <= MERGE_MIN * 60 and t.date() == groups[-1][0].date()
                and bool(pfg) == bool(groups[-1][3]) and (not pfg or rel == groups[-1][4])):
            groups[-1][1] = max(t, groups[-1][1])            # the run waits for the latest release of its group
            groups[-1][2].append(w)
            if pfg: groups[-1][3].append(pfg)
            groups[-1][5] = groups[-1][5] or lt
        else:
            groups.append([t, t, [w], [pfg] if pfg else [], rel if pfg else None, lt])
    # 1167e: the live tools' routine runs (LT_ROUTINE_UTC), added after the release runs are grouped so none is moved to a later minute
    for day in days(lo.astimezone(UTC).date(), (hi - lo).days + 2):
        for hm, wd in LT_ROUTINE_UTC:
            if wd is not None and day.weekday() != wd:
                continue
            t = dt.datetime.combine(day, dt.time(int(hm[:2]), int(hm[3:])), tzinfo=UTC).astimezone(ET)
            if not (lo <= t <= hi):
                continue
            near = [g for g in groups if abs((g[1] - t).total_seconds()) <= MERGE_MIN * 60]
            if near:
                near[0][5] = True
            else:
                groups.append([t, t, ["the live tools' routine refresh (%s UTC; was live-tools.yml's GitHub cron only)" % hm], [], None, True])
    groups.sort(key=lambda g: g[1])
    return [dict({'ny': t.strftime('%Y-%m-%d %H:%M'), 'utc': t.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),
                  'why': list(dict.fromkeys(w))}, **({'wait': list(dict.fromkeys(p))} if p else {}),
                 **({'release_ny': rel.strftime('%Y-%m-%d %H:%M')} if (p and rel is not None) else {}),
                 **({'live_tools': True} if (set(p) & LIVE_TOOLS_GROUPS or lt) else {})) for _, t, w, p, rel, lt in groups]


def write_slots(slots, state):
    path = os.path.join(ROOT, TOOL['run_slots'])
    old = jload(path, {}) or {}
    doc = {'built_at': (state or {}).get('built_at') or old.get('built_at'), 'version': (state or {}).get('version') or old.get('version'),
           'zone': 'America/New_York',
           'refresh_incomplete': (state or {}).get('refresh_incomplete'),   # 818: FRED unreachable on this build; the Worker retries while it stands
           'generated_utc': dt.datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'rule': ('a run is started when a slot has passed since built_at and no run is under way, at most three times for '
                    'one slot, eight minutes apart; the Cloudflare Worker checks every five minutes and GitHub\'s own schedule '
                    'is the second line; nothing depends on the Mac'),
           'made_by': ('ops/calendar_build.py (22 September 2026; faster from 25 September 2026, collection 411; 1167, 24 November 2026): '
                       'a run 3 minutes BEFORE each release read from its publisher or polled on FRED, set up and waiting at the release '
                       'minute (release_ny) and asking the publisher every 5 seconds from then; a run 5 minutes after each other release the '
                       'site shows (FRED-read releases: FRED\'s measured post plus 5 minutes), the S&P 500 close and its official close at '
                       'FRED\'s evening post on NYSE trading days, a look-again only for a release that is due and not posted (10, 30 and '
                       '90 minutes); nothing else'),
           'fallback': 'weekdays 08:35, 09:35, 10:20 and 16:35 (New York time; the Cloudflare Worker\'s own times), used only if this list cannot be read',   # 1166: was 08:35, 09:45, 10:15, 16:20, 20:10 (before C1021)
           'slots': slots}
    jsave(path, doc)


def main():
    out_dir = os.path.join(ROOT, TOOL['site_public'], 'ops')
    st = jload(os.path.join(ROOT, TOOL['state']), {}) or {}
    # WHEN THE CALENDAR IS ASKED (22 September 2026; Anthony: "should the release dates system only update when a new point
    # of data has released for that series?"). A new data point does not change a schedule: the next day is already on it.
    # What changes one is an agency's announcement - a holiday move, a shutdown's postponements, next year's calendar - which
    # comes on its own day. So the calendars are asked once a day, at the first run that happens anyway (a dozen look-ups,
    # about two seconds, never a run of its own), and again at every run while a release is overdue, so a postponement is
    # seen the moment it matters.
    prev_v = (jload(LAST_VERSION, {}) or {}).get('version')
    if st.get('version') and prev_v and st['version'] != prev_v:
        VERSION_CHANGED[0] = '%s -> %s' % (prev_v, st['version'])
        print('ops calendar: a new version is live (%s): every release calendar and every link is checked again' % VERSION_CHANGED[0])
    FORCE[0] = bool(VERSION_CHANGED[0])
    # 1167: an overdue release re-asks its own calendar (the release ids of the waiting rows, from the last calendar built)
    _pend_ids = {p.get('ids') for p in (jload(PENDING, {}) or {}).get('pending', [])}
    _last_cal = jload(os.path.join(out_dir, 'release_calendar.json'), {}) or {}
    FORCE_RIDS.clear()
    FORCE_RIDS.update(str(r.get('release_id')) for r in _last_cal.get('rows', []) if r.get('ids') in _pend_ids and r.get('release_id') is not None)
    cal = build(allow_fetch='--offline' not in sys.argv)
    cal['tool_version'], cal['built_at'] = st.get('version'), st.get('built_at')
    if '--print' in sys.argv:
        for r in cal['rows']:
            print('%-30s %-26s next %-16s%s build %-10s confirmed to %s %s' % (
                r['ids'][:30], (r['short'] or '')[:26], r['next_ny'], ' (exp)' if r['next_expected'] else '      ',
                r['build_next'], r['confirmed_through'], '' if r['agrees_with_build'] else 'DISAGREES'))
        return
    new_rows = page_rows(os.path.join(ROOT, TOOL['data_page'])) + home_rows(os.path.join(ROOT, TOOL.get('home_page', '')))
    old_rows = parse_rows(git_text(TOOL['data_page']))
    old_state = {}
    try:
        old_state = json.loads(git_text(TOOL['state']) or '{}')
    except Exception:
        pass
    if '--slots' in sys.argv:
        pend = (jload(PENDING, {}) or {}).get('pending', [])
        nowx = now_et()
        for s in schedule(cal, st, pend):
            if nowx.strftime('%Y-%m-%d') <= s['ny'][:10] <= (nowx + dt.timedelta(days=7)).strftime('%Y-%m-%d'):
                print(s['ny'], ' | '.join(s['why']))
        return
    jsave(os.path.join(out_dir, 'release_calendar.json'), cal)
    DISAGREE[:] = ['%s: the tool says %s, the calendar %s' % (r['short'], r['build_next'], (r['next_ny'] or '?')[:10])
                   for r in cal['rows'] if not r['agrees_with_build']]
    fomc_future = [x for x in sorted(set(TOOL.get('fomc_decision_days', []) + agency_dates('fomc', False, now_et().date())))
                   if x > now_et().date().isoformat()]
    if len(fomc_future) < 3:
        GLITCH.append('FOMC calendar: only %d decision days known ahead' % len(fomc_future))
    LINKS[:] = link_gaps(page_rows(os.path.join(ROOT, TOOL['data_page'])), cal['rows'], '--offline' not in sys.argv,
                         now_et().date(), force=bool(VERSION_CHANGED[0]))
    if st.get('version'):
        jsave(LAST_VERSION, {'version': st['version'], 'seen_utc': dt.datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),
                             'what': 'the version the last calendar was built for; a change re-checks every calendar and link'})
    pend, came = pending_update(cal, new_rows, old_rows, (old_state or {}).get('built_at'))
    waiting = {p['ids']: p['due_ny'] for p in pend}
    for r in cal['rows']:                        # the pages show "not yet published" for these instead of rolling forward
        r['waiting_since_due'] = waiting.get(r['ids'])
    jsave(os.path.join(out_dir, 'release_calendar.json'), cal)
    slots = schedule(cal, st, pend)
    write_slots(slots, st)
    nowx = now_et().strftime('%Y-%m-%d %H:%M')
    nxt = [s for s in slots if s['ny'] > nowx]
    short = [r['ids'] for r in cal['rows'] if len([x for x in r['times'] if x['ny'] > nowx]) < MIN_FUTURE]
    COUNTS.update(rows=len(cal['rows']), timed=sum(1 for r in cal['rows'] if r['time_known']),
                  linked=sum(1 for r in page_rows(os.path.join(ROOT, TOOL['data_page'])) if (r.get('link') or '').strip()))
    if GAPS:
        print('ops calendar: WHAT THE SITE SHOWS WITHOUT A FULL RELEASE DAY AND TIME: ' + '; '.join(GAPS))
    if LINKS:
        print('ops calendar: links to check: ' + '; '.join(LINKS))
    print('ops calendar: %d rows (%d with clock times); %d waiting%s; schedule of %d runs, next %s (%s)%s' % (
        len(cal['rows']), sum(1 for r in cal['rows'] if r['time_known']), len(pend),
        (' (' + ', '.join('%s due %s' % (p['short'], p['due_ny'][5:]) for p in pend) + ')') if pend else '',
        len(slots), nxt[0]['ny'] if nxt else None, '; '.join(nxt[0]['why'])[:120] if nxt else '-',
        ('; fewer than %d future days for: %s' % (MIN_FUTURE, ', '.join(short))) if short else ''))


DISAGREE = []
LINKS = []
COUNTS = {}


def status(ok, why=''):
    try:
        jsave(os.path.join(OPS, 'out', 'calendar_status.json'), {'ok': ok, 'why': why, 'disagree': DISAGREE[:6], 'glitch': GLITCH[:6],
                                                                'gaps': GAPS[:6], 'links': LINKS[:4], 'version_change': VERSION_CHANGED[0],
                                                                'rows': COUNTS.get('rows'), 'timed': COUNTS.get('timed'), 'linked': COUNTS.get('linked'),
                                                                'utc': dt.datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')})
    except Exception:
        pass


if __name__ == '__main__':
    try:
        main()
        status(True)
    except Exception as e:
        import traceback
        traceback.print_exc()
        print('ops calendar: FAILED (%s: %s); what is published stands (the tool\'s own slot list)' % (type(e).__name__, e))
        status(False, '%s: %s' % (type(e).__name__, str(e)[:200]))
    sys.exit(0)
