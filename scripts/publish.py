#!/usr/bin/env python3
"""Publish U.S. credit union failure reports to this GitHub Pages site. Standard library only
(rendering share cards needs cairosvg; see scripts/og.py).

Add (or refresh) one failed bank. A report folder is <year>/<slug>/ holding
data.json (scripts/fetch_bank.py), narrative.json (written per bank) and
report.html (scripts/render_report.py), already passed by scripts/verify.py:
  python3 scripts/publish.py add --slug nano-banc --dir 2026/nano-banc [--preliminary]

  It writes data.csv, the Method and sources section, the share card figures
  (og.json) and the card, adds the bank to reports.json and rebuilds the site.
  --preliminary marks a report whose figures could not all be verified: the page
  gets noindex and a visible notice, and the home list labels it.

Rebuild every page and the home and year indexes from what is in the repo:
  python3 scripts/publish.py build

Re-render share cards (all, or one) and rebuild:
  python3 scripts/publish.py og --change "What changed and why" [--slug 2026/nano-banc]

Log a change on the public Changes page (changes/index.html) and rebuild:
  python3 scripts/publish.py log --type Typography --text "Made report headings slightly smaller." \
      [--page 2026/nano-banc] [--date 2026-12-19 --time "9:15 PM"]

Every change that reaches the site gets a dated line in data/changes.json, however
small (typography, wording, a fixed number, a new source). "add" logs new and
updated reports by itself; "og" needs --change; anything else needs "log" before
it is committed. "build" warns when the working tree has changes and the log has
no new line. Write each line in plain American English for a reader, not a developer.

data/failures.json is the list of every U.S. failure (with or without a report).
It sets the home card's count, so add each new closing there first, even before
its report exists.
"""
import argparse, csv, html, json, os, re, shutil, sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, "reports.json")
FAILURES = os.path.join(ROOT, "data", "failures.json")
SITE_TITLE = "U.S. Credit Union Failures"
SITE_URL = "https://dmgerbino.github.io/us-credit-union-failures/"
SITE_DESC = "Every U.S. credit union the NCUA liquidated or merged away with Share Insurance Fund help, with reports charting the call report data that led to it."
AUTHOR = "David Gerbino"
AUTHOR_URL = "https://dmgerbino.com"
CARDS = os.path.join(ROOT, "data", "cards.json")
CHANGES = os.path.join(ROOT, "data", "changes.json")
REPO_URL = "https://github.com/dmgerbino/us-credit-union-failures"
TZ = "America/New_York"
CHANGE_TYPES = ("Launch", "First draft", "New report", "New reports", "Report update", "Data", "Method", "Wording",
                "Design", "Typography", "Fix", "Share images", "Process")
OG_MARK = ("<!-- pub:og -->", "<!-- /pub:og -->")
METHOD_TEMPLATE = os.path.join(ROOT, "templates", "method-and-sources.html")
METHOD_MARK = ("<!-- pub:method -->", "<!-- /pub:method -->")
MAX_BYTES = 50 * 1024 * 1024
# Dark is the default on every page; light only when the reader picks it with the
# toggle. The choice is stored per browser under one key for the whole site.
THEME_KEY = "uscuf-theme"
THEME_HEAD = ('<script>(function(){var t=null;try{t=localStorage.getItem("%s")}catch(e){}'
              'document.documentElement.setAttribute("data-theme",t==="light"?"light":"dark")})()</script>' % THEME_KEY)
CDN_D3 = re.compile(r'<script[^>]+src="https://[^"]*d3[^"]*\.js"[^>]*></script>')


def load(path=MANIFEST):
    return json.load(open(path)) if os.path.exists(path) else []


def save(rows):
    with open(MANIFEST, "w") as f:
        json.dump(rows, f, indent=2)
        f.write("\n")


def fmt_date(s):
    return date.fromisoformat(s).strftime("%b %-d, %Y")


def money(m):
    if m is None:
        return "n/a"
    if m >= 1000:
        return f"${m/1000:.1f}B"
    if m >= 1:
        return f"${m:.1f}M"
    return f"${m*1000:,.0f}K" if m >= 0.001 else f"${m*1e6:,.0f}"


# ------------------------------------------------------------ method section
def render_method(method, sources):
    if not method or not method.strip():
        sys.exit("--method is required: one paragraph ending with the date the data was read.")
    if not sources:
        sys.exit('At least one --source "Label|URL" is required.')
    items = []
    for s in sources:
        if "|" not in s:
            sys.exit(f'--source must be "Label|URL", got: {s}')
        label, url = (x.strip() for x in s.rsplit("|", 1))
        if not label or not re.match(r"https?://", url):
            sys.exit(f"--source needs a plain-English label and an http(s) URL, got: {s}")
        items.append(f'<li><a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">'
                     f'{html.escape(label, quote=False)}</a></li>')
    t = open(METHOD_TEMPLATE, encoding="utf-8").read()
    t = re.sub(r"<!--(?! /?pub:method).*?-->\n?", "", t, flags=re.S)
    text = re.sub(r"\s*Not investment advice\.?\s*$", "", " ".join(method.split()))
    return (t.replace("{{METHOD}}", html.escape(text, quote=False))
             .replace("{{SOURCES}}", "\n".join(items)).strip())


def swap_method(src, block):
    a, b = METHOD_MARK
    i = src.find(a)
    if i >= 0:
        return src[:i] + block + src[src.find(b, i) + len(b):]
    for tag in ("</footer>", "</main>", "</body>"):
        k = src.rfind(tag)
        if k >= 0:
            return src[:k] + block + "\n" + src[k:]
    return src + block


def set_method(slug, method, sources):
    p = os.path.join(ROOT, slug, "report.html")
    src = open(p, encoding="utf-8").read()
    open(p, "w", encoding="utf-8").write(swap_method(src, render_method(method, sources)))


# --------------------------------------------------------------- share tags
def card_version():
    m = re.search(r'^CARD_VERSION = "([^"]+)"', open(os.path.join(ROOT, "scripts", "og.py")).read(), re.M)
    return m.group(1) if m else "1"


def card_time(rel):
    """When scripts/og.py last rendered this card (ISO 8601 with offset)."""
    times = json.load(open(CARDS)) if os.path.exists(CARDS) else {}
    if rel not in times:
        sys.exit(f"No render time for {rel} in data/cards.json; run python3 scripts/publish.py og")
    return times[rel]


def version(ts):
    """Compact cache-buster from a render time: 20261128T004512-1."""
    return re.sub(r"[-:]", "", ts[:19]) + "-" + card_version()


def og_tags(title, desc, url, image, alt, published, modified, kind="article"):
    """Open Graph, Twitter, author and date tags. published/modified are ISO 8601 times."""
    e = lambda x: html.escape(x, quote=True)
    tags = [
        ("name", "author", AUTHOR), ("property", "article:author", AUTHOR),
        ("property", "article:published_time", published),
        ("property", "article:modified_time", modified),
        ("property", "og:updated_time", modified),
        ("name", "publish_date", published),
        ("property", "og:publish_date", published),
        ("property", "og:type", kind), ("property", "og:site_name", SITE_TITLE),
        ("property", "og:title", title), ("property", "og:description", desc),
        ("property", "og:url", url), ("property", "og:image", image),
        ("property", "og:image:width", "1200"), ("property", "og:image:height", "630"),
        ("property", "og:image:alt", alt),
        ("name", "twitter:card", "summary_large_image"), ("name", "twitter:title", title),
        ("name", "twitter:description", desc), ("name", "twitter:image", image),
        ("name", "twitter:image:alt", alt),
    ]
    return (OG_MARK[0] + "\n" + "\n".join(f'<meta {k}="{n}" content="{e(v)}">' for k, n, v in tags)
            + "\n" + OG_MARK[1])


def bank_head(slug, row):
    rendered = card_time(f"{slug}/og.png")
    published = row.get("published_at") or rendered
    title = f'{row["credit_union"]} failure, {fmt_date(row["closed"])}'
    url = f"{SITE_URL}{slug}/"
    out = [og_tags(title, row["headline"], url, f"{url}og.png?v={version(rendered)}",
                   f'{row["credit_union"]} failure card: net worth ratio, total assets and estimated loss to the Share Insurance Fund',
                   published, rendered)]
    out.append(f'<link rel="canonical" href="{url}">')
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": title,
          "description": row["headline"], "datePublished": published,
          "dateModified": rendered, "url": url,
          "image": f"{url}og.png", "author": {"@type": "Person", "name": AUTHOR, "url": AUTHOR_URL},
          "about": {"@type": "BankOrCreditUnion", "name": row["credit_union"],
                    "address": f'{row["city"]}, {row["state"]}'}}
    ds = {"@context": "https://schema.org", "@type": "Dataset", "name": f'{row["credit_union"]} call report series',
          "description": f'Quarterly call report figures for {row["credit_union"]} before its failure.',
          "url": url, "creator": {"@type": "Person", "name": AUTHOR, "url": AUTHOR_URL},
          "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": f"{url}data.json"},
                           {"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": f"{url}data.csv"}]}
    for obj in (ld, ds):
        out.append('<script type="application/ld+json">' + json.dumps(obj) + "</script>")
    if row.get("preliminary"):
        out.append('<meta name="robots" content="noindex">')
    return "\n".join(out)


PUB_CSS = """<style>
.pub-nav{max-width:760px;margin:0 auto;padding:12px 16px 0;font:600 .875rem/1.4 var(--sans,system-ui,-apple-system,sans-serif)}
.pub-nav a{color:var(--color-secondary,#2C4A6E)}
.pub-pre{max-width:760px;margin:8px auto 0;padding:0 16px;font:.875rem/1.5 var(--sans,system-ui,sans-serif);color:var(--color-warning,#7A4F00)}
.pub-pre span{display:block;background:var(--color-warning-lt,#FFF4DC);border:1px solid var(--color-border,#E2DFD8);border-radius:8px;padding:8px 16px}
.pub-dl{font-size:.875rem}
.pub-chg{font-size:.875rem;margin:var(--space-md,24px) 0 0}
.pub-chg a{display:inline-block;padding:10px 0;color:var(--color-secondary,#2C4A6E)}
</style>"""


def build_page(slug, row):
    d = os.path.join(ROOT, slug)
    src = open(os.path.join(d, "report.html"), encoding="utf-8").read()
    depth = "../" * slug.count("/") + "../"
    src = CDN_D3.sub(f'<script src="{depth}assets/d3.min.js"></script>', src)
    hd = re.search(r"<head[^>]*>", src, re.I)
    src = src[:hd.end()] + "\n" + THEME_HEAD + src[hd.end():]
    h = re.search(r"</head>", src, re.I)
    src = src[:h.start()] + bank_head(slug, row) + "\n" + src[h.start():]
    nav = PUB_CSS + f'<nav class="pub-nav"><a href="{depth}">← All U.S. credit union failures</a></nav>'
    if row.get("preliminary"):
        nav += ('<p class="pub-pre" role="note"><span>Preliminary: published for review. The figures come from '
                'the credit union\'s 5300 call reports and passed automated checks, but the report has not had its final read. '
                'See the data notes at the end.</span></p>')
    m = re.search(r"<body[^>]*>", src, re.I)
    src = src[:m.end()] + "\n" + nav + "\n" + src[m.end():]
    dl = ('<p class="pub-dl">Download the data: <a href="data.json">JSON</a>, '
          '<a href="data.csv">CSV</a></p>')
    k = src.find(METHOD_MARK[0])
    if k >= 0:
        src = src[:k] + dl + "\n" + src[k:]
    chg = f'<p class="pub-chg"><a href="{depth}changes/">Changes to this site</a></p>'
    k = src.rfind("</footer>")
    src = (src[:k] + chg + "\n" + src[k:]) if k >= 0 else src.replace("</body>", chg + "\n</body>")
    open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(src)


def write_csv(slug):
    data = json.load(open(os.path.join(ROOT, slug, "data.json")))
    series = data["series"]
    quarters = [p["quarter"] for p in next(iter(series.values()))]
    with open(os.path.join(ROOT, slug, "data.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["quarter"] + list(series))
        for i, q in enumerate(quarters):
            w.writerow([q] + [series[k][i]["value"] for k in series])


# ------------------------------------------------------------------ indexes
INDEX_CSS = """
:root{--bg:#000000;--surface:#0D0D0D;--fg:#F0EDEA;--muted:#A39F99;--rule:#1F1F1F;--accent:#5B9BD5;--loss:#FF6B52;--warn:#F5A623;--knob:#F0EDEA;color-scheme:dark}
:root[data-theme="light"]{--bg:#F7F6F3;--surface:#FFFFFF;--fg:#1A1918;--muted:#5C5750;--rule:#E2DFD8;--accent:#2C4A6E;--loss:#C8412D;--warn:#7A4F00;--knob:#FFFFFF;color-scheme:light}
.top{display:flex;justify-content:flex-end;align-items:center;gap:8px;font-size:.875rem;color:var(--muted);margin-bottom:16px}
.toggle{position:relative;display:inline-block;width:52px;height:28px;cursor:pointer}
.toggle input{position:absolute;opacity:0;width:100%;height:100%;margin:0;cursor:pointer}
.toggle-track{position:absolute;inset:0;border-radius:14px;background:var(--rule);border:1px solid var(--rule)}
.toggle-track::after{content:'';position:absolute;top:2px;left:2px;width:22px;height:22px;border-radius:50%;background:var(--knob);border:1px solid var(--rule);transition:transform .28s cubic-bezier(.34,1.56,.64,1)}
.toggle input:checked+.toggle-track::after{transform:translateX(24px)}
.toggle input:focus-visible+.toggle-track{outline:3px solid var(--accent);outline-offset:2px}
@media (prefers-reduced-motion:reduce){.toggle-track::after{transition:none}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:1rem/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:46rem;margin:0 auto;padding:2rem max(16px,env(safe-area-inset-right,0px)) 4rem max(16px,env(safe-area-inset-left,0px))}
h1{font-size:1.953rem;line-height:1.2;margin:0 0 .5rem;text-wrap:balance}
h2{font-size:1.25rem;margin:2rem 0 .25rem;display:flex;align-items:baseline;gap:8px}
h2 a{color:inherit;text-decoration:none}
h2 .ct{font-size:.875rem;font-weight:500;color:var(--muted)}
.sub{color:var(--muted);margin:0 0 1rem;max-width:60ch}
.yr{color:var(--muted);font-size:.875rem;margin:0 0 12px}
ul{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:8px}
.it{display:flex;flex-direction:column;gap:2px;background:var(--surface);border:1px solid var(--rule);border-radius:12px;padding:12px 16px;color:inherit;text-decoration:none;min-width:0}
a.it{border-left:4px solid var(--loss)}
a.it:hover,a.it:focus-visible{border-color:var(--accent);border-left-color:var(--loss)}
a.it:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
a.it.rc,a.it.rc:hover,a.it.rc:focus-visible{border-left-color:var(--accent)}
.nm{font-weight:650}
a.it .nm{color:var(--accent);text-decoration:underline;text-underline-offset:2px}
.mt{color:var(--muted);font-size:.875rem}
.hl{margin-top:4px;line-height:1.4}
.tag{font-size:.875rem;color:var(--warn);margin-left:8px;white-space:nowrap}
.none{color:var(--muted);font-size:.875rem}
footer{margin-top:2.5rem;color:var(--muted);font-size:.875rem}
footer a{color:var(--accent)}
footer .chg{display:inline-block;margin-top:8px;padding:10px 0}
.cg-day{margin:2rem 0 .5rem}
.cg-day h2{margin:0}
.cg-note{color:var(--muted);font-size:.875rem;margin:.25rem 0 0;max-width:60ch}
.cg .it{gap:6px}
.cg-top{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px;font-size:.875rem;color:var(--muted)}
.cg-type{font-weight:650;color:var(--fg);border:1px solid var(--rule);border-radius:999px;padding:1px 10px}
.cg-txt{line-height:1.5;max-width:65ch}
.cg-links{font-size:.875rem;display:flex;flex-wrap:wrap;gap:4px 16px}
.cg-links a{color:var(--accent);display:inline-block;padding:4px 0}
.def{font-size:.875rem;color:var(--muted);max-width:60ch;margin:0 0 1rem}
.sb{margin:1rem 0 .5rem;display:flex;flex-direction:column;gap:8px}
.sb-key{display:flex;gap:16px;font-size:.875rem;color:var(--muted)}
.sb-key i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.sb-row{display:grid;grid-template-columns:3rem 1fr 2rem;align-items:center;gap:8px}
.sb-y,.sb-n{font-size:.875rem;color:var(--muted)}
.sb-n{text-align:right;color:var(--fg);font-weight:650}
.sb-bar{display:flex;height:20px;background:var(--surface);border:1px solid var(--rule);border-radius:6px;overflow:hidden}
.sb-c{background:var(--loss)}
.sb-m{background:var(--warn)}
"""


KIND = {"closure": "Liquidated", "merger": "NCUA-arranged merger"}


def loss_text(m):
    return "loss not yet estimated" if m is None else f"{money(m)} est. loss to the Share Insurance Fund"


def year_section(year, fails, reports, prefix, heading_link=True):
    by_slug = {r["slug"]: r for r in reports}
    fails = sorted(fails, key=lambda f: f["closed"], reverse=True)
    total = sum(f.get("est_loss_m") or 0 for f in fails)
    items = []
    for f in fails:
        slug = f"{year}/{f['slug']}" if f.get("slug") else None
        r = by_slug.get(slug)
        meta = (f'{html.escape(f["city"])}, {f["state"]} · {KIND[f["kind"]].lower().replace("ncua", "NCUA")} {fmt_date(f["closed"])} · '
                f'{loss_text(f.get("est_loss_m"))}')
        if not f.get("ncua_confirmed", True):
            meta += ' <span class="tag">Reported; not yet confirmed by the NCUA</span>'
        if r:
            pre = ' <span class="tag">Preliminary</span>' if r.get("preliminary") else ""
            items.append(f'<li><a class="it" href="{prefix}{slug}/"><span class="nm">{html.escape(f["credit_union"])}</span>'
                         f'<span class="mt">{meta}{pre}</span>'
                         f'<span class="hl">{html.escape(r["headline"])}</span></a></li>')
        else:
            items.append(f'<li><div class="it"><span class="nm">{html.escape(f["credit_union"])}</span>'
                         f'<span class="mt">{meta}</span><span class="hl">{html.escape(f.get("cause") or "")}</span>'
                         f'<span class="none">Report not published yet</span></div></li>')
    word = "failure" if len(fails) == 1 else "failures"
    title = f'<a href="{prefix}{year}/">{year}</a>' if heading_link else str(year)
    return (f'<section aria-labelledby="y{year}"><h2 id="y{year}">{title} '
            f'<span class="ct">{len(fails)} {word}, {money(total)} est. loss</span></h2>'
            f'<ul>{"".join(items)}</ul></section>')


def stacked_bars(fails, years):
    """Failures per year as one bar, split into liquidations and NCUA-arranged mergers."""
    top = max(len([f for f in fails if f["closed"].startswith(y)]) for y in years) or 1
    rows = []
    for y in sorted(years):
        yf = [f for f in fails if f["closed"].startswith(y)]
        c = sum(1 for f in yf if f["kind"] == "closure"); m = len(yf) - c
        rows.append(f'<div class="sb-row"><span class="sb-y">{y}</span><div class="sb-bar" role="img" '
                    f'aria-label="{y}: {c} liquidated, {m} NCUA-arranged mergers">'
                    f'<span class="sb-c" style="width:{100 * c / top:.1f}%"></span>'
                    f'<span class="sb-m" style="width:{100 * m / top:.1f}%"></span></div>'
                    f'<span class="sb-n">{len(yf)}</span></div>')
    return ('<section class="sb" aria-label="Failures by year"><div class="sb-key"><span><i class="sb-c"></i>Liquidated</span>'
            '<span><i class="sb-m"></i>NCUA-arranged merger</span></div>' + "".join(rows) + '</section>')


def page(title, desc, url, image, body, stamp, kind="website", prefix=""):
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
          "description": desc, "url": url, "image": image.split("?")[0],
          "datePublished": stamp, "dateModified": stamp,
          "author": {"@type": "Person", "name": AUTHOR, "url": AUTHOR_URL}}
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
{THEME_HEAD}
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc, quote=True)}">
<link rel="canonical" href="{url}">
{og_tags(title, desc, url, image, "U.S. Credit Union Failures by @dmgerbino: count of credit union failures this year", stamp, stamp, kind)}
<script type="application/ld+json">{json.dumps(ld)}</script>
<style>{INDEX_CSS}</style></head><body><main>
<div class="top"><span id="theme-label" aria-live="polite">Dark mode</span>
<label class="toggle" for="theme-toggle"><input type="checkbox" id="theme-toggle" role="switch" aria-label="Dark mode" aria-checked="true" checked><span class="toggle-track"></span></label></div>
{body}
<footer>By <a href="https://dmgerbino.com">dmgerbino.com</a>. Failure list from the NCUA and its inspector general; reports built from 5300 call report data. Not investment advice.<br><a class="chg" href="{prefix}changes/">Changes to this site</a></footer>
</main>
<script>(function(){{var r=document.documentElement,t=document.getElementById("theme-toggle"),l=document.getElementById("theme-label");
function a(d){{r.setAttribute("data-theme",d?"dark":"light");t.checked=d;t.setAttribute("aria-checked",String(d));l.textContent=d?"Dark mode":"Light mode"}}
a(r.getAttribute("data-theme")!=="light");
t.addEventListener("change",function(){{a(t.checked);try{{localStorage.setItem("{THEME_KEY}",t.checked?"dark":"light")}}catch(e){{}}}})}})()</script>
</body></html>
"""


def recap_section():
    """A link to each year's recap page (recap/<year>/index.html), newest first."""
    d = os.path.join(ROOT, "recap")
    items = []
    for y in sorted(os.listdir(d) if os.path.isdir(d) else [], reverse=True):
        f = os.path.join(d, y, "index.html")
        if not os.path.isfile(f):
            continue
        src = open(f, encoding="utf-8").read()
        t = re.search(r"<title>(.*?)</title>", src, re.S)
        m = re.search(r'<meta property="og:description" content="(.*?)"', src, re.S)
        if not t:
            continue
        items.append(f'<li><a class="it rc" href="recap/{y}/"><span class="nm">{t.group(1).strip()}</span>'
                     + (f'<span class="hl">{m.group(1).strip()}</span>' if m else "") + '</a></li>')
    if not items:
        return ""
    return f'<section aria-label="Recap"><ul>{"".join(items)}</ul></section>'


def build_index(rows):
    fails = load(FAILURES)
    years = sorted({f["closed"][:4] for f in fails}, reverse=True)
    # The home card is re-rendered on every publish; its render time is the
    # publish date of the home and year pages and the image's cache-buster.
    stamp = card_time("og.png")
    image = f"{SITE_URL}og.png?v={version(stamp)}"
    sections = [year_section(y, [f for f in fails if f["closed"].startswith(y)], rows, "") for y in years]
    body = (f"<h1>{SITE_TITLE}</h1><p class=\"sub\">Every federally insured U.S. credit union that failed, by year. "
            f"Each report charts the credit union's last five years of call report data. Newest first.</p>"
            f"<p class=\"def\">A failure here is an NCUA liquidation, or a merger the NCUA arranged with help from the "
            f"Share Insurance Fund. Voluntary mergers are left out.</p>"
            + stacked_bars(fails, years) + recap_section() + "".join(sections))
    open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8").write(page(SITE_TITLE, SITE_DESC, SITE_URL, image, body, stamp))
    for y in years:
        os.makedirs(os.path.join(ROOT, y), exist_ok=True)
        yf = [f for f in fails if f["closed"].startswith(y)]
        t = f"U.S. credit union failures in {y}"
        d = f"All {len(yf)} U.S. credit union failures in {y}, with reports charting the data behind each."
        body = (f'<nav class="yr"><a href="../">← All years</a></nav><h1>{t}</h1>'
                + year_section(y, yf, rows, "../", heading_link=False))
        open(os.path.join(ROOT, y, "index.html"), "w", encoding="utf-8").write(page(t, d, f"{SITE_URL}{y}/", image, body, stamp, prefix="../"))
    build_changes(image, stamp)
    open(os.path.join(ROOT, ".nojekyll"), "w").close()


# ------------------------------------------------------------- changes log
def load_changes():
    return load(CHANGES)


def change_key(e):
    """Sort key: date, then clock time (12-hour, Eastern), newest first when reversed."""
    from datetime import datetime
    t = e.get("time") or "11:59 PM"
    return (e["date"], datetime.strptime(t, "%I:%M %p").time())


def build_changes(image, stamp):
    """changes/index.html: every change to the site, grouped by day, newest first."""
    entries = sorted(load_changes(), key=change_key, reverse=True)
    days, out = [], []
    for e in entries:
        if not days or days[-1][0] != e["date"]:
            days.append((e["date"], []))
        days[-1][1].append(e)
    for day, es in days:
        draft_only = all(x.get("draft") for x in es)
        note = ('<p class="cg-note">Made in the private draft, before the site went public.</p>'
                if draft_only else "")
        items = []
        for e in es:
            when = ("about " if e.get("approx") else "") + e["time"] if e.get("time") else ""
            links = "".join(f'<a href="../{html.escape(l["path"])}">{html.escape(l["label"])}</a>'
                            for l in e.get("links", []))
            items.append(f'<li><div class="it"><div class="cg-top"><span class="cg-type">{html.escape(e["type"])}</span>'
                         + (f'<span>{when}</span>' if when else "") + '</div>'
                         f'<span class="cg-txt">{html.escape(e["text"])}</span>'
                         + (f'<span class="cg-links">{links}</span>' if links else "") + '</div></li>')
        out.append(f'<section class="cg" aria-labelledby="d{day}"><div class="cg-day"><h2 id="d{day}">{fmt_date(day)}</h2>{note}</div>'
                   f'<ul>{"".join(items)}</ul></section>')
    t = f"Changes to {SITE_TITLE}"
    d = "Every change to this site, newest first, including small ones like typography."
    body = (f'<nav class="yr"><a href="../">← All years</a></nav><h1>Changes</h1>'
            f'<p class="sub">Every change to this site, newest first, including small ones like typography. '
            f'Times are Eastern, taken from when each change was made or reported in the work log; '
            f'"about" marks a time that isn\'t recorded exactly.</p>' + "".join(out)
            + f'<p class="cg-note" style="margin-top:2rem">Every file change is also in the '
              f'<a href="{REPO_URL}/commits/main">site\'s history on GitHub</a>.</p>')
    os.makedirs(os.path.join(ROOT, "changes"), exist_ok=True)
    open(os.path.join(ROOT, "changes", "index.html"), "w", encoding="utf-8").write(
        page(t, d, f"{SITE_URL}changes/", image, body, stamp, prefix="../"))


def log_change(text, kind, pages=(), when=None, approx=False):
    """Append one dated line to data/changes.json (Eastern time, now unless given)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if kind not in CHANGE_TYPES:
        sys.exit(f"--type must be one of: {', '.join(CHANGE_TYPES)}")
    now = datetime.now(ZoneInfo(TZ))
    day, clock = when if when else (now.date().isoformat(), now.strftime("%-I:%M %p"))
    rows = [r for r in load_rows_for_links()]
    links = []
    for p in pages:
        p = p.strip("/")
        r = next((x for x in rows if x["slug"] == p), None)
        label = r["credit_union"].replace(" Federal Credit Union", "").replace(" Credit Union", "") if r else p
        links.append({"label": label, "path": p + "/" if p else ""})
    e = {"date": day, "time": clock, "type": kind, "text": " ".join(text.split())}
    if approx:
        e["approx"] = True
    if links:
        e["links"] = links
    entries = load_changes() + [e]
    with open(CHANGES, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"Logged: {day} {clock} [{kind}] {e['text']}")


def load_rows_for_links():
    return load()


def check_logged():
    """Warn when files changed since the last commit but data/changes.json did not."""
    import subprocess
    try:
        out = subprocess.run(["git", "-C", ROOT, "status", "--porcelain"], capture_output=True, text=True, check=True).stdout
    except Exception:
        return
    changed = [l[3:] for l in out.splitlines() if l.strip()]
    if changed and not any(c.endswith("data/changes.json") for c in changed):
        print("Reminder: files changed but data/changes.json has no new line. "
              "Log it with: python3 scripts/publish.py log --type <type> --text \"...\"")


def check_sizes():
    big = [os.path.join(dp, f) for dp, _, fs in os.walk(ROOT) if "/.git" not in dp
           for f in fs if os.path.getsize(os.path.join(dp, f)) > MAX_BYTES]
    if big:
        sys.exit("Files over 50 MB: " + ", ".join(big))


# ----------------------------------------------------------------- commands
def render_cards(rows, slugs=(), force=False):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import og
    og.home_png()  # the count can change with any publish
    for r in rows:
        png = os.path.join(ROOT, r["slug"], "og.png")
        if force or r["slug"] in slugs or not os.path.exists(png):
            og.bank_png(r)


def money_card(m):
    """Card figure: $1.23B, $114M, $8.4M, $787K, or whole dollars under $10,000 ($5,380)."""
    if m >= 1000: return f"${m/1000:.2f}B"
    if m >= 100: return f"${m:.0f}M"
    if m >= 1: return f"${m:.1f}M"
    if m >= 0.01: return f"${m*1000:,.0f}K"
    return f"${m*1e6:,.0f}"


def method_text(d, read_on):
    F, fail = d["facts"], d["failure"]
    loss = ("The estimated loss to the Share Insurance Fund is from the NCUA Office of Inspector General"
            if fail.get("est_loss_m") else "The NCUA had not published a loss estimate")
    return (f"Quarterly figures cover {F['first_quarter']} to {F['last_quarter']} and come from "
            f"{d['credit_union']['name']}'s 5300 call reports as published by the NCUA, in dollars as filed. "
            f"Income items are filed year to date and converted to single quarters; margins and cost of funds use "
            f"average balances. The CU Texas ratio and other ratios are computed from the call report lines (definitions "
            f"in Data notes), and every figure was recomputed independently before publishing. {loss}; the closing "
            f"date, acquirer and grounds for closing are from the NCUA's announcement. Data was read on {read_on}.")


def cmd_add(a):
    """Publish a report folder made by fetch_bank.py + render_report.py (and passed by verify.py)."""
    src = os.path.abspath(a.dir)
    d = json.load(open(os.path.join(src, "data.json")))
    n = json.load(open(os.path.join(src, "narrative.json")))
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from render_report import fill
    F, fail, bank = d["facts"], d["failure"], d["credit_union"]
    year = fail["closed"][:4]
    slug = f"{year}/{a.slug}"
    if not any(f.get("slug") == a.slug and f["closed"] == fail["closed"] for f in load(FAILURES)):
        sys.exit(f"{a.slug} (closed {fail['closed']}) is not in data/failures.json; add it to data/failures.json first.")
    dest = os.path.join(ROOT, slug)
    os.makedirs(dest, exist_ok=True)
    for name in ("data.json", "narrative.json", "report.html"):
        if os.path.abspath(os.path.join(src, name)) != os.path.abspath(os.path.join(dest, name)):
            shutil.copyfile(os.path.join(src, name), os.path.join(dest, name))
    write_csv(slug)

    import og
    read_on = date.today().strftime("%b %-d, %Y")
    sources = [f'{s["label"]}|{s["url"]}' for s in d["sources"]]
    for e in n.get("external", {}).values():
        sources.append(f'{e["label"]}|{e["url"]}')
    seen, uniq = set(), []
    for s in sources:
        if s.rsplit("|", 1)[1] not in seen:
            seen.add(s.rsplit("|", 1)[1]); uniq.append(s)
    set_method(slug, method_text(d, read_on), uniq)

    cost = F.get("est_loss_m")
    spec = {"place": f'{bank["city"]}, {bank["state"]}', "acquirer": fail.get("acquirer") or "",
            "kind": fail["kind"],
            "assets": money_card(F["assets_last_m"]), "assets_note": f'{F["last_quarter"]} call report',
            "cost": money_card(cost) if cost else "Pending",
            "cost_note": "Inspector general" if cost else "Not yet estimated"}
    json.dump(spec, open(os.path.join(dest, "og.json"), "w"), indent=2, ensure_ascii=False)

    rows = load()
    today = date.today().isoformat()
    row = {"slug": slug, "year": int(year), "credit_union": bank["name"], "city": bank["city"], "state": bank["state"],
           "closed": fail["closed"], "acquirer": fail.get("acquirer"), "kind": fail["kind"],
           "headline": fill(n["headline"], F, n.get("external", {})), "added": today,
           "published_at": og.now_iso()}
    if a.preliminary:
        row["preliminary"] = True
    old = next((r for r in rows if r["slug"] == slug), None)
    if old:
        row["added"] = old["added"]
        row["published_at"] = old.get("published_at") or row["published_at"]
        if row["added"] != today:
            row["updated"] = today
    rows = [r for r in rows if r["slug"] != slug] + [row]
    save(rows)
    if a.change:
        log_change(a.change, "Report update" if old else "New report", [slug])
    elif old:
        log_change(f"Updated the report on {bank['name']}.", "Report update", [slug])
    else:
        log_change(f"Added a report on {bank['name']}, {KIND[fail['kind']].replace('Liquidated', 'liquidated')} "
                   f"{fmt_date(fail['closed'])}.", "New report", [slug])
    render_cards(rows, slugs=[slug])
    cmd_build(None)


def cmd_og(a):
    log_change(a.change, "Share images", a.slug)
    rows = load()
    render_cards(rows, slugs=a.slug, force=not a.slug)
    cmd_build(None)


def cmd_build(_):
    rows = load()
    for r in rows:
        build_page(r["slug"], r)
    build_index(rows)
    check_sizes()
    print(f"Built {len(rows)} report page(s), the home page, the year pages and the Changes page")
    check_logged()


def cmd_log(a):
    when = (a.date, a.time) if a.date and a.time else None
    if bool(a.date) != bool(a.time):
        sys.exit("Give --date and --time together, or neither")
    log_change(a.text, a.type, a.page, when, a.approx)
    cmd_build(None)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("add", help="Publish a verified report folder (data.json, narrative.json, report.html)")
    p.add_argument("--slug", required=True)
    p.add_argument("--dir", required=True)
    p.add_argument("--preliminary", action="store_true")
    p.add_argument("--change", help="Line for the Changes page (default: Added/Updated the report on ...)")
    p.set_defaults(fn=cmd_add)
    sp.add_parser("build").set_defaults(fn=cmd_build)
    o = sp.add_parser("og")
    o.add_argument("--slug", action="append", default=[])
    o.add_argument("--change", required=True, help="Line for the Changes page: what changed on the cards and why")
    o.set_defaults(fn=cmd_og)
    g = sp.add_parser("log", help="Add a dated line to the public Changes page and rebuild")
    g.add_argument("--text", required=True)
    g.add_argument("--type", required=True, help=", ".join(CHANGE_TYPES))
    g.add_argument("--page", action="append", default=[], help="Page it touched, e.g. 2026/nano-banc (repeatable)")
    g.add_argument("--date", help="YYYY-MM-DD, Eastern (default today)")
    g.add_argument("--time", help='e.g. "9:15 PM", Eastern (default now)')
    g.add_argument("--approx", action="store_true", help="The time is approximate")
    g.set_defaults(fn=cmd_log)
    a = ap.parse_args()
    a.fn(a)
