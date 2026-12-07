#!/usr/bin/env python3
"""Live link check for terminology.html (network; run before each WordPress paste).

    scripts/check_seen_in.py

Checks, against the live site:

1. Every asset URL in data/seen_in.yaml answers 200 with no redirect and
   declares itself as <link rel="canonical">, so "As seen in" links always
   point at the page search engines credit, never at an alias that redirects.
2. Every anchor a use names exists on that page (id="<anchor>").
3. Every absolute tokeneconomics.com link written by hand in terminology.html
   (outside the generated entries) passes the same test, fragments allowed
   only where the id exists.

Exit 0 = clean. Python 3 stdlib only (YAML via pin_data.parse_yaml).
"""
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, __import__("os").path.dirname(__file__))
from pin_data import PAGE, ROOT, parse_yaml  # noqa: E402

UA = {"User-Agent": "tf-terminology-linkcheck/1.0"}
CANON = re.compile(r'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']', re.I)
_cache = {}


def fetch(url):
    if url not in _cache:
        req = urllib.request.Request(url, headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                _cache[url] = (r.status, r.geturl(), r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            _cache[url] = (e.code, url, "")
        except Exception as e:  # network failure: report, do not crash
            _cache[url] = (0, url, str(e))
    return _cache[url]


def check_page(url, anchors, label, problems):
    st, final, body = fetch(url)
    if st != 200:
        problems.append("%s: %s answers %s" % (label, url, st or body))
        return
    if final != url:
        problems.append("%s: %s redirects to %s (link the final URL)" % (label, url, final))
    m = CANON.search(body)
    if not m:
        problems.append("%s: %s has no rel=canonical" % (label, url))
    elif m.group(1) != final:
        problems.append("%s: %s declares canonical %s" % (label, final, m.group(1)))
    for a in anchors:
        if ('id="%s"' % a) not in body and ("id='%s'" % a) not in body:
            problems.append("%s: anchor #%s not found on %s" % (label, a, url))


def main():
    problems = []
    raw = parse_yaml(ROOT / "data" / "seen_in.yaml") or {}
    assets = raw.get("assets") or {}
    anchors = {aid: set() for aid in assets}
    for uses in (raw.get("terms") or {}).values():
        for u in uses or []:
            if isinstance(u, dict) and u.get("anchor") and u.get("asset") in anchors:
                anchors[u["asset"]].add(u["anchor"])
    for aid, a in assets.items():
        check_page(a["url"], sorted(anchors[aid]), "seen_in %s" % aid, problems)

    page = PAGE.read_text(encoding="utf-8")
    hand = re.sub(r"<!--tfg:entries-->.*?<!--/tfg:entries-->", "", page, flags=re.S)
    by_page = {}
    for href in re.findall(r'href="(https://www\.tokeneconomics\.com/[^"]*)"', hand):
        base, _, frag = href.partition("#")
        by_page.setdefault(base, set())
        if frag:
            by_page[base].add(frag)
    for base, frags in sorted(by_page.items()):
        check_page(base, sorted(frags), "terminology.html link", problems)

    n = len(assets) + len(by_page)
    if problems:
        print("check_seen_in: %d problem(s) across %d pages" % (len(problems), n))
        for p in problems:
            print("  - " + p)
        sys.exit(1)
    print("check_seen_in: clean (%d pages: %d seen_in assets, %d hand-written links)" % (n, len(assets), len(by_page)))


if __name__ == "__main__":
    main()
