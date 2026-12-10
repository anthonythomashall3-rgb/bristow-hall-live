"""Chronology version 4 of the Bristow-Hall System (collection 1174, RECORD-1174/1176/1178; rulings of 25 Nov 2026). No AI.
The growth cycle chronology on the Conference Board's Coincident Economic Index: payrolls, real personal income less transfer payments,
industrial production and real manufacturing and trade sales, with the Conference Board's standardization factors (effective Feb 2019).
Trend: centred 75-month moving average of the series extended 37 months forward by an AR(12) model of monthly growth (last 30 years)
and 37 months back at the average growth of its first 120 months (PREREG-1180, adopted 26 Nov 2026). Turning points: the
full Bry-Boschan routine. A contraction counts when its deviation falls FLOOR points or more and ends below trend; one that fails is removed
with its trough and the lower of its two peaks. Published dates (Zarnowitz and Ozyildirim 2002, Conference Board) stand through 2000; NBER
dates mark recessions. Tier 1: the live reading (not a call). Tier 2: an episode is confirmed once its trough is WAIT (10) months old."""
import numpy as np, pandas as pd
TCB = dict(PAYEMS=0.5290, W875RX1=0.2054, INDPRO=0.1454, CMRMTSPL=0.1202)
FLOOR = 0.95; WAIT = 10          # 1193: an episode is confirmed closed once it meets the rule on the day's data and its trough is 10 months old (RECORD-1182)
IND_FALL = 0.7; IND_PROD = 2.2; IND_FALL2 = 0.6; IND_HOURS = 0.2; IND_FALL3 = 0.4; IND_PROD3 = 1.5; IND_FC_CUT = 0.8; IND_FALL4 = 0.3; IND_PMI = 12.0; IND_FALL6 = 0.2; IND_SALES = 3.25; IND_UR = 0.25; IND_PMI7 = 10.0; IND_HOLD_DAYS = 7   # 1196: the indicator's start rule, six routes, held a week (RECORDS 1195, 1196, 1197, 1200, 1203, 1204; 1286: the route 'index fall 0.3 and production's gap down 3.2' was removed on 10 Dec 2026, it was never the first to call an episode on the record of 1962 to 2026, so no call day changes)
ZO = [('1948-01','1949-10'),('1951-01','1952-07'),('1953-03','1954-08'),('1957-02','1958-04'),('1960-01','1961-02'),
      ('1962-04','1964-01'),('1966-03','1967-10'),('1969-08','1970-11'),('1973-11','1975-04'),('1979-03','1980-07'),
      ('1981-07','1982-12'),('1984-09','1987-01'),('1989-01','1991-12'),('1995-01','1996-01')]
ZO_PEAK_2000 = '2000-06'
OECD = [('2000-05','2003-02'),('2007-11','2009-05'),('2012-04','2014-02'),('2015-03','2017-03'),('2020-01','2020-05')]   # 1273: peaks as FRED USARECM, USAREC and USARECP give them (each was one month early)
M = lambda s: pd.Timestamp(s + '-01')
def mdiff(a, b): return (a.year - b.year) * 12 + a.month - b.month
def ov(a, b, c, d): return not ((b if b is not None else M('2100-01')) < c or a > (d if d is not None else M('2100-01')))

def index(ser, start='1947-01-01'):
    chg = {n: (lambda x: (200 * (x - x.shift(1)) / (x + x.shift(1))).dropna())(ser[n][ser[n].index >= pd.Timestamp(start)]) for n in TCB}
    df = pd.DataFrame(chg); last = min(chg['PAYEMS'].index[-1], chg['INDPRO'].index[-1]); df = df[df.index <= last]
    av = df.notna(); wm = pd.DataFrame({n: av[n] * TCB[n] for n in TCB}); wm = wm.div(wm.sum(axis=1), axis=0)
    c = (df.fillna(0) * wm).sum(axis=1); lv = [100.0]
    for x in c.values: lv.append(lv[-1] * (200 + x) / (200 - x))
    return pd.Series(lv[1:], index=c.index), av

# ---------- smoothing tools ----------
SPW = np.array([-3,-6,-5,3,21,46,67,74,67,46,21,3,-5,-6,-3]) / 320.0
def pad(v, k):
    return np.r_[np.full(k, v[:k].mean()), v, np.full(k, v[-k:].mean())]
def spencer(v):
    p = pad(v, 7); return np.convolve(p, SPW[::-1], mode='valid')
def cma(v, k):
    """centred moving average of span k (2xk for even k)"""
    if k % 2 == 1:
        h = k // 2; p = pad(v, h); return np.convolve(p, np.ones(k) / k, mode='valid')
    w = np.r_[0.5, np.ones(k - 1), 0.5] / k; h = k // 2; p = pad(v, h); return np.convolve(p, w, mode='valid')
def mcd_span(v):
    c = spencer(v); i = v - c
    for k in range(1, 7):
        I = np.mean(np.abs(i[k:] - i[:-k])); C = np.mean(np.abs(c[k:] - c[:-k]))
        if C > 0 and I / C < 1: return k
    return 6

# ---------- Bry-Boschan ----------
def local_turns(v, win):
    t = []
    for i in range(len(v)):
        a, b = max(0, i - win), min(len(v), i + win + 1); seg = v[a:b]
        if v[i] == seg.max() and (seg == v[i]).sum() == 1: t.append((i, 'P'))
        elif v[i] == seg.min() and (seg == v[i]).sum() == 1: t.append((i, 'T'))
    return t
def alternate(t, v):
    out = []
    for i, k in sorted(t):
        if out and out[-1][1] == k:
            j = out[-1][0]
            if (k == 'P' and v[i] > v[j]) or (k == 'T' and v[i] < v[j]): out[-1] = (i, k)
        else: out.append((i, k))
    return out
def min_cycle(t, v, mc):
    t = list(t); changed = True
    while changed:
        changed = False
        for a in range(len(t) - 2):
            if t[a + 2][0] - t[a][0] < mc:
                i, k = t[a]; j, _ = t[a + 2]
                drop = a if ((k == 'P' and v[i] < v[j]) or (k == 'T' and v[i] > v[j])) else a + 2
                del t[drop]; t = alternate(t, v); changed = True; break
    return t
def refine(t, v, win):
    out = []
    for i, k in t:
        a, b = max(0, i - win), min(len(v), i + win + 1); seg = v[a:b]
        j = a + (int(np.argmax(seg)) if k == 'P' else int(np.argmin(seg))); out.append((j, k))
    return alternate(out, v)
def bry_boschan(x, mp=5, mc=15, ends=6):
    v = np.asarray(x, float); n = len(v)
    sp = spencer(v); d = v - sp; sd = d.std(); v1 = np.where(np.abs(d) > 3.5 * sd, sp, v)
    m12 = cma(v1, 12)
    t = alternate(local_turns(m12, 5), m12)
    s1 = spencer(v1); t = refine(t, s1, 5); t = min_cycle(t, s1, mc)
    k = max(3, min(6, mcd_span(v1))); mm = cma(v1, k); t = refine(t, mm, 5)
    t = refine(t, v, max(4, k))
    t = [(i, kk) for i, kk in t if ends <= i <= n - 1 - ends]
    # end turns must be the extremes relative to values closer to the end
    while t:
        i, kk = t[0]; seg = v[:i]
        if (kk == 'P' and len(seg) and seg.max() > v[i]) or (kk == 'T' and len(seg) and seg.min() < v[i]): t = t[1:]
        else: break
    while t:
        i, kk = t[-1]; seg = v[i + 1:]
        if (kk == 'P' and len(seg) and seg.max() > v[i]) or (kk == 'T' and len(seg) and seg.min() < v[i]): t = t[:-1]
        else: break
    changed = True
    while changed:
        changed = False
        t2 = min_cycle(t, v, mc)
        if t2 != t: t = t2; changed = True; continue
        for a in range(len(t) - 1):
            if t[a + 1][0] - t[a][0] < mp: del t[a:a + 2]; t = alternate(t, v); changed = True; break
    return t
def simple_bb(x, win=5, mp=5, mc=15):
    v = np.asarray(x, float); t = alternate(local_turns(v, win), v)
    t = [(i, k) for i, k in t if win <= i <= len(v) - 1 - win]
    changed = True
    while changed:
        changed = False
        for a in range(len(t) - 1):
            if t[a + 1][0] - t[a][0] < mp: del t[a:a + 2]; t = alternate(t, v); changed = True; break
        if changed: continue
        t2 = min_cycle(t, v, mc)
        if t2 != t: t = t2; changed = True
    return t

def ma75(y):
    v = y.values; n = len(v); h = 37; m = np.full(n, np.nan)
    for i in range(h, n - h): m[i] = v[i - h:i + h + 1].mean()
    a, b = h, n - h - 1; s0 = (m[a + 35] - m[a]) / 35; s1 = (m[b] - m[b - 35]) / 35
    for i in range(0, a): m[i] = m[a] - s0 * (a - i)
    for i in range(b + 1, n): m[i] = m[b] + s1 * (i - b)
    return pd.Series(m, index=y.index)

def trend(y, ar_years=30, p=12, h=37):
    """Centred 75-month moving average; the end months use the series extended h months by an AR(p) model of monthly growth."""
    v = y.values; dy = np.diff(v)[-12 * ar_years:]; Yv = dy[p:]
    X = np.column_stack([np.ones(len(Yv))] + [dy[p - k:-k] for k in range(1, p + 1)]); b = np.linalg.lstsq(X, Yv, rcond=None)[0]
    hist = list(dy[-p:]); lv = v[-1]; fut = []
    for _ in range(h): g = float(np.r_[1.0, hist[::-1][:p]] @ b); hist.append(g); lv += g; fut.append(lv)
    g0 = (v[120] - v[0]) / 120; x = np.r_[v[0] - g0 * np.arange(h, 0, -1), v, fut]
    return pd.Series(np.convolve(x, np.ones(75) / 75, mode='valid'), index=y.index)

def contractions(dev, floor=FLOOR):
    v = dev.values; t = bry_boschan(v); changed = True
    while changed:
        changed = False
        for a in range(len(t) - 1):
            (i, k), (j, kk) = t[a], t[a + 1]
            if k == 'P' and kk == 'T' and not (v[j] < 0 and v[i] - v[j] >= floor):
                nx = a + 2 if a + 2 < len(t) and t[a + 2][1] == 'P' else None
                if nx is None: break
                drop = [a, a + 1] if v[i] < v[t[nx][0]] else [a + 1, nx]
                t = [x for q, x in enumerate(t) if q not in drop]; changed = True; break
    # 1193 (RECORD-1182): the loop above cannot test the last contraction (removal needs a later peak). One that does not meet the rule is
    # not counted; it stays part of the open slowdown until it does.
    if len(t) >= 2 and t[-2][1] == 'P' and t[-1][1] == 'T' and not (v[t[-1][0]] < 0 and v[t[-2][0]] - v[t[-1][0]] >= floor): t = t[:-2]
    out = []; p = None
    for i, k in t:
        if k == 'P': p = i
        elif p is not None: out.append((dev.index[p], dev.index[i])); p = None
    return out

def build(ser, nber):
    """Returns the deviation, the adopted episodes (peak, trough or None, source, method dates) and the tier 1 live reading."""
    lvl, av = index(ser); y = np.log(lvl); dev = 100 * (y - trend(y)); closed = contractions(dev)
    eps = []
    for a, b in ZO + [(ZO_PEAK_2000, None)]:
        pa, pb = M(a), (M(b) if b else None)
        m = min([x for x in closed if ov(x[0], x[1], pa, pb if pb is not None else M('2000-12'))], key=lambda q: abs(mdiff(q[0], pa)))
        eps.append(dict(peak=pa, trough=pb if pb is not None else m[1], source='Zarnowitz-Ozyildirim 2002' if b else 'Zarnowitz 2003/2007 peak; method trough',
                        method_peak=m[0], method_trough=m[1]))
    for p, t in closed:
        if p > M('2001-01'): eps.append(dict(peak=p, trough=t, source='chronology v4 method', method_peak=p, method_trough=t))
    # open episode: judged like a closed one, on its lowest month so far (the provisional trough), not on the latest month
    last_tr = max(t for _, t in closed); after = dev[dev.index > last_tr]; pk = after.idxmax(); post = dev[dev.index > pk]
    now = float(dev.iloc[-1]); low = post.idxmin() if len(post) else pk
    fall = float(dev[pk] - dev[low]); meets = len(post) >= 6 and fall >= FLOOR and float(dev[low]) < 0
    if meets: eps.append(dict(peak=pk, trough=None, source='chronology v4 method', method_peak=pk, method_trough=None, low=low))
    elif len(post) >= 6 and fall > 0:
        # a slowdown under way that is not (yet) a disturbance: listed as unsettled, never counted as a disturbance or a recession
        eps.append(dict(peak=pk, trough=None, source='chronology v4 method', method_peak=pk, method_trough=None, low=low, unsettled=True))
    last = dev.index[-1]
    for e in eps:
        e['nber'] = [(x, z) for x, z in nber if ov(e['peak'], e['trough'], M(x), M(z))]
        e['oecd'] = [(x, z) for x, z in OECD if ov(e['peak'], e['trough'], M(x), M(z))]
        mp, mt = e['method_peak'], e['method_trough']
        e['fall_pp'] = round(float(dev[mp] - (dev[mt] if mt is not None else dev[e['low']])), 2)
        e['confirmed'] = e['trough'] is not None and mdiff(last, e['trough']) >= WAIT
    live = dict(data_through=last.strftime('%Y-%m'), components_in_latest_month=[n for n in TCB if bool(av.iloc[-1][n])],
                gap_from_trend=round(now, 2), below_trend=bool(now < 0), high_since_last_trough=pk.strftime('%Y-%m'),
                high_gap=round(float(dev[pk]), 2), lowest_since_high=low.strftime('%Y-%m'), lowest_gap=round(float(dev[low]), 2),
                fall_to_lowest=round(fall, 2), meets_disturbance_rule_on_todays_data=bool(meets),
                typical_error_latest_month_pp=2.3, note='a reading of current conditions, not a call')
    return lvl, dev, eps, live


def indicator(ser, dev, hours=None, fc_cut=None, pmi_fall=None, sales_fall=None, ur_rise=None):
    """The real-time disturbance indicator (RECORD-1195). Reading since the last counted contraction: the high is the largest 3-month median
    of the gap, the low the smallest monthly gap after it, at least 3 months after the high. Start rule, either route:
      1. index fall IND_FALL (0.7) and production's own gap down IND_PROD (2.2) between the high month and the low month;
      2. index fall IND_FALL2 (0.6), the same production fall, and factory hours (3-month average) IND_HOURS (0.2) below their 12-month high.
      3. index fall IND_FALL3 (0.4), production's gap down IND_PROD3 (1.5), and the professional forecasters' median forecast of real GDP growth over
         the next four quarters IND_FC_CUT (0.8) point or more below its high of the last 4 surveys (fc_cut; Survey of Professional Forecasters).
      4. index fall IND_FALL4 (0.3) and the purchasing managers' index IND_PMI (12) points or more below its 12-month high (pmi_fall).
      5. (removed 10 Dec 2026, RECORD-1286; the numbers of routes 6 and 7 are kept so the daily log's columns keep their meaning)
      6. index fall IND_FALL6 (0.2) and total business sales IND_SALES (3.25) percent or more below their 12-month high (sales_fall).
      7. unemployment (3-month average) up IND_UR (0.25) or more from its low of the 12 months before, and the purchasing managers' index IND_PMI7 (10) or more below its 12-month high.
    A start is confirmed once the rule has held IND_HOLD_DAYS. Value = the larger route's smallest ratio to its line; met at 1.00 or more.
    Record on 1,242 release days, 1962 to 2026: no false alarm, 6 of 6 disturbances; a false alarm in 3 to 7 of 999 draws of print-sized noise."""
    closed = contractions(dev); base = max(t for _, t in closed) if closed else dev.index[0]
    hi = dev.rolling(3).median(); after = hi[hi.index > base].dropna()
    out = dict(line=1.0, index_fall_line=IND_FALL, production_fall_line=IND_PROD, hours_route=dict(index_fall_line=IND_FALL2, hours_drop_line=IND_HOURS), forecast_route=dict(index_fall_line=IND_FALL3, production_fall_line=IND_PROD3, forecast_cut_line=IND_FC_CUT), pmi_route=dict(index_fall_line=IND_FALL4, pmi_fall_line=IND_PMI), sales_route=dict(index_fall_line=IND_FALL6, sales_fall_line=IND_SALES), labour_route=dict(unemployment_rise_line=IND_UR, pmi_fall_line=IND_PMI7), value=0.0, index_fall=0.0, production_fall=0.0,
               hours_drop=None, high_month=None, low_month=None, months_since_high=0, met_today=False)
    hd = None
    if hours is not None and len(hours) > 20:
        h3 = hours.rolling(3).mean().dropna(); hd = float(h3.iloc[-12:].max() - h3.iloc[-1]); out['hours_drop'] = round(hd, 2)
    if len(after) >= 2:
        pk = after.idxmax(); post = dev[dev.index > pk]
        if len(post) >= 1:
            low = post.idxmin(); x = ser['INDPRO']; x = x[(x.index >= pd.Timestamp('1947-01-01')) & (x.index <= dev.index[-1])]; li = np.log(x); ipd = 100 * (li - trend(li))
            fall = float(hi[pk] - dev[low]); pf = float(ipd[ipd.index <= pk].iloc[-1] - ipd[ipd.index <= low].iloc[-1])
            r1 = min(fall / IND_FALL, pf / IND_PROD); r2 = min(fall / IND_FALL2, pf / IND_PROD, hd / IND_HOURS) if hd is not None else 0.0
            r3 = min(fall / IND_FALL3, pf / IND_PROD3, fc_cut / IND_FC_CUT) if fc_cut is not None else 0.0
            r4 = min(fall / IND_FALL4, pmi_fall / IND_PMI) if pmi_fall is not None else 0.0
            r6 = min(fall / IND_FALL6, sales_fall / IND_SALES) if sales_fall is not None else 0.0
            r7 = min(ur_rise / IND_UR, pmi_fall / IND_PMI7) if (ur_rise is not None and pmi_fall is not None) else 0.0
            out.update(forecast_cut=(round(float(fc_cut), 2) if fc_cut is not None else None), pmi_fall=(round(float(pmi_fall), 1) if pmi_fall is not None else None), sales_fall=(round(float(sales_fall), 2) if sales_fall is not None else None), unemployment_rise=(round(float(ur_rise), 2) if ur_rise is not None else None), value=round(max(0.0, r1, r2, r3, r4, r6, r7), 2), index_fall=round(fall, 2), production_fall=round(pf, 2), high_month=pk.strftime('%Y-%m'), low_month=low.strftime('%Y-%m'), months_since_high=len(post),
                       met_today=bool(len(post) >= 3 and ((pf >= IND_PROD and (fall >= IND_FALL or (fall >= IND_FALL2 and hd is not None and hd >= IND_HOURS))) or (fc_cut is not None and fall >= IND_FALL3 and pf >= IND_PROD3 and fc_cut >= IND_FC_CUT) or (pmi_fall is not None and fall >= IND_FALL4 and pmi_fall >= IND_PMI) or (sales_fall is not None and fall >= IND_FALL6 and sales_fall >= IND_SALES) or (ur_rise is not None and pmi_fall is not None and ur_rise >= IND_UR and pmi_fall >= IND_PMI7))))
            out['_raw'] = dict(fall=fall, prod=pf, hours=hd)   # 1276: unrounded, for the shadow log only; main_v4 takes it off before anything is written
    return out, closed


def indicator_step(st, ind, counted, last, today, release_day):
    """One run of the indicator's state (1273; main_v4 held this inline before). st: the state carried from the last run. ind: today's reading
    from indicator(). counted: the day's counted contractions. last: the latest month of the index. today, release_day: ISO dates; release_day
    is the latest day on which the printings of the four components changed.
    On: ended when a counted contraction after the high has a trough WAIT months old (unchanged).
    Off: a start needs the rule met today, no counted contraction after the high already WAIT months past its trough (unchanged), and
      - the trough guard (1273, PREREG-1274): the high later than the trough of the episode last ended. Without it the state, run in order
        1962 to 2026, started again after an end six times (1968, 1993, 2015, 2017, twice in 2018) and called 2014 to 2016 on 26 Feb 2016;
      - the hold the replay tested (1273): still met after a release that came IND_HOLD_DAYS or more after the day it was first met. Before,
        7 calendar days sufficed whether or not a release had come (264 and 244 of 999 noise draws false, against 16 and 8)."""
    import datetime as _dt
    st = dict(st or {})
    if st.get('on'):
        hm = M(st.get('high_month') or '1900-01')
        done = [t for p_, t in counted if t > hm and mdiff(last, t) >= WAIT]
        if done: st = dict(on=False, start_confirmed=st.get('start_confirmed'), high_month=st.get('high_month'), end_confirmed=today, trough=max(done).strftime('%Y-%m'))
        return st
    hm = M(ind['high_month']) if ind.get('high_month') else None
    ok = bool(ind.get('met_today')) and hm is not None and not [t for p_, t in counted if t > hm and mdiff(last, t) >= WAIT]   # no start for an episode already confirmed closed
    if ok and st.get('trough') and not hm > M(st['trough']): ok = False
    if ok:
        ps = st.get('pending_since') or today
        if (_dt.date.fromisoformat(release_day) - _dt.date.fromisoformat(ps)).days >= IND_HOLD_DAYS: return dict(on=True, start_confirmed=today, high_month=ind['high_month'], end_confirmed=None)
        st['pending_since'] = ps; return st
    st.pop('pending_since', None); return st

def record_step(rec, live, st):
    """1277: the real-time record the page shows. rec: the rows of the fixed file (v4/indicator_record_1962_2026.csv); live: the episodes
    carried in chronology.json since that file was made; st: the indicator state after today's step. An episode the file does not hold as
    closed is carried in live from the day it is first seen; its end day and trough are written the day the indicator turns off. Returns
    (the rows for the page, live). Pure."""
    live = [dict(x) for x in (live or [])]; st = st or {}; sc = st.get('start_confirmed')
    if sc and not [r for r in rec if r.get('start_confirmed') == sc and r.get('end_confirmed')]:
        x = next((l for l in live if l.get('start_confirmed') == sc), None)
        if x is None:
            f = next((r for r in rec if r.get('start_confirmed') == sc), None) or {}
            hm = st.get('high_month') or ''
            x = dict(peak=f.get('peak') or hm, trough='', cls='open', start_confirmed=sc, end_confirmed='', high_read=f.get('high_read') or hm)
            live.append(x)
        if not st.get('on') and st.get('end_confirmed') and not x.get('end_confirmed'):
            x.update(trough=st.get('trough') or '', cls='closed', end_confirmed=st['end_confirmed'])
    keys = set(l.get('start_confirmed') for l in live)
    return [dict(r) for r in rec if r.get('start_confirmed') not in keys] + live, live


def data_stamp(ser):
    """A fingerprint of the four components (latest month and the last 36 values of each): it changes on a new month or a revision."""
    import hashlib
    return hashlib.sha1('|'.join('%s:%s:%s' % (n, ser[n].index[-1].strftime('%Y-%m'), ','.join('%.4f' % float(x) for x in ser[n].iloc[-36:])) for n in TCB).encode()).hexdigest()[:12]
