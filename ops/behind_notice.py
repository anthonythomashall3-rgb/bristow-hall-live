#!/usr/bin/env python3
"""A FIGURE BEHIND ITS SOURCE IS TOLD ONCE (1289g, 23 Dec 2026; no AI).

Since 1289g the source gate publishes a page whose figure is right but older than its source instead of holding it
(s2/source_gate.py, behind_failures). This reads the gate's report and tells the phone, through s2/alert.sh, when the set of figures
that are behind is new, and again only if the same set is still behind 24 hours later. Nothing behind: the note is cleared, so the
next one is told at once. The note is ops/state/behind_seen.json, saved with the run's other state files. Never fails its caller.
    python3 ops/behind_notice.py --report <source_gate_report.json> [--dry]"""
import argparse, json, os, subprocess, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEN = os.path.join(ROOT, 'ops', 'state', 'behind_seen.json')
ALERT = os.path.join(ROOT, 'data', '105_bristow_hall_system_2026-09-08', 'workspace', 's2', 'alert.sh')
AGAIN_H = 24


def decide(rows, seen, now):
    """(message or None, the note to keep or None to clear)"""
    if not rows: return None, None
    key = sorted('%s|%s|%s' % (r.get('page'), r.get('label'), r.get('expected')) for r in rows)
    if seen and seen.get('key') == key and now - float(seen.get('told') or 0) < AGAIN_H * 3600: return None, seen
    pages = sorted({str(r.get('page')) for r in rows}); r0 = rows[0]
    why = str(r0.get('detail') or '').replace('BEHIND ITS SOURCE (published, not held): ', '').replace('AHEAD OF FRED (published, not held): ', '')[:140]
    msg = ('%d figure(s) on %s differ in period from the source the check reads (behind it, or a release FRED has not posted yet). Nothing is held: every page is published as built. First: %s - %s'
           % (len(rows), ', '.join(pages)[:80], str(r0.get('label'))[:60], why))
    return msg, dict(what='the figures the source gate last reported as behind their source, and when the phone was told (ops/behind_notice.py)',
                     key=key, told=now, told_utc=time.strftime('%Y-%m-%d %H:%M', time.gmtime(now)))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--report', required=True); ap.add_argument('--dry', action='store_true'); a = ap.parse_args()
    try:
        rep = json.load(open(a.report)); rows = (rep.get('behind_failures') or []) + (rep.get('ahead_unconfirmed') or [])   # 1289i: and a release FRED has not posted yet
        try: seen = json.load(open(SEEN))
        except Exception: seen = None
        msg, keep = decide(rows, seen, time.time())
        if msg:
            print('behind notice:', msg)
            if not a.dry: subprocess.run(['bash', ALERT, 'BEHIND ITS SOURCE', msg], timeout=90)
        else:
            print('behind notice: %s' % ('nothing is behind its source' if not rows else '%d figure(s) behind, already told' % len(rows)))
        if not a.dry:
            if keep is None:
                if os.path.exists(SEEN): os.remove(SEEN)
            elif keep is not seen:
                os.makedirs(os.path.dirname(SEEN), exist_ok=True); json.dump(keep, open(SEEN, 'w'), indent=1)
    except Exception as e:
        print('behind notice: not made (%s: %s)' % (type(e).__name__, e))
    return 0


if __name__ == '__main__':
    sys.exit(main())
