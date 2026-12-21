#!/usr/bin/env python3
"""Render a credit union failure report from data.json + narrative.json into report.html.

    python3 scripts/render_report.py --dir 2026/nano-banc [--out path/report.html]

Narrative text never types a figure. It cites computed facts as placeholders:
    {nwr_last:pct1}    -> -145.4%       {delinquent_last_m:usd} -> $0.6 million
    {est_loss_m:usd}   -> $97 million   {worst_quarter}         -> Q1 2026
    {closed:date}      -> Sep 30, 2026  {loss_to_assets:x}      -> 1.6 times
    {ext.KEY}          -> an external fact from narrative.json "external", which
                          must carry its own source URL (cited in Method and sources)
Formats: pct0 pct1 pct2 usd usd0 usd1 usdabs usdk usdkabs usdd x date int raw (default raw). usdk shows $ millions in thousands,
usdd in whole dollars, for very small credit unions.

narrative.json fields:
  headline     one-line finding (home list, og:description)
  dek          two or three sentences under the title
  sections     {texas|credit|margin|funding|income|capital|resolution: {h2, p}}
               each h2 states the finding; p explains it
  annotations  [{chart, series?, quarter, text, dx, dy, anchor, wide_only?}]
  timeline     [{date: YYYY-MM-DD | YYYY-MM | YYYY, text, url}]  regulatory and enforcement events
  notes        extra data notes (strings, placeholders allowed)
  external     {KEY: {value, label, url}}
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "templates", "report.html")
TOKEN = re.compile(r"\{(ext\.)?([a-z0-9_]+)(?::([a-z0-9]+))?\}")
SECTION_ORDER = ["credit", "margin", "funding", "income", "capital", "resolution"]


def fmt_value(v, f):
    if v is None:
        raise ValueError("placeholder has no value")
    if f in ("pct0", "pct1", "pct2"):
        return f"{float(v):.{f[-1]}f}%"
    if f == "usdd":     # $ millions shown in whole dollars, e.g. 0.00537985 -> $5,380
        a, sign = abs(float(v)), "−" if float(v) < 0 else ""
        return f"{sign}${round(a * 1e6):,}"
    if f == "usdk":     # tiny banks: $ millions shown in thousands, e.g. 0.067 -> $67,000
        a, sign = abs(float(v)), "−" if float(v) < 0 else ""
        k = round(a * 1000)
        return f"{sign}$0" if k == 0 else f"{sign}${k:,},000"
    if f == "usdkabs":  # magnitude only, in thousands
        return fmt_value(abs(float(v)), "usdk")
    if f == "usdabs":   # magnitude only, for "lost $75.3 million"
        return fmt_value(abs(float(v)), "usd1")
    if f in ("usd", "usd0", "usd1"):
        a, sign = abs(float(v)), "−" if float(v) < 0 else ""
        if a >= 1000:
            return f"{sign}${a/1000:.2f}".rstrip("0").rstrip(".") + " billion"
        if f == "usd0" or (f == "usd" and a >= 100):
            return f"{sign}${a:.0f} million"
        return f"{sign}${a:.1f} million"
    if f == "x":
        return f"{float(v):.1f} times".replace(".0 times", " times")
    if f == "int":
        return f"{int(round(float(v))):,}"
    if f == "date":
        return dt.date.fromisoformat(v).strftime("%B %-d, %Y")
    return str(v)


def money(v):
    """Short dollar label for widgets: whole dollars under $10,000, thousands under $1 million, else $M/$B."""
    a = abs(float(v))
    if a < 0.01:
        return fmt_value(v, "usdd")
    if a < 1:  # whole dollars when the figure is known to the dollar ($152,877), else thousands
        return fmt_value(v, "usdd" if round(a * 1e6) % 1000 else "usdk")
    return fmt_value(v, "usd").replace(" million", "M").replace(" billion", "B")


def fill(text, facts, external):
    def sub(m):
        ext, key, f = m.group(1), m.group(2), m.group(3) or "raw"
        if ext:
            if key not in external:
                raise KeyError(f"unknown external fact {{ext.{key}}}")
            return str(external[key]["value"])
        if key not in facts:
            raise KeyError(f"unknown fact {{{key}}}")
        try:
            return fmt_value(facts[key], f)
        except ValueError:
            raise ValueError(f"fact {{{key}}} is empty for this bank; rewrite that sentence")
    return TOKEN.sub(sub, text)


def esc(s):
    return html.escape(s, quote=False)


def table(quarters, cols):
    head = "".join(f"<th>{esc(lbl)}</th>" for lbl, _, _ in cols)
    rows = []
    for q in quarters:
        cells = []
        for _, key, f in cols:
            v = q["metrics"][key]
            cells.append("<td>n/a</td>" if v is None else f"<td>{fmt_value(v, f).replace(' million', 'M').replace(' billion', 'B')}</td>")
        rows.append(f"<tr><td>{q['quarter']}</td>{''.join(cells)}</tr>")
    return (f'<details class="tbl"><summary>Show the numbers</summary><div class="tbl-wrap"><table class="data">'
            f'<thead><tr><th>Quarter</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div></details>')


def chart_meta(d):
    """Captions, screen-reader text and default readouts, written from the data."""
    F, b = d["facts"], d["credit_union"]["name"]
    p1 = lambda v: "n/a" if v is None else f"{v:.1f}%"
    u = money
    cap = {
        "texas": "CU Texas ratio: loans two or more months delinquent plus foreclosed assets, as a share of net worth plus loan loss reserves, minus goodwill and other intangibles",
        "credit": "Loans two or more months delinquent vs. allowance for loan losses",
        "margin": "Cost of funds vs. net interest margin on assets, annualized by quarter",
        "funding": "Share of shares, deposits and borrowings",
        "income": "Quarterly net income",
        "capital": "Net worth ratio. Dashed lines mark the 7% well capitalized and 6% adequately capitalized levels",
    }
    aria = {
        "texas": f"Line chart: {b} CU Texas ratio went from {p1(F['texas_first'])} in {F['first_quarter']} to {p1(F['texas_last'])} in {F['texas_last_defined_quarter']}.",
        "credit": f"Line chart: delinquent loans went from {u(F['delinquent_first_m'])} to {u(F['delinquent_last_m'])}; reserves from {u(F['allowance_first_m'])} to {u(F['allowance_last_m'])}.",
        "margin": f"Line chart: cost of funds went from {p1(F['cof_first'])} to {p1(F['cof_last'])}; net interest margin from {p1(F['nim_first'])} to {p1(F['nim_last'])}.",
        "funding": f"Line chart: checking (share drafts) went from {p1(F['checking_first'])} to {p1(F['checking_last'])} of shares; outside money (non-member deposits and borrowings) from {p1(F['outside_first'])} to {p1(F['outside_last'])}.",
        "income": f"Bar chart of quarterly net income; the largest loss was {u(F['worst_net_income_m'])} in {F['worst_quarter']}.",
        "capital": f"Line chart: net worth ratio went from {p1(F['nwr_first'])} to {p1(F['nwr_last'])}.",
    }
    readout = {
        "texas": f"Tap or hover a chart for any quarter. {F['n_quarters']} quarters of call reports, {F['first_quarter']} to {F['last_quarter']}.",
        "credit": (f"Reserves covered {p1(F['coverage_last'])} of delinquent loans in {F['last_quarter']}."
                   if F.get("coverage_last") is not None else f"No loans were delinquent in {F['last_quarter']}."),
        "margin": f"Assets yielded {p1(F['yield_last'])} in {F['last_quarter']}.",
        "funding": f"Outside money peaked at {p1(F['outside_peak'])} of funding in {F['outside_peak_quarter']}.",
        "income": f"Cumulative net income, {F['first_quarter']} to {F['last_quarter']}: {u(F['cum_net_income_m'])}.",
        "capital": f"Net worth went from {u(F['net_worth_first_m'])} to {u(F['net_worth_last_m'])}.",
    }
    return {k: {"caption": cap[k], "aria": aria[k], "readout": readout[k]} for k in cap}


TABLES = {
    "texas": [("CU Texas ratio", "texas_ratio", "pct1")],
    "credit": [("Delinquent", "delinquent_m", "usd1"), ("Reserves", "allowance_m", "usd1"), ("Coverage", "reserve_coverage", "pct0")],
    "margin": [("Cost of funds", "cost_of_funds", "pct2"), ("NIM", "nim", "pct2"), ("Asset yield", "asset_yield", "pct2")],
    "funding": [("Checking", "checking_share", "pct1"), ("Outside money", "outside_share", "pct1")],
    "income": [("Net income", "net_income_m", "usd1"), ("Provision", "provision_m", "usd1"), ("Non-int. expense", "noninterest_expense_m", "usd1")],
    "capital": [("Net worth ratio", "net_worth_ratio", "pct2"), ("Net worth", "net_worth_m", "usd1"), ("Assets", "assets_m", "usd1")],
}


def figure(key, meta, quarters):
    return (f'<figure><figcaption>{esc(meta["caption"])}</figcaption>'
            f'<div class="chart" id="c-{key}"></div>'
            f'<p class="readout" id="c-{key}-readout" aria-live="polite"></p>'
            f'{table(quarters, TABLES[key])}</figure>')


def resolution_block(d, fill_):
    F, fail = d["facts"], d["failure"]
    assets, loss = F.get("assets_last_exact_m") or F["assets_last_m"], F.get("est_loss_m")
    u = money
    top = max(assets, loss or 0)
    rows = [f'<div class="split-row"><p class="split-title">Total assets, {F["last_quarter"]} call report</p>'
            f'<div class="bar"><div class="seg keep" style="flex:{assets}"></div><div class="seg dim" style="flex:{top - assets}"></div></div>'
            f'<div class="legend"><div>Assets<strong>{u(assets)}</strong></div></div></div>']
    if loss:
        rows.append(f'<div class="split-row"><p class="split-title">Estimated loss to the Share Insurance Fund</p>'
                    f'<div class="bar"><div class="seg hatch" style="flex:{loss}"></div><div class="seg dim" style="flex:{top - loss}"></div></div>'
                    f'<div class="legend"><div>Est. loss<strong>{u(loss)}</strong></div></div></div>')
    label = f"Total assets {u(assets)}" + (f"; estimated loss to the Share Insurance Fund {u(loss)}" if loss else "")
    src = "NCUA Office of Inspector General" if loss else "No loss estimate published yet"
    return (f'<figure><figcaption>Resolution, $ millions</figcaption>'
            f'<div class="split" role="img" aria-label="{html.escape(label, quote=True)}.">{"".join(rows)}</div>'
            f'<p class="readout">Source: {esc(F["last_quarter"])} call report; loss estimate from the {src}.</p></figure>')


BANDS = [(7, "b-well", "Well capitalized, 7% or more"), (6, "b-adequate", "Adequate, 6% to 7%"),
         (4, "b-under", "Undercapitalized, 4% to 6%"), (2, "b-sig", "Significantly under, 2% to 4%"),
         (-1e9, "b-crit", "Critically under, below 2%")]


def lens_widget(kind, d, F):
    L = d.get("lenses", {})
    u = money
    if kind == "nwr":
        cells = []
        for p in L.get("net_worth", []):
            cls, lab = next((c, l) for lim, c, l in BANDS if p["value"] >= lim)
            cells.append(f'<span class="{cls}" title="{esc(p["quarter"])}: {p["value"]:.1f}%"></span>')
        key = "".join(f'<span><i class="{c}"></i>{esc(l)}</span>' for _, c, l in BANDS)
        first, last = L["net_worth"][0]["quarter"], L["net_worth"][-1]["quarter"]
        return (f'<div class="bands" role="img" aria-label="Capital band each quarter, {esc(first)} to {esc(last)}">{"".join(cells)}</div>'
                f'<p class="src" style="display:flex;justify-content:space-between"><span>{esc(first)}</span><span>{esc(last)}</span></p>'
                f'<div class="bands-key">{key}</div>')
    if kind == "loans":
        m = L["loan_mix_before"]
        if not m["rows"]:
            return f'<p class="src">Share of loans, {esc(m["quarter"])} call report: no loans on the books</p>'
        rows = "".join(f'<span>{esc(r["label"])}</span><span class="track"><span class="fill" style="display:block;width:{max(r["share"],0.5)}%"></span></span>'
                       f'<span class="num">{r["share"]:.0f}%</span>' for r in m["rows"])
        return (f'<p class="src">Share of loans, {esc(m["quarter"])} call report, total {u(m["total_m"])}</p>'
                f'<div class="hbar">{rows}</div>')
    if kind == "fom":
        f = L["fom"]
        items = [("Membership type", f["tom_label"].capitalize()), ("Chartered", f["year_opened"] or "Not given"),
                 ("Low-income designation", "Yes" if f["low_income"] else "No"),
                 ("Minority depository institution", "Yes" if f["mdi"] else "No")]
        return '<div class="facts">' + "".join(f'<div>{esc(k)}<strong>{esc(v)}</strong></div>' for k, v in items) + "</div>"
    if kind == "fund":
        fd = L["fund"]
        items = [("Est. loss, this failure", u(F["est_loss_m"]) if F.get("est_loss_m") else "Not published"),
                 ("Fund assets, " + fd["as_of"], u(fd["total_assets_m"])),
                 ("Share of the fund", ("Under 0.01%" if F["loss_share_of_fund"] < 0.005 else f'{F["loss_share_of_fund"]:.2f}%') if F.get("loss_share_of_fund") is not None else "Not published"),
                 (("All failures in 2026 so far, NCUA", u(fd["ytd_losses_m"])) if F.get("closed", "")[:4] == "2026"
                  else (f'All {F.get("closed", "")[:4]} failures listed here', u(F["year_losses_m"])))]
        return '<div class="facts">' + "".join(f'<div>{esc(k)}<strong>{esc(v)}</strong></div>' for k, v in items) + "</div>"
    if kind == "mergers":
        rows = "".join(f'<tr><td>{esc(m["credit_union"])}</td><td>{esc(m["acquirer"] or "Not named")}</td>'
                       f'<td class="r">{esc(dt.date.fromisoformat(m["closed"]).strftime("%b %Y"))}</td>'
                       f'<td class="r">{esc("Not yet published" if m["cost_m"] is None else fmt_value(m["cost_m"], "usdd") if m["cost_m"] < 1 else u(m["cost_m"]))}</td></tr>'
                       for m in sorted(L["mergers"], key=lambda m: m["closed"], reverse=True))
        return ('<div class="scroll"><table class="mtable"><thead><tr><th>Credit union</th><th>Merged into</th>'
                f'<th class="r">Date</th><th class="r">Fund cost</th></tr></thead><tbody>{rows}</tbody></table></div>')
    return ""


def lenses_block(d, n, f):
    if not n.get("lenses"):
        return ""
    F = d["facts"]
    parts = [f'<section id="measures"><h2>{esc(f(n.get("lenses_h2") or "Credit union measures"))}</h2>']
    if n.get("lenses_intro"):
        parts.append(f'<p>{esc(f(n["lenses_intro"]))}</p>')
    for i, l in enumerate(n["lenses"], 1):
        src = " · ".join(f'<a href="{html.escape(s["url"], quote=True)}" target="_blank" rel="noopener">{esc(s["label"])}</a>'
                         for s in l.get("sources", []))
        parts.append(f'<div class="lens" id="measure-{esc(l["key"])}"><h3>{i}. {esc(f(l["h3"]))}</h3>'
                     f'<span class="tag">{esc(l["trust"])}</span><p>{esc(f(l["p"]))}</p>'
                     f'{lens_widget(l.get("widget"), d, F)}'
                     f'<p class="src">Sources: {src}</p></div>')
    parts.append("</section>")
    return "".join(parts)


def render(d, n):
    F = d["facts"]
    ext = n.get("external", {})
    f = lambda s: fill(s, F, ext)
    meta = chart_meta(d)
    sec = n["sections"]
    out = []
    out.append(f'<section class="hero" style="padding-top:0"><h1>{esc(f(n.get("title") or "How " + d["credit_union"]["name"] + " failed"))}</h1>'
               f'<p class="dek">{esc(f(n["dek"]))}</p>')
    if "texas" in sec:
        out.append(f'<p>{esc(f(sec["texas"]["p"]))}</p>')
    out.append(figure("texas", meta["texas"], d["quarters"]) + "</section>")
    for key in SECTION_ORDER:
        if key not in sec:
            continue
        s = sec[key]
        body = resolution_block(d, f) if key == "resolution" else figure(key, meta[key], d["quarters"])
        out.append(f'<section><h2>{esc(f(s["h2"]))}</h2><p>{esc(f(s["p"]))}</p>{body}</section>')
    if n.get("timeline"):
        items = []
        for e in sorted(n["timeline"], key=lambda e: e["date"]):
            ln = len(e["date"])   # YYYY-MM-DD, YYYY-MM, or YYYY when only the year is known
            day = (dt.date.fromisoformat(e["date"]).strftime("%B %-d, %Y") if ln == 10
                   else dt.date.fromisoformat(e["date"] + "-01").strftime("%B %Y") if ln == 7
                   else e["date"])
            src = f' <a href="{html.escape(e["url"], quote=True)}" target="_blank" rel="noopener">Source</a>' if e.get("url") else ""
            items.append(f'<li><time datetime="{e["date"]}">{day}</time>{esc(f(e["text"]))}{src}</li>')
        out.append(f'<section><h2>{esc(f(n.get("timeline_h2") or "How regulators responded"))}</h2>'
                   f'<ol class="timeline">{"".join(items)}</ol></section>')

    out.append(lenses_block(d, n, f))
    notes = [f(x) for x in n.get("notes", [])]
    for c in d["checks"]:
        if c["status"] in ("warn", "fail"):
            notes.append(c["detail"])
    foot = ['<h2>Data notes</h2>',
            f'<p>Figures are from the credit union\'s 5300 call reports as published by the NCUA, {F["first_quarter"]} to {F["last_quarter"]}, '
            f'and from the NCUA\'s announcements and its Office of Inspector General. Income is filed year to date; quarterly figures are the differences.</p>',
            '<p>CU Texas ratio = (loans two or more months delinquent + foreclosed and repossessed assets) / '
            '(net worth + allowance for loan losses - goodwill - other intangible assets), from call report lines '
            '(041B + 798A) / (997 + AS0048 - 009D2 - AS0032), with 719 in place of AS0048 before a credit union adopted CECL loss accounting. It adapts the bank '
            'Texas ratio to credit unions: net worth stands in for bank equity, intangibles are taken out as banks take them '
            'out of tangible equity, and delinquency starts at two months rather than the 90 days banks use. '
            'Net worth ratio = net worth / total assets; the NCUA treats 7% as well '
            'capitalized and 6% as adequately capitalized. Net interest margin and asset yield are each quarter\'s interest '
            'income (net of interest expense for the margin), annualized, over average total assets; credit unions do not '
            'report earning assets. Cost of funds is interest and dividend expense, annualized, over average shares, deposits '
            'and borrowings. Outside money is non-member deposits plus borrowings, as a share of shares, deposits and borrowings.</p>']
    if notes:
        foot.append("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in notes) + "</ul>")

    payload = {"quarters": [q["quarter"] for q in d["quarters"]],
               "series": {k: [p["value"] for p in v] for k, v in d["series"].items()},
               "charts": {k: {"aria": v["aria"], "readout": v["readout"]} for k, v in meta.items()},
               "annotations": [dict(a, text=f(a["text"])) for a in n.get("annotations", [])]}
    title = f(n.get("title") or "How " + d["credit_union"]["name"] + " failed")
    t = open(TEMPLATE, encoding="utf-8").read()
    return (t.replace("__TITLE__", esc(title))
             .replace("__DESC__", html.escape(f(n["headline"]), quote=True))
             .replace("__BODY__", "\n".join(out))
             .replace("__NOTES__", "\n".join(foot))
             .replace("__DATA__", json.dumps(payload).replace("</", "<\\/")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="folder holding data.json and narrative.json")
    ap.add_argument("--out")
    a = ap.parse_args()
    d = json.load(open(os.path.join(a.dir, "data.json")))
    n = json.load(open(os.path.join(a.dir, "narrative.json")))
    try:
        page = render(d, n)
    except (KeyError, ValueError) as e:
        sys.exit(f"narrative.json: {e}")
    out = a.out or os.path.join(a.dir, "report.html")
    open(out, "w", encoding="utf-8").write(page)
    print(out)


if __name__ == "__main__":
    main()
