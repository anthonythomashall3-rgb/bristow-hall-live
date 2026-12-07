#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""THE MONTH-AHEAD DRILL OF THE STATE TOOLS (1283, 6 December 2026; RECORD-1254 item 1; Anthony: "do all"). On 1 December 2026 the
Philadelphia Fed posted a new month of the State index, the State chronology reached that month for the first time since the stress
map went live, and the map could not be built: a fault that had been in the map from the start and showed only when an input gained a
month. The clock drill (ops/clock_drill.sh) moves the clock; it does not move the data. This drill moves the data.

After the state is restored (ops/live_tools/state.py restore) it gives the State tools next month's releases before they exist, one
case at a time, and runs the whole rebuild and every check of ops/live_tools/run_live_tools.sh (MODE=parity: no download) on each:

  index       the State coincident index gains a month and nothing else does (1 December 2026);
  jobs        the State unemployment rates and payrolls gain a month and the index does not (every BLS State release day);
  all         all three gain a month.

The month added is made up (the index and payrolls continue their last month's change; the rate repeats), so the figures mean nothing;
what is read is whether the tools build and pass their own checks with a month they have not seen. The clock is moved 31 days on with
the data when faketime is there. Nothing is published, committed or kept: the inputs are put back after each case and the run uploads
no state. Exit 1 when a case fails (the workflow tells the phone, weeks before the release would have). No AI.

    python3 ops/live_tools/month_ahead_drill.py [index jobs all]        (on the runner, after state.py restore)"""
import datetime as dt, glob, json, os, shutil, subprocess, sys, time

HOME = '/Users/anthonyhall'
D32 = HOME + '/Projects/Onset Detector Data/1032_state_recession_indicator_all_states_dc_2026-11-09'
DI = HOME + '/Projects/Disturbance Indicator Data/03_data/state'
PHILLY = D32 + '/data/philly/coincident-revised.xls'
UR = DI + '/fred_state_ur'; PAY = DI + '/fred_state_payrolls'; LEDGER = D32 + '/data/real_time_caller'
OPS = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get('DRILL_OUT') or os.path.join(os.environ.get('RUNNER_TEMP') or '/tmp', 'month_ahead_drill')
SNAP = os.path.join(OUT, 'inputs_as_restored')


def next_month(d): return dt.date(d.year + d.month // 12, d.month % 12 + 1, 1)


def advance_csv(folder):
    """each <series>.csv (date,value; monthly): one more month; payrolls continue their last change, a rate repeats"""
    n = 0; last = set()
    for f in sorted(glob.glob(os.path.join(folder, '*.csv'))):
        rows = [r for r in open(f).read().split('\n') if r.strip()]
        d1, v1 = rows[-1].split(',')[:2]; d0, v0 = rows[-2].split(',')[:2]
        nd = next_month(dt.date.fromisoformat(d1[:10]))
        v = float(v1) + (float(v1) - float(v0)) if folder == PAY else float(v1)
        open(f, 'a').write(('' if open(f).read().endswith('\n') else '\n') + '%s,%s\n' % (nd.isoformat(), ('%.1f' % v)))
        n += 1; last.add(nd.isoformat()[:7])
    assert n >= 50 and len(last) == 1, 'the State files in %s do not end on one month (%s)' % (folder, sorted(last))
    return n, last.pop()


def advance_index():
    """the Philadelphia Fed workbook, every sheet as it is, with one more month on each sheet (the last month's change continued)"""
    import xlrd, xlwt
    b = xlrd.open_workbook(PHILLY); w = xlwt.Workbook(); fmt = xlwt.easyxf(num_format_str='YYYY-MM-DD'); new = None
    for s in b.sheets():
        ws = w.add_sheet(s.name)
        for i in range(s.nrows):
            for j, c in enumerate(s.row(i)):
                if c.ctype == xlrd.XL_CELL_DATE: ws.write(i, j, xlrd.xldate_as_datetime(c.value, b.datemode), fmt)
                elif c.ctype not in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK): ws.write(i, j, c.value)
        a, z = s.row(s.nrows - 2), s.row(s.nrows - 1)
        assert z[0].ctype == xlrd.XL_CELL_DATE, 'sheet %s does not end on a dated row' % s.name
        nd = next_month(xlrd.xldate_as_datetime(z[0].value, b.datemode).date()); new = nd.isoformat()[:7]
        ws.write(s.nrows, 0, dt.datetime(nd.year, nd.month, 1), fmt)
        for j in range(1, s.ncols):
            if z[j].ctype == xlrd.XL_CELL_NUMBER:
                ws.write(s.nrows, j, z[j].value + ((z[j].value - a[j].value) if (s.name == 'Indexes' and a[j].ctype == xlrd.XL_CELL_NUMBER) else 0.0))
    w.save(PHILLY)
    return new


def snapshot():
    if os.path.isdir(SNAP): shutil.rmtree(SNAP)
    os.makedirs(SNAP)
    shutil.copy2(PHILLY, os.path.join(SNAP, 'coincident-revised.xls'))
    for k, d in (('ur', UR), ('pay', PAY), ('ledger', LEDGER)):
        if os.path.isdir(d): shutil.copytree(d, os.path.join(SNAP, k))


def put_back():
    shutil.copy2(os.path.join(SNAP, 'coincident-revised.xls'), PHILLY)
    for k, d in (('ur', UR), ('pay', PAY), ('ledger', LEDGER)):
        if os.path.isdir(os.path.join(SNAP, k)):
            shutil.rmtree(d, ignore_errors=True); shutil.copytree(os.path.join(SNAP, k), d)


def run_case(case):
    put_back(); added = {}
    if case in ('index', 'all'): added['index'] = advance_index()
    if case in ('jobs', 'all'):
        added['unemployment rates'] = advance_csv(UR)[1]; added['payrolls'] = advance_csv(PAY)[1]
    lt = os.path.join(OUT, case); shutil.rmtree(lt, ignore_errors=True); os.makedirs(lt)
    env = dict(os.environ, MODE='parity', LT_OUT=lt, PY=sys.executable)
    cmd = ['bash', os.path.join(OPS, 'run_live_tools.sh')]
    clock = None
    if shutil.which('faketime') and os.environ.get('DRILL_CLOCK', '1') == '1':
        clock = (dt.datetime.now() + dt.timedelta(days=31)).strftime('%Y-%m-%d %H:%M:%S'); cmd = ['faketime', clock] + cmd
    t0 = time.time(); r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    try: st = json.load(open(os.path.join(lt, 'status.json')))
    except Exception: st = {}
    ok = r.returncode == 0 and st.get('state_stress_ok') is True
    through = None
    try: through = json.load(open(D32 + '/out/damage_line_v4_a198_1032.json')).get('through')
    except Exception: pass
    res = dict(case=case, ok=ok, added=added, clock=clock, stopped_at=st.get('stopped_at'), chronology_through=through, seconds=round(time.time() - t0))
    print('month-ahead drill, %-5s: %s (added %s; the chronology then reads through %s; clock %s; %d s)%s' % (
        case, 'pass' if ok else 'FAIL', ', '.join('%s %s' % kv for kv in added.items()), through, clock or 'not moved', res['seconds'],
        '' if ok else ' - stopped at: %s' % (st.get('stopped_at') or 'the run itself (exit %s)' % r.returncode)), flush=True)
    if not ok:
        try: print(''.join(open(os.path.join(lt, 'run.log')).readlines()[-60:]))
        except Exception: print(r.stdout[-3000:], r.stderr[-3000:])
    return res


def main():
    cases = [a for a in sys.argv[1:] if a in ('index', 'jobs', 'all')] or ['index', 'jobs', 'all']
    os.makedirs(OUT, exist_ok=True); snapshot(); R = []
    try:
        for c in cases:
            try: R.append(run_case(c))
            except Exception as e:
                R.append(dict(case=c, ok=False, error='%s: %s' % (type(e).__name__, e))); print('month-ahead drill, %-5s: FAIL (the drill itself: %s: %s)' % (c, type(e).__name__, e), flush=True)
    finally:
        put_back()
    bad = [r for r in R if not r['ok']]
    json.dump(dict(at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), cases=R), open(os.path.join(OUT, 'month_ahead_drill.json'), 'w'), indent=1)
    print('month-ahead drill: %d case(s), %d failure(s)' % (len(R), len(bad)))
    return 1 if bad else 0


if __name__ == '__main__': sys.exit(main())
