"""1243 (Anthony, 29 Nov 2026: State calls may change with each release; everything called as fast as possible; the chronology and the stress
map agree 100%; "go" to the chronology with the certain caller on top).

The real-time State caller (state_real_time_caller_1238.py, RECORD-1239) keeps a ledger of live calls. This module hands the chronology's
builder the States with a live call, so the builder can open a period for a State the caller has called and the chronology does not show
yet. The period is then graded and classed by the chronology's own rule, written to the same two files every page reads, and so shown the
same way on the State page and the stress map. At a later release the chronology either holds a period of its own there (the called
period is then no longer added) or the call ends and the period is gone. No AI."""
import os, json
import pandas as pd

def live_calls(collection):
    """{State: first month of the call} from the caller's last summary; {} when there is none. LT_TEST_CALLS (ST:YYYY-MM,...) replaces it in a test run."""
    t = os.environ.get('LT_TEST_CALLS', '').strip()
    if t: return {x.split(':')[0]: x.split(':')[1] for x in t.split(',') if ':' in x}
    f = os.path.join(collection, 'out', 'state_real_time_caller_1243.json')
    if not os.path.exists(f): return {}
    try: S = json.load(open(f))['states']
    except Exception as e: print('state_calls_1243: summary not read (%r); no called period added' % (e,)); return {}
    return {st: v['since'] for st, v in S.items() if v.get('level') in ('disturbance call', 'recession call') and v.get('since')}

def called_peak(since, last):
    """A call made at month-end M rests on the State's data through M - 1: the period's first month is M - 1, or the chronology's last month
    if that is earlier; its peak is the month before (a period is shown from the month after its peak)."""
    first = min(pd.Timestamp(since + '-01') - pd.DateOffset(months=1), last)
    return first - pd.DateOffset(months=1)
