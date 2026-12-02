#!/usr/bin/env bash
# THE CLOCK DRILL (1264, 2 December 2026; Anthony, 1 December: a drill that runs the whole build ahead of time; RECORD-1254 item 1).
# The calendar drill (ops/calendar_drill.py) asks the date rules alone. This runs THE WHOLE BUILD AND THE PAGES with the clock moved
# to the days on which builds have broken or could: the first day of each of the next three months, the first business day after
# each, New Year's Day and the day after, and the next jobs Friday. The data are the committed data (BHS_MODE=build reads no network),
# so figures look stale to the build's freshness checks and those may hold: that is expected and is not a failure. A failure is
#   - the build or the pages crash (a Python traceback, or an exit code other than 0 or 10), or
#   - the data page comes out with a blank or missing 'Next published' cell, or a tool page is missing.
# It publishes nothing and commits nothing. Needs libfaketime (apt install faketime). Output: one line a day; exit 1 on any failure.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
SITE="data/105_bristow_hall_system_2026-09-08/site/public"
DAYS=$(python3 - <<'PY'
import datetime as d
t=d.date.today(); out=set()
def wd(x):
    while x.weekday()>=5: x+=d.timedelta(days=1)
    return x
for k in range(1,4):
    n=t.year*12+t.month-1+k; f=d.date(n//12,n%12+1,1)
    b=wd(f); out|={f, b, wd(b+d.timedelta(days=1))}                    # the 1st, the first weekday, the weekday after it
    fr=f+d.timedelta(days=(4-f.weekday())%7); out|={fr}                # the month's first Friday (the jobs report)
out.add(d.date(t.year,12,31))
print(' '.join(sorted(x.isoformat() for x in out if x>t)))
PY
)
bad=0
for D in $DAYS; do
  git checkout -q -- data 2>/dev/null; git clean -fdq data 2>/dev/null
  LOG="/tmp/clock_drill_$D.log"
  # the clock must really be moved, for Python as for the shell, or the drill proves nothing
  SEEN="$(faketime "$D 10:31:00" python3 -c 'import datetime;print(datetime.date.today())' 2>/dev/null)"
  if [ "$SEEN" != "$D" ]; then echo "clock drill $D: FAIL (the clock was not moved: Python sees $SEEN)"; bad=$((bad+1)); continue; fi
  faketime "$D 10:31:00" env BHS_MODE=build TZ=America/Chicago bash run_cloud.sh > "$LOG" 2>&1; rc=$?
  tb=$(grep -c "^Traceback" "$LOG")
  cells=$(python3 - "$SITE" <<'PY'
import re,sys,os
try:
    h=open(os.path.join(sys.argv[1],'data','index.html'),errors='replace').read()
    nx=re.findall(r'<td class="num nx">(.*?)</td>',h,re.S)
    miss=[p for p in ('index.html','detector/index.html','data/index.html','forecaster/index.html','state-onset/index.html','stress-map/index.html','disturbance/index.html') if not os.path.isfile(os.path.join(sys.argv[1],p))]
    print('%d rows, %d blank, %d pages missing' % (len(nx), sum(1 for x in nx if 'class="na"' in x or not re.sub(r'<[^>]+>','',x).strip()), len(miss)))
except Exception as e: print('data page not read (%s)' % e)
PY
)
  ok=1
  case "$rc" in 0|10) ;; *) ok=0 ;; esac
  [ "$tb" = "0" ] || ok=0
  case "$cells" in *" 0 blank, 0 pages missing") ;; *) ok=0 ;; esac
  case "$cells" in "0 rows"*) ok=0 ;; esac
  if [ "$ok" = "1" ]; then echo "clock drill $D: pass (exit $rc; $cells)"; else echo "clock drill $D: FAIL (exit $rc; $tb traceback(s); $cells)"; grep -n -A6 "^Traceback" "$LOG" | head -24; tail -5 "$LOG"; bad=$((bad+1)); fi
done
git checkout -q -- data 2>/dev/null; git clean -fdq data 2>/dev/null
echo "clock drill: $(echo $DAYS | wc -w) days, $bad failure(s)"
[ "$bad" = "0" ]
