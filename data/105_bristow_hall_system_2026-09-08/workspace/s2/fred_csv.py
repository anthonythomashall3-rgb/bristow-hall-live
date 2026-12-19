"""One FRED series as the chart download's CSV text (observation_date,<SID>), with a second route (1289, 19 Dec 2026).

From the night of 18 to 19 December 2026 FRED's keyless chart download (fred.stlouisfed.org/graph/fredgraph.csv) answers GitHub's
runners "403 Access Denied". Every reader of it kept its cache or failed without a hold: the disturbance chronology was not rebuilt and
c1021's six series stood on their caches. The download is tried first, exactly as before (the default client, a fresh read); when it
fails or answers something that is not the file, the same series is read from FRED's own API (api.stlouisfed.org, FRED_API_KEY, which
the source gate already uses) and written in the same layout: the same dates, the same values, an empty field where FRED has none.
No key or both routes down: the first error is raised, so each caller's own handling (cache, held file, failed step) runs as before."""
import os, json, time, urllib.request, urllib.parse


def _ok(b, sid):
    return b[:16].lower().startswith(b'observation_date') and b.count(b'\n') >= 2


def read(sid, timeout=60, fresh=True, say=None):
    """bytes of the CSV; raises when neither route gives the file"""
    url = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id=' + sid + ('&bhs_t=%d' % time.time() if fresh else '')
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r: b = r.read()
        if _ok(b, sid): return b
        first = RuntimeError('FRED chart download of %s answered %d bytes that are not the file' % (sid, len(b)))
    except Exception as e:
        first = e
    key = (os.environ.get('FRED_API_KEY') or '').strip()
    if not key: raise first
    try:
        q = urllib.parse.urlencode({'series_id': sid, 'api_key': key, 'file_type': 'json'})
        with urllib.request.urlopen(urllib.request.Request('https://api.stlouisfed.org/fred/series/observations?' + q, headers={'User-Agent': 'bristow-hall-system/1.0'}), timeout=timeout) as r:
            obs = json.load(r)['observations']
        if not obs: raise RuntimeError('no observations')
        b = ('observation_date,%s\n' % sid + ''.join('%s,%s\n' % (o['date'], '' if o['value'] in ('.', '', None) else o['value']) for o in obs)).encode()
        (say or print)('fred_csv: %s read from the FRED API (the chart download failed: %s)' % (sid, str(first)[:60]))
        return b
    except Exception:
        raise first
