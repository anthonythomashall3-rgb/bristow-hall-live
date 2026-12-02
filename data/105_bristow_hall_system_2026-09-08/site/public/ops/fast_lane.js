/* THE FAST LANE ON THE PAGE (1259, 1 December 2026; Anthony: "as close to the minute as possible"; "Yes, provisional").
   The front page's tiles are written by the full build, about 74 s after a release. The update run writes the release's own figures
   to /fast.json at the starter within seconds (s2/fast_lane.py). This script reads that file when the page opens and every 5 s after,
   and shows a figure on its tile, marked provisional, while all of these hold: the file has not expired (15 minutes), the tile does
   not already carry that period, and the site's build is still the one the figure was written against. When the full build is live
   the page is loaded again and shows the build's own figures; the mark is gone. If anything fails the page stays as built. */
(function () {
  var SRC = 'https://bhr-dispatch.anthonythomashall3.workers.dev/fast.json';
  var test = /[?&]fast=test\b/.test(location.search);
  var shown = false, reloaded = false;
  function get(u, cb) {
    try { fetch(u, { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; }).then(cb).catch(function () { cb(null); }); }
    catch (e) { cb(null); }
  }
  function tiles() {
    var out = {}, t = document.querySelectorAll('#tiles .tile');
    for (var i = 0; i < t.length; i++) { var l = t[i].querySelector('.lab'); if (l) out[l.textContent.trim()] = t[i]; }
    return out;
  }
  function apply(doc, built) {
    if (!doc || !doc.items || !doc.items.length) return;
    if (doc.expires && Date.parse(doc.expires) < Date.now()) return;
    if (!test && doc.base_built && built && built > doc.base_built) {          // the full build is live
      if (shown && !reloaded) { reloaded = true; location.reload(); }
      return;
    }
    var T = tiles();
    doc.items.forEach(function (it) {
      var el = T[it.lab]; if (!el) return;
      var v = el.querySelector('.val b'), s = el.querySelector('.sub'); if (!v || !s) return;
      if (el.getAttribute('data-fast') === it.period) return;                   // already shown
      if (!test && s.textContent.indexOf(it.sub) === 0 && v.textContent === it.val) return;   // the page was built with it
      v.textContent = it.val;
      s.textContent = it.sub + ' · provisional';
      s.title = it.source + '; to be confirmed by the full build';
      el.setAttribute('data-fast', it.period); shown = true;
    });
  }
  function tick() {
    get(SRC + (test ? '?ref=test&' : '?') + 't=' + Math.floor(Date.now() / 3000), function (doc) {
      if (!doc || !doc.items || !doc.items.length) return;
      get('/run_slots.json?t=' + Date.now(), function (j) { apply(doc, j && j.built_at); });
    });
  }
  function start() { tick(); setInterval(tick, 5000); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { setTimeout(start, 300); });
  else setTimeout(start, 300);
})();
