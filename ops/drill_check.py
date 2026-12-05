"""The revision drill on a schedule (24 September 2026, collection 371; plan Step 5 item 13, Step 6 R3 and R10).

The workflow revision-drill.yml builds the state from the committed data (BHS_MODE=build): once plain (the base), once for each
of the four draws of collection 334 (BHS_REVISION_SEED = 1:typical, 2:typical, 3:typical, 1:all - the pre-first-print claims
histories re-drawn from the Department's real revisions), and once more plain (the base again). Each build's out/bhs_state.json
and out/frozen_record.json are kept under ops/out/drill/<label>_state.json and <label>_frozen.json. This script compares.

The pass line (written in 371's PREREG before the first run): for every draw the walked diary (episodes: open day, close day,
branches) is identical to the base's, the standing is identical, the frozen replay's PEAKS are identical, and the drill was
applied (state['revision_drill']['active'] with every series perturbed) - a draw whose drill did not run equals the base
trivially and is a FAIL, not a pass; and the second base equals the first in every key but the build stamps. The frozen
replay's TROUGH moves are reported, never a failure (334: they move in 4-5 of 9 pre-2002 episodes per draw).

Usage: python3 ops/drill_check.py <dir> [label ...]      (labels default to the four draws). Prints one line; exits 0 always."""
import json, os, sys

def load(d, label):
    s = json.load(open(os.path.join(d, label + '_state.json')))
    f = json.load(open(os.path.join(d, label + '_frozen.json')))
    return s, f

def diary(s): return [(e.get('open_pub'), e.get('close_pub'), e.get('open_branch'), e.get('close_branch')) for e in s.get('episodes') or []]
def peaks(f): return [x.get('published') for x in f if x.get('kind') == 'peak']
def troughs(f): return [x.get('published') for x in f if x.get('kind') == 'trough']

def routes_line(days=31):
    """1276 (RECORD-1274): how close each route of the disturbance indicator came to being met in the last month, from the shadow log
    (s2/disturbance/out/shadow_log.csv; distances in print sizes, 0 or less is met). Off: a route close to met is close to a start call.
    On: where the shadow end rule stands. Reported only."""
    import csv
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', '105_bristow_hall_system_2026-09-08', 'workspace', 's2', 'disturbance', 'out', 'shadow_log.csv')
    R = list(csv.DictReader(open(p)))[-days:]
    if not R: return 'disturbance routes | the shadow log is empty'
    last = R[-1]; near = []
    for k in ('r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'r7', 's1', 's2', 's3'):
        v = [(float(r[k]), r['date']) for r in R if r.get(k) not in (None, '')]
        if v: m = min(v); near.append('%s %.1f (%s)' % (k, m[0], m[1]))
    if last.get('indicator_on') == '1':
        head = 'indicator on; shadow end rule: 12-month growth %s against %.2f needed, PMI %s above its low against 4, %s' % (last.get('growth_12m'), float(last['pace_at_call']) - 0.75 if last.get('pace_at_call') else float('nan'), last.get('pmi_rise'), ('WOULD HAVE ENDED ' + last['end_would_have_come']) if last.get('end_would_have_come') else 'not met')
    else:
        head = 'indicator off; shadow starts: ' + ', '.join('%s %s' % (k, last.get('start_seven_' + k) or 'none') for k in ('s1', 's2', 's3'))
    return 'disturbance routes | %d days to %s | %s | nearest to met, print sizes: %s' % (len(R), last['date'], head, '; '.join(near) or 'no reading')

def main():
    d = sys.argv[1]; labels = sys.argv[2:] or ['1_typical', '2_typical', '3_typical', '1_all']
    base_s, base_f = load(d, 'base')
    out = {'version': base_s.get('version'), 'base_built_at': base_s.get('built_at'), 'draws': {}, 'base_again': None}
    ok = True; rows = []
    for lab in labels:
        try: s, f = load(d, lab)
        except Exception as e:
            out['draws'][lab] = {'error': repr(e)}; ok = False; rows.append('%s | MISSING (%r)' % (lab, e)); continue
        rd = s.get('revision_drill') or {}
        applied = bool(rd.get('active')) and all((v or {}).get('weeks_perturbed', 0) > 0 for v in (rd.get('series') or {}).values()) and len(rd.get('series') or {}) == 3
        c = {'walked_diary_identical': diary(s) == diary(base_s),
             'standing_identical': (s.get('standing') or {}) == (base_s.get('standing') or {}),
             'frozen_peaks_identical': peaks(f) == peaks(base_f),
             'drill_applied': applied}
        bt, dt = troughs(base_f), troughs(f)
        moved = [(a, b) for a, b in zip(bt, dt) if a != b] if len(bt) == len(dt) else [('count', '%d vs %d' % (len(bt), len(dt)))]
        c_ok = all(c.values()); ok = ok and c_ok
        out['draws'][lab] = {'checks': c, 'troughs_moved': moved, 'pass': c_ok}
        rows.append('%s | diary %s | standing %s | peaks %s | drill applied %s | troughs moved %d %s' % (lab, c['walked_diary_identical'], c['standing_identical'], c['frozen_peaks_identical'], applied, len(moved), moved))
    # the base again: the drill leaves nothing behind
    try:
        s2, f2 = load(d, 'base_again')
        # 1281 (5 Dec 2026): THE CLOCK IS NOT A DIFFERENCE, AT ANY DEPTH. The ender's block (E22, ported 9 November) carries its own
        # 'built' time, one level down, so the two bases differed in 'ender' by the minutes between them and the drill of
        # 1 December failed with every draw clean. 'built' and 'built_at' are left out wherever they are; a failure names the fields.
        def _nc(x):
            if isinstance(x, dict): return {k: _nc(v) for k, v in x.items() if k not in ('built', 'built_at')}
            if isinstance(x, list): return [_nc(v) for v in x]
            return x
        def _fields(a, b, pre=''):
            if isinstance(a, dict) and isinstance(b, dict):
                return [f for k in sorted(set(a) | set(b)) for f in _fields(a.get(k), b.get(k), pre + '.' + str(k))]
            return [] if json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str) else [pre.lstrip('.')]
        diff = [f for k in set(base_s) | set(s2) if k not in ('built', 'built_at') for f in _fields(_nc(base_s.get(k)), _nc(s2.get(k)), k)]
        same_frozen = json.dumps(base_f, sort_keys=True) == json.dumps(f2, sort_keys=True)
        out['base_again'] = {'keys_differing': sorted(diff), 'frozen_identical': same_frozen, 'pass': not diff and same_frozen}
        ok = ok and not diff and same_frozen
        rows.append('base again | keys differing %s | frozen identical %s' % (sorted(diff), same_frozen))
    except Exception as e:
        out['base_again'] = {'error': repr(e)}; ok = False; rows.append('base again | MISSING (%r)' % (e,))
    out['verdict'] = 'PASS' if ok else 'FAIL'
    n_draw = sum(1 for v in out['draws'].values() if v.get('pass'))
    moved = ['%s:%d' % (k, len(v.get('troughs_moved') or [])) for k, v in out['draws'].items() if 'checks' in v]
    print('Revision drill: %s (%s; %d of %d draws clean: peaks, diary and standing unmoved; frozen troughs moved %s)' % (out['verdict'], base_s.get('version'), n_draw, len(labels), ' '.join(moved)))
    for r in rows: print('  ' + r)
    try: print('  ' + routes_line())   # 1276: reported, never part of the verdict
    except Exception as e: print('  disturbance routes | not read (%r)' % (e,))
    os.makedirs(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out'), exist_ok=True)
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out', 'drill_check.json'), 'w'), indent=1)

if __name__ == '__main__':
    main()
