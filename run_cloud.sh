#!/bin/bash
# The update, the build and the site, run anywhere.
#
# The rule's chain has the collection's path written into it in many places, as ~/Projects/Onset Detector Data or
# ~/mnt/Onset Detector Data. Rather than edit dozens of files and risk changing what the rule reads, the runner
# puts the bundle where the chain already looks: one symlink, and every hardcoded path resolves.
#
# The Mac's bhs_run.sh also deploys with wrangler and writes the forward ledger; this does neither. Publishing here
# is committing the built site, which Cloudflare Pages picks up, so no Cloudflare credential lives in a runner.
set -euo pipefail
export PYTHONUNBUFFERED=1   # 818: a run stopped at the limit still shows every line it printed (block-buffered pipes lost them on 21 Oct)
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/Projects" "$HOME/mnt"
ln -sfn "$HERE/data" "$HOME/Projects/Onset Detector Data"
ln -sfn "$HERE/data" "$HOME/mnt/Onset Detector Data"
# Directories the update WRITES to. They are not in the freeze, which lists what the rule READS, so the bundle
# does not carry them and the first cloud run died on a missing one. Created here rather than committed, because
# an empty directory is not something git can carry anyway.
for d in 25_fred_daily_weekly/fred_weekly 25_fred_daily_weekly/fred_daily \
         24_bristow_rule_lab/workspace/lab/data/fred_weekly 24_bristow_rule_lab/workspace/lab/rt/vint \
         186_realtime_channels_2026-09-15/data 186_realtime_channels_2026-09-15/data_highfreq \
         186_realtime_channels_2026-09-15/vintages 45_dol_first_prints_2026-09 \
         109_home_tiles_2026-09-11 191_standing_collector_2026-09-16/warehouse; do
  mkdir -p "$HERE/data/$d"
done

cd "$HERE/data/105_bristow_hall_system_2026-09-08/workspace"
mkdir -p out cache cache/surveys cache/closers ../live ../site/public
# THE GATE'S REFERENCE (20 September 2026, site-UI chat; collection 274). s2/deploy_gate.py decides by comparing this
# build with the state LAST PUBLISHED, which it reads from cache/last_deployed_state.json - a file only the Mac's
# bhs_run.sh ever wrote. On this runner it was whatever copy the bundle carried (v3.56, built 18 September), so from
# v3.57 every run read "standing changed" and a failed page check could never hold a build: the gate was off without
# saying so. The state this runner last published is the one the previous run committed, ../site/public/bhs_state.json,
# read here before this run's build replaces it - the same file, for the same reason, as the call alert below.
[ -f ../site/public/bhs_state.json ] && cp ../site/public/bhs_state.json cache/last_deployed_state.json || true
MODE="${BHS_MODE:-full}"    # full | build | site (20 September 2026; Anthony: "make these processes as fast as possible")
# 1167 (24 Nov 2026): tests of the faster build, on a test branch only (update.yml passes OPS_SIMULATE off main alone): memo_cold - the closers
# computed from an empty store, one after another; memo_cold_warm - from an empty store with the warmers; serial_build - the starter, the
# ender and the build one after another (as before 1167). Each writes the same files, so two runs are compared file for file.
case "${OPS_SIMULATE:-}" in
  memo_cold)      export BHS_MEMO_DIR="cache/closers_cold_${GITHUB_RUN_ID:-local}" BHS_MEMO_WARM=0 ;;
  memo_cold_warm) export BHS_MEMO_DIR="cache/closers_cold_${GITHUB_RUN_ID:-local}" BHS_MEMO_WARM=1 ;;
  serial_build)   export BHS_SERIAL_BUILD=1 BHS_MEMO_WARM=0 ;;
  profile_build)  export BHS_PROFILE=1 BHS_MEMO_DIR="cache/closers_cold_${GITHUB_RUN_ID:-local}" BHS_MEMO_WARM=0 ;;   # bhs_build.py under cProfile from an empty store (out/bhs_build.prof)
esac
# THE RELEASE CALENDAR, ONCE A MONTH (21 September 2026, collection 278). bhs_calendar_fetch.py reads FRED's calendars for
# the jobs report, JOLTS, housing starts and the weekly claims. The Mac ran it at the first run of each month and this
# runner never did, so the cloud went by the calendar the bundle carried (fetched 14 September) and the usual-timing
# guesses beyond it. The mark is committed with the data, so this runs once a month; a failure leaves the calendar in hand.
# EVERY DAY, NOT EVERY MONTH (22 September 2026, collection 306; Anthony: "always know when the next data is available/
# coming so it automatically updates the schedule"). An agency that moves a release (the autumn 2025 shutdown moved a
# season of them) is on FRED's calendar within a day, and a month was too long to find out. Four calls to FRED, once a day.
MARK="cache/calendar_fetched_on"
# v3.73 (23 September 2026, collection 333): the grade reads GDP and GDPNow; a schedule without their rows is re-fetched today whatever the mark says
grep -q "^GDPC1," cache/release_schedule.csv 2>/dev/null || rm -f "$MARK"
# C1021 (1022): the G.17 (INDPRO, release 13) is on the schedule; a schedule without its rows is re-fetched today
grep -q "^INDPRO," cache/release_schedule.csv 2>/dev/null || rm -f "$MARK"
if [ "$MODE" != "site" ] && [ "$(cat "$MARK" 2>/dev/null)" != "$(date +%F)" ]; then
  if python3 bhs_calendar_fetch.py > out/calendar_fetch.out 2>&1; then date +%F > "$MARK"; echo "calendar: $(head -1 out/calendar_fetch.out)"
  else echo "calendar fetch failed; the calendar in hand stands: $(tail -1 out/calendar_fetch.out)"; fi
fi
if [ "$MODE" = "site" ]; then
  # re-render the pages from the state the previous run committed; nothing is fetched or built
  cp ../site/public/bhs_state.json out/bhs_state.json
  echo "site mode: pages re-rendered from the committed state built $(python3 -c "import json;print(json.load(open('out/bhs_state.json'))['built_at'])")"
else
  if [ "$MODE" = "full" ]; then python3 bhs_update.py --no-build; else echo "build mode: no update; the data as committed"; fi
  # C1021 (1022, 8 November 2026; Anthony: "all auto-updating functions of v3.76 starter are removed and replaced with C1021"):
  # the v3.76 starter's pre-build jobs (s2/backstop.py as an opener, s2/activity_opener.py, s2/state_breadth.py) no longer run.
  # THE C1021 STARTER (s2/c1021.py): the pillars, the calls and today's reading from first prints and vintages, before the build.
  # It MUST succeed: a starter that cannot read its inputs stops the run rather than publish a page without the alarm.
  # v3.73 (23 September 2026, collection 333; collection 331): the committee watch, once a day; a dating the chronology file lacks raises a flag, moves nothing; never fails the run
  # (1167: before the starter now; it reads and writes nothing the starter, the ender or the build's walk uses)
  if [ "$(cat cache/chronology_watch_on 2>/dev/null)" != "$(date +%F)" ]; then python3 s2/chronology_watch.py && date +%F > cache/chronology_watch_on || true; fi
  # 1116g (17 November 2026): FRED's release calendar is asked before the build as well (the detector's next G.17 day reads it)
  # (1167: before the starter now, so the build that starts beside it reads this run's calendar; a release slot's run asked it before the release,
  # and that ask is waited for first, at most 60 s, so the two never write the cache at once)
  if [ -n "${RUNNER_TEMP:-}" ] && [ -f "$RUNNER_TEMP/pre_calendar.pid" ]; then
    PC=$(cat "$RUNNER_TEMP/pre_calendar.pid"); for i in $(seq 1 600); do kill -0 "$PC" 2>/dev/null || break; sleep 0.1; done
    tail -2 "$RUNNER_TEMP/pre_calendar.log" 2>/dev/null || true
  fi
  python3 "$HERE/ops/calendar_refresh.py" && CAL_ASKED=$(date +%s) || true
  # 1265 (2 Dec 2026; Anthony: "as close to the minute as possible"): THE DISTURBANCE SERIES ARE DOWNLOADED BESIDE THE STARTER AND THE ENDER,
  # not after the build. s2/disturbance/fred_refresh.py reads six FRED series (no key: it cannot crowd the keyed readers) into a
  # temporary folder and moves them into place whole; nothing the starter, the ender or bhs_build.py reads. It took 4 s between the
  # build and the pages (run 46511570675); it is waited for at the place it used to run.
  FR_LOG="${RUNNER_TEMP:-$PWD/out}/fred_refresh.log"; FR_RC="${RUNNER_TEMP:-$PWD/out}/fred_refresh.rc"; rm -f "$FR_RC"
  ( rc=0; python3 s2/disturbance/fred_refresh.py > "$FR_LOG" 2>&1 || rc=$?; echo "$rc" > "$FR_RC" ) &
  FR_PID=$!
  # E22 (1031, 9 November 2026; Anthony: "lets port e22"): THE ENDER (s2/e22.py) after the starter: C1021's opens, E22's closes, the closing reading.
  # If it fails, the run does NOT stop (1031b, 9 Nov 2026: the starter's alarm must keep publishing): the alert goes out on every channel,
  # the ender's last state (out/e22_state.json, committed by the last good run) stands, and the watchdog reports 'ENDER DID NOT RUN' each run
  # until it runs; with no last state at all the run stops.
  # 1167 (24 Nov 2026; Anthony: "under 3 minutes of data releases"): THE BUILD BESIDE THE STARTER AND THE ENDER. bhs_build.py spends its first
  # 30 to 100 s on the v3.76 walk's closers, which read none of the starter's or the ender's files; it now starts with them and waits, before it
  # reads out/c1021_state.json, until both have finished (BHS_STARTER_DONE_FILE: "0" when the starter succeeded and the ender's state stands).
  # A starter that fails stops the run as before, and the build never reads a state this run did not make. BHS_SERIAL_BUILD=1: one after another.
  TMPD="${RUNNER_TEMP:-$PWD/out}"; DONE_F="$TMPD/.starter_ender_done"; BLOG="$TMPD/bhs_build.log"; rm -f "$DONE_F" "$DONE_F.tmp"   # the runner's own temp: nothing committed
  done_mark() { echo "$1" > "$DONE_F.tmp" && mv -f "$DONE_F.tmp" "$DONE_F"; }
  if [ "${BHS_SERIAL_BUILD:-0}" != "1" ] && grep -q BHS_STARTER_DONE_FILE bhs_build.py; then
    if [ "${BHS_PROFILE:-0}" = "1" ]; then BPY="-m cProfile -o out/bhs_build.prof"; else BPY=""; fi
    [ "${OPS_SIMULATE:-}" = "profile_warm" ] && BPY="-m cProfile -o out/bhs_build.prof"   # 1266 TEMPORARY: the build as it runs, memo store warm
    BHS_STARTER_DONE_FILE="$DONE_F" python3 $BPY bhs_build.py > "$BLOG" 2>&1 &
    BUILD_PID=$!
    end_build() { BRC=0; wait "$BUILD_PID" || BRC=$?; cat "$BLOG"; rm -f "$DONE_F"; return $BRC; }
    if [ "${OPS_SIMULATE:-}" = "compare_se" ]; then   # 1266 TEMPORARY (this branch only): the old starter and ender against the new, file for file
      for S in c1021 e22; do
        T0=$(date +%s.%N); python3 s2/${S}_old_1266.py > out/${S}_old.run 2>&1; echo "COMPARE $S old: exit $? in $(python3 -c "print(round($(date +%s.%N)-$T0,1))") s"
        mkdir -p /tmp/cmp_old_$S; cp -r out /tmp/cmp_old_$S/; cp -r cache/c1021 /tmp/cmp_old_$S/ 2>/dev/null; cp -r cache/e22 /tmp/cmp_old_$S/ 2>/dev/null
        T0=$(date +%s.%N); python3 s2/$S.py > out/${S}_new.run 2>&1; echo "COMPARE $S new: exit $? in $(python3 -c "print(round($(date +%s.%N)-$T0,1))") s"
        python3 - "$S" <<'CMP'
import sys,os,json,hashlib,re
S=sys.argv[1]; old='/tmp/cmp_old_'+S; diff=[]; n=0
def norm(p):
    b=open(p,'rb').read()
    if p.endswith('.json'):
        try:
            j=json.loads(b)
            def strip(x):
                if isinstance(x,dict): return {k:strip(v) for k,v in x.items() if k not in ('built','built_at','ran','run_at','now','elapsed','seconds','log','fetched')}
                if isinstance(x,list): return [strip(v) for v in x]
                return x
            return json.dumps(strip(j),sort_keys=True).encode()
        except Exception: pass
    return b
for sub,cur in (('out','out'),('c1021','cache/c1021'),('e22','cache/e22')):
    for d,_,fs in os.walk(os.path.join(old,sub)):
        for f in fs:
            if f.endswith(('.run','.prof','.profrun','.out','.log')): continue
            a=os.path.join(d,f); b=os.path.join(cur,os.path.relpath(a,os.path.join(old,sub)))
            if not os.path.exists(b): diff.append('missing '+b); continue
            n+=1
            if norm(a)!=norm(b): diff.append('DIFFERS '+b)
print('COMPARE %s: %d files compared, %d differ %s'%(S,n,len(diff),diff[:12]))
CMP
      done
    fi
    if ! python3 s2/c1021.py; then done_mark starter-failed; end_build || true; echo 'C1021: the starter failed - the run stops'; exit 1; fi
    if ! python3 s2/e22.py; then
      bash s2/alert.sh 'ENDER FAILED' "s2/e22.py failed on run ${GITHUB_RUN_ID:-local}; the ender's last state stands ($(python3 -c "import json;print(json.load(open('out/e22_state.json')).get('today'))" 2>/dev/null || echo none))" || true
      if ! { test -f out/e22_state.json && test -f cache/e22/closing_daily.csv; }; then done_mark ender-failed-no-state; end_build || true; echo 'E22: no last state to stand on - the run stops'; exit 1; fi
    fi
    done_mark 0
    end_build
    if [ "${OPS_SIMULATE:-}" = "profile_warm" ]; then cat out/bhs_build_timing.txt | sed 's/^/BPROF timing | /'; python3 -c "import pstats;pstats.Stats('out/bhs_build.prof').sort_stats('cumulative').print_stats(70)" | grep -v "^$" | cut -c1-200 | sed 's/^/BPROF | /'; python3 -c "import pstats;pstats.Stats('out/bhs_build.prof').sort_stats('tottime').print_stats(25)" | grep -v "^$" | cut -c1-200 | sed 's/^/BPROF tot | /'; fi
  else
    python3 s2/c1021.py
    if ! python3 s2/e22.py; then
      bash s2/alert.sh 'ENDER FAILED' "s2/e22.py failed on run ${GITHUB_RUN_ID:-local}; the ender's last state stands ($(python3 -c "import json;print(json.load(open('out/e22_state.json')).get('today'))" 2>/dev/null || echo none))" || true
      test -f out/e22_state.json && test -f cache/e22/closing_daily.csv || { echo 'E22: no last state to stand on - the run stops'; exit 1; }
    fi
    python3 bhs_build.py
  fi
  # 818 (22 October 2026): a run through a FRED outage publishes what it has and says so in the state; the Worker reads
  # refresh_incomplete from run_slots.json and starts the next try itself (every 30 minutes) until a run refreshes in full
  python3 - <<'INCOMPLETE' || true
import json, os
p='out/bhs_state.json'; st=json.load(open(p)); fu='cache/fred_unreachable.json'
if os.path.exists(fu):
    st['refresh_incomplete']=json.load(open(fu)); print('REFRESH INCOMPLETE:', st['refresh_incomplete'].get('fred'), st['refresh_incomplete'].get('why'), len(st['refresh_incomplete'].get('series_not_refreshed') or []), 'series stand as on file')
else: st.pop('refresh_incomplete', None)
json.dump(st, open(p,'w'))
INCOMPLETE
fi
# THE TIME MACHINE'S VINTAGES, IN THIS RUN'S DEPLOY (22 November 2026, collection 1162; Anthony: "automatically live updating with the most current
# vintage forever and always and as fast as it possibly can be"). Until today /time-machine/ took its vintages only after the run, from
# time-machine.yml, and a second deploy (8 to 12 minutes later), and a release waited for FRED's post (the jobs report 9:24 to 10:43 AM ET).
# Now, in every run and mode: (1) --fast, no FRED call: the release-day vintage the update has just written into its vintage tables (the
# publisher's own first print, checked against FRED's vintage when FRED posts) and, on a CPI day, the BLS's unadjusted index; (2) every
# vintage from ALFRED, in the background while the pages are built, waited for before the run ends. Each file is written whole or not at
# all; a failure leaves the held files; never fails the run.
python3 s2/time_machine/tm_build.py --fast || echo "time machine fast: failed; the held files stand"
( rc=0; timeout 170 python3 s2/time_machine/tm_build.py > out/tm_build.out 2>&1 || rc=$?; echo "time machine pull: exit $rc" >> out/tm_build.out ) &
TM_PULL=$!
trap 'kill "$TM_PULL" 2>/dev/null || true' EXIT     # a run that stops early leaves no pull writing behind it
# THE CALL ALERT (20 September 2026, collection 257; ask 42): a build whose standing differs from the LAST PUBLISHED state
# (../site/public/bhs_state.json, committed by the previous run) is the event the system exists for; alerted here, on every
# channel, before the gate or the deploy can hold it. BHS_DRILL=yes sends a fire-drill alert through the same path.
[ "$MODE" = "site" ] || python3 - <<'STANDING' || true
import json, os, subprocess
new = json.load(open('out/bhs_state.json')).get('standing') or {}
old = {}
for cand in ('../site/public/bhs_state.json', '../bhs_state.json'):
    try: old = json.load(open(cand)).get('standing') or {}; break
    except Exception: continue
if old and (new.get('state'), new.get('since')) != (old.get('state'), old.get('since')):   # v3.64: the state and its day, not the dict (the branch names changed its keys)
    msg = "THE RULE'S STANDING CHANGED: %s since %s (%s) -> %s since %s (%s), dated %s. Built %s." % (old.get('state'), old.get('since'), old.get('branch') or old.get('leg'), new.get('state'), new.get('since'), new.get('branch') or new.get('leg'), new.get('dated'), json.load(open('out/bhs_state.json')).get('built_at'))
    print(msg); subprocess.run(['bash', 's2/alert.sh', 'THE RULE CALLED' if new.get('state') == 'open' else 'THE RULE CLOSED', msg], timeout=90)
else: print('standing unchanged:', new)
STANDING
# v3.59 (20 September 2026): the leg-proposal alert (257 part 2) is gone with the leg tier; the call alert above stands.
if [ "${BHS_DRILL:-no}" = "yes" ]; then bash s2/alert.sh "FIRE DRILL" "A drill from the cloud runner (run ${GITHUB_RUN_ID:-local}, $(date -u +%FT%TZ)): the call-alert path works if this reached the phone and a GitHub issue."; fi
# The build writes the state to out/. The site reads it from ../site/. On the Mac, bhs_run.sh copies between the
# two, and this runner did not: the first green cloud run rebuilt everything and then published the stale copy
# the bundle happened to carry. A run that succeeds while publishing yesterday is worse than one that fails.
cp out/bhs_state.json ../site/bhs_state.json
cp out/bhs_state.json ../bhs_state.json
# 1141 (17 November 2026; Anthony: "ensure that we fix the issue and that this never happens again"): the disturbance chronology's six
# FRED series are downloaded BEFORE the site build, so the data page shows this run's read, not the last run's (three updates were held
# on 17 Nov by a revision the data page could never catch up with: s2/disturbance/fred_refresh.py). The chronology step below then uses
# these same files. If the download fails the old files stand and the chronology step downloads as before. Never fails the run.
if [ -n "${FR_PID:-}" ]; then
  wait "$FR_PID" 2>/dev/null || true; cat "$FR_LOG" 2>/dev/null || true
  if [ "$(cat "$FR_RC" 2>/dev/null)" = "0" ]; then export BHS_DIST_FRED_READY=1; else export BHS_DIST_FRED_READY=0; fi
elif python3 s2/disturbance/fred_refresh.py; then export BHS_DIST_FRED_READY=1; else export BHS_DIST_FRED_READY=0; fi
# 1116g (17 November 2026; Anthony: "Check ntfy and fix the issue"): FRED's release calendar is asked BEFORE the site build too, so the
# pages' "next published" days are this run's (FRED listed the G.17 annual revision of 24 Nov in the afternoon; the pages said 16 Dec and
# the gate held the 4:20 PM update twice). Never fails the run.
# 1265 (2 Dec 2026): asked once a run. The ask before the build (above) is seconds old in a full run; a second ask of the same 20
# releases cost 3.4 s for "none changed". It is asked again only when the first did not succeed or is more than two minutes old.
if [ -n "${CAL_ASKED:-}" ] && [ $(( $(date +%s) - CAL_ASKED )) -lt 120 ]; then echo "release calendar asked $(( $(date +%s) - CAL_ASKED )) s ago in this run: not asked again"
else python3 "$HERE/ops/calendar_refresh.py" || true; fi
# THE BACKSTOP TIER (20 September 2026, collection 249): three outside zero-false-alarm rules run as a SHADOW tier beside
# the rule - they never open, move or close an episode. Writes out/backstop_state.json and site/public/detector/backstop.json. A
# failure here never fails the run. 1052 speed (19 Nov 2026): run BEFORE the site build - the data page's backstop rows read
# out/backstop_state.json, and run after it they showed the last run's week (the ETA 539 week of 14 Nov was held by the gate:
# "shows 2026-10-31 but 2026-11-07 was published", update run 44621366959, whose own backstop had read 2026-11-07).
[ "$MODE" = "site" ] || python3 s2/backstop.py || true
# 1167: Tool 4's inputs, fetched beside the build (update.yml), are in before the pages that show them are written
if [ -n "${RUNNER_TEMP:-}" ] && [ -f "$RUNNER_TEMP/tool4_prefetch.pid" ]; then
  T4=$(cat "$RUNNER_TEMP/tool4_prefetch.pid"); for i in $(seq 1 900); do kill -0 "$T4" 2>/dev/null || break; sleep 0.1; done
  tail -3 "$RUNNER_TEMP/tool4_prefetch.log" 2>/dev/null || true
fi
# ONE NUMBER (24 November 2026, collection 1167; Anthony: recessions and disturbances "graded the same way", line 2.00): the register is dated
# first, on the same FRED read as the data page, so the indicator's recession grades and the line inside them are the register's (one rule)
if [ "${BHS_DIST_FRED_READY:-0}" = 1 ]; then python3 s2/disturbance/disturbance_chronology.py --data s2/disturbance/out/fred_latest --out s2/disturbance/out > out/register_first.out 2>&1 || echo "register first: failed; the last register stands"; fi
python3 s2/one_scale.py indicator || true
python3 bhs_site.py
# THE NATIONAL DISTURBANCE CHRONOLOGY (9 November 2026; Anthony: "make the disturbance indicator autoupdating forever"):
# re-dates every disturbance from current FRED data by the fixed rule and writes /disturbance/ over the stub bhs_site.py
# has just written; on any failure it puts the last good page back. Never fails the run. Research home:
# ~/Projects/Disturbance Indicator Data/10_chronology_site.
python3 s2/disturbance/disturbance_site.py || true
# THE TIME MACHINE (16 November 2026, collection 1137): the recessions and disturbances drawn above its timeline, from the chronology just re-dated; never fails the run
python3 s2/time_machine/tm_bands.py || true
# THE STATE RECESSION CHRONOLOGY AND DAMAGE GRADE (14 November 2026; Anthony: "publish to the live site"): writes the page
# built in collection 1032 (s2/state_onset/page.html) over the stub bhs_site.py writes at /state-onset/; never fails the run
python3 s2/state_onset/state_onset_site.py || true
# THE NATIONAL STRESS MAP (15 November 2026; Anthony: "ENSURE THAT EVERYTHING IS LIVE UPDATING"): writes the page built in collection 1052
# (s2/stress_map/page.html, committed by the Mac job com.bristowhall.stressmap1052 after its checks pass) over the stub bhs_site.py writes at /stress-map/; never fails the run
python3 s2/stress_map/stress_map_site.py || true
# ONE NUMBER (24 November 2026, collection 1167; was the one scale of 1140): the State page and the stress map, built by code outside this
# repository, are placed on one number (the grade is the damage; a month of a recession period never below 2.00) (s2/one_scale.py);
# a page that cannot be converted keeps its last converted copy; never fails the run
python3 s2/one_scale.py pages || true
# THE RUN SLOTS (21 September 2026, collection 278): the release times at which the Cloudflare Worker and the Mac start the
# next runs, published with the site (site/public/run_slots.json); never fails the run
python3 s2/run_slots.py || true
# THE WATCHDOG (v3.67, 22 September 2026, collection 295): a stale channel, an opener that did not run, a late breadth month or
# an FOMC calendar about to end is alerted (s2/alert.sh), once in three days while it lasts; never fails the run
[ "$MODE" = "site" ] || python3 s2/watchdog.py || true
# collection 335 (23 September 2026; plan L5, L7, item 18): the shadow scoreboard after the tier; on the first run of a new year the expansion ledger; never fail the run
[ "$MODE" = "site" ] || python3 s2/scoreboard.py || true
[ "$MODE" = "site" ] || python3 s2/data_census.py || true   # collection 337: the data census
if [ "$MODE" != "site" ] && [ "$(cat cache/expansion_ledger_year 2>/dev/null)" != "$(date +%Y)" ]; then python3 s2/expansion_ledger.py && date +%Y > cache/expansion_ledger_year || true; fi

# and prove it: the published state must be the one this run built, not the one the bundle carried
python3 - <<'CHECK'
import json, sys
a = json.load(open('out/bhs_state.json'))['built_at']
b = json.load(open('../site/public/bhs_state.json'))['built_at']
print('built_at: built %s, published %s' % (a, b))
if a != b:
    sys.exit('the site published a state this run did not build')
CHECK
# the time machine's ALFRED pull, started above, is in before the run ends (1162). 1167: a release slot's run (BHS_RELEASE_RUN=1, set by the wait)
# gives it at most 25 s more: the release's own vintage is already in (--fast, above), and anything ALFRED posts later is taken by the
# time-machine workflow, which looks again after this run and starts a site run when ALFRED has more. Its files are written whole or not at all.
if [ "${BHS_RELEASE_RUN:-0}" = "1" ]; then
  for i in $(seq 1 250); do kill -0 "$TM_PULL" 2>/dev/null || break; sleep 0.1; done
  kill -0 "$TM_PULL" 2>/dev/null && { kill "$TM_PULL" 2>/dev/null || true; echo "time machine pull: still asking ALFRED 25 s after the build; left to the time-machine workflow" >> out/tm_build.out; }
fi
wait "$TM_PULL" 2>/dev/null || true
if grep -q "time machine pull: exit 0" out/tm_build.out 2>/dev/null; then grep -E "CHANGED|kept until|ALFRED differs|refused|time machine data" out/tm_build.out | tail -14 || true
else echo "time machine pull: did not finish; the files as --fast left them stand:"; tail -6 out/tm_build.out 2>/dev/null || true; fi
