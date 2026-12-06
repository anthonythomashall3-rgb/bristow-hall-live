#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""THE STRESS MAP OPENS LIGHT (1283, 6 December 2026; Anthony: "do all"). The built page carries every State's county layer inside itself
(50 packed blocks and the State metrics: 6.9 of its 7.7 MB, 5.4 MB on the wire), and a reader's browser takes all of it before the map
shows, though it reads one State's block only when that State is opened. This step makes the copy of the site that is published:
the same files, except that each block is a file beside the page (/stress-map/st/<State>.bin, /stress-map/mx.bin: the same packed
bytes, not base64) and the page fetches a block when it is first needed. No figure, colour or date changes: the bytes a browser unpacks
are the bytes the builder packed, and this step checks that before it says yes.

    python3 ops/stress_map_split.py <site folder> <new folder for the copy>

The site folder itself (committed, read by the gate, the checks and one_scale.py) is not touched. Exit 0: the copy is complete and
checked, publish it. Any other exit: publish the site folder as it is (the page as before). Never holds a publish. No AI."""
import base64, gzip, hashlib, json, os, re, shutil, sys

OLD_FN = "function b64gunzip(s){"
NEW_FN = ("function b64gunzip(s){if(/^\\/stress-map\\/(st\\/[A-Z]{2}|mx)\\.bin\\?h=[0-9a-f]+$/.test(s)){var _g=function(){return fetch(s).then(function(r){"
          "if(!r.ok)throw new Error('HTTP '+r.status);return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).text();}).then(JSON.parse);};"
          "return _g().catch(function(){return new Promise(function(ok){setTimeout(ok,1500);}).then(_g);});}")
DATA_RX = re.compile(r'(<script id="data" type="application/json">)(.*?)(</script>)', re.S)


def split(src, dst):
    page = os.path.join(src, 'stress-map', 'index.html')
    t = open(page, encoding='utf-8').read()
    m = DATA_RX.search(t)
    assert m, 'no data block on the page'
    assert t.count(OLD_FN) == 1, 'the page does not unpack its blocks the way this step knows (%d)' % t.count(OLD_FN)
    raw = m.group(2)
    J = json.loads(raw.replace('<\\/', '</')); V = J['v2']
    assert isinstance(V.get('st'), dict) and len(V['st']) >= 50, 'no State blocks'
    for asc in (False, True):          # the data written back as the builder wrote it, so only the blocks change
        if json.dumps(J, separators=(',', ':'), ensure_ascii=asc).replace('</', '<\\/') == raw: break
    else: asc = False
    if os.path.exists(dst): shutil.rmtree(dst)
    try: shutil.copytree(src, dst, copy_function=os.link)          # links, not copies: the site is 120 MB
    except Exception:
        if os.path.exists(dst): shutil.rmtree(dst)
        shutil.copytree(src, dst)
    out = os.path.join(dst, 'stress-map'); os.makedirs(os.path.join(out, 'st'), exist_ok=True)
    files = {}
    def put(rel, b64):
        b = base64.b64decode(b64); json.loads(gzip.decompress(b))          # it unpacks and it is the builder's JSON
        open(os.path.join(out, rel), 'wb').write(b); files[rel] = b
        return '/stress-map/%s?h=%s' % (rel, hashlib.sha1(b).hexdigest()[:12])
    for st in sorted(V['st']):
        assert re.fullmatch(r'[A-Z]{2}', st), 'not a State code: %r' % st
        V['st'][st] = put('st/%s.bin' % st, V['st'][st])
    if isinstance(V.get('mx'), str) and len(V['mx']) > 1000: V['mx'] = put('mx.bin', V['mx'])
    t2 = t[:m.start(2)] + json.dumps(J, separators=(',', ':'), ensure_ascii=asc).replace('</', '<\\/') + t[m.end(2):]
    t2 = t2.replace(OLD_FN, NEW_FN)
    p2 = os.path.join(out, 'index.html'); tmp = p2 + '.split'
    open(tmp, 'w', encoding='utf-8').write(t2); os.replace(tmp, p2)          # a new file: the linked original is not written to
    # the check: the site folder's page is as it was, and every block read back from the copy is the block the page carried
    assert open(page, encoding='utf-8').read() == t, 'the site folder was changed'
    J0 = json.loads(raw.replace('<\\/', '</'))['v2']
    J2 = json.loads(DATA_RX.search(open(p2, encoding='utf-8').read()).group(2).replace('<\\/', '</'))['v2']
    for st, ref in J2['st'].items():
        rel = re.fullmatch(r'/stress-map/(st/[A-Z]{2}\.bin)\?h=[0-9a-f]{12}', ref).group(1)
        assert open(os.path.join(out, rel), 'rb').read() == base64.b64decode(J0['st'][st]), 'block %s differs' % st
    if 'mx.bin' in files: assert open(os.path.join(out, 'mx.bin'), 'rb').read() == base64.b64decode(J0['mx']), 'the metrics block differs'
    for k in J0:
        if k not in ('st', 'mx'): assert J0[k] == J2[k], 'the page data changed at %s' % k
    return len(t), len(t2), len(files), sum(len(b) for b in files.values())


if __name__ == '__main__':
    try:
        a, b, n, s = split(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]))
        print('stress map split: the page %.2f MB -> %.2f MB; %d blocks beside it (%.2f MB), each read when first opened; checked' % (a / 1e6, b / 1e6, n, s / 1e6))
        sys.exit(0)
    except Exception as e:
        print('stress map split: NOT done (%s: %s); the site is published as built' % (type(e).__name__, e))
        try: shutil.rmtree(os.path.abspath(sys.argv[2]), ignore_errors=True)
        except Exception: pass
        sys.exit(1)
