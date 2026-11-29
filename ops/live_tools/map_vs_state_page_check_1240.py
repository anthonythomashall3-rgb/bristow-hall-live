"""1240 (Anthony, 29 Nov 2026: "make sure that our stress map agrees 100% with our state recession chronology").
Reads the two pages as built and compares every State, every month from July 1979 to the State page's last month:
  1. status: the State page's table (a period runs from the month after its peak to its trough; a recession outranks a disturbance)
     against the stress map's status of the month (recession, disturbance, none);
  2. grade: the State page's line against the grade the stress map shows for the month (the map's own display function, copied);
  3. periods: every period of the State page's table is a period of the map with the same first month, last month and class
     (a jobless-recovery row inside a recession period is not a separate period on the map);
  4. now: the State page's status now against the map's status of the State page's last month.
Works on the pages before and after they are put on the published scale (the scale mark says which).
    python3 map_vs_state_page_check_1240.py <stress-map/index.html> <state-onset/index.html> [out.json]
Exit 1 on any difference. No AI."""
import sys, re, json, math, datetime

def G1(gi, rec):   # the stress map page's function G1
    gi = max(0, math.floor(gi + 0.5))
    return max(1, math.floor(100 + 1.125 * (gi - 200) + 1e-9 + 0.5) / 100) if rec else min(0.99, math.floor(gi / 2 + 1e-9 + 0.5) / 100)

def ordm(s): return int(s[:4]) * 12 + int(s[5:7]) - 1
def mstr(o): return '%04d-%02d' % (o // 12, o % 12 + 1)

def read(map_path, page_path):
    h = open(map_path, encoding='utf-8').read(); m = re.search(r'<script id="data" type="application/json">', h); assert m, 'stress map: no data block'
    J = json.JSONDecoder().raw_decode(h[m.end():])[0]
    h = open(page_path, encoding='utf-8').read(); i = h.find('const ALL = '); assert i >= 0, 'State page: no data (const ALL)'
    return J, json.JSONDecoder().raw_decode(h[i + len('const ALL = '):])[0]

def check(J, A):
    conv_map = bool(J.get('scale')); s0 = ordm(J['start']); R = dict(states=0, state_months=0, status_diff=[], grade_diff=[], period_diff=[], now_diff=[], map_scale=J.get('scale'))
    for st in sorted(A):
        a = A[st]; m = J['states'].get(st)
        if m is None: R['period_diff'].append(dict(st=st, what='State not on the map')); continue
        R['states'] += 1; conv_page = bool(a.get('scale')); off = J['n'] - len(m['s']); D = [d[:7] for d in a['series']['dates']]; V = a['series']['values']
        last = a['now']['last_month']; sp = a.get('nber') or []
        mp = {p[0]: p for p in m['per']}
        for x in sp:
            if x.get('nested'): continue
            y = mp.get(mstr(ordm(x['peak']) + 1))
            if y is None: R['period_diff'].append(dict(st=st, peak=x['peak'], what='on the State page, not on the map'))
            elif y[2] != x['cls'] or (not x.get('open') and y[1] != x['trough']): R['period_diff'].append(dict(st=st, peak=x['peak'], what='class or end differs', page=[x['trough'], x['cls']], map=y[:3]))
        pk = {mstr(ordm(x['peak']) + 1) for x in sp}
        for y in m['per']:
            if (y[1] or '9999-99') >= '1979-08' and y[0] >= '1979-07' and y[0] not in pk and y[0] <= last: R['period_diff'].append(dict(st=st, first_month=y[0], what='on the map, not on the State page'))
        for o in range(ordm('1979-07'), ordm(last) + 1):
            k = mstr(o); cl = 'N'
            for x in sp:
                if x['peak'] < k <= (x['trough'] or last): cl = 'R' if (x['cls'] == 'recession' or cl == 'R') else 'D'
            i = o - s0 - off; mc = m['s'][i]; R['state_months'] += 1
            if cl != mc: R['status_diff'].append(dict(st=st, month=k, state_page=cl, map=mc))
            if k in D and V[D.index(k)] is not None:
                v = V[D.index(k)]; g = m['g'][i]
                if conv_page: shown = G1(g, mc == 'R') if mc in 'RD' else 0.0
                else: shown = g / 100 if mc in 'RD' else 0.0
                if abs(shown - v) > 0.0101: R['grade_diff'].append(dict(st=st, month=k, map_status=mc, map=shown, state_page=v))
        n = a['now']; i = ordm(last) - s0 - off; mc = m['s'][i]; pg = 'N' if not n.get('in') else ('R' if n.get('class') == 'recession' else 'D')
        if pg != mc: R['now_diff'].append(dict(st=st, month=last, state_page=pg, map=mc))
    R['ok'] = not (R['status_diff'] or R['grade_diff'] or R['period_diff'] or R['now_diff']) and R['states'] >= 50
    return R

if __name__ == '__main__':
    J, A = read(sys.argv[1], sys.argv[2]); R = check(J, A); R['checked'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    if len(sys.argv) > 3: json.dump(R, open(sys.argv[3], 'w'), indent=1)
    print('map against State chronology (1240): %d States, %d State-months; status differs %d, grade differs %d, periods differ %d, now differs %d: %s' % (
        R['states'], R['state_months'], len(R['status_diff']), len(R['grade_diff']), len(R['period_diff']), len(R['now_diff']), 'ok' if R['ok'] else 'FAILED'))
    for k in ('status_diff', 'grade_diff', 'period_diff', 'now_diff'):
        for r in R[k][:8]: print('  ', k, r)
    sys.exit(0 if R['ok'] else 1)
