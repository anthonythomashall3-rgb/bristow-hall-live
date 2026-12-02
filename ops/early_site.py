"""FIGURES FIRST, THE PICTURES FOLLOW (1258, 1 December 2026; Anthony: "as close to the minute as possible"; his choice the same evening:
"Figures first"). Until now a build waited about 14 s for the home page's card pictures before anything was published. The pictures
are of the pages; the figures do not depend on them. This writes the site as it stands the moment the checks and the source gate have
passed, with the home page pointing at the pictures of the build before (their files, unchanged), so the figures can be published at
once; the pictures of this build go out with the run's ordinary publish some seconds later.

  python3 ops/early_site.py snap  PRE  SITE        before the card camera starts: the home page with the previous build's pictures
                                                   (each checked against its sha256 in the previous cards.json), those pictures and
                                                   that cards.json, kept in PRE. Writes PRE/ok only when every picture is there.
  python3 ops/early_site.py make  PRE  SITE  OUT   after the gate: SITE copied to OUT with PRE's files over it.
Exit 1 (and no early publish) when anything is missing; the run's ordinary publish is untouched either way. No AI."""
import os, re, sys, json, shutil, hashlib


def snap(pre, site):
    shutil.rmtree(pre, ignore_errors=True); os.makedirs(pre)
    cj = json.load(open(os.path.join(site, 'cards.json')))
    if cj.get('failed'): print('early site: the previous cards.json records a failure'); return 1
    cards = cj['cards']
    t = open(os.path.join(site, 'index.html'), encoding='utf-8').read()
    m = re.search(r'const T=\[(.*?)\n  \];', t, re.S)
    if not m: print('early site: the home page has no card list'); return 1
    hrefs = re.findall(r"href:'(/[^']+/)'", m.group(1))
    for href, c in cards.items():
        src = os.path.join(site, href.strip('/'), 'card.png')
        if not os.path.isfile(src) or hashlib.sha256(open(src, 'rb').read()).hexdigest() != c['sha256']:
            print('early site: %s: the previous picture is missing or is not the one cards.json names' % href); return 1
        dst = os.path.join(pre, href.strip('/'), 'card.png'); os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(src, dst)
    if any(h not in cards for h in hrefs): print('early site: a card on the home page has no previous picture'); return 1

    def img_for(mm):     # the same rewrite as s2/card_shots.py build(), with the previous build's sha
        body = mm.group(0); href = re.search(r"href:'(/[^']+/)'", body).group(1); v = cards[href]['sha256'][:8]
        body = re.sub(r",img:'[^']*'", '', body).replace(',spark:true', '')
        return body.replace("href:'%s'" % href, "href:'%s',img:'%scard.png?v=%s'" % (href, href, v), 1)
    block = re.sub(r"\{n:'[^}]*\}", img_for, m.group(1)); t = t[:m.start(1)] + block + t[m.end(1):]
    for old in ('style="object-fit:fill"', 'style="object-fit:cover;object-position:top"'):
        t = t.replace(old, 'style="object-fit:cover;object-position:center;background:#fff"')
    open(os.path.join(pre, 'index.html'), 'w', encoding='utf-8').write(t)
    json.dump(cj, open(os.path.join(pre, 'cards.json'), 'w'), indent=1)
    open(os.path.join(pre, 'ok'), 'w').write('%d\n' % len(cards))
    print('early site: the home page with the previous build\'s %d pictures is kept' % len(cards)); return 0


def make(pre, site, out):
    if not os.path.isfile(os.path.join(pre, 'ok')): print('early site: nothing kept before the camera started; no early publish'); return 1
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(site, out, ignore=shutil.ignore_patterns('*.tmp'))
    n = 0
    for root, _, files in os.walk(pre):
        for f in files:
            if f == 'ok': continue
            rel = os.path.relpath(os.path.join(root, f), pre); dst = os.path.join(out, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(os.path.join(root, f), dst); n += 1
    print('early site: written with %d kept files over it' % n); return 0


if __name__ == '__main__':
    a = sys.argv[1:]
    try: sys.exit(snap(a[1], a[2]) if a and a[0] == 'snap' else make(a[1], a[2], a[3]))
    except Exception as e:
        print('early site: failed (%s: %s); no early publish' % (type(e).__name__, e)); sys.exit(1)
