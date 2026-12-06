// bhr-dispatch - starts the Bristow-Hall site's update right after each data release.
// C1021 (8 November 2026, collection 1022; Anthony: "replace the old github worker that is responsible for live-updating with the
// new github worker that is for version c1021"): the slots this Worker starts are C1021's releases - weekly claims (Thursday
// 8:30), the Employment Situation (8:30), JOLTS (10:00), the G.17 (9:15), the S&P 500 close (4:00) and the month-end averages
// (FEDFUNDS, GS10, GS1 the first business day after month end; Baa read the 7th), all from /run_slots.json. The v3.76 starter's
// slots (the H.15 week, Google's day, the FOMC statement, the ETA 539 month) are gone with it.
// (v3.60, 21 September 2026, collection 278; Anthony: "MAKE SURE THAT THERE ARE NO ERRORS IN THE LIVE UPDATING FUNCTION
// ... AND THAT OUR LIVE UPDATING IS SCHEDULED ON DATA RELEASE DATES AND TIMES"; "MAKE SURE THERE ARE NEVER ANY ERRORS
// AGAIN WITH THE GITHUB AND THE AUTO UPDATING")
//
// The update is a GitHub Actions run (update.yml in anthonythomashall3-rgb/bristow-hall-live, about three minutes).
// GitHub's own scheduler could not be relied on to start it: its firings came two to four hours late on 18 and 19
// September and stopped after 19 September 17:10Z. This Worker runs every minute on Cloudflare's Cron Triggers (every five
// minutes until 25 September 2026; collection 411 - see scheduled() below).
// It reads the release slots the site publishes (/run_slots.json, written by s2/run_slots.py from the release calendar)
// and the time of the build the site carries. When a slot has passed since that build and no run is under way, it starts
// the workflow. A run that ends without bringing the site past the slot is retried after eight minutes, three starts at
// most for one slot; after that it waits for the next slot. The phone hears of a failed run and of a slot given up, each
// at most once a day. When run_slots.json cannot be read, or lists no future slot, it uses its own weekday times:
// WEEKDAY_TIMES below, New York time (08:35, 09:35, 10:20 and 16:35 since C1021; 08:35, 09:45, 10:15, 16:20 and 20:10 from collection 411). Every check writes a heartbeat (last_tick) that the
// status page shows and that every workflow run reads: if the Worker stops, the workflow says so. GitHub's own schedule is
// the second line. Nothing depends on the Mac (Anthony, 21 September 2026: "DONT RELY ON THE MAC AT ALL").
//
//
// 22 September 2026 (collection 306; Anthony: "I NEED TO KNOW IF EVERY UPDATE WORKS SUCCESSFULLY OR NOT ... I SHOULD NEVER
// GET A NOTIFICATION THAT THE AUTOMATIC UPDATING FEATURE HAS FAILED"): every run now sends its own message (ops/notify.py,
// success or failure), so this Worker no longer sends the once-a-day "the update failed". It speaks only about what a run
// cannot say itself, once per slot or per run: a run that ended without sending its message (cancelled, timed out, or
// failed before it could); a slot whose three starts all failed; a run stuck for more than 25 minutes; a slot that could
// not be started at all.
//
// Secrets (Cloudflare dashboard > Workers & Pages > bhr-dispatch > Settings > Variables and Secrets):
//   GH_TOKEN     a fine-grained GitHub token for anthonythomashall3-rgb/bristow-hall-live, Actions: Read and write
//   NTFY_TOPIC   the phone alert topic (the site's own; set from the Mac's local.env without being shown)
// KV namespace STATE (BHR_DISPATCH_STATE): the heartbeat and which alerts were already sent.
// Opening the Worker's URL shows what it would do now and its last heartbeat; it starts nothing and never calls GitHub.

// the deployed code's version: every workflow run compares it with the repository's copy of this file, so a starter
// redeployed from an old clone is caught (22 September 2026, collection 306)
const VERSION = '2026-12-02 (bristow-hall-live; C1021 starter; queue-stall recovery; ghost runs passed; day cap 40; DOL State files watched by size; /fast.json; own start trusted 4 min; starts the capture; a held slot retried twice)';   // 1022: the starter for the C1021 version of the tool
const REPO = 'anthonythomashall3-rgb/bristow-hall-live';
const WORKFLOW = 'update.yml';
const SITE = 'https://bristowhallsystem.pages.dev';   // 1155: the site's address since 18 Nov 2026 (the old one only redirects)
const MAX_PER_SLOT = 3;                  // starts for one slot, then wait for the next slot
const MAX_PER_DAY = 40;                  // starts in one New York day. 1155 (19 Nov 2026): was 10, and 19 Nov listed 10 slots - with the retries of the held runs the cap was
                                         // used up by the afternoon and the 8:20 PM slot (the S&P 500 official close) was not started ("10 starts today already"). 25 Nov lists 12
                                         // slots before any retry. The per-slot cap (3) still stops a fault that repeats; the repository is public, so Actions minutes are free.
const RETRY_GAP_MS = 8 * 60000;          // after a run ends without moving the site, wait this long before the next start
const INCOMPLETE_GAP_MS = 30 * 60000;    // 818: a build that published through a FRED outage (refresh_incomplete) is tried again this often
const MAX_INCOMPLETE_PER_DAY = 20;       // 818: starts after incomplete builds in one New York day (the repository is public: Actions minutes are free)
// used only when run_slots.json cannot be read or lists no future slot (22 September 2026: the release-driven schedule is
// in that file; these are the common release windows, and nothing on weekends)
const WEEKDAY_TIMES = ['08:35', '09:35', '10:20', '16:35'];   // C1021 (1022): claims/jobs 8:30, G.17 9:15, JOLTS 10:00, the close and the month-end averages 4:00-4:15 (was 08:35, 09:45, 10:15, 16:20, 20:10)
const SATURDAY_TIMES = [];
const SLOT_RE = /^\d{4}-\d\d-\d\d \d\d:\d\d$/;
const ACTIVE = ['queued', 'in_progress', 'pending', 'waiting', 'requested'];
const QUEUE_STALL_MS = 20 * 60000;          // 1022: a run still 'queued' (no runner) after this long is cancelled and started again by hand
const STUCK_MS = 55 * 60000;              // longer than the job's own 50-minute limit: queued for a runner, or GitHub itself stuck
// A GHOST RUN (12 November 2026): run 43097051970 sat 'queued' from 11 November 15:36 New York, GitHub refused to cancel it
// (409, "has not been queued yet"), and every check after it read "a run is under way" - the 12 November 08:35 claims slot was
// never started. A run not completed after STUCK_MS (longer than the job's own limit) cannot be running: it is told once
// (the 'stuck' alert) and no longer counts as a run under way.
const ghost = (x, now) => x.status !== 'completed' && now - new Date(x.run_started_at || x.created_at) > STUCK_MS;
const live = (x, now) => ACTIVE.includes(x.status) && !ghost(x, now);
const GATE_STEP = 'check what was built before letting it out';     // the checks: a run that failed here was HELD
const NOTIFY_STEP = 'tell Anthony how the update went';   // the workflow step that sends each run's own message
// a named client: the site answers 403 to anonymous scripted user agents (Python's default, found 21 September 2026)
const HDR = { 'cache-control': 'no-cache', 'user-agent': 'bhr-dispatch' };

const FMT = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23', weekday: 'short',
});
function nyParts(date) {
  const p = {};
  for (const x of FMT.formatToParts(date)) p[x.type] = x.value;
  const hour = p.hour === '24' ? '00' : p.hour;
  return { day: `${p.year}-${p.month}-${p.day}`, hm: `${hour}:${p.minute}`,
           wd: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(p.weekday) };
}
function ny(date) { const p = nyParts(date); return `${p.day} ${p.hm}`; }
// 'YYYY-MM-DD HH:MM' in New York -> the instant (23 September 2026, collection 356): guess it as UTC, read the guess in New York,
// move by the difference; two passes settle it on either side of a clock change
function nyDate(s) {
  const target = new Date(`${s.replace(' ', 'T')}:00Z`); let t = target.getTime();
  for (let k = 0; k < 2; k++) t -= new Date(`${ny(new Date(t)).replace(' ', 'T')}:00Z`) - target;
  return new Date(t);
}
// THE DEAD-MAN (23 September 2026, collection 356; risks register R9: "no successful run in three days raises the alarm"). Whatever
// the cause - runs failing without a word, the workflow disabled, the month's minutes spent, starts that GitHub accepts and never
// runs - a site that has carried the same build for more than three days while release slots have passed since it, the newest
// more than two hours ago, has stopped updating. A holiday weekend alone never trips it: the newest missed slot must be two hours
// old, and a run takes minutes.
const DEAD_MS = 72 * 3600000, DEAD_SLOT_MS = 2 * 3600000;
function deadman(s, now) {
  if (!s.built || !s.due || s.built >= s.due) return null;
  const b = nyDate(s.built), d = nyDate(s.due);
  if (now - b <= DEAD_MS || now - d <= DEAD_SLOT_MS) return null;
  return `The site has carried the build of ${s.built} (New York) for ${Math.floor((now - b) / 3600000)} hours; the newest release slot, ${s.due}, passed ${Math.round((now - d) / 60000)} minutes ago without a build.`;
}

// the built-in slots for yesterday, today and tomorrow (New York dates)
function fallbackSlots(now) {
  const out = [];
  for (const k of [-1, 0, 1]) {
    const p = nyParts(new Date(now.getTime() + k * 86400000));
    const times = p.wd >= 1 && p.wd <= 5 ? WEEKDAY_TIMES : (p.wd === 6 ? SATURDAY_TIMES : []);
    for (const t of times) out.push(`${p.day} ${t}`);
  }
  return out.sort();
}

async function siteState(now) {
  let slots = null, built = null, source = 'run_slots.json', incomplete = null;
  try {
    const r = await fetch(`${SITE}/run_slots.json?t=${now.getTime()}`, { headers: HDR });
    const j = JSON.parse(await r.text());            // an unknown path answers 200 with the home page: parse, never trust r.ok
    if (Array.isArray(j.slots)) slots = j.slots.map(s => s && s.ny).filter(s => SLOT_RE.test(s || ''));
    if (SLOT_RE.test(j.built_at || '')) built = j.built_at;
    if (j.refresh_incomplete && j.refresh_incomplete.fred) incomplete = j.refresh_incomplete;   // 818
  } catch (e) { /* read below */ }
  if (!built) {
    try {
      const r = await fetch(`${SITE}/detector/bhs_state.json?t=${now.getTime()}`, { headers: HDR });
      const m = (await r.text()).match(/"built_at"\s*:\s*"(\d{4}-\d\d-\d\d \d\d:\d\d)"/);
      if (m) built = m[1];
    } catch (e) { /* unknown */ }
  }
  const nowNY = ny(now);
  if (!slots || !slots.some(s => s > nowNY)) { slots = fallbackSlots(now); source = 'built-in weekday times'; }
  slots = [...new Set(slots)].sort();
  const passed = slots.filter(s => s <= nowNY);
  return { now: nowNY, built, due: passed.length ? passed[passed.length - 1] : null,
           next: slots.find(s => s > nowNY) || null, source, incomplete };
}

function gh(env, path, init = {}) {
  return fetch(`https://api.github.com${path}`, {
    ...init,
    headers: { 'Authorization': `Bearer ${env.GH_TOKEN}`, 'Accept': 'application/vnd.github+json',
               'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'bhr-dispatch', ...(init.headers || {}) },
  });
}

async function kvGet(env, k) { try { return env.STATE ? await env.STATE.get(k) : null; } catch (e) { return null; } }
async function kvPut(env, k, v, ttl) {
  try { if (env.STATE) await env.STATE.put(k, v, ttl ? { expirationTtl: Math.max(60, ttl) } : undefined); } catch (e) { /* best effort */ }
}

async function ntfy(env, title, msg) {
  if (!env.NTFY_TOPIC) return false;
  try {
    const r = await fetch(`https://ntfy.sh/${env.NTFY_TOPIC}`, { method: 'POST', body: msg,
      headers: { 'Title': `Bristow-Hall: ${title}`, 'Priority': 'high' } });
    return r.ok;
  } catch (e) { return false; }
}

// one alert per key per ttl seconds (the key is remembered in KV); without KV, at most one an hour
// 1271 (3 Dec 2026): THE RELEASE-SECOND CAPTURE IS STARTED FROM HERE. The private repository bh-rtdb-capture saves the BLS data files
// at the release second for the RealTime Database (collection 1034). Its own GitHub schedule fired 7 to 9 hours late on every one of
// its 16 scheduled runs (11 to 16 November), after every release, and the job was switched off. This Worker keeps time: on weekdays at
// 07:35 and 09:05 New York (an hour before the Bureau's 08:30 and 10:00) it starts capture.yml once; the script waits for a due
// release and ends at once when none is due. A start GitHub refuses (this Worker's token cannot reach that repository) is alerted once a day.
const CAPTURE_REPO = 'anthonythomashall3-rgb/bh-rtdb-capture';
async function startCapture(env, now) {
  const p = nyParts(now);
  if (p.wd < 1 || p.wd > 5 || !env.GH_TOKEN) return null;
  const slot = (p.hm >= '07:35' && p.hm < '07:50') ? '0735' : (p.hm >= '09:05' && p.hm < '09:20') ? '0905' : null;
  if (!slot) return null;
  const key = `capture:${p.day}:${slot}`;
  if (await kvGet(env, key)) return null;
  const r = await gh(env, `/repos/${CAPTURE_REPO}/actions/workflows/capture.yml/dispatches`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ref: 'main' }) });
  if (r.status === 204) { await kvPut(env, key, now.toISOString(), 86400); return { started: slot }; }
  await alertOnce(env, `capture-refused:${p.day}`, 86400, 'the release-second capture could not be started',
    `GitHub answered ${r.status} when the starter tried to start capture.yml in ${CAPTURE_REPO}. The starter's token needs access to that repository (Actions: read and write). Until then the BLS first prints are not captured at the release second.`, now);
  return { refused: r.status };
}

async function alertOnce(env, key, ttl, title, msg, now) {
  if (env.STATE) {
    if (await kvGet(env, `alert:${key}`)) return false;
    await kvPut(env, `alert:${key}`, now.toISOString(), ttl);
  } else if (nyParts(now).hm.slice(3) >= '05') return false;
  const ok = await ntfy(env, title, msg);
  if (!ok && env.STATE) { try { await env.STATE.delete(`alert:${key}`); } catch (e) { /* next tick */ } }   // not sent: try again next tick
  return ok;
}

// did the run send its own message? If not, say what we know, once per run
async function runInfo(env, run) {
  const known = await kvGet(env, `runchk:${run.id}`);
  if (known) { try { return JSON.parse(known); } catch (e) { return { state: known }; } }
  let sent = false, ran = 0, held = false;
  try {
    const j = await (await gh(env, `/repos/${REPO}/actions/runs/${run.id}/jobs`)).json();
    for (const job of j.jobs || []) for (const st of job.steps || []) {
      if (st.name === NOTIFY_STEP && st.conclusion === 'success') sent = true;
      if (st.name === GATE_STEP && st.conclusion === 'failure') held = true;
      if (st.conclusion && st.conclusion !== 'skipped') ran++;
    }
  } catch (e) { ran = 1; /* unknown: treat as not sent */ }
  const info = { state: sent ? 'sent' : (ran ? 'silent' : 'superseded'), held, fresh: true };
  await kvPut(env, `runchk:${run.id}`, JSON.stringify({ state: info.state, held }), 7 * 86400);
  return info;
}

// did the run send its own message? If not, say what we know, once per run
async function silentRun(env, run, s, now) {
  const info = await runInfo(env, run);
  if (!info.fresh) return info;
  const sent = info.state === 'sent', ran = info.state !== 'superseded';
  // a run GitHub cancelled before any step ran (a newer start took its place in the queue) is not a failure
  if (!sent && ran)
    await ntfy(env, 'an update run ended without its own report',
      `A run (${run.event}, started ${ny(new Date(run.created_at))} New York time) ended ${run.conclusion} without sending its message: https://github.com/${REPO}/actions/runs/${run.id}. The site carries the build of ${s.built || '(unreadable)'}; ${s.built && s.due && s.built >= s.due ? 'it is current' : 'the Worker starts the next try itself'}.`);
  return info;
}

const TOKEN_HELP = "Make a new one at github.com > Settings > Developer settings > Fine-grained tokens (this repository only; Actions: Read and write) and put it in the Worker's secret GH_TOKEN (Cloudflare > Workers & Pages > bhr-dispatch > Settings > Variables and Secrets).";

async function tokenCheck(env, now) {
  // once a day (09:00 New York): is the token still accepted, and how long has it left?
  try {
    const r = await gh(env, `/repos/${REPO}`);
    if (r.status === 401 || r.status === 403 || r.status === 404) {
      await alertOnce(env, 'token-refused', 86000, "the update starter's GitHub token",
        `GitHub refuses the token the Cloudflare Worker bhr-dispatch uses to start the site's update (${r.status}). ${TOKEN_HELP}`, now);
      return `refused (${r.status})`;
    }
    const exp = r.headers.get('github-authentication-token-expiration');
    if (!exp) return 'accepted; no expiry date';
    const left = Math.floor((new Date(exp.replace(' UTC', 'Z').replace(' ', 'T')) - now) / 86400000);
    if (left <= 30)
      await alertOnce(env, 'token-expiry', 86000, "the update starter's GitHub token",
        `The GitHub token the Cloudflare Worker bhr-dispatch uses to start the site's update expires on ${exp} (${left} days). ${TOKEN_HELP}`, now);
    return `accepted; expires ${exp} (${left} days)`;
  } catch (e) { return `not checked (${e})`; }
}

// act=false (a browser opening the Worker's URL): say what would be done; nothing is started and GitHub is not called
async function decide(env, now, act) {
  const s = await siteState(now);
  const out = { ...s, token: env.GH_TOKEN ? 'set' : 'MISSING', decision: '' };
  const hm = s.now.slice(11), day = s.now.slice(0, 10);
  if (act && env.GH_TOKEN && hm >= '09:00' && hm < '09:05') out.token = await tokenCheck(env, now);
  // the site's schedule could not be read: the starter runs on its fallback times and says so, once a day
  if (act && (s.source !== 'run_slots.json' || !s.built))
    await alertOnce(env, `slotlist:${day}`, 86400, "the update starter cannot read the site's schedule",
      `The Worker could not read ${SITE}/run_slots.json (${s.built ? 'no future slot listed' : 'no build time'}); it starts runs at its fallback times (weekdays ${WEEKDAY_TIMES.join(', ')} New York) until the next build publishes the list again.`, now);
  // EVERY FINISHED RUN ON MAIN IS LOOKED AT ONCE, whatever the site shows (22 September 2026, collection 306): a run that could
  // not send its own message is reported here, and a new version's run that GitHub dropped from the queue is started again
  let runs = null;
  if (act && env.GH_TOKEN) {
    const r = await gh(env, `/repos/${REPO}/actions/workflows/${WORKFLOW}/runs?branch=main&per_page=20`);
    if (r.ok) {
      runs = (await r.json()).workflow_runs || [];
      const recent = runs.filter(x => x.status === 'completed' && now - new Date(x.updated_at) < 2 * 86400000).slice(0, 6);
      for (const run of recent) if (run.conclusion !== 'success') await silentRun(env, run, s, now);
      // A NEW VERSION'S RUN THAT GITHUB DROPPED FROM ITS QUEUE (a newer start took its place before any step ran) is started
      // again, unless a later run has already done the work: every run checks out main as it stands, so a later run that
      // sent its own message ran the new code. The newest push is looked at, not only the newest run (a GitHub firing that
      // found the site current can be newer than the dropped push).
      const active0 = runs.find(x => live(x, now));
      const push = runs.find(x => x.event === 'push');
      if (push && !active0 && push.status === 'completed' && push.conclusion === 'cancelled' && !(await kvGet(env, `pushrec:${push.id}`))) {
        const info = await runInfo(env, push);
        if (info.state === 'superseded') {
          let covered = null;
          for (const x of runs) {                          // newest first: only the runs created after the push
            if (x.id === push.id) break;
            if (x.status === 'completed' && (await runInfo(env, x)).state === 'sent') { covered = x; break; }
          }
          if (covered) {
            await kvPut(env, `pushrec:${push.id}`, `covered by run ${covered.id}`, 7 * 86400);
          } else {
            const d0 = await gh(env, `/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ ref: 'main', inputs: { mode: 'full', origin: 'push-recovery', slot: '' } }) });
            if (d0.status === 204) {
              await kvPut(env, `pushrec:${push.id}`, now.toISOString(), 7 * 86400);
              out.decision = `a new version's run was dropped from GitHub's queue; started it again`;
              return out;
            }
            // refused: the next tick tries again, and the slot logic below still runs (and alerts if a slot cannot be started)
            out.restart_refused = `a new version's run was dropped from GitHub's queue; starting it again was refused (${d0.status})`;
          }
        }
      }
      // A RUN GITHUB LEAVES QUEUED (8 November 2026, collection 1022: the C1021 push runs sat 'queued' for 1 h 40 min while a
      // by-hand dispatch started at once). A run queued (not yet running) for more than QUEUE_STALL_MS is cancelled once and
      // started again by hand; the phone hears. One recovery per run, at most 3 a day; a recovery that also stalls is only told.
      const queued = runs.find(x => x.status === 'queued' && !ghost(x, now));
      if (queued && now - new Date(queued.created_at) > QUEUE_STALL_MS && !(await kvGet(env, `qstall:${queued.id}`))) {
        const nq = parseInt(await kvGet(env, `qstalls:${day}`) || '0', 10);
        const mins = Math.round((now - new Date(queued.created_at)) / 60000);
        if (nq < 3 && !['queue-recovery'].includes(queued.display_title || '')) {
          const c = await gh(env, `/repos/${REPO}/actions/runs/${queued.id}/cancel`, { method: 'POST' });
          const d1 = await gh(env, `/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ref: 'main', inputs: { mode: 'full', origin: 'queue-recovery', slot: '' } }) });
          await kvPut(env, `qstall:${queued.id}`, now.toISOString(), 7 * 86400);
          await kvPut(env, `qstalls:${day}`, String(nq + 1), 2 * 86400);
          await alertOnce(env, `qstall-told:${queued.id}`, 86400, "an update run was stuck in GitHub's queue",
            `Run ${queued.id} (${queued.event}) had waited ${mins} minutes for a GitHub runner. The Worker ${c.status === 202 ? 'cancelled it' : 'could not cancel it (' + c.status + ')'} and ${d1.status === 204 ? 'started a fresh run by hand' : 'could not start a fresh run (' + d1.status + ')'}. Runs: https://github.com/${REPO}/actions`, now);
          if (d1.status === 204) { out.decision = `a run waited ${mins} minutes in GitHub's queue; cancelled it and started a fresh one`; return out; }
        } else {
          await kvPut(env, `qstall:${queued.id}`, 'told only', 7 * 86400);
          await alertOnce(env, `qstall-told:${queued.id}`, 86400, "an update run is stuck in GitHub's queue",
            `Run ${queued.id} has waited ${mins} minutes for a GitHub runner${nq >= 3 ? ' (3 recoveries today already; not retried)' : ''}. GitHub's status: https://www.githubstatus.com . Runs: https://github.com/${REPO}/actions`, now);
        }
      }
    } else {
      await alertOnce(env, `gh-list-${r.status}`, 3500, 'the update starter cannot reach GitHub',
        `GitHub answered ${r.status} to the list of runs. The Worker tries again every five minutes; GitHub's own schedule is the second line.`, now);
    }
  }
  if (!s.due) { out.decision = 'no slot has passed in the listed window'; return out; }
  if (s.built && s.built >= s.due && !s.incomplete) { out.decision = `current: the site carries the build of ${s.built}, after the ${s.due} slot`; return out; }
  if (s.built && s.built >= s.due && s.incomplete) {   // 818: the build published, but FRED was unreachable: try again every 30 minutes
    if (!env.GH_TOKEN || !act) { out.decision = `incomplete: the build of ${s.built} could not reach FRED; ${act ? 'no GitHub token' : 'the next five-minute check starts a run'}`; return out; }
    if (runs === null) { out.decision = 'incomplete: the list of runs could not be read'; return out; }
    const active = runs.find(x => live(x, now));
    if (active) { out.decision = `incomplete: a run is under way (${active.status})`; return out; }
    const last = runs.find(x => x.event !== 'schedule' || x.conclusion !== 'success');
    if (last && now - new Date(last.updated_at) < INCOMPLETE_GAP_MS) { out.decision = `incomplete: the build of ${s.built} could not reach FRED; the next start is due after ${ny(new Date(new Date(last.updated_at).getTime() + INCOMPLETE_GAP_MS))}`; return out; }
    const n = parseInt(await kvGet(env, `incstarts:${day}`) || '0', 10);
    if (n >= MAX_INCOMPLETE_PER_DAY) { out.decision = `incomplete: ${n} retries today already; the next slot tries again`; return out; }
    const d = await gh(env, `/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ref: 'main', inputs: { mode: 'full', origin: 'slot', slot: s.due } }),
    });
    if (d.status === 204) { await kvPut(env, `incstarts:${day}`, String(n + 1), 2 * 86400); out.decision = `incomplete: the build of ${s.built} could not reach FRED; started retry ${n + 1} of ${MAX_INCOMPLETE_PER_DAY} for today`; }
    else out.decision = `incomplete: GitHub refused to start the retry: ${d.status}`;
    return out;
  }
  const behind = `behind: the site carries the build of ${s.built || '(unreadable)'}, before the ${s.due} slot`;
  const dm = deadman(s, now);
  if (dm) {
    out.deadman = dm;
    if (act) await alertOnce(env, `deadman:${day}`, 86400, 'the site has stopped updating',
      `${dm} The Worker keeps starting runs every five minutes; GitHub's own schedule is the second line. Runs: https://github.com/${REPO}/actions . Status: https://bhr-dispatch.anthonythomashall3.workers.dev`, now);
  }
  if (!env.GH_TOKEN) { out.decision = `${behind}; no GitHub token is set, so nothing can be started from here`; return out; }
  if (!act) { out.decision = `${behind}; the next five-minute check starts a run unless one is under way`; return out; }
  if (runs === null) { out.decision = `${behind}; the list of runs could not be read`; return out; }
  const dead = runs.find(x => ghost(x, now));
  if (dead)
    await alertOnce(env, `stuck:${dead.id}`, 86400, 'an update run is stuck',
      `The run started ${ny(new Date(dead.created_at))} New York time has been ${dead.status} for ${Math.round((now - new Date(dead.created_at)) / 60000)} minutes and GitHub will not end it. The Worker no longer waits for it: runs are started past it. https://github.com/${REPO}/actions/runs/${dead.id}`, now);
  const active = runs.find(x => live(x, now));
  if (active) {
    out.decision = `${behind}; a run is under way (${active.status}, started ${ny(new Date(active.created_at))})`;
    const age = now - new Date(active.run_started_at || active.created_at);
    if (age > STUCK_MS)
      await alertOnce(env, `stuck:${active.id}`, 86400, 'an update run is stuck',
        `The run started ${ny(new Date(active.created_at))} New York time has been ${active.status} for ${Math.round(age / 60000)} minutes (they take 2-4; GitHub stops a run at 50). The site still carries the build of ${s.built || '(unreadable)'}. https://github.com/${REPO}/actions/runs/${active.id}`, now);
    return out;
  }
  // the runs that tried this slot, newest first; a GitHub firing that found nothing to do is not a try (it ends "success"
  // at once, and a run that did the work and succeeded would have brought the site past the slot)
  // 1279 (4 Dec 2026): a run that ended "success" and left the site behind the slot is a re-render (the live tools' site-mode run), not a
  // try at the slot. On 4 December such a run (08:41) stood in front of the held run of 08:34: the hold was no longer seen, and the
  // retry clock started again from it.
  const since = runs.filter(x => ny(new Date(x.created_at)) >= s.due && x.conclusion !== 'success');
  // a run the checks HELD is not started again for the same slot: the same data would be held again (the run sent its own
  // message); the next slot, or a fix, moves it on
  if (since.length && since[0].conclusion !== 'success') {
    const info = await runInfo(env, since[0]);
    if (info.held) {
      // 1279 (4 Dec 2026): A HELD SLOT IS TRIED AGAIN TWICE, 10 AND 25 MINUTES ON. On the jobs report of 4 December the checks held the 08:27
      // slot at 08:34 because FRED had not posted; FRED posted at about 08:50 and nothing started a run until one was started by hand at
      // 08:52. A hold is most often a source that is late, and it clears by itself. The first retry starts 10 minutes after the held run
      // ended, the second 15 minutes after the first; then the next slot, as before. The phone is told of the same hold once (ops/notify.py).
      const heldN = since.filter(x => x.conclusion !== 'success').length;
      const waitMin = heldN === 1 ? 10 : heldN === 2 ? 15 : null;
      const ended = new Date(since[0].updated_at);
      if (waitMin === null || now - ended < waitMin * 60000) {
        out.decision = `${behind}; the checks held the run for this slot - ` + (waitMin === null ? `waiting for the next slot (${s.next})` : `retry ${heldN} of 2 after ${ny(new Date(ended.getTime() + waitMin * 60000))}`);
        return out;
      }
    }
  }
  if (since.length >= MAX_PER_SLOT) {
    out.decision = `${behind}; ${since.length} runs since the slot have not brought the site past it - waiting for the next slot (${s.next})`;
    await alertOnce(env, `gaveup:${s.due}`, 86400, 'the update did not reach the site',
      `${out.decision}. Each run sent its own message; the last: https://github.com/${REPO}/actions/runs/${since[0].id} (${since[0].conclusion}). The site still carries the build of ${s.built || '(unreadable)'}.`, now);
    return out;
  }
  if (since.length) {
    const retryAt = new Date(new Date(since[0].updated_at).getTime() + RETRY_GAP_MS);
    if (now < retryAt) { out.decision = `${behind}; the run for this slot ended ${since[0].conclusion}; the next start is due after ${ny(retryAt)}`; return out; }
  }
  // 1268 (2 Dec 2026): A START IS NOT REPEATED BECAUSE GITHUB'S LIST HAS NOT CAUGHT UP. On 2 December, 11:45 to 11:50 New York, the list of
  // runs did not show the run this Worker had just started (the same list hid a finished run from the live tools for 45 minutes), so
  // the slot looked untried at every one-minute check: five runs were started a minute apart and each new one cancelled the one
  // waiting. The Worker now remembers its own start for a slot and, for four minutes, trusts that over the list.
  const mine = await kvGet(env, `slotstart:${s.due}`);
  if (mine && now - new Date(mine) < 4 * 60000) {
    out.decision = `${behind}; a run for this slot was started at ${ny(new Date(mine))} - waiting for it to appear in GitHub's list`;
    return out;
  }
  const started = parseInt(await kvGet(env, `starts:${day}`) || '0', 10);
  if (started >= MAX_PER_DAY) {
    out.decision = `${behind}; ${started} starts today already - no more until tomorrow (a fault that repeats must not use up the month's minutes)`;
    await alertOnce(env, `daycap:${day}`, 86400, 'the update starter stopped for today',
      `${out.decision}. Every run sent its own message; the last: https://github.com/${REPO}/actions/runs/${(since[0] || runs[0] || {}).id}. A push to main, or a run started by hand, still goes.`, now);
    return out;
  }
  const d = await gh(env, `/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ref: 'main', inputs: { mode: 'full', origin: 'slot', slot: s.due } }),
  });
  if (d.status === 204) {
    await kvPut(env, `slotstart:${s.due}`, now.toISOString(), 3600);     // 1268
    await kvPut(env, `starts:${day}`, String(started + 1), 2 * 86400);
    out.decision = `${behind}; started a run for the ${s.due} slot (start ${since.length + 1} of ${MAX_PER_SLOT})`;
    return out;
  }
  out.decision = `${behind}; GitHub refused to start the run: ${d.status} ${(await d.text()).slice(0, 200)}`;
  // once per slot and status: the next five-minute check tries again by itself, and GitHub's own schedule is the second line
  await alertOnce(env, `dispatch-${d.status}:${s.due}`, 86400, 'the update could not be started',
    `${out.decision}. The Worker keeps trying every five minutes and GitHub's own schedule is the second line.`, now);
  return out;
}

// 1167f (26 Nov 2026; Anthony: "within minutes of the data release"): THE DEPARTMENT'S STATE FILES, WATCHED. The ETA 539 (the State weekly
// claims, due Thursday 3:55 PM ET; the week of 21 Nov was still not posted on 26 Nov) and the ETA 5159 (monthly, no announced day) reached the
// State page and the stress map only at the next live-tools run, up to half a day later. Every five minutes the Worker reads the last line
// of each file (a 4 KB range request) and, when its date is newer than the last one seen or the file is larger (1167l), starts on main what reads it (live-tools.yml;
// for the 539 also update.yml, whose breadth object reads it) - unless a run of that workflow is queued, or started after the file's
// Last-Modified (that run reads the new file). The date and size seen are kept in KV (a
// write only when it changes); a refused start is alerted once and tried again at the next check.
const DOL_FILES = { ar539: 'https://oui.doleta.gov/unemploy/csv/ar539.csv', ar5159: 'https://oui.doleta.gov/unemploy/csv/ar5159.csv' };
const DOL_MIN_FIELDS = { ar539: 20, ar5159: 40 };
const WAITING = ['queued', 'pending', 'waiting', 'requested'];
// what each file feeds: the live tools (the State page, the stress map) read both; the update's breadth object reads the 539 (s2/state539_live.py)
const DOL_TARGETS = { ar539: [['live-tools.yml', { mode: 'full' }], ['update.yml', { mode: 'full', origin: 'dol' }]], ar5159: [['live-tools.yml', { mode: 'full' }]] };

async function dolTail(name) {
  const r = await fetch(DOL_FILES[name], { headers: { 'Range': 'bytes=-4096', 'User-Agent': 'bhr-dispatch', 'Cache-Control': 'no-cache' } });
  if (r.status !== 206) { try { await r.body?.cancel(); } catch (e) { /* nothing */ } return { error: `HTTP ${r.status}` }; }
  const lines = (await r.text()).split('\n').map(x => x.trim()).filter(Boolean);
  const f = (lines[lines.length - 1] || '').split(',');
  const day = (f[1] || '').replace(/"/g, '');
  if (f.length < DOL_MIN_FIELDS[name] || !/^\d{4}-\d\d-\d\d$/.test(day)) return { error: 'no whole last line' };
  const size = ((r.headers.get('content-range') || '').split('/')[1] || '').trim();   // 1167l: the file's whole size
  return { day, size, modified: r.headers.get('last-modified') || '' };
}

async function watchDol(env, now) {
  const out = {}; const started = {};
  for (const name of Object.keys(DOL_FILES)) {
    let t;
    try { t = await dolTail(name); } catch (e) { out[name] = `not read (${String(e).slice(0, 80)})`; continue; }
    if (t.error) { out[name] = `not read (${t.error})`; continue; }
    // 1167l (27 Nov 2026): the file's size as well as its last line's date. The file is sorted by State, so its last line is Wyoming's:
    // the 539 week of 21 Nov came out on 26 Nov for every State but NV and WY, the last line still read 14 Nov, and nothing was started.
    // A new week or month makes the file larger: a newer last line, or the same last line in a larger file, starts the runs. A file no
    // larger than the largest seen starts nothing (and is not kept), so an older copy served for a moment cannot start them twice.
    const kept = (await kvGet(env, `dol_tail:${name}`)) || ''; const [seen, seenSize] = kept.split('|');
    const size = Number(t.size) || 0, was = Number(seenSize) || 0, now_ = `${t.day}|${t.size}`;
    if (!seen) { await kvPut(env, `dol_tail:${name}`, now_); out[name] = `first read: ${t.day}, ${t.size} bytes`; continue; }
    if (!(t.day > seen || (t.day === seen && was > 0 && size > was))) {
      if (t.day === seen && !was && size) await kvPut(env, `dol_tail:${name}`, now_);   // a date kept before 1167l: its size added, nothing started
      out[name] = `${t.day}, ${t.size} bytes (seen: ${kept})`; continue;
    }
    const mod = Date.parse(t.modified) || now.getTime(); const said = []; let refused = false;
    for (const [wf, inputs] of DOL_TARGETS[name]) {
      let covered = !!started[wf];
      if (!covered) {
        try {
          const runs = (await (await gh(env, `/repos/${REPO}/actions/workflows/${wf}/runs?branch=main&per_page=10`)).json()).workflow_runs || [];
          covered = runs.some(x => WAITING.includes(x.status) || (x.status === 'in_progress' && Date.parse(x.run_started_at || x.created_at) >= mod));
        } catch (e) { covered = false; }
      }
      if (covered) { said.push(`${wf}: a run reads it already`); continue; }
      const d = await gh(env, `/repos/${REPO}/actions/workflows/${wf}/dispatches`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ref: 'main', inputs }),
      });
      if (d.status === 204) { started[wf] = true; said.push(`${wf} started`); continue; }
      refused = true; said.push(`GitHub refused to start ${wf}: ${d.status}`);
      await alertOnce(env, `dolwatch-${d.status}:${name}:${wf}:${t.day}`, 86400, 'a run for the new Department file could not be started',
        `The Department posted ${name}.csv through ${t.day}; GitHub refused to start ${wf} (${d.status}). The Worker tries again every five minutes.`, now);
    }
    if (!refused) await kvPut(env, `dol_tail:${name}`, now_);
    out[name] = `${t.day}, ${t.size} bytes new (was ${kept}): ${said.join('; ')}`;
  }
  return out;
}

export default {
  async scheduled(event, env, ctx) {
    const now = new Date(event.scheduledTime);
    // EVERY MINUTE (25 September 2026, collection 411; Anthony: "does it fetch fast? It better fetch fast"). A slot used to wait up
    // to five minutes for the next check. Now the Worker wakes every minute, but between the five-minute checks it only reads the
    // site's schedule and acts only when a slot passed in the last five minutes and the site is still behind it - so a release's
    // run starts within a minute of its slot, and GitHub is not asked, nor the heartbeat written, more often than before (KV's free
    // allowance is 1,000 writes a day; the heartbeat stays on the five-minute check).
    const five = now.getUTCMinutes() % 5 === 0;
    if (!five) {
      let s = null;
      try { s = await siteState(now); } catch (e) { return; }
      if (!(s.due && (!s.built || s.built < s.due) && now - nyDate(s.due) < 5 * 60000)) return;
    }
    const watch = five ? watchDol(env, now).catch(e => ({ error: String(e).slice(0, 200) })) : Promise.resolve(null);   // 1167f: beside the decision
    ctx.waitUntil(decide(env, now, true)
      .catch(async e => {   // v3.67 (22 September 2026, collection 295): a crash of the starter is alerted, once in six hours, not only logged
        const msg = `ERROR ${String(e && e.stack || e).slice(0, 500)}`;
        try { await alertOnce(env, `worker-error:${ny(now).slice(0, 10)}`, 21600, 'the update starter crashed', msg, now); } catch (e2) { /* best effort */ }
        return { now: ny(now), decision: msg };
      })
      .then(async o => {
        const w = await watch; if (w) o.dol_watch = w;   // 1167f: what the Department's files showed, in the heartbeat
        if (five) { try { const c = await startCapture(env, now); if (c) o.capture = c; } catch (e) { o.capture = { error: String(e).slice(0, 120) }; } }   // 1271
        o.tick_utc = new Date().toISOString();
        console.log(JSON.stringify(o));
        if (five || /started a run|started it again/.test(o.decision || ''))
          await kvPut(env, 'last_tick', JSON.stringify(o));     // the heartbeat the status page, the Mac and the workflow read
      }));
  },
  async fetch(request, env) {
    // 1259 (1 Dec 2026; Anthony: "as close to the minute as possible"; "Yes, provisional"): THE FAST LANE'S FILE. /fast.json is the small
    // file the update run writes the second a publisher's release is found (s2/fast_lane.py: branch fast-lane of the repository, written
    // with the run's own token). The pages read it here and show its figures, marked provisional, until the full build confirms them.
    // Read from GitHub with the starter's token, kept 3 s at the edge. It starts nothing, writes nothing, and whatever goes wrong
    // answers an empty list: the pages then show what they were built with. The rest of this Worker is untouched by it.
    try {
      const u = new URL(request.url);
      if (u.pathname === '/fast.json') {
        const H = { 'content-type': 'application/json; charset=utf-8', 'access-control-allow-origin': '*', 'cache-control': 'public, max-age=3' };
        const ref = u.searchParams.get('ref') === 'test' ? 'fast-lane-test' : 'fast-lane';
        const key = new Request(`https://fast.bhr-dispatch.internal/${ref}`);
        let hit = null;
        try { hit = await caches.default.match(key); } catch (e) { hit = null; }
        if (hit) return hit;
        let body = '{"v":1,"items":[]}';
        try {
          const r = await fetch(`https://api.github.com/repos/${REPO}/contents/fast.json?ref=${ref}&t=${Date.now()}`, {
            headers: { 'Authorization': `Bearer ${env.GH_TOKEN}`, 'Accept': 'application/vnd.github.raw+json',
                       'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'bhr-dispatch' } });
          if (r.ok) { const t = await r.text(); JSON.parse(t); if (t.length < 20000) body = t; }
        } catch (e) { /* the empty list */ }
        const resp = new Response(body, { headers: H });
        try { await caches.default.put(key, resp.clone()); } catch (e) { /* not kept */ }
        return resp;
      }
    } catch (e) { /* fall through to the status page */ }
    // ?simulate_now=<ISO time> (23 September 2026, collection 356): the drill for the dead-man and the slot logic - what the
    // Worker would decide at that moment on the site as it stands; like every page view it starts nothing and sends nothing
    let sim = null;
    try { sim = new URL(request.url).searchParams.get('simulate_now'); } catch (e) { sim = null; }
    const when = sim && !isNaN(Date.parse(sim)) ? new Date(sim) : new Date();
    const o = await decide(env, when, false);
    if (sim) o.simulated_now = when.toISOString();
    let last = null, age = null;
    try { last = JSON.parse(await kvGet(env, 'last_tick')); age = Math.round((Date.now() - Date.parse(last.tick_utc)) / 60000); } catch (e) { /* none yet */ }
    return new Response(JSON.stringify({ worker: 'bhr-dispatch', version: VERSION, what: 'starts the Bristow-Hall update at the release slots', ...o,
      dol_watch: { ar539: await kvGet(env, 'dol_tail:ar539'), ar5159: await kvGet(env, 'dol_tail:ar5159') },   // 1167f: the newest date seen in each file (1167l: and its size)
      last_tick: last, last_tick_minutes_ago: age, heartbeat: age === null ? 'none recorded yet' : (age <= 15 ? 'ok' : 'LATE') }, null, 1),
      { headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
  },
};
