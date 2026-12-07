/* THE NEXT-PUBLISHED DAYS ROLL FORWARD BY THEMSELVES (ops/site/next_published.js; 22 September 2026, collection 306).
   Anthony: "if new data is supposed to come sep 27, and then sep 27 passes and its data has been updated, then it should
   say the next time the data updates". The site is built at the release slots, and a day it prints as "next" can pass
   before the next build. This reads /ops/release_calendar.json (written at every update run by ops/calendar_build.py
   from FRED's release calendars and the agencies' clock times) and, by the reader's own clock:
     - on the data page, a "Next published" day that has gone by becomes the next scheduled release, with its time (ET);
     - on the front page, each reading's "next release" does the same;
     - the data page says when the site next updates itself (from /run_slots.json).
   It never replaces a day the build gave that is still ahead (it only adds that day's clock time). If anything fails,
   the page stays exactly as it was built. */
(function () {
  'use strict';
  if (!window.fetch || !window.Intl) return;
  var TZ = 'America/New_York';
  var FD = new Intl.DateTimeFormat('en-US', {timeZone: TZ, month: 'short', day: 'numeric', year: 'numeric'});
  var FW = new Intl.DateTimeFormat('en-US', {timeZone: TZ, weekday: 'short', month: 'short', day: 'numeric'});
  var FT = new Intl.DateTimeFormat('en-US', {timeZone: TZ, hour: 'numeric', minute: '2-digit'});
  var FI = new Intl.DateTimeFormat('en-CA', {timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit'});
  var FH = new Intl.DateTimeFormat('en-GB', {timeZone: TZ, hour: '2-digit', minute: '2-digit', hourCycle: 'h23'});
  function norm(s) { return String(s || '').toLowerCase().replace(/\s+/g, ' ').trim(); }
  function nyDay(ms) { return FI.format(new Date(ms)); }
  function nyStamp(ms) { return nyDay(ms) + ' ' + FH.format(new Date(ms)); }
  function label(t, known, tnote) {
    var d = new Date(Date.parse(t.utc));
    // the day and the clock time only; whose hour it is stays in the calendar file, not on the page (Anthony, 22 September
    // 2026: "DONT INCLUDE ANY WORDS AND JUST GIVE US THE TIME")
    return FD.format(d) + (known ? ', ' + FT.format(d) + ' ET' : '') + (t.expected ? ' (expected)' : '');
  }
  // the data page's cell: the day as the build prints it, the clock time on a second line in the page's small grey
  function fill(cell, t, known, note, tnote) {
    var d = new Date(Date.parse(t.utc));
    cell.textContent = FD.format(d);
    var bits = [];
    if (known) bits.push(FT.format(d) + ' ET');
    // whose hour it is (the market close, a morning we read at, a derived series) is NOT printed: the cell carries the day
    // and the clock time only (Anthony, 22 September 2026); the calendar file keeps time_note for the record
    // "expected": past the last day the agency has published, projected from its own pattern; it becomes the agency's day
    // as soon as FRED lists it (the calendar is rebuilt at every update)
    if (t.expected) bits.push('expected');
    if (note) bits.push(note);
    if (bits.length) {
      var u = document.createElement('div');
      u.className = 'u';
      u.textContent = bits.join(', ');
      cell.appendChild(u);
    }
  }
  // the entry to show for a row, or null to leave the build's text as it is. Adds .note when the last release is not on
  // the site yet: the agency has not posted it (the update's own check says so), or the site has not updated since.
  function choose(r, buildDay, now, builtAt) {
    var times = r.times || [], nxt = null, prev = null, i;
    for (i = 0; i < times.length; i++) {
      if (Date.parse(times[i].utc) > now) { if (!nxt) nxt = times[i]; } else prev = times[i];
    }
    // WHILE A RELEASE IS BEING FETCHED (audit-0925, 25 Sep 2026; Anthony: "fix the s&p 500 issue while its fetching"). From
    // 4:00 PM until the run that reads the close had published, the S&P 500 row already showed the next trading day while its
    // value was still the day before's close. A release whose time has passed but that no build has read yet - the build the
    // site carries (cal.built_at, New York) is older than the release plus the time the tool needs before it can read it (its
    // read lag; the close settles by 4:15) - is still the next one the site publishes, so it stays, day and clock time only.
    // Once a build after it is published, the next one shows (below). Only rows a run is timed to read (their own slot, or the
    // close run) and read within three hours of their release; if no build comes within three hours of that, the page rolls
    // forward as before (a late run is the checks' business).
    if (prev && !prev.expected && builtAt) {
      var close = /^rule: nyse_close/.test(r.source || '');
      var lag = (+r.read_lag_min || 0) + (close ? 15 : 0), readAt = Date.parse(prev.utc) + lag * 60000;
      if ((r.slots || close) && lag <= 180 && now < readAt + 3 * 3600 * 1000 && builtAt < nyStamp(readAt)) return { t: prev };
    }
    // audit-0924 (24 Sep 2026; Anthony: the day it is next published, exact dates only, no sentences): a release the site
    // has read is never shown as due or pending - the next one is. A late feed is the checks' business, not the page's.
    if (!nxt) return null;
    var today = nyDay(now), passedToday = false;
    for (i = 0; i < times.length; i++) {
      if (times[i].ny.slice(0, 10) === today && Date.parse(times[i].utc) <= now) passedToday = true;
    }
    if (!buildDay || buildDay < today || (buildDay === today && passedToday)) return { t: nxt };   // the build's day has gone by
    if (buildDay === nxt.ny.slice(0, 10)) return { t: nxt };                                        // the same day: add its time
    if (!nxt.expected && nxt.ny.slice(0, 10) < buildDay) return { t: nxt };      // the agency's own nearer day wins over the build's
    for (i = 0; i < times.length; i++) { if (times[i].ny.slice(0, 10) === buildDay) return { t: times[i] }; }
    return null;                                                                          // the build knows a later day
  }
  function get(url) {
    return fetch(url + (url.indexOf('?') < 0 ? '?' : '&') + 't=' + Date.now(), {cache: 'no-store'})
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
  }
  var now = Date.now();
  // THE DATA PAGE (15 November 2026, collection 1052; Anthony 12:34 PT: every Next published row carries the exact time, no gaps). The
  // build writes each row's coming times (data-nexts, UTC, from s2/next_published.py: the publisher's day and clock, or the run that
  // rebuilds a Bristow-Hall layer) and prints the first as "Nov 19, 2026, 8:30 AM ET". When that time passes before the next build,
  // the cell shows the row's next time, same format. Nothing is looked up; if anything fails the cell stays as built.
  try {
    var tb = document.getElementById('dtab');
    if (tb && tb.tHead && tb.tBodies.length) {
      var css = document.createElement('style');
      css.textContent = '#dtab .v{white-space:normal}';
      document.head.appendChild(css);
      var ths = tb.tHead.querySelectorAll('th'), col = -1, i;
      for (i = 0; i < ths.length; i++) { if (ths[i].getAttribute('data-k') === 'next') col = i; }
      if (col >= 0) {
        Array.prototype.forEach.call(tb.tBodies[0].rows, function (tr) {
          var ts = String(tr.getAttribute('data-nexts') || '').split(' ').filter(Boolean), k;
          for (k = 0; k < ts.length; k++) {
            var ms = Date.parse(ts[k]);
            if (ms > now) {
              if (k > 0 && tr.cells[col]) {
                var d = new Date(ms);
                tr.cells[col].textContent = FD.format(d) + ', ' + FT.format(d) + ' ET';
                tr.setAttribute('data-next', nyDay(ms));
              }
              break;
            }
          }
        });
      }
    }
  } catch (e) { /* the data page stays as built */ }
  get('/ops/release_calendar.json').then(function (cal) {
    var byIds = {};
    (cal.rows || []).forEach(function (r) { byIds[norm(r.ids)] = r; });
    // the front page's readings: the first tile is the indicator, the rest follow H.tiles in order
    try {
      var tiles = document.querySelectorAll('#tiles .tile:not([data-tool])');   // 1283: the tool tiles (disturbance, forecaster) are not figures
      /* global H */
      var HT = (typeof H !== 'undefined' && H && H.tiles) ? H.tiles : null;
      if (HT && tiles.length === HT.length + 1) {
        HT.forEach(function (t, k) {
          var r = byIds[norm(t.sid)];
          var sub = tiles[k + 1].querySelector('.sub');
          // 1281 (5 Dec 2026): a tile the build gave no next day (FRED listed none) takes the calendar's next release
          if (!r || !sub) return;
          var pick = choose(r, t.next || null, now, cal.built_at);
          if (!pick) return;
          var lab = label(pick.t, r.time_known, r.time_note), note = pick.note || '';
          sub.textContent = String(t.sub || '') + '; next release ' + lab;
        });
      }
    } catch (e) { /* the front page stays as built */ }
  }).catch(function () { /* the page stays as built */ });
  // audit-0924 (24 Sep 2026): no 'This page updates itself...' sentence on the data page (Anthony: no explanatory sentences)
  var leg = null;
  if (leg) {
    get('/run_slots.json').then(function (rs) {
      var stamp = nyStamp(now), next = null, i, s = rs.slots || [];
      for (i = 0; i < s.length; i++) { if (s[i].ny > stamp) { next = s[i]; break; } }
      if (!next) return;
      var t = Date.parse(next.utc), day = nyDay(t) === nyDay(now) ? 'today' : FW.format(new Date(t));
      var p = document.createElement('p');
      p.className = 'dleg';
      p.id = 'ops-next-update';
      p.textContent = 'This page updates itself after each release. Next update: ' + day + ', ' + FT.format(new Date(t)) +
        ' ET' + (rs.built_at ? ' (the page now carries the build of ' + rs.built_at + ' ET).' : '.');
      leg.parentNode.insertBefore(p, leg.nextSibling);
    }).catch(function () { /* nothing to add */ });
  }
})();
