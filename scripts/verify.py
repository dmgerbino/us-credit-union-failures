#!/usr/bin/env python3
"""Verify a credit union failure report before it is published. Exit 1 on any failure.

    python3 scripts/verify.py --dir 2026/nano-banc

Checks, each independent of the code that produced the numbers:
  1. Recompute every charted metric from the raw call report fields in
     data.json with a separate implementation, and compare.
  2. The narrative types no figures of its own: every number is a {placeholder}
     resolved from data.json facts or a sourced external fact. Allowed literals:
     years, quarter names, and the supervisory thresholds 100%, 7%, 6%, 4% and 2%.
  3. Every placeholder resolves to a non-empty value, and every external fact
     has a source URL.
  4. report.html carries exactly the series in data.json, and no unfilled
     placeholder survives in the page.
  5. No data check in data.json has status "fail".
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_report import TOKEN, fill  # noqa: E402

TOL = 0.05
# Supervisory thresholds: Texas ratio 100%; NCUA prompt corrective action net worth
# levels 7% (well capitalized), 6% (adequately), 4% (undercapitalized) and 2% (critically).
ALLOWED = re.compile(r"\b(19|20)\d{2}\b|\bQ[1-4]\b|\b(100|7|6|4|2)%")


def f0(v):
    return 0.0 if v is None else float(v)


def recompute(q, prev):
    """Second, deliberately plain implementation of the metric formulas (NCUA 5300 lines)."""
    r, p = q["raw"], prev["raw"]
    same = q["period"][:4] == prev["period"][:4]
    flow = lambda k: f0(r.get(k)) - (f0(p.get(k)) if same else 0)
    mean = lambda f: (f(r) + f(p)) / 2
    div = lambda a, b: None if not b else 100 * a / b
    acl = f0(r.get("ACCT_AS0048")) or f0(r.get("ACCT_719"))
    cap = f0(r.get("ACCT_997")) + acl - f0(r.get("ACCT_009D2")) - f0(r.get("ACCT_AS0032"))
    funds = lambda x: f0(x.get("ACCT_018")) + f0(x.get("ACCT_860C"))
    return {
        "texas_ratio": div(f0(r.get("ACCT_041B")) + f0(r.get("ACCT_798A")), cap) if cap > 0 else None,
        "delinquent_m": f0(r.get("ACCT_041B")) / 1e6,
        "allowance_m": acl / 1e6,
        "nim": div(4 * (flow("ACCT_115") - flow("ACCT_350")), mean(lambda x: f0(x.get("ACCT_010")))),
        "cost_of_funds": div(4 * flow("ACCT_350"), mean(funds)),
        "outside_share": div(f0(r.get("ACCT_880")) + f0(r.get("ACCT_860C")), funds(r)),
        "checking_share": div(f0(r.get("ACCT_902")), f0(r.get("ACCT_018"))),
        "net_income_m": flow("ACCT_661A") / 1e6,
        "net_worth_ratio": div(f0(r.get("ACCT_997")), f0(r.get("ACCT_010"))),
    }


def strings(n):
    """Every narrative string that reaches the page."""
    out = [n.get("headline", ""), n.get("title", ""), n.get("dek", "")]
    for s in n.get("sections", {}).values():
        out += [s.get("h2", ""), s.get("p", "")]
    out += [a["text"] for a in n.get("annotations", [])]
    out += [e["text"] for e in n.get("timeline", [])]
    out += n.get("notes", [])
    for l in n.get("lenses", []):
        out += [l.get("h3", ""), l.get("p", ""), l.get("trust", "")]
    out += [n.get("lenses_h2", ""), n.get("lenses_intro", "")]
    return [s for s in out if s]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    a = ap.parse_args()
    d = json.load(open(os.path.join(a.dir, "data.json")))
    n = json.load(open(os.path.join(a.dir, "narrative.json")))
    errors, warns = [], []

    # 1. independent recomputation; needs the quarter before the first charted one
    qs = d["quarters"]
    by_date = {q["period"]: q for q in qs}
    if d.get("prior_raw"):
        by_date[d["prior_period"]] = {"raw": d["prior_raw"], "period": d["prior_period"]}
    for q in qs:
        prev = by_date.get(q["prev_period"])
        if prev is None:
            errors.append(f"{q['quarter']}: prior quarter {q['prev_period']} missing from data.json")
            continue
        mine = recompute(q, prev)
        for k, v in mine.items():
            theirs = q["metrics"][k]
            if (v is None) != (theirs is None) or (v is not None and abs(v - theirs) > TOL * max(1, abs(v) / 100)):
                errors.append(f"{q['quarter']} {k}: data.json has {theirs}, recomputed {v if v is None else round(v, 3)}")
    for k, series in d["series"].items():
        for i, pt in enumerate(series):
            if pt["value"] != qs[i]["metrics"][k]:
                errors.append(f"series {k} {pt['quarter']} doesn't match the quarter's metric")

    # 2-3. narrative figures
    ext = n.get("external", {})
    for key, e in ext.items():
        if not str(e.get("url", "")).startswith("http"):
            errors.append(f"external fact {key} has no source URL")
    for s in strings(n):
        bare = TOKEN.sub("", s).replace(d["credit_union"]["name"], "")  # a name may hold a number (Teamsters Local 92)
        bare = ALLOWED.sub("", bare)
        bare = re.sub(r"\b(January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}\b", "", bare)
        if re.search(r"\d", bare):
            errors.append(f"literal number in narrative (use a placeholder): {s[:90]}")
        try:
            fill(s, d["facts"], ext)
        except (KeyError, ValueError) as e:
            errors.append(f"{e} in: {s[:80]}")

    # 4. the page
    page_path = os.path.join(a.dir, "report.html")
    if os.path.exists(page_path):
        page = open(page_path, encoding="utf-8").read()
        m = re.search(r'<script type="application/json" id="report-data">(.*?)</script>', page, re.S)
        payload = json.loads(m.group(1).replace("<\\/", "</")) if m else {}
        for k, series in d["series"].items():
            if payload.get("series", {}).get(k) != [p["value"] for p in series]:
                errors.append(f"report.html series {k} differs from data.json")
        visible = re.sub(r"<script.*?</script>", "", page, flags=re.S)
        if TOKEN.search(visible):
            errors.append("report.html has an unfilled placeholder: " + TOKEN.search(visible).group(0))
    else:
        warns.append("report.html not rendered yet; page checks skipped")

    # 5. data checks
    for c in d.get("checks", []):
        if c["status"] == "fail":
            errors.append(f"data check {c['id']}: {c['detail']}")
        elif c["status"] == "warn":
            warns.append(f"data check {c['id']}: {c['detail']}")

    for w in warns:
        print("WARN", w)
    for e in errors:
        print("FAIL", e)
    print("PASS" if not errors else f"FAIL: {len(errors)} problem(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
