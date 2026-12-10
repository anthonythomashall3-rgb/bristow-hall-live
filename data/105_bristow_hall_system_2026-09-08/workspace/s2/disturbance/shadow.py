"""The shadow log of the disturbance indicator (collection 1276; RECORDS 1273, 1274, 1276). NOTHING HERE MAKES A CALL OR REACHES A PAGE.

Each run it reads, on the day's data:
  (a) the routes of the indicator (six since 10 Dec 2026, RECORD-1286; column r5, the removed route, is left empty): how far each is from being met, in print sizes (the size of the change a new print makes to a reading);
  (b) the three start routes the search of PREREG-1274 picked;
  (c) the end rule of PREREG-1273.
(b) and (c) had no false call on the record, 1962 to 2026, and were NOT adopted: the same selections run on part of the record failed on the
rest (22 of the 50 best start routes; end rules as fast as (c) on an unseen episode 23 to 47 percent of the time). The only test of them on
data nobody has seen is this log. One row a day goes to out/shadow_log.csv; the state is carried in out/shadow_state.json. Neither file is
read by any page. Anthony, 3 Dec 2026: "go".

The start routes are run through the indicator's own state step (chronology_v4.indicator_step), once joined to the seven routes one at a time
and once all together: the day each machine would have confirmed a start. The end rule is read while the indicator is on: the day it would
have ended the episode."""
import os, json, csv, io, datetime as dt, urllib.request
import numpy as np, pandas as pd

SD = dict(fall=0.084, prod=0.141, hours=0.105, pmi=0.85, sales=0.3, ur=0.1, jobs=0.103, prod12=0.148, pay6=0.055, starts=0.707)   # print sizes (collections 1195 to 1204, 1274)
S1_PMI, S1_JOBS = 12.0, 0.2          # route s1: PMI 12 or more below its 12-month high and factory jobs 0.2 percent or more below their 12-month high
S2_PROD, S2_PROD12 = 2.0, 1.0        # route s2: production down 2.0 against its trend from the high and 1.0 percent below its 12-month high
S3_PAY6, S3_STARTS = 0.5, 15.0       # route s3: payrolls 0.5 point short of normal growth over 6 months and housing starts 15 percent below their 12-month high
END_GAP, END_PMI, END_HOLD_DAYS, END_FROM_MONTHS = 0.75, 4.0, 42, 9   # the end rule of PREREG-1273
AT_CALL = {'2024-07-05': dict(pace=2.4943, month='2024-05')}   # the open episode: the expansion's pace and the latest month as read on the figures of 5 Jul 2024 (collection 1273)
COLS = ['date', 'release_day', 'data_through', 'indicator_on', 'high_month', 'months_since_high',
        'r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'r7', 's1', 's2', 's3',
        'pmi_fall', 'jobs_fall', 'production_fall', 'production_12m_fall', 'payroll_shortfall_6m', 'starts_fall', 's1_met', 's2_met', 's3_met',
        'start_seven_s1', 'start_seven_s2', 'start_seven_s3', 'start_seven_all',
        'growth_12m', 'pace_at_call', 'pmi_rise', 'recession_call', 'end_ok', 'end_ok_since', 'end_would_have_come']

def M(s): return pd.Timestamp(str(s)[:7] + '-01')

def normal_growth(y, r, p, nber, kind='exp', mmin=12):
    """Average monthly growth of normal months, percent a year (the function of collections 1271 to 1274). y: logs by month. r: the month the
    average runs to. p: the latest month. Normal months are not in a recession and not in the 12 months after its trough. 'exp': this expansion
    and no more than 60 months, mmin months needed. 'hyb': the same when it has 24 normal months, otherwise the normal months of the last 120.
    None in the 12 months after a trough, or with no recession before."""
    y = y.dropna(); r, p = M(r), M(p); dy = y.diff(); ok = pd.Series(True, index=y.index); A = None
    for a, b in nber:
        a, b = M(a), M(b)
        if a >= p: continue
        b12 = b + pd.DateOffset(months=12)
        if b12 > p: return None
        ok[(ok.index > a) & (ok.index <= b12)] = False; A = b12 if (A is None or b12 > A) else A
    if A is None: return None
    def avg(lo):
        x = dy[(dy.index > lo) & (dy.index <= r) & ok.reindex(dy.index).fillna(False)].dropna()
        return (1200 * float(x.mean()), len(x)) if len(x) else (None, 0)
    v, n = avg(max(A, r - pd.DateOffset(months=60)))
    if kind == 'exp': return v if n >= mmin else None
    if n >= 24: return v
    v2, n2 = avg(r - pd.DateOffset(months=120)); return v2 if n2 >= mmin else None

def dist(*parts):
    """How far a route is from being met, in print sizes: the largest shortfall of its conditions. 0 or less: met. A condition with no print
    noise (the forecasters) that is not met, or a reading that is missing, leaves the route not near (None)."""
    d = []
    for x, line, sd in parts:
        if x is None: return None
        if sd == 0:
            if x < line: return None
            continue
        d.append((line - x) / sd)
    return round(max(d), 2) if d else 0.0

def fetch_fred(sid, held, state, key):
    """The latest figures of one FRED series, with a held file for when the download fails; asked at most once in three hours."""
    s = None
    try: s = pd.read_csv(held, index_col=0, parse_dates=True).iloc[:, 0].dropna()
    except Exception: s = None
    now = dt.datetime.now(dt.timezone.utc); last = state.get(key)
    if last and (now - dt.datetime.fromisoformat(last)).total_seconds() < 3 * 3600 and s is not None: return s
    state[key] = now.isoformat(timespec='seconds')   # one attempt in three hours, whether or not it succeeds: a slow FRED costs a build 15 seconds once
    try:
        rq = urllib.request.Request('https://fred.stlouisfed.org/graph/fredgraph.csv?id=' + sid)   # no browser header: FRED stalls requests that carry one
        nb = pd.read_csv(io.BytesIO(urllib.request.urlopen(rq, timeout=15).read()), index_col=0, parse_dates=True).iloc[:, 0]; nb = pd.to_numeric(nb, errors='coerce').dropna()
        if len(nb) >= 300 and (nb > 0).all() and (s is None or nb.index[-1] >= s.index[-1]): s = nb; s.rename(sid).to_csv(held)
    except Exception as e_: print('shadow: %s not refreshed (%s); the held file is used' % (sid, str(e_)[:80]))
    return s

def readings(v4, lvl, dev, ser, ind, raw, nber, pmi_fall, pmi_rise, fc_cut, sales_fall, ur_rise, jobs, starts):
    """Every reading of the log, from the day's figures. raw: the indicator's unrounded index fall, production fall and hours drop."""
    y = np.log(lvl); L = y.index[-1]; n = int(ind.get('months_since_high') or 0); o = dict(data_through=L.strftime('%Y-%m'), months_since_high=n, high_month=ind.get('high_month'))
    fall = raw.get('fall') if raw else None; prod = raw.get('prod') if raw else None; hours = raw.get('hours') if raw else None
    rd3 = n >= 3 and fall is not None
    o['r1'] = dist((fall, v4.IND_FALL, SD['fall']), (prod, v4.IND_PROD, SD['prod'])) if rd3 else None
    o['r2'] = dist((fall, v4.IND_FALL2, SD['fall']), (prod, v4.IND_PROD, SD['prod']), (hours, v4.IND_HOURS, SD['hours'])) if rd3 else None
    o['r3'] = dist((fall, v4.IND_FALL3, SD['fall']), (fc_cut, v4.IND_FC_CUT, 0), (prod, v4.IND_PROD3, SD['prod'])) if rd3 else None
    o['r4'] = dist((fall, v4.IND_FALL4, SD['fall']), (pmi_fall, v4.IND_PMI, SD['pmi'])) if rd3 else None
    o['r5'] = None   # 1286: route 5 removed from the indicator; the column stays so earlier rows keep their meaning
    o['r6'] = dist((sales_fall, v4.IND_SALES, SD['sales']), (fall, v4.IND_FALL6, SD['fall'])) if rd3 else None
    o['r7'] = dist((ur_rise, v4.IND_UR, SD['ur']), (pmi_fall, v4.IND_PMI7, SD['pmi'])) if rd3 else None
    ip = np.log(pd.to_numeric(ser['INDPRO'], errors='coerce').dropna()); ip = ip[ip.index <= L]; prod12 = float(100 * (ip.iloc[-12:].max() - ip.iloc[-1]))
    pay = np.log(pd.to_numeric(ser['PAYEMS'], errors='coerce').dropna()); pp = pay.index[-1]; pay6 = None
    N = normal_growth(pay, pp - pd.DateOffset(months=6), pp, nber, 'hyb')
    if N is not None: pay6 = float(N * 6 / 12 - 100 * (pay.iloc[-1] - pay.iloc[-7]))
    jobs_fall = None
    if jobs is not None and len(jobs) >= 12: lj = np.log(jobs.astype(float)); jobs_fall = float(100 * (lj.iloc[-12:].max() - lj.iloc[-1]))
    starts_fall = None
    if starts is not None and len(starts) >= 15: ls = np.log(starts.astype(float)).rolling(3).mean().dropna(); starts_fall = float(100 * (ls.iloc[-12:].max() - ls.iloc[-1]))
    rd1 = n >= 1 and fall is not None
    o['s1'] = dist((pmi_fall, S1_PMI, SD['pmi']), (jobs_fall, S1_JOBS, SD['jobs'])) if rd1 else None
    o['s2'] = dist((prod, S2_PROD, SD['prod']), (prod12, S2_PROD12, SD['prod12'])) if rd3 else None
    o['s3'] = dist((pay6, S3_PAY6, SD['pay6']), (starts_fall, S3_STARTS, SD['starts'])) if rd1 else None
    for k in ('s1', 's2', 's3'): o[k + '_met'] = bool(o[k] is not None and o[k] <= 0)
    o.update(pmi_fall=pmi_fall, jobs_fall=jobs_fall, production_fall=prod, production_12m_fall=prod12, payroll_shortfall_6m=pay6, starts_fall=starts_fall,
             growth_12m=float(100 * (y.iloc[-1] - y.iloc[-13])), pmi_rise=pmi_rise)
    return o

def pace_at_call(lvl, dev, high_month, nber):
    """The expansion's pace up to the indicator's high month, read on the day of a start call (3 or more normal months needed)."""
    y = np.log(lvl); L = y.index[-1]; pk = M(high_month)
    hi = pk if (L - pk).days <= 800 else dev.rolling(3, center=True).mean().iloc[-24:].idxmax()
    return normal_growth(y, hi, L, nber, 'exp', mmin=3)

def end_step(e, o, last, today, release_day, recession_call):
    """One run of the end rule while the indicator is on. e: its state for this episode (pace and latest month at the call, the first day of
    the present unbroken run of days it has been met, the day it would have ended the episode)."""
    e = dict(e); ok = False
    if e.get('pace') is not None and not recession_call and o.get('growth_12m') is not None and o.get('pmi_rise') is not None:
        ok = (o['growth_12m'] - e['pace'] >= -END_GAP) and (o['pmi_rise'] >= END_PMI)
    if ok:
        e['since'] = e.get('since') or today
        months = (M(last).year - M(e['month']).year) * 12 + M(last).month - M(e['month']).month
        if not e.get('would_end') and months >= END_FROM_MONTHS and (dt.date.fromisoformat(release_day) - dt.date.fromisoformat(e['since'])).days >= END_HOLD_DAYS: e['would_end'] = today
    else: e['since'] = None
    e['ok'] = bool(ok); return e

def recession_calls(path, start):
    """True when the recession caller has made a call since 365 days before the start call, or has a recession open (the end rule then stands aside)."""
    try:
        s = json.load(open(path)); st = (s.get('standing') or {}).get('state')
        if st and st != 'closed': return True
        lo = (dt.date.fromisoformat(start) - dt.timedelta(days=365)).isoformat() if start else '9999'
        return any(str(e.get('open_pub') or '') >= lo for e in s.get('episodes') or [])
    except Exception: return False

def run(v4, here, out_dir, lvl, dev, ser, ind, raw, counted, st, nber, today, release_day, pmi_fall, pmi_rise, fc_cut, sales_fall, ur_rise):
    """One run: read, step the machines, write the day's row. Returns the row."""
    os.makedirs(out_dir, exist_ok=True); sp = os.path.join(out_dir, 'shadow_state.json'); lp = os.path.join(out_dir, 'shadow_log.csv')
    try: S = json.load(open(sp))
    except Exception: S = {}
    jobs = fetch_fred('MANEMP', os.path.join(here, 'v4', 'factory_jobs.csv'), S, 'jobs_asked')
    starts = None
    try:   # housing starts, newest printing, from the file the recession tool keeps current
        hp = os.path.join(here, '..', '..', '..', '..', 'onset-detector-new-2026-08-23', '27_realtime_vintages', 'alfred_all_vintages', 'HOUST_all_vintages.csv')
        hc = pd.read_csv(hp, nrows=0).columns; hv = pd.read_csv(hp, usecols=[hc[0], hc[-1]], index_col=0, parse_dates=True)
        starts = pd.to_numeric(hv.iloc[:, 0], errors='coerce').dropna()
    except Exception as e_: print('shadow: housing starts not read (%s)' % str(e_)[:80])
    o = readings(v4, lvl, dev, ser, ind, raw, nber, pmi_fall, pmi_rise, fc_cut, sales_fall, ur_rise, jobs, starts); last = dev.index[-1]
    # the start machines: the indicator's own state step, with one route (or all three) joined to the seven
    mach = S.get('machines') or {}
    for k, flag in (('s1', o['s1_met']), ('s2', o['s2_met']), ('s3', o['s3_met']), ('all', o['s1_met'] or o['s2_met'] or o['s3_met'])):
        m = mach.get(k) or dict(st)      # the first run starts each machine where the indicator stands
        mach[k] = v4.indicator_step(m, dict(met_today=bool(ind.get('met_today')) or bool(flag), high_month=ind.get('high_month')), counted, last, today, release_day)
    # the end rule, for the episode the indicator is in
    E = S.get('end') or {}
    if st.get('on'):
        key = st.get('start_confirmed')
        if E.get('start') != key:
            at = AT_CALL.get(key) or dict(pace=pace_at_call(lvl, dev, st.get('high_month') or ind.get('high_month'), nber), month=last.strftime('%Y-%m'))
            E = dict(start=key, pace=at['pace'], month=at['month'], since=None, would_end=None)
        rc = recession_calls(os.path.join(here, '..', '..', 'out', 'bhs_state.json'), key)
        E = dict(end_step(E, o, last, today, release_day, rc), recession_call=bool(rc))
    S.update(machines=mach, end=E, last_run=today); json.dump(S, open(sp, 'w'), indent=1)
    f = lambda x, k=3: '' if x is None else (('%.' + str(k) + 'f') % x)
    row = dict(date=today, release_day=release_day, data_through=o['data_through'], indicator_on=int(bool(st.get('on'))), high_month=o['high_month'] or '', months_since_high=o['months_since_high'])
    for k in ('r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'r7', 's1', 's2', 's3'): row[k] = f(o[k], 2)
    for k in ('pmi_fall', 'jobs_fall', 'production_fall', 'production_12m_fall', 'payroll_shortfall_6m', 'starts_fall', 'growth_12m', 'pmi_rise'): row[k] = f(o[k])
    for k in ('s1', 's2', 's3'): row[k + '_met'] = int(o[k + '_met'])
    for k in ('s1', 's2', 's3', 'all'): row['start_seven_' + k] = (mach[k].get('start_confirmed') or '') if mach[k].get('on') else ''
    on = bool(st.get('on'))
    row.update(pace_at_call=f(E.get('pace'), 4) if on else '', recession_call=int(bool(E.get('recession_call'))) if on else '', end_ok=int(bool(E.get('ok'))) if on else '',
               end_ok_since=(E.get('since') or '') if on else '', end_would_have_come=(E.get('would_end') or '') if on else '')
    rows = []
    if os.path.exists(lp):
        with open(lp, newline='') as fh: rows = [r for r in csv.DictReader(fh) if r.get('date') != today]
    rows.append(row)
    with open(lp, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    return row
