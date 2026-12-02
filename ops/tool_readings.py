"""THE READING OF EVERY TOOL THE DETECTOR'S STATE DOES NOT CARRY (1264, 2 December 2026; Anthony, 1 December: the phone hears "if a tool
has changed its reading"). ops/notify.py reads the recession indicator, the standing and the forecaster from their own files. This
reads the other two from what the site publishes:
  the State chronology   each State's standing (in a recession or disturbance, since when, its class) and whether its signal is on,
                         from the page's own data (state-onset/index.html, const ALL)
  the disturbance tool   whether the disturbance indicator is on, its confirmed start and end, and the newest episode's status,
                         from workspace/s2/disturbance/out/chronology.json
The stress map colours each State by the same damage grade as the State chronology, so a change there is a change here.
changes(old, new) gives one short line for each reading that differs. No AI."""
import os, re, json


def read(site, workspace):
    out = {'states': {}, 'disturbance': {}}
    try:
        h = open(os.path.join(site, 'state-onset', 'index.html'), errors='replace').read()
        i = h.index('const ALL = ') + len('const ALL = '); A, _ = json.JSONDecoder().raw_decode(h[i:])
        for st, a in A.items():
            n = a.get('now') or {}
            out['states'][st] = {'name': a.get('name', st), 'in': bool(n.get('in')), 'since': n.get('since'), 'class': n.get('class'), 'signal': bool(a.get('signal_on'))}
    except Exception as e:
        out['states_error'] = '%s: %s' % (type(e).__name__, str(e)[:80])
    try:
        c = json.load(open(os.path.join(workspace, 's2', 'disturbance', 'out', 'chronology.json')))
        s = (c.get('indicator') or {}).get('state') or {}; ep = (c.get('episodes') or [{}])[-1]
        out['disturbance'] = {'on': s.get('on'), 'start_confirmed': s.get('start_confirmed'), 'end_confirmed': s.get('end_confirmed'),
                              'episodes': len(c.get('episodes') or []), 'last_peak': ep.get('peak'), 'last_trough': ep.get('trough'), 'last_status': ep.get('status')}
    except Exception as e:
        out['disturbance_error'] = '%s: %s' % (type(e).__name__, str(e)[:80])
    return out


def changes(old, new):
    L = []
    so, sn = (old or {}).get('states') or {}, (new or {}).get('states') or {}
    if so and sn:
        ent, left, sig, other = [], [], [], []
        for st in sorted(sn):
            a, b = so.get(st), sn[st]
            if not a: continue
            if b['in'] and not a['in']: ent.append('%s (%s)' % (b['name'], b.get('class') or 'since %s' % b.get('since')))
            elif a['in'] and not b['in']: left.append(b['name'])
            elif b['in'] and (a.get('class'), a.get('since')) != (b.get('class'), b.get('since')): other.append('%s: %s → %s' % (b['name'], a.get('class'), b.get('class')))
            if b['signal'] != a['signal']: sig.append('%s %s' % (b['name'], 'on' if b['signal'] else 'off'))
        if ent: L.append('State chronology, entered: ' + ', '.join(ent[:8]) + (' and %d more' % (len(ent) - 8) if len(ent) > 8 else ''))
        if left: L.append('State chronology, ended: ' + ', '.join(left[:8]) + (' and %d more' % (len(left) - 8) if len(left) > 8 else ''))
        if other: L.append('State chronology, changed: ' + '; '.join(other[:5]))
        if sig: L.append('State signal: ' + ', '.join(sig[:10]) + (' and %d more' % (len(sig) - 10) if len(sig) > 10 else ''))
    do, dn = (old or {}).get('disturbance') or {}, (new or {}).get('disturbance') or {}
    if do and dn:
        if do.get('on') != dn.get('on'): L.append('Disturbance indicator: %s → %s' % ('on' if do.get('on') else 'off', 'on' if dn.get('on') else 'off'))
        for k, what in (('start_confirmed', 'start confirmed'), ('end_confirmed', 'end confirmed'), ('last_status', 'newest episode'), ('episodes', 'episodes')):
            if do.get(k) != dn.get(k): L.append('Disturbance chronology, %s: %s → %s' % (what, do.get(k), dn.get(k)))
    return L


if __name__ == '__main__':
    # python3 ops/tool_readings.py --diff     in a run, after the publish and before the run's commit: the readings as published
    # against ops/state/tool_readings.json (what was last told); the differences go to ops/out/tool_changes.json for ops/notify.py
    # and the state file is brought up to date, so the run's own commit carries it and a change is told once.
    import sys
    OPS = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(OPS)
    try: TOOL = json.load(open(os.path.join(OPS, 'tool.json')))
    except Exception: TOOL = {}
    site = os.path.join(ROOT, TOOL.get('site_public', 'data/105_bristow_hall_system_2026-09-08/site/public'))
    ws = os.path.join(ROOT, TOOL.get('workspace', 'data/105_bristow_hall_system_2026-09-08/workspace'))
    new = read(site, ws)
    if '--diff' not in sys.argv: print(json.dumps(new, indent=1)[:1500]); sys.exit(0)
    sp = os.path.join(OPS, 'state', 'tool_readings.json'); op = os.path.join(OPS, 'out', 'tool_changes.json')
    try: old = json.load(open(sp))
    except Exception: old = None
    L = changes(old, new)
    os.makedirs(os.path.dirname(op), exist_ok=True); json.dump({'lines': L}, open(op, 'w'), indent=1)
    if (L or not old) and new.get('states') and new.get('disturbance'):
        os.makedirs(os.path.dirname(sp), exist_ok=True); json.dump(new, open(sp, 'w'), indent=0, sort_keys=True)
    print('tool readings: %d States, %d in a period; disturbance indicator %s; %d change(s)%s' % (
        len(new.get('states') or {}), sum(1 for v in (new.get('states') or {}).values() if v['in']), 'on' if (new.get('disturbance') or {}).get('on') else 'off',
        len(L), (': ' + '; '.join(L)) if L else ''))
