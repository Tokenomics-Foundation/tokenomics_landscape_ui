#!/usr/bin/env python3
"""Data pinning helper for terminology.html (Definitions WG).

    scripts/pin_data.py v0.0.3

Reads the pinned YAML (data/<version>/tokenomics_mindmap.yaml, taken from a
named tag of the tokenomics_mindmap repo) and regenerates ONLY the marked
regions of terminology.html:

  <!--tfg:entries--> ... <!--/tfg:entries-->   static A-Z nav + one article per node
  <!--tfg:stats-->   ... <!--/tfg:stats-->     "N terms, M of them KPIs" (optional: the
                                             lede may be hand-edited to drop the counts)
  <!--tfg:pill-->    ... <!--/tfg:pill-->      "Working Group draft . mind map vX"
  <!--tfg:definition--> ... <!--/tfg:definition-->  root node's definition (start-here card)
  tokenomics_mindmap.yaml (vX)                 version note in the header comment

"As seen in" lines come from data/seen_in.yaml (hand-edited crosswalk of
published Tokenomics Foundation assets that use a term). It is not part of the
pinned mind map, so editing it and re-running with the same version is the
normal way to add a use.

It also writes two Markdown views from the same data, in the same run, so they
cannot drift from the page: terminology.md (glossary, A-Z) and kpis.md (KPIs
grouped by branch). Both are generated files: never hand-edit them. They carry
a stable <a id="slug"> anchor per entry, the same slug the page uses for #slug.

Every term is real HTML (h2 per letter, h3 per entry) so crawlers and
no-JavaScript readers get the content; nothing is inlined as a JSON blob.
This is a maintenance helper, not a page build: everything outside the markers
stays hand-editable, and the page remains one self-contained file (per the TF
Mini-Tool Guide: no build step, no fork).

Idempotent: running again with the same version reports "identical" and writes
nothing. Refuses the conversion if the data text contains an em dash (U+2014)
or en dash (U+2013): house rules say none ship.

YAML parse: PyYAML when available, otherwise node with the vendored
js-yaml.min.js. Python 3 stdlib plus one of those two.
"""
import html
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = ROOT / "terminology.html"
DASHES = ("\u2014", "\u2013")
# seen_in.yaml asset URLs must be written exactly as each page's rel="canonical".
CANONICAL_URL = re.compile(r"^https://www\.tokeneconomics\.com/(?:[a-z0-9-]+/)+$")


def parse_yaml(path):
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # PyYAML
        return yaml.safe_load(text)
    except ImportError:
        pass
    js = (
        "const y=require('%s');const fs=require('fs');"
        "process.stdout.write(JSON.stringify(y.load(fs.readFileSync('%s','utf8'))));"
        % (ROOT / "vendor" / "js-yaml.min.js", path)
    )
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("pin_data: no PyYAML and node js-yaml failed: %s" % r.stderr.strip()[:300])
    return json.loads(r.stdout)


def slugify(s):
    return re.sub(r"^-+|-+$", "", re.sub(r"[^a-z0-9]+", "-", s.lower()))


def as_list(v):
    # A bare string is one link; iterating it would emit one link per character.
    if not v:
        return []
    return [v] if isinstance(v, str) else list(v)


def flatten(name, node, path, out):
    out.append({
        "name": name,
        "path": path,
        "type": node.get("Type") or "Concept",
        "desc": node.get("Description") or "",
        "links": as_list(node.get("Links")),
        "slug": slugify(path.replace(" > ", " ")),
    })
    for k, v in (node.get("children") or {}).items():
        flatten(k, v or {}, path + " > " + k, out)


def esc(s):
    return html.escape(str(s), quote=True)


def letter_of(name):
    L = (name[:1] or "#").upper()
    return L if "A" <= L <= "Z" else "#"


def sort_key(t):
    # Symbols ahead of letters, then case-insensitive name, then path (stable).
    return (0 if letter_of(t["name"]) == "#" else 1, t["name"].casefold(), t["path"])


def seen_html(t):
    if not t.get("seen"):
        return ""
    a = ['<a href="%s">%s</a>' % (esc(u["url"]), esc(u["label"])) for u in t["seen"]]
    return '\n      <p class="tfg-seen"><span>As seen in:</span> %s</p>' % ", ".join(a)


def load_seen(terms):
    path = ROOT / "data" / "seen_in.yaml"
    if not path.is_file():
        return
    raw = parse_yaml(path) or {}
    for t in terms:
        for l in t["links"]:
            if re.match(r"https?://(www\.)?tokeneconomics\.com(/|$)", str(l)):
                sys.exit("pin_data: mind map node %r carries Foundation link %s in Links. Links are external "
                         "sources only; list the asset in data/seen_in.yaml (\"As seen in\") and drop the "
                         "link from the mind map." % (t["path"], l))
    if any(d in json.dumps(raw, ensure_ascii=False) for d in DASHES):
        sys.exit("pin_data: data/seen_in.yaml contains an em/en dash; house rules forbid it.")
    assets = raw.get("assets") or {}
    for aid, a in assets.items():
        if not CANONICAL_URL.match(str((a or {}).get("url", ""))):
            sys.exit("pin_data: data/seen_in.yaml: asset %r url is not in canonical form "
                     "(https://www.tokeneconomics.com/<path>/, no query or fragment)." % aid)
    by_slug = {t["slug"]: t for t in terms}
    for slug, uses in (raw.get("terms") or {}).items():
        if slug not in by_slug:
            sys.exit("pin_data: data/seen_in.yaml lists unknown slug %r (not in this mind map version)." % slug)
        out = []
        for u in uses or []:
            if isinstance(u, str):
                u = {"asset": u}
            a = assets.get(u.get("asset"))
            if not a or not a.get("title") or not a.get("url"):
                sys.exit("pin_data: data/seen_in.yaml: %r uses unknown or incomplete asset %r." % (slug, u.get("asset")))
            if a.get("top_level") and u.get("anchor"):
                sys.exit("pin_data: data/seen_in.yaml: %r links an anchor on %r, which is top_level: "
                         "uses must link the canonical page itself." % (slug, u.get("asset")))
            extra = set(u) - {"asset", "anchor"}
            if extra:
                sys.exit("pin_data: data/seen_in.yaml: %r use of %r has %s; a use is the asset title and "
                         "link only, no notes explaining relevance." % (slug, u.get("asset"), sorted(extra)))
            label = a["title"]
            url = a["url"] + ("#" + u["anchor"] if u.get("anchor") else "")
            out.append({"label": label, "url": url})
        by_slug[slug]["seen"] = out


def entry_html(t):
    parts = t["path"].split(" > ")
    crumb = " <b>&rsaquo;</b> ".join(esc(p) for p in parts)
    is_kpi = t["type"].upper() == "KPI"
    links = ""
    if t["links"]:
        a = []
        for l in t["links"]:
            host = re.sub(r"^https?://", "", str(l)).split("/")[0]
            a.append('<a href="%s" target="_blank" rel="noopener">%s</a>' % (esc(l), esc(host)))
        links = '\n      <p class="tfg-links">%s</p>' % "".join(a)
    return (
        '    <article class="tfg-entry" id="tfg-%(slug)s" data-type="%(type)s" data-letter="%(L)s">\n'
        '      <h3 class="tfg-term"><a class="tfg-termlink" href="#%(slug)s">%(name)s</a> '
        '<span class="tfg-badge %(cls)s">%(type)s</span></h3>\n'
        '      <p class="tfg-path">%(crumb)s</p>\n'
        '      <p class="tfg-def">%(desc)s</p>%(seen)s%(links)s\n'
        '    </article>'
    ) % {
        "slug": esc(t["slug"]), "type": esc(t["type"]), "L": letter_of(t["name"]),
        "cls": "kpi" if is_kpi else "concept", "name": esc(t["name"]),
        "crumb": crumb, "desc": esc(t["desc"]), "links": links, "seen": seen_html(t),
    }


def build_entries(terms):
    terms = sorted(terms, key=sort_key)
    letters = []
    for t in terms:
        L = letter_of(t["name"])
        if L not in letters:
            letters.append(L)
    out = ['  <nav class="tfg-alpha" id="tfg-alpha" aria-label="Alphabet">']
    out.append('    <a href="#/" class="tfg-all on" data-letter="">All</a>')
    out += ['    <a href="#tfg-letter-%s" data-letter="%s">%s</a>' % (L, L, L) for L in letters]
    out.append("  </nav>")
    out.append('  <div class="tfg-list" id="tfg-body">')
    cur = None
    for t in terms:
        L = letter_of(t["name"])
        if L != cur:
            cur = L
            out.append('    <h2 class="tfg-letter" id="tfg-letter-%s" data-letter="%s">%s</h2>' % (L, L, L))
        out.append(entry_html(t))
    out.append("  </div>")
    return "\n".join(out)


MD_SPECIALS = re.compile(r"([\\`*_\[\]<>|])")


def mdesc(s):
    return MD_SPECIALS.sub(r"\\\1", str(s))


def md_entry(t, level="###"):
    parts = t["path"].split(" > ")
    lines = [
        '<a id="%s"></a>' % t["slug"],
        "%s %s" % (level, mdesc(t["name"])),
        "",
        "**%s** &middot; %s" % (t["type"], " > ".join(mdesc(p) for p in parts)),
        "",
        mdesc(t["desc"]),
    ]
    if t.get("seen"):
        lines += ["", "As seen in: " + ", ".join("[%s](%s)" % (mdesc(u["label"]), u["url"]) for u in t["seen"])]
    if t["links"]:
        lines += ["", "Sources: " + ", ".join("<%s>" % l for l in t["links"])]
    return "\n".join(lines)


def md_header(title, ver, blurb):
    return (
        "# %s\n\n"
        "%s Pinned to mind map %s. Published by the Tokenomics Foundation as an open, "
        "vendor-neutral resource. CC BY 4.0.\n\n"
        "<!-- GENERATED by scripts/pin_data.py from data/%s/tokenomics_mindmap.yaml. Do not edit by hand. -->\n"
    ) % (title, blurb, ver, ver)


def build_glossary_md(terms, ver, nk):
    terms = sorted(terms, key=sort_key)
    out = [md_header("Tokenomics Terminology", ver,
                     "%d terms, %d of them KPIs (also listed in kpis.md)." % (len(terms), nk))]
    cur = None
    for t in terms:
        L = letter_of(t["name"])
        if L != cur:
            cur = L
            out.append("## %s\n" % L)
        out.append(md_entry(t) + "\n")
    return "\n".join(out)


def build_kpis_md(terms, ver):
    kpis = [t for t in terms if t["type"].upper() == "KPI"]
    groups = {}
    for t in kpis:
        groups.setdefault(t["path"].split(" > ")[1] if " > " in t["path"] else t["path"], []).append(t)
    out = [md_header("Tokenomics Key Performance Indicators", ver,
                     "%d KPIs from the Tokenomics mind map, grouped by branch." % len(kpis))]
    for branch in sorted(groups, key=str.casefold):
        out.append("## %s\n" % mdesc(branch))
        for t in sorted(groups[branch], key=lambda x: (x["name"].casefold(), x["path"])):
            out.append(md_entry(t) + "\n")
    return "\n".join(out)


def write_if_changed(path, text):
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old == text:
        return "identical"
    path.write_text(text, encoding="utf-8")
    return "written (%d bytes)" % len(text.encode("utf-8"))


def swap(text, tag, inner, multiline=False, optional=False):
    pat = re.compile(r"(<!--tfg:%s-->)(.*?)(<!--/tfg:%s-->)" % (tag, tag), re.S)
    sep = "\n" if multiline else ""
    new, n = pat.subn(lambda m: m.group(1) + sep + inner + sep + m.group(3), text, count=1)
    if n != 1:
        if optional:
            return text  # marker intentionally removed by hand (e.g. lede copy edit); fine.
        sys.exit("pin_data: marker <!--tfg:%s--> not found; page drifted from the expected shape, fix by hand." % tag)
    return new


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__.strip())
    ver = sys.argv[1]
    if not ver.startswith("v"):
        ver = "v" + ver
    ypath = ROOT / "data" / ver / "tokenomics_mindmap.yaml"
    if not ypath.is_file():
        sys.exit("pin_data: no vendored YAML at %s (vendor it first: git -C ../tokenomics_mindmap show %s:tokenomics_mindmap.yaml > %s)" % (ypath, ver, ypath))
    data = parse_yaml(ypath)
    if not isinstance(data, dict) or len(data) != 1:
        sys.exit("pin_data: expected exactly one top-level key in %s, got %s" % (ypath, type(data).__name__))
    if any(d in json.dumps(data, ensure_ascii=False) for d in DASHES):
        sys.exit("pin_data: the data contains an em/en dash; house rules forbid it, fix the YAML first.")
    top = list(data)[0]
    node = data[top] or {}
    terms = []
    flatten(top, {"Description": node.get("Description", ""), "children": node.get("children", {})}, top, terms)
    slugs = [t["slug"] for t in terms]
    if len(set(slugs)) != len(slugs):
        sys.exit("pin_data: duplicate slugs in the data; deep links would collide.")
    if any(not t["desc"] for t in terms):
        sys.exit("pin_data: a node has an empty description; every entry must carry a definition.")
    nk = sum(1 for t in terms if t["type"].upper() == "KPI")
    load_seen(terms)

    src = PAGE.read_text(encoding="utf-8")
    new = swap(src, "entries", build_entries(terms), multiline=True)
    new = swap(new, "stats", "%d terms, %d of them KPIs" % (len(terms), nk), optional=True)
    new = swap(new, "definition", esc(terms[0]["desc"]))
    new = swap(new, "pill", "Working Group draft &middot; mind map %s" % ver)
    new, n3 = re.subn(r"tokenomics_mindmap\.yaml \([^)]*\)", "tokenomics_mindmap.yaml (%s)" % ver, new, count=1)
    if n3 != 1:
        sys.exit("pin_data: header version note not found; fix by hand.")

    page = write_if_changed(PAGE, new)
    gloss = write_if_changed(ROOT / "terminology.md", build_glossary_md(terms, ver, nk))
    kpis = write_if_changed(ROOT / "kpis.md", build_kpis_md(terms, ver))
    print("pin_data: %s %s, terminology.md %s, kpis.md %s (%s: %d entries, %d KPIs)" % (PAGE.name, page, gloss, kpis, ver, len(terms), nk))


if __name__ == "__main__":
    main()
