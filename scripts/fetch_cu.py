#!/usr/bin/env python3
"""Build a failed credit union's data.json from NCUA 5300 call report data.

    python3 scripts/fetch_cu.py --slug jackson-area-federal-credit-union [--quarters 20]

Reads the credit union's row in data/failures.json (charter number, closing date) and
the last call report it filed before closing, then 20 quarters back (plus one more for
averages and year-to-date differences). Writes <year>/<slug>/data.json.
"""
import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ncua  # noqa: E402

ROOT = ncua.ROOT


def qlabel(q):
    y, m = q.split("-")
    return f"Q{int(m) // 3} {y}"


def g(r, k):
    v = r.get(k)
    return 0.0 if v is None else float(v)


def pct(a, b):
    return None if not b else round(100.0 * a / b, 2)


def M(v):
    return round(v / 1e6, 3)


def flows(r, p, q, pq):
    """Single-quarter amounts from year-to-date filings."""
    same = q[:4] == pq[:4]
    return {k: g(r, k) - (g(p, k) if same else 0.0) for k in ncua.YTD}


def compute(rows):
    """rows: [(quarter, raw)] oldest first; the first is only the prior for averages."""
    out = []
    for i in range(1, len(rows)):
        (pq, p), (q, r) = rows[i - 1], rows[i]
        f = flows(r, p, q, pq)
        acl = g(r, "ACCT_AS0048") or g(r, "ACCT_719")
        nw = g(r, "ACCT_997")
        intangibles = g(r, "ACCT_009D2") + g(r, "ACCT_AS0032")
        cap = nw + acl - intangibles  # CU Texas ratio: tangible net worth plus loan loss allowance
        problem = g(r, "ACCT_041B") + g(r, "ACCT_798A")
        avg_assets = (g(r, "ACCT_010") + g(p, "ACCT_010")) / 2
        funds = lambda x: g(x, "ACCT_018") + g(x, "ACCT_860C")
        avg_funds = (funds(r) + funds(p)) / 2
        provision = f["ACCT_IS0017"] if r.get("ACCT_IS0017") is not None else f["ACCT_300"]
        m = {
            "texas_ratio": pct(problem, cap) if cap > 0 else None,
            "delinquent_m": M(g(r, "ACCT_041B")),
            "allowance_m": M(acl),
            "intangibles_m": M(intangibles),
            "reserve_coverage": pct(acl, g(r, "ACCT_041B")),
            "delinquency_rate": pct(g(r, "ACCT_041B"), g(r, "ACCT_025B")),
            "nim": pct((f["ACCT_115"] - f["ACCT_350"]) * 4, avg_assets),
            "cost_of_funds": pct(f["ACCT_350"] * 4, avg_funds),
            "asset_yield": pct(f["ACCT_115"] * 4, avg_assets),
            "checking_share": pct(g(r, "ACCT_902"), g(r, "ACCT_018")),
            "outside_share": pct(g(r, "ACCT_880") + g(r, "ACCT_860C"), funds(r)),
            "net_income_m": M(f["ACCT_661A"]),
            "provision_m": M(provision),
            "noninterest_expense_m": M(f["ACCT_671"]),
            "net_worth_ratio": pct(nw, g(r, "ACCT_010")),
            "net_worth_m": M(nw),
            "assets_m": M(g(r, "ACCT_010")),
            "loans_m": M(g(r, "ACCT_025B")),
            "shares_m": M(g(r, "ACCT_018")),
            "cash_m": M(g(r, "ACCT_AS0009") if r.get("ACCT_AS0009") is not None else g(r, "ACCT_730A") + g(r, "ACCT_730B")),
            "nonmember_m": M(g(r, "ACCT_880")),
            "borrowings_m": M(g(r, "ACCT_860C")),
            "members": int(g(r, "ACCT_083")),
        }
        out.append({"quarter": qlabel(q), "period": q, "prev_period": pq, "raw": r, "flows": f, "metrics": m})
    return out


def run_checks(qs, fail, name_seen):
    checks = []
    add = lambda cid, status, detail: checks.append({"id": cid, "status": status, "detail": detail})
    n = len(qs)
    opened = (qs[-1]["raw"].get("year_opened") or "").strip()
    # A credit union chartered inside the window has had no more quarters to file. With 4 or
    # more charted quarters it gets a shorter report, with a data note saying why.
    young = opened.isdigit() and int(opened) >= int(qs[0]["prev_period"][:4])
    if n >= 8:
        add("quarters", "info", f"{n} quarters of 5300 call reports.")
    elif young and n >= 4:
        add("quarters", "warn", f"This is a shorter report: the credit union was chartered in {opened}, so it filed only "
            f"{n} quarters of call reports after its first, {qs[0]['quarter']} to {qs[-1]['quarter']}, not the five years "
            "charted for older credit unions.")
    else:
        add("quarters", "fail", f"{n} quarters of 5300 call reports.")
    bad = []
    for q in qs:
        rep = q["raw"].get("ACCT_998")
        ours = q["metrics"]["net_worth_ratio"]
        if rep is not None and ours is not None and abs(rep / 100 - ours) > 0.15:
            bad.append(f'{q["quarter"]} ({ours:.2f}% computed, {rep / 100:.2f}% filed)')
    add("net_worth_ratio", "warn" if bad else "info",
        "Net worth ratio computed from net worth and total assets differs from the ratio filed in " + ", ".join(bad) + "."
        if bad else "Computed net worth ratio matches the ratio filed every quarter.")
    gaps = [q["quarter"] for q in qs if q["metrics"]["texas_ratio"] is None]
    if gaps:
        add("texas_gap", "warn", "The CU Texas ratio is not shown for " + ", ".join(gaps) +
            ", when net worth plus loan loss reserves, less intangibles, was zero or negative; the ratio has no meaning there.")
    last = qs[-1]
    if fail.get("assets_m"):
        a, b = fail["assets_m"], last["metrics"]["assets_m"]
        status = "info" if abs(a - b) / max(a, b) <= 0.1 else "warn"
        amt = lambda m: f"${m:.1f} million" if m >= 1 else f"${round(m * 1000):,},000"
        add("assets_two_sources", status,
            f"Total assets: about {amt(a)} in the NCUA announcement, {amt(b)} in the {last['quarter']} call report.")
    if name_seen.upper() not in fail["credit_union"].upper():
        add("name", "warn", f"Call report name {name_seen!r} differs from the NCUA name; matched by charter number.")
    return checks


def first(qs, k):
    return next((q["metrics"][k] for q in qs if q["metrics"][k] is not None), None)


def lastv(qs, k):
    return next((q["metrics"][k] for q in reversed(qs) if q["metrics"][k] is not None), None)


def peak(qs, k, low=False):
    vals = [(q["metrics"][k], q["quarter"]) for q in qs if q["metrics"][k] is not None]
    return (min if low else max)(vals) if vals else (None, None)


def facts_from(qs, fail):
    F = {"first_quarter": qs[0]["quarter"], "last_quarter": qs[-1]["quarter"], "n_quarters": len(qs)}
    for k, short in [("texas_ratio", "texas"), ("delinquent_m", "delinquent"), ("allowance_m", "allowance"),
                     ("reserve_coverage", "coverage"), ("delinquency_rate", "delinquency_rate"), ("nim", "nim"),
                     ("cost_of_funds", "cof"), ("asset_yield", "yield"), ("checking_share", "checking"),
                     ("outside_share", "outside"), ("net_worth_ratio", "nwr"), ("net_worth_m", "net_worth"),
                     ("assets_m", "assets"), ("loans_m", "loans"), ("shares_m", "shares"), ("cash_m", "cash"),
                     ("nonmember_m", "nonmember"), ("borrowings_m", "borrowings"), ("members", "members")]:
        sfx = "_m" if k.endswith("_m") else ""
        base = short.removesuffix("_m") if sfx else short
        F[f"{base}_first{sfx}"] = first(qs, k)
        F[f"{base}_last{sfx}"] = lastv(qs, k)
    for k, base in [("texas_ratio", "texas"), ("outside_share", "outside"), ("net_worth_ratio", "nwr"),
                    ("assets_m", "assets"), ("cash_m", "cash")]:
        v, q = peak(qs, k)
        sfx = "_m" if k.endswith("_m") else ""
        F[f"{base}_peak{sfx}"], F[f"{base}_peak_quarter"] = v, q
    cross = next((q["quarter"] for q in qs if (q["metrics"]["texas_ratio"] or 0) >= 100), None)
    F["texas_cross_100"] = cross
    F["texas_last_defined_quarter"] = next((q["quarter"] for q in reversed(qs) if q["metrics"]["texas_ratio"] is not None), None)
    wi = min(range(len(qs)), key=lambda i: qs[i]["metrics"]["net_income_m"])
    w, pw = qs[wi], qs[max(wi - 1, 0)]
    F.update(worst_quarter=w["quarter"], worst_net_income_m=w["metrics"]["net_income_m"],
             cum_net_income_m=round(sum(q["metrics"]["net_income_m"] for q in qs), 3),
             before_worst_quarter=pw["quarter"],
             expense_worst_m=w["metrics"]["noninterest_expense_m"], expense_before_m=pw["metrics"]["noninterest_expense_m"],
             cash_before_m=pw["metrics"]["cash_m"], cash_worst_m=w["metrics"]["cash_m"],
             cash_drop_m=round(pw["metrics"]["cash_m"] - w["metrics"]["cash_m"], 3),
             loans_before_m=pw["metrics"]["loans_m"], loans_worst_m=w["metrics"]["loans_m"],
             assets_before_m=pw["metrics"]["assets_m"], assets_worst_m=w["metrics"]["assets_m"],
             nwr_before=pw["metrics"]["net_worth_ratio"], nwr_worst=w["metrics"]["net_worth_ratio"],
             net_worth_before_m=pw["metrics"]["net_worth_m"], net_worth_worst_m=w["metrics"]["net_worth_m"],
             delinquency_rate_before=pw["metrics"]["delinquency_rate"], texas_before=pw["metrics"]["texas_ratio"],
             outside_before=pw["metrics"]["outside_share"], nonmember_before_m=pw["metrics"]["nonmember_m"],
             members_before=pw["metrics"]["members"])
    losses = [q for q in qs if q["metrics"]["net_income_m"] < 0]
    F["loss_quarters"] = len(losses)
    F["profit_quarters_before_worst"] = sum(1 for q in qs[:wi] if q["metrics"]["net_income_m"] >= 0)
    F.update(closed=fail["closed"], est_loss_m=fail.get("est_loss_m"), ncua_assets_m=fail.get("assets_m"),
             acquirer=fail.get("acquirer"), kind=fail["kind"])
    if fail.get("est_loss_m") and F["assets_last_m"]:
        F["loss_to_assets"] = round(fail["est_loss_m"] / F["assets_last_m"], 2)
        F["loss_pct_of_assets"] = round(100 * fail["est_loss_m"] / (g(qs[-1]["raw"], "ACCT_010") / 1e6), 1)
    # Largest one-quarter fall in net worth, in whole dollars as filed (not rounded to thousands)
    drops = [(g(qs[i - 1]["raw"], "ACCT_997") - g(qs[i]["raw"], "ACCT_997"), i) for i in range(1, len(qs))]
    if drops:
        dv, di = max(drops)
        if dv > 0:
            F.update(nw_drop_quarter=qs[di]["quarter"], nw_drop_prev_quarter=qs[di - 1]["quarter"],
                     nw_drop_before_m=g(qs[di - 1]["raw"], "ACCT_997") / 1e6, nw_drop_after_m=g(qs[di]["raw"], "ACCT_997") / 1e6,
                     nw_drop_net_income_m=qs[di]["flows"]["ACCT_661A"] / 1e6)
    F["assets_last_exact_m"] = g(qs[-1]["raw"], "ACCT_010") / 1e6
    F["members_peak"] = max(q["metrics"]["members"] for q in qs)
    return F

TOM = {"00": "community", "01": "associational, faith-based", "02": "associational, fraternal",
       "03": "associational, other", "04": "educational", "05": "military", "06": "government",
       "10": "single employer group, manufacturing", "11": "single employer group, manufacturing",
       "12": "single employer group, manufacturing", "13": "single employer group, manufacturing",
       "14": "single employer group, manufacturing", "15": "single employer group, manufacturing",
       "20": "single industry, finance and trade", "21": "single industry, health care",
       "22": "single industry, transportation", "23": "single industry, communications and utilities",
       "24": "single common bond, other", "34": "multiple common bond, mostly educational",
       "35": "multiple common bond, mostly military", "36": "multiple common bond, mostly government",
       "98": "multiple common bond, other", "99": "state-chartered (no federal code)",
       "66": "community, rural district", "77": "community, next to a metro area"}
for c in ("40", "41", "42", "43", "44", "49"):
    TOM[c] = "multiple common bond, mostly manufacturing"
for c in ("50", "51", "52", "53"):
    TOM[c] = "multiple common bond, mostly services"
TOM["54"] = "multiple common bond, mostly faith-based"

LOAN_MIX = [("Vehicle", ["ACCT_385", "ACCT_370"]), ("First mortgages", ["ACCT_703A|ACCT_703"]),
            ("Other real estate", ["ACCT_386A", "ACCT_386B"]), ("Business", ["ACCT_400T1|ACCT_400A"]),
            ("Credit cards", ["ACCT_396"]), ("Other unsecured", ["ACCT_397", "ACCT_397A"]),
            ("Student", ["ACCT_698A"])]


def gv(r, spec):
    for k in spec.split("|"):
        if r.get(k) is not None:
            return float(r[k])
    return 0.0


def loan_mix(r):
    total = float(r.get("ACCT_025B") or 0)
    rows = [(lab, sum(gv(r, s) for s in specs)) for lab, specs in LOAN_MIX]
    other = total - sum(v for _, v in rows)
    if other > 0.005 * total:
        rows.append(("Everything else", other))
    out = [{"label": lab, "m": round(v / 1e6, 3), "share": round(100 * v / total, 1) if total else None}
           for lab, v in rows if v > 0]
    out.sort(key=lambda x: -x["m"])
    ind = float(r.get("ACCT_618A") or 0)
    part = float(r.get("ACCT_619") or 0)
    return {"total_m": round(total / 1e6, 3), "rows": out,
            "indirect_share": round(100 * ind / total, 1) if total else None,
            "participation_share": round(100 * part / total, 1) if total else None}


def lenses(qs, rows, fail, F):
    raw = {q: r for q, r in rows}
    by_label = {q["quarter"]: q for q in qs}
    pw = by_label[F["before_worst_quarter"]]
    info = rows[-1][1]
    tom = (info.get("tom_code") or "").strip()
    fom = {"tom_code": tom, "tom_label": TOM.get(tom, "not listed"),
           "low_income": (info.get("limited_inc") or "") == "1",
           "mdi": (info.get("ismdi") or "").lower() == "true",
           "year_opened": (info.get("year_opened") or "").strip()}
    mix_before = loan_mix(pw["raw"])
    mix_first = loan_mix(qs[0]["raw"])
    nw = [(q["quarter"], q["metrics"]["net_worth_ratio"]) for q in qs if q["metrics"]["net_worth_ratio"] is not None]
    fund = json.load(open(os.path.join(ROOT, "data", "ncusif.json")))
    fails = json.load(open(os.path.join(ROOT, "data", "failures.json")))
    fail_year = (F.get("closed") or "")[:4]
    mergers = [{"credit_union": f["credit_union"], "closed": f["closed"], "acquirer": f.get("acquirer"),
                "cost_m": f.get("est_loss_m"), "source": f.get("source")}
               for f in fails if f["kind"] == "merger"]
    F.update(
        tom_label=fom["tom_label"], year_opened=fom["year_opened"],
        quarters_well=sum(1 for _, v in nw if v >= 7),
        nwr_first_below7=next((q for q, v in nw if v < 7), None),
        nwr_first_below2=next((q for q, v in nw if v < 2), None),
        nwr_min=min(v for _, v in nw) if nw else None,
        top_loan_label=mix_before["rows"][0]["label"].lower() if mix_before["rows"] else None,
        top_loan_share=mix_before["rows"][0]["share"] if mix_before["rows"] else None,
        indirect_share_before=mix_before["indirect_share"],
        participation_share_before=mix_before["participation_share"],
        loans_mix_total_m=mix_before["total_m"],
        fund_assets_m=fund["total_assets_m"], fund_q3_losses_m=fund["q3_losses_m"],
        fund_ytd_losses_m=fund["ytd_losses_m"], fund_ytd_failures=fund["ytd_failures"],
        fund_q3_net_income_m=fund["q3_net_income_m"],
        year_failures=sum(1 for f in fails if f["closed"][:4] == fail_year),
        year_losses_m=round(sum(f.get("est_loss_m") or 0 for f in fails if f["closed"][:4] == fail_year), 3),
        merger_count=len(mergers), merger_cost_m=round(sum(m["cost_m"] or 0 for m in mergers), 3))
    if F.get("est_loss_m"):
        F["loss_share_of_fund"] = round(100 * F["est_loss_m"] / fund["total_assets_m"], 2)
    return {"fom": fom, "loan_mix_before": dict(mix_before, quarter=pw["quarter"]),
            "loan_mix_first": dict(mix_first, quarter=qs[0]["quarter"]),
            "net_worth": [{"quarter": q, "value": v} for q, v in nw], "fund": fund, "mergers": mergers}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--quarters", type=int, default=20)
    ap.add_argument("--out")
    ap.add_argument("--from-json", help="reuse the call report rows saved in an existing data.json instead of downloading "
                    "them again (to refresh facts after data/failures.json changes)")
    a = ap.parse_args()
    fails = json.load(open(os.path.join(ROOT, "data", "failures.json")))
    fail = next((f for f in fails if f["slug"] == a.slug), None)
    if not fail:
        sys.exit(f"{a.slug} is not in data/failures.json")
    last = fail["last_call_report"]
    rows = []
    if a.from_json:
        old = json.load(open(a.from_json))
        rows = [(old["prior_period"], old["prior_raw"])] + [(q["period"], q["raw"]) for q in old["quarters"]]
    else:
        for q in ncua.quarters_back(last, a.quarters + 1):
            r = ncua.read_quarter(q, fail["charter"])
            if r:
                rows.append((q, r))
    if len(rows) < 2:
        sys.exit("Fewer than two quarters of call reports found.")
    qs = compute(rows)
    name_seen = rows[-1][1].get("name", "")
    checks = run_checks(qs, fail, name_seen)
    F = facts_from(qs, fail)
    L = lenses(qs, rows, fail, F)
    series = {k: [{"quarter": q["quarter"], "value": q["metrics"][k]} for q in qs] for k in qs[0]["metrics"]}
    sources = [{"label": f"NCUA 5300 call report data, {qs[0]['quarter']} to {qs[-1]['quarter']}",
                "url": "https://ncua.gov/analysis/credit-union-corporate-call-report-data/quarterly-data"}]
    if fail.get("source"):
        sources.append({"label": "NCUA announcement" if "press-release" in fail["source"] else "NCUA Office of Inspector General",
                        "url": fail["source"]})
    for k in ("source2", "source3"):
        if fail.get(k):
            u = fail[k]
            sources.append({"label": "NCUA Office of Inspector General limited review" if "/audit-reports/" in u
                            else "NCUA conservatorship announcement" if "press-release" in u and "conserved" in u
                            else "NCUA announcement" if "press-release" in u
                            else "NCUA Office of Inspector General semiannual report", "url": u})
    d = {"generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
         "basis": "NCUA 5300 call report, whole dollars as filed; shown in $ millions",
         "credit_union": {"name": fail["credit_union"], "charter": fail["charter"], "city": fail["city"],
                          "state": fail["state"], "name_in_call_report": name_seen},
         "failure": fail, "prior_period": rows[0][0], "prior_raw": rows[0][1], "quarters": qs, "series": series, "facts": F, "lenses": L, "checks": checks, "sources": sources}
    out = a.out or os.path.join(ROOT, fail["closed"][:4], a.slug, "data.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(d, open(out, "w"), indent=1)
    for c in checks:
        print(f"{c['status'].upper():4} {c['id']}: {c['detail']}")
    print(out)


if __name__ == "__main__":
    main()
