#!/usr/bin/env python3
"""Real-time State caller: a Disturbance call and a Recession call, dated from the day they fire (1238/1239, 29 Nov 2026). No AI.

Anthony 28 Nov 2026: "keep working until we have the product that we desire" (RECORD-1237). NOT on any page yet: this step only
computes and keeps the ledger; what is shown, and the wording, wait for his ruling.

At each completed month-end, from what is published by then:
  sahm  State unemployment rate, 3-month average less the lowest 3-month average of the 12 before it (points);
  pay   State payrolls, 3-month average, % below the highest of the 12 before it, counted only when not rising;
  ins   State insured unemployment rate (ETA 539: continued claims over covered employment), 13-week average less the same
        13 weeks a year earlier, weeks to 14 days before the month-end (points);
  idx   Philadelphia Fed State coincident index, % below the highest of the 12 months before, counted only when not above its
        level three months earlier;
  wc    weeks of State benefits compensated (ETA 5159 c38), three-month sum on a year earlier, %, read two month-ends late;
  ic13  State initial claims (ETA 539 c3 + c7), 13-week average on the same 13 weeks a year earlier, %, weeks to 10 days
        before the month-end; nic13 the same for the sum of the 50 States.
Anthony 29 Nov 2026: no Watch tier; "a certain disturbance and a certain recession tier" (RECORD-1239).
Disturbance call (a State disturbance, or a recession, is under way) opens when any route holds (RECORD-1226, RECORD-1237):
  1 sahm >= 0.50 and pay >= 0.3 and ins >= 0.4;  2 idx >= 3;  3 pay (floored at 0) summed over nine month-ends >= 6;
  4 sahm >= 0.75, pay >= 0.3 and ins >= 0.4 each within the last four month-ends;  5 sahm >= 0.50 and wc >= 39.921;
  F ic13 >= 10 and nic13 >= 20 at this month-end and the one before.
  It ends after three month-ends with no leg (sahm >= 0.50, pay >= 0.3, ins >= 0.4) and no route; its last month is the last
  with one. On the record of April 1995 to September 2026 none of its 180 calls met no State period.
Recession call: an open Disturbance call becomes a Recession call at the first month-end, while a leg or a route still holds,
  at which payrolls (3-month average) are 2.0% or more below their 12-month high (pay >= 2.0). It stays one until the call
  ends. On the same record none of the 115 such calls met no State recession.
Dates never change afterwards: the ledger records each call when it is made, and later data do not rewrite it.

usage: state_real_time_caller_1238.py --ur DIR --pay DIR --ar539 CSV --ar5159 CSV --index XLS --ledger JSON --out JSON [--asof YYYY-MM-DD]
"""
import sys, os, json, argparse, calendar, datetime as dt
import numpy as np, pandas as pd
STS = 'AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split()
LINES = dict(sahm=0.5, sahm_hi=0.75, pay=0.3, ins=0.4, idx=3.0, pay9=6.0, wc=39.921, ic13=10.0, nic13=20.0, recession_pay=2.0)
mi = lambda s: int(s[:4]) * 12 + int(s[5:7]) - 1
ms = lambda i: '%04d-%02d' % (i // 12, i % 12 + 1)
mend = lambda m: pd.Timestamp('%s-%02d' % (ms(m), calendar.monthrange(m // 12, m % 12 + 1)[1]))
def sahm_of(y):
    if len(y) < 15: return None
    m3 = np.convolve(y, np.ones(3) / 3, 'valid'); return float(m3[-1] - m3[-13:-1].min())
def pay_of(y):
    if len(y) < 15: return None
    m3 = np.convolve(y, np.ones(3) / 3, 'valid'); hi = m3[-13:-1].max(); return float((hi - m3[-1]) / hi * 100) if m3[-1] <= m3[-2] else 0.0
def idx_of(y):
    if len(y) < 14: return None
    return float((y[-13:-1].max() - y[-1]) / y[-13:-1].max() * 100) if y[-1] <= y[-4] else 0.0
def monthly(path):
    d = pd.read_csv(path); s = pd.Series(pd.to_numeric(d.iloc[:, 1], errors='coerce').values, index=[mi(str(x)) for x in d.iloc[:, 0]]).dropna(); return s[~s.index.duplicated(keep='last')].sort_index()
class Inputs:
    def __init__(self, a):
        self.ur = {st: monthly(os.path.join(a.ur, st + 'UR.csv')) for st in STS if os.path.exists(os.path.join(a.ur, st + 'UR.csv'))}
        self.pay = {st: monthly(os.path.join(a.pay, st + 'NA.csv')) for st in STS if os.path.exists(os.path.join(a.pay, st + 'NA.csv'))}
        w = pd.read_csv(a.ar539, usecols=['st', 'rptdate', 'c2', 'c3', 'c7', 'c8', 'c18'], low_memory=False); w = w[w.st.isin(STS)]
        for c in ('c3', 'c7', 'c8', 'c18'): w[c] = pd.to_numeric(w[c], errors='coerce')
        w['ic'] = w.c3.fillna(0) + w.c7.fillna(0); w['iur'] = w.c8 / w.c18.where(w.c18 > 0) * 100
        self.ic = w.assign(d=pd.to_datetime(w.rptdate, errors='coerce')).dropna(subset=['d']).pivot_table(index='d', columns='st', values='ic', aggfunc='last').sort_index()
        self.iur = w.assign(d=pd.to_datetime(w.c2, errors='coerce')).dropna(subset=['d']).pivot_table(index='d', columns='st', values='iur', aggfunc='last').sort_index()
        self.ic['US'] = self.ic[[s for s in STS if s in self.ic]].sum(axis=1, min_count=45)
        m = pd.read_csv(a.ar5159, usecols=['st', 'rptdate', 'c38'], low_memory=False); m['m'] = [mi(str(x)) for x in m.rptdate]; m['c38'] = pd.to_numeric(m.c38, errors='coerce')
        self.wc = m[m.st.isin(STS)].pivot_table(index='m', columns='st', values='c38', aggfunc='last').sort_index(); self.wc = self.wc.where(self.wc > 0)
        x = pd.read_excel(a.index); x = x.rename(columns={x.columns[0]: 'date'}); x['date'] = pd.to_datetime(x.date, errors='coerce'); x = x.dropna(subset=['date'])
        x.index = [d.year * 12 + d.month - 1 for d in x.date]; self.idx = x[[c for c in x.columns if c in STS]].apply(pd.to_numeric, errors='coerce')
    def newest(self):
        return dict(unemployment=ms(int(max(s.index.max() for s in self.ur.values()))), payrolls=ms(int(max(s.index.max() for s in self.pay.values()))), weekly_claims=str(self.ic.index.max().date()), eta5159=ms(int(self.wc.index.max())), index=ms(int(self.idx.index.max())))
    def ready(self, m):
        """Is everything a month-end needs on file? The rate and payrolls for the month before; claims to the cut."""
        need = m - 1; ok = sum(1 for st in STS if st in self.ur and self.ur[st].index.max() >= need) >= 45 and sum(1 for st in STS if st in self.pay and self.pay[st].index.max() >= need) >= 45
        return ok and self.ic.index.max() >= mend(m) - pd.Timedelta(days=38)
    def readings(self, m):
        e = mend(m); out = {}
        icw = self.ic[self.ic.index <= e - pd.Timedelta(days=10)]; a13 = icw.rolling(13).mean(); y13 = (a13 / a13.shift(52) - 1) * 100
        fresh = len(icw) and (e - pd.Timedelta(days=10) - icw.index[-1]).days <= 28; nic = float(y13['US'].iloc[-1]) if fresh and np.isfinite(y13['US'].iloc[-1]) else None
        iuw = self.iur[self.iur.index <= e - pd.Timedelta(days=14)]
        for st in STS:
            r = dict(sahm=None, pay=None, ins=None, idx=None, wc=None, ic13=None, nic13=nic)
            if st in self.ur: r['sahm'] = sahm_of(self.ur[st][self.ur[st].index <= m - 1].to_numpy())
            if st in self.pay: r['pay'] = pay_of(self.pay[st][self.pay[st].index <= m - 1].to_numpy()[-40:])
            if st in iuw and len(iuw) >= 66:
                v = iuw[st]; d = v.iloc[-13:].mean() - v.iloc[-65:-52].mean(); r['ins'] = float(d) if np.isfinite(d) else None
            if st in self.idx: r['idx'] = idx_of(self.idx[st][self.idx.index <= m - 1].dropna().to_numpy())
            if st in self.wc:
                s = self.wc[st].reindex(range(int(self.wc.index.min()), m - 1)); s3 = s.rolling(3).sum()
                if len(s3) > 12 and np.isfinite(s3.iloc[-1]) and np.isfinite(s3.iloc[-13]) and s3.iloc[-13] > 0: r['wc'] = float((s3.iloc[-1] / s3.iloc[-13] - 1) * 100)
            if fresh and st in y13 and np.isfinite(y13[st].iloc[-1]): r['ic13'] = float(y13[st].iloc[-1])
            out[st] = {k: (None if v is None else round(v, 4)) for k, v in r.items()}
        return out
g = lambda r, k: -1e9 if r.get(k) is None else r[k]
def step(S, m, r):
    """One State, one month-end. S is the State's ledger entry; r the readings. Returns the routes that held."""
    L = LINES; rec = S.setdefault('recent', []); f0 = g(r, 'ic13') >= L['ic13'] and g(r, 'nic13') >= L['nic13']
    rec.append(dict(m=ms(m), sahm=r.get('sahm'), pay=r.get('pay'), ins=r.get('ins'), f0=bool(f0))); del rec[:-12]
    last = [x for x in rec if mi(x['m']) > m - 9]; last4 = [x for x in rec if mi(x['m']) > m - 4]; prev = [x for x in rec if mi(x['m']) == m - 1]
    routes = []
    if g(r, 'sahm') >= L['sahm'] and g(r, 'pay') >= L['pay'] and g(r, 'ins') >= L['ins']: routes.append('1')
    if g(r, 'idx') >= L['idx']: routes.append('2')
    if sum(max(x['pay'] or 0.0, 0.0) for x in last) >= L['pay9']: routes.append('3')
    if any(g(x, 'sahm') >= L['sahm_hi'] for x in last4) and any(g(x, 'pay') >= L['pay'] for x in last4) and any(g(x, 'ins') >= L['ins'] for x in last4): routes.append('4')
    if g(r, 'sahm') >= L['sahm'] and g(r, 'wc') >= L['wc']: routes.append('5')
    if f0 and prev and prev[0]['f0']: routes.append('F')
    leg = g(r, 'sahm') >= L['sahm'] or g(r, 'pay') >= L['pay'] or g(r, 'ins') >= L['ins']
    cur = S.get('call'); on = bool(routes); keep = leg or 'F' in routes
    if cur is None:
        if on: S['call'] = cur = dict(start=ms(m), quiet=0, routes_at_start=routes, recession_since=None)
    else:
        cur['quiet'] = 0 if (on or keep) else cur['quiet'] + 1
        if cur['quiet'] >= 3:
            S.setdefault('history', []).append(dict(start=cur['start'], end=ms(m - 2), routes_at_start=cur.get('routes_at_start'), recession_since=cur.get('recession_since'))); S['call'] = cur = None
    if cur is not None and cur['quiet'] == 0 and cur.get('recession_since') is None and g(r, 'pay') >= L['recession_pay']: cur['recession_since'] = ms(m)
    return routes
def release_day_upgrade(led, I, today):
    """1248 (Anthony, 29 Nov 2026, "yes"; RECORD-1247): the Recession call is made on the first run after the State jobs release, not held for the
    month-end. For the month in progress, once the release for the month before is on file (45 States), a State whose call was live at the last
    month-end and whose payrolls (3-month average) are 2.0% or more below their 12-month high and not rising becomes a Recession call, dated today.
    On the record this was a median 9 days sooner with no Recession call meeting no recession. Opening a call stays at month-ends."""
    m = mi(led['last_month']) + 1; need = m - 1; up = []
    if mend(m) <= today or sum(1 for st in STS if st in I.pay and I.pay[st].index.max() >= need) < 45: return up
    for st in STS:
        c = led['states'].get(st, {}).get('call')
        if not c or c.get('quiet') != 0 or c.get('recession_since') or st not in I.pay or I.pay[st].index.max() < need: continue
        v = pay_of(I.pay[st][I.pay[st].index <= need].to_numpy()[-40:])
        if v is not None and v >= LINES['recession_pay']: c['recession_since'] = str(today.date()); c['recession_on_release_day'] = dict(data_month=ms(need), payrolls_below_high=round(v, 2)); up.append(st)
    return up
def summary(led, m, R):
    out = dict(mark='state-real-time-caller-1238', month_end=ms(m), lines=LINES, states={})
    for st in STS:
        S = led['states'].get(st, {}); c = S.get('call')
        out['states'][st] = dict(level='none' if not c else ('recession call' if c.get('recession_since') else 'disturbance call'), since=(c or {}).get('start'), recession_since=(c or {}).get('recession_since'), readings=R.get(st), history=S.get('history', [])[-6:])
    out['counts'] = dict(recession_call=sum(1 for s in out['states'].values() if s['level'] == 'recession call'), disturbance_call=sum(1 for s in out['states'].values() if s['level'] == 'disturbance call'))
    return out
def main():
    ap = argparse.ArgumentParser(); [ap.add_argument('--' + k, required=k != 'asof') for k in ('ur', 'pay', 'ar539', 'ar5159', 'index', 'ledger', 'out', 'asof')]; a = ap.parse_args()
    today = pd.Timestamp(a.asof) if a.asof else pd.Timestamp(dt.date.today()); led = json.load(open(a.ledger)); I = Inputs(a); m = mi(led['last_month']) + 1; R = {}; done = []
    while mend(m) <= today:
        if not I.ready(m): print('month-end', ms(m), 'not evaluated: its data are not all on file', I.newest()); break
        R = I.readings(m)
        for st in STS: step(led['states'].setdefault(st, {}), m, R[st])
        led['last_month'] = ms(m); led.setdefault('evaluated', []).append(dict(month_end=ms(m), on=str(today.date()), newest=I.newest())); done.append(ms(m)); m += 1
    up = release_day_upgrade(led, I, today)
    if up: print('Recession call on the release day (1248):', up)
    if done or up:
        tmp = a.ledger + '.tmp'; json.dump(led, open(tmp, 'w'), indent=0, sort_keys=True); os.replace(tmp, a.ledger)
    if not R: R = I.readings(mi(led['last_month']))
    out = summary(led, mi(led['last_month']), R); out['evaluated_this_run'] = done; out['recession_calls_made_on_release_day_this_run'] = up; json.dump(out, open(a.out, 'w'), indent=1)
    print('State real-time caller: evaluated', done or 'nothing new', '| through', led['last_month'], '| disturbance calls', out['counts']['disturbance_call'], '| recession calls', out['counts']['recession_call'])
if __name__ == '__main__': main()
