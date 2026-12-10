#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""THE PHONE LAYER ON EVERY PAGE (9 Dec 2026; Anthony: "make sure that our website is 100% phone friendly"). Copies ops/site/mobile.css
and ops/site/mobile.js into the built site (/ops/) and links them from every page that carries the masthead, just before </head>, so
the layer's rules come after the page's own. At 760px and narrower the pages get the Menu button, tables and charts that fit or swipe,
and larger things to press; a wider screen sees no change. No figure, date or word is touched. Idempotent: a page that carries the tags
is brought to the current version of the files and nothing else. Never fails a run.
    python3 ops/mobile_layer.py <site/public>"""
import hashlib, os, re, shutil, sys
OPS = os.path.dirname(os.path.abspath(__file__))
MARK_A, MARK_B = '<!-- phone layer -->', '<!-- /phone layer -->'


def main(root):
    v = hashlib.sha256(b''.join(open(os.path.join(OPS, 'site', f), 'rb').read() for f in ('mobile.css', 'mobile.js'))).hexdigest()[:10]
    os.makedirs(os.path.join(root, 'ops'), exist_ok=True)
    for f in ('mobile.css', 'mobile.js'): shutil.copyfile(os.path.join(OPS, 'site', f), os.path.join(root, 'ops', f))
    tag = (MARK_A + '<script>document.documentElement.className+=" mjs"</script><link rel="stylesheet" href="/ops/mobile.css?v=%s">'
           '<script src="/ops/mobile.js?v=%s" defer></script>' % (v, v) + MARK_B + '\n')
    n = 0
    for d, _, fs in os.walk(root):
        for f in fs:
            if not f.endswith('.html'): continue
            p = os.path.join(d, f); t = open(p, encoding='utf-8', errors='replace').read()
            if '<header class="bh">' not in t: continue          # a redirect stub or a bare file
            t2 = re.sub(re.escape(MARK_A) + '.*?' + re.escape(MARK_B) + r'\n?', '', t, flags=re.S)
            m = re.search(r'</head>', t2, re.I)
            if not m: continue
            if not re.search(r'<meta[^>]+name="viewport"', t2, re.I): tag_ = '<meta name="viewport" content="width=device-width, initial-scale=1">\n' + tag
            else: tag_ = tag
            t2 = t2[:m.start()] + tag_ + t2[m.start():]
            if t2 != t: open(p, 'w', encoding='utf-8').write(t2); n += 1
    print('phone layer: version %s, written on %d page(s)' % (v, n))


if __name__ == '__main__':
    try: main(sys.argv[1])
    except Exception as e: print('phone layer: not applied (%s); the pages stand as built' % e)
