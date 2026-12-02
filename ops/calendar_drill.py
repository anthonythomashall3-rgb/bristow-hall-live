"""THE CALENDAR DRILL (1257, 1 December 2026; Anthony: "will work forever"). On 1 December 2026 three date rules failed on the same day
(a calendar that had run out, a rule that skipped the first of a month, a holiday) and each held every build. None would have been
found by a test run on an ordinary day. This drill moves the clock: for every day of the next DAYS days, at three times of the day,
with the calendars exactly as they are held now (so they do run out), it asks
  1. every kind of data-page row for its next published time: none may be blank, and none may be in the past;
  2. the build's month-average and jobs-report next days: each must be a day the source gate accepts for that build day.
It reads no network, publishes nothing and changes nothing. Exit 1 with the list of failures.  python3 ops/calendar_drill.py [DAYS]"""
import os, re, sys, json, datetime as dt, importlib.util
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.path.join(ROOT, 'data', '105_bristow_hall_system_2026-09-08', 'workspace')
def load(name, path):
    sp = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
NP = load('next_published', os.path.join(WS, 's2', 'next_published.py'))
SG = load('source_gate', os.path.join(WS, 's2', 'source_gate.py'))
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 1100
bad = []
# ---- the row kinds: the publishers' typed schedules (s2/tool_inputs.py CAL), every calendar row, every release, the tools' own layers
src = open(os.path.join(WS, 's2', 'tool_inputs.py')).read()
specs = []
for k, rids, days in re.findall(r"'([a-z_0-9:]+)': \(\[([0-9, ]*)\], '[^']*', \[([^\]]*)\]\)", src):
    if k != 'inputs': specs.append(('pub', k, re.findall(r'\d{4}-\d\d-\d\d', days)))
specs += [('cal', i) for i in NP.CALR] + [('inputs', [r]) for r in NP.RID_PUB] + [('static',), ('derived_detector',), ('derived_state',)]
# ---- the build's own rules, as bhs_build.py states them (the block between the two markers, run with the drill's day as today)
b = open(os.path.join(WS, 'bhs_build.py')).read(); i = b.index('def _fedhol_1257'); j = b.index('\nR=[]', i); BLOCK = compile(b[i:j], 'bhs_build.py[1257]', 'exec')
import pandas as pd
start = dt.date.today(); n_times = 0
for k in range(DAYS):
    day = start + dt.timedelta(days=k)
    for hm in ((0, 5), (10, 31), (21, 30)):
        now = dt.datetime(day.year, day.month, day.day, hm[0], hm[1], tzinfo=NP.ET)
        for sp in specs:
            n_times += 1
            try: ts = NP.upcoming(sp, now, inputs=[now + dt.timedelta(days=3)]) if sp[0] == 'derived_state' else NP.upcoming(sp, now)
            except Exception as e: bad.append('%s %s: next published raised %r' % (now.strftime('%Y-%m-%d %H:%M'), sp[:2], e)); continue
            if not ts: bad.append('%s %s: no next published time' % (now.strftime('%Y-%m-%d %H:%M'), sp[:2]))
            elif ts[0] <= now: bad.append('%s %s: next published %s is not after now' % (now.strftime('%Y-%m-%d %H:%M'), sp[:2], ts[0]))
    g = {'datetime': dt, 'pd': pd, 'json': json, 'os': os, 'today': day}
    cwd = os.getcwd(); os.chdir(WS)
    try: exec(BLOCK, g)
    finally: os.chdir(cwd)
    bd = day.isoformat()
    for back in (1, 2, 3):          # the newest month in hand: last month, or one or two before it (a late post)
        through = SG.madd(bd[:7], -back)
        for sid, dday in (('FEDFUNDS', 1), ('BAA', 1)):
            got = g['_mavg_next'](through, dday)
            days_ = (1, 7) if SG.MONTH_AVG_RULE[sid] == 'bday_or_day7' else (1,)
            exp = set()
            for d0 in days_:
                for kk in range(2, 40):
                    m = SG.madd(through, kk); c = SG.bday(dt.date(int(m[:4]), int(m[5:7]), d0)).isoformat()
                    if c > bd: exp.add(c); break
            if got not in exp: bad.append('%s %s through %s: the build says %s, the gate accepts %s' % (bd, sid, through, got, sorted(exp)))
    ff = g['first_fri'](day)
    if not ff or ff <= bd: bad.append('%s jobs report: the build says %s' % (bd, ff))
    elif (dt.date.fromisoformat(ff) - day).days > 45: bad.append('%s jobs report: the build says %s, more than 45 days on' % (bd, ff))
print('calendar drill: %d days from %s, %d row kinds, %d next-published times asked; %d failure(s)' % (DAYS, start, len(specs), n_times, len(bad)))
for x in bad[:40]: print('  FAIL', x)
if len(bad) > 40: print('  ... and %d more' % (len(bad) - 40))
sys.exit(1 if bad else 0)
