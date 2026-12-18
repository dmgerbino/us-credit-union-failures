#!/usr/bin/env python3
"""Draft a narrative.json for a credit union report from its data.json facts.

    python3 scripts/draft_narrative.py --dir 2025/aldersgate-federal-credit-union [--force]

The draft is rule-based: every figure is a placeholder, and each section's wording
follows what the facts show. Read and edit the draft before publishing.
"""
import argparse, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATES = {"IL": "Illinois", "OH": "Ohio", "KY": "Kentucky", "MD": "Maryland", "TX": "Texas", "LA": "Louisiana",
          "NJ": "New Jersey", "CA": "California", "PA": "Pennsylvania", "AR": "Arkansas", "MO": "Missouri",
          "GA": "Georgia", "MS": "Mississippi"}
CALL = {"label": "NCUA 5300 call reports", "url": "https://ncua.gov/analysis/credit-union-corporate-call-report-data/quarterly-data"}
PCA = {"label": "NCUA prompt corrective action bands", "url": "https://ncua.gov/regulation-supervision/regulatory-compliance-resources/net-worth-ratio-plan-and-prompt-corrective-action-resources/prompt-corrective-action-faqs"}
TOMSRC = {"label": "Callahan, meaning of the membership codes", "url": "https://callahan-associates-inc.helpscoutdocs.com/article/292-understanding-tom-codes"}
BRIEF = {"label": "NCUA Board briefing, Dec 17, 2026", "url": "https://ncua.gov/newsroom/press-release/2026/ncua-board-briefed-2027-2028-budget-share-insurance-fund-regulatory-updates-and-agency"}
EQUITY = {"label": "NCUA, projecting the equity ratio", "url": "https://ncua.gov/support-services/share-insurance-fund/equity-ratio-normal-operating-level/projecting-equity-ratio"}
FLOOR = {"value": "1.20%", "label": "Equity ratio below which the NCUA must charge a premium or adopt a restoration plan", "url": EQUITY["url"]}

# What the NCUA or its inspector general said, in plain words (no figures).
CU = {
 "aldersgate-federal-credit-union": dict(short="Aldersgate", cause="the inspector general says management's fraud across several loans and share accounts left it insolvent",
     fraud=("Fraud or insider misconduct: named by the inspector general", "Inspector general finding",
            "The inspector general says Aldersgate failed because of management's fraudulent activity involving several loans and share accounts. The NCUA liquidated it for insolvency. We have not found court records on the people involved.")),
 "butler-heritage-federal-credit-union": dict(short="Butler Heritage", cause="the inspector general blames mismanagement that brought continued losses and gaps in record keeping, Bank Secrecy Act and information technology compliance"),
 "eastern-kentucky-federal-credit-union": dict(short="Eastern Kentucky", cause="the inspector general says management lacked follow-up on, and detailed knowledge of, its own loan book"),
 "members-first-of-maryland-federal-credit-union": dict(short="Members First", cause="the inspector general cites pervasive record keeping weaknesses, poor earnings, high operating expenses and falling net worth"),
 "team-financial-federal-credit-union": dict(short="Team Financial", cause="the inspector general says extensive operational and financial failures left it critically undercapitalized and insolvent"),
 "teamsters-local-92-federal-credit-union": dict(short="the credit union", cause="the inspector general cites persistent record keeping and internal control failures; the cash assistance also covered contract obligations and building repairs the acquirer would otherwise have taken on"),
 "total-community-action-federal-credit-union": dict(short="Total Community Action", cause="the inspector general cites weak leadership, high delinquencies and loan losses, severe record keeping problems and inaccurate books"),
 "unilever-federal-credit-union": dict(short="Unilever", cause="the inspector general says two employees hid borrowings to conceal fraud and mask the credit union's true liquidity",
     fraud=("Fraud or insider misconduct: named by the inspector general", "Inspector general finding",
            "The inspector general says two Unilever employees hid borrowings and used them to conceal their fraud and the credit union's true liquidity. That is why the call reports looked sound: the borrowings that would show the strain were not on the books.")),
 "copper-and-glass-federal-credit-union": dict(short="Copper & Glass", cause="the inspector general says weak internal controls allowed insider fraud that made it insolvent", conserved="2025-11-18",
     fraud=("Fraud or insider misconduct: named by the inspector general", "Inspector general finding",
            "The inspector general says weak internal controls let insider fraud make Copper & Glass insolvent. The NCUA's cash assistance to the acquirer went partly to cover the resulting deficit in retained earnings.")),
 "north-bay-credit-union": dict(short="North Bay", cause="the inspector general says it grew into higher-risk, complex business lines, including serving marijuana-related businesses and fintechs", state_chartered=True),
 "noteworthy-federal-credit-union": dict(short="Noteworthy", cause="the inspector general has not yet given a reason"),
 "people-trust-community-federal-credit-union": dict(short="People Trust", cause="the NCUA says it was insolvent and run in an unsafe and unsound manner", conserved="2026-01-16"),
 "beverly-hills-city-employees-federal-credit-union": dict(short="Beverly Hills City Employees", cause="the NCUA cited unsafe and unsound practices", conserved="2026-01-22"),
 "wedevelopment-federal-credit-union": dict(short="WeDevelopment", cause="the NCUA cited unsafe and unsound practices", conserved="2026-07-10"),
}

def money(F, k, abs_=False):
    v = F.get(k)
    if v is None: return None
    if abs(v) < 1: return "{%s:%s}" % (k, "usdkabs" if abs_ else "usdk")
    return "{%s:%s}" % (k, "usdabs" if abs_ else "usd")

def article(F, k, abs_=False):
    """'a' or 'an' for the dollar figure that money() will render ($8.4 million, $11,000 and $18 million take 'an')."""
    import re, sys, os
    sys.path.insert(0, os.path.dirname(__file__))
    from render_report import fmt_value
    v = F.get(k)
    f = re.search(r":(\w+)\}", money(F, k, abs_)).group(1)
    first = re.match(r"[−-]?\$(\d+)", fmt_value(v, f)).group(1)
    return "an" if first.startswith("8") or first in ("11", "18") else "a"

def draft(d):
    F, fail, L = d["facts"], d["failure"], d["lenses"]
    slug = fail["slug"]; c = CU[slug]; s = c["short"]; S = s[0].upper() + s[1:]
    name = d["credit_union"]["name"]; place = f'{fail["city"]}, {STATES[fail["state"]]}'
    merger, est = fail["kind"] == "merger", fail.get("est_loss_m") is not None
    m = lambda k, a=False: money(F, k, a)
    cons = c.get("conserved")
    import datetime as dt
    consd = dt.date.fromisoformat(cons).strftime("%B %-d, %Y") if cons else None

    # headline
    if F["texas_cross_100"]:
        head = f"{name}'s CU Texas ratio passed the 100% warning line in {{texas_cross_100}}, and its net worth ratio fell to {{nwr_last:pct1}} before the NCUA {'merged it away' if merger else 'closed it'}."
    elif F["quarters_well"] == F["n_quarters"]:
        head = f"{name} reported a well-capitalized balance sheet in every quarter, then the NCUA {'arranged its merger' if merger else 'closed it'}{', at an estimated cost of ' + m('est_loss_m') + ' to the insurance fund' if est else ''}."
    else:
        head = f"{name} lost money in {{loss_quarters:int}} of {{n_quarters:int}} quarters, and its net worth ratio fell from {{nwr_peak:pct1}} to {{nwr_last:pct1}} before the NCUA {'arranged its merger' if merger else 'closed it'}."
    # dek
    if merger:
        act = f"The NCUA merged {name} of {place} into {{acquirer}} on {{closed:date}}"
        act += f", after running it as conservator since {consd}" if cons else " with cash assistance from the Share Insurance Fund"
    else:
        act = f"The NCUA liquidated {name} of {place} on {{closed:date}}"
        if cons: act += f", after running it as conservator since {consd}"
        if fail.get("acquirer"): act += "; {acquirer} took over its members' accounts"
    dek = act + f". {c['cause'][0].upper() + c['cause'][1:]}. "
    dek += (f"The NCUA's inspector general estimates {article(F, 'est_loss_m')} {m('est_loss_m')} loss to the Share Insurance Fund." if est
            else "The NCUA has not yet published what it cost the Share Insurance Fund.")

    sec = {}
    # CU Texas ratio
    gap = F["texas_last_defined_quarter"] != F["last_quarter"]
    if F["texas_cross_100"]:
        p = f"The CU Texas ratio rose from {{texas_first:pct1}} in {{first_quarter}} past the 100% warning line in {{texas_cross_100}}, and peaked at {{texas_peak:pct1}} in {{texas_peak_quarter}}."
    else:
        p = f"The CU Texas ratio never reached the 100% warning line. It peaked at {{texas_peak:pct1}} in {{texas_peak_quarter}}."
        if est or merger: p += " Late loans and repossessed property were not what brought it down."
    if gap: p += " After {texas_last_defined_quarter} the ratio has no meaning, because net worth plus reserves, less intangibles, fell to zero or below."
    sec["texas"] = {"p": p}
    # credit
    hi = (F["delinquency_rate_last"] or 0) >= 4
    cov = F.get("coverage_last")
    p = f"Loans two or more months delinquent went from {m('delinquent_first_m')} to {m('delinquent_last_m')}, or from {{delinquency_rate_first:pct1}} to {{delinquency_rate_last:pct1}} of loans."
    if cov is not None and F["delinquent_last_m"]: p += " Reserves covered {coverage_last:pct0} of them at the end."
    p += f" The loan book went from {m('loans_first_m')} to {m('loans_last_m')}."
    sec["credit"] = {"h2": ("Late loans rose to {delinquency_rate_last:pct1} of the loan book" if hi else "Late loans stayed a small share of the loan book"), "p": p}
    # margin
    dn = F["nim_last"] - F["nim_first"]
    h2 = ("The margin narrowed from {nim_first:pct2} to {nim_last:pct2}" if dn < -0.5 else
          "The margin widened from {nim_first:pct2} to {nim_last:pct2}" if dn > 0.5 else "The margin barely moved")
    sec["margin"] = {"h2": h2, "p": "Cost of funds went from {cof_first:pct2} to {cof_last:pct2} of shares, deposits and borrowings, and the net interest margin on assets went from {nim_first:pct2} to {nim_last:pct2}." +
                     (" The margin alone does not explain the failure." if dn >= -0.5 else " A thinner margin left less income to absorb losses.")}
    # funding
    big = F["outside_peak"] >= 10
    p = f"Members' shares went from {m('shares_first_m')} to {m('shares_last_m')}, and membership from {{members_first:int}} to {{members_last:int}}."
    p += " Non-member deposits and borrowings were {outside_first:pct1} of funding in {first_quarter}, peaked at {outside_peak:pct1} in {outside_peak_quarter} and ended at {outside_last:pct1}." if big else (" Non-member deposits and borrowings stayed small, at {outside_last:pct1} of funding at the end." if F.get("outside_last") else " It had no non-member deposits or borrowings at the end.")
    sec["funding"] = {"h2": ("Outside money reached {outside_peak:pct0} of its funding" if big else "Members' shares funded nearly all of it"), "p": p}
    # income
    lossq = F["loss_quarters"]
    if lossq * 2 >= F["n_quarters"]:
        h2 = "It lost money in {loss_quarters:int} of {n_quarters:int} quarters"
    elif F["worst_net_income_m"] < 0:
        h2 = "Its worst quarter, {worst_quarter}, brought " + article(F, "worst_net_income_m", True) + " " + m("worst_net_income_m", True) + " loss"
    else:
        h2 = "It stayed profitable on paper"
    cum = F["cum_net_income_m"]
    p = (f"Across the {{n_quarters:int}} quarters charted it lost a combined {m('cum_net_income_m', True)}." if cum < 0 else
         f"Across the {{n_quarters:int}} quarters charted it earned a combined {m('cum_net_income_m')}.")
    if F["worst_net_income_m"] < 0:
        p += f" Its worst quarter was {{worst_quarter}}, a net loss of {m('worst_net_income_m', True)}"
        p += ", after {profit_quarters_before_worst:int} profitable quarters before it." if F["profit_quarters_before_worst"] >= 4 else "."
    sec["income"] = {"h2": h2, "p": p}
    # capital
    p = "The NCUA treats a credit union as well capitalized at a 7% net worth ratio and adequately capitalized at 6%."
    if F["quarters_well"] == F["n_quarters"]:
        p += f" {S} stayed above 7% in every quarter charted, ending at {{nwr_last:pct1}}, so its call reports never showed a capital problem."
        h2 = "The net worth ratio never fell below 7%"
    else:
        p += f" {S} was at 7% or more in {{quarters_well:int}} of {{n_quarters:int}} quarters and first fell below it in {{nwr_first_below7}}."
        if F["nwr_first_below2"]: p += " It fell below 2%, the NCUA's lowest band, in {nwr_first_below2}."
        h2 = "The net worth ratio fell from {nwr_peak:pct1} to {nwr_last:pct1}"
    p += f" Net worth went from {m('net_worth_first_m')} to {m('net_worth_last_m')}."
    sec["capital"] = {"h2": h2, "p": p}
    # resolution
    if merger and not est:
        h2 = "The NCUA has not said what the merger cost"
        p = f"The NCUA placed {s} into conservatorship on {consd}, citing unsafe and unsound practices, and after several months merged it into {{acquirer}} on {{closed:date}}. Members kept their insured accounts. Neither the NCUA nor its inspector general has published the cost to the Share Insurance Fund."
    else:
        h2 = "The estimated loss to the insurance fund is " + m("est_loss_m")
        if merger:
            p = f"The NCUA approved {s}'s merger into {{acquirer}} on {{closed:date}} with cash assistance from the Share Insurance Fund. The inspector general puts the cost at {m('est_loss_m')}"
        else:
            p = f"The NCUA liquidated {s} on {{closed:date}}" + (", and {acquirer} bought assets and took over its share accounts" if fail.get("acquirer") else "") + f". The inspector general puts the estimated loss to the Share Insurance Fund at {m('est_loss_m')}"
        p += ", {loss_to_assets:x} the assets in its last call report." if F.get("loss_to_assets") and F["loss_to_assets"] >= 0.1 else "."
        p += " Members kept their insured accounts."
    sec["resolution"] = {"h2": h2, "p": p}

    # timeline
    src = fail["source"]; tl = []
    if cons:
        tl.append({"date": cons, "text": f"The NCUA places {name} into conservatorship.", "url": fail.get("source2") if "conserved" in (fail.get("source2") or "") else src})
    tl.append({"date": fail["closed"], "text": ("The NCUA merges the credit union into {acquirer}." if merger else
               "The NCUA liquidates the credit union" + ("; {acquirer} takes over its share accounts." if fail.get("acquirer") else ".")), "url": src})
    if est:
        ig = fail["source2"] if fail.get("source2") and "oig" in fail["source2"] else fail["source"]
        tl.append({"date": fail["closed"][:4], "text": f"The NCUA inspector general reports an estimated loss of {m('est_loss_m')} to the Share Insurance Fund.", "url": ig})

    notes = []
    if est: notes.append("The estimated loss to the Share Insurance Fund comes from the NCUA inspector general's semiannual report; it can change as the NCUA sells assets.")
    if c.get("state_chartered"): notes.append(f"{S} was state-chartered, so the NCUA shared supervision with its state regulator; its call reports carry no federal field of membership code.")

    # lenses
    fom = L["fom"]
    lens = []
    if F["quarters_well"] == F["n_quarters"]:
        nwp = f"Credit unions build capital only from retained earnings, so the net worth ratio is their core health measure. {S} was at 7% or more in every one of its {{n_quarters:int}} quarters and bottomed at {{nwr_min:pct1}}."
    else:
        nwp = f"Credit unions build capital only from retained earnings, so the net worth ratio is their core health measure. {S} was well capitalized, at 7% or more, in {{quarters_well:int}} of {{n_quarters:int}} quarters, first fell below 7% in {{nwr_first_below7}}"
        nwp += (", fell below 2%, the NCUA's lowest band, in {nwr_first_below2}" if F["nwr_first_below2"] else "") + ", and bottomed at {nwr_min:pct1}."
    lens.append({"key": "nwr", "widget": "nwr", "trust": "Call report, checked against the filed ratio", "h3": "Net worth ratio over time", "p": nwp, "sources": [CALL, PCA]})
    fr = c.get("fraud")
    if fr:
        lens.append({"key": "fraud", "widget": None, "trust": fr[1], "h3": fr[0], "p": fr[2], "sources": [{"label": "NCUA inspector general", "url": fail["source2"] if fail.get("source2") and "oig" in fail["source2"] else src}]})
    else:
        lens.append({"key": "fraud", "widget": None, "trust": "None named by the NCUA or its inspector general", "h3": "Fraud or insider misconduct: none named",
                     "p": f"Neither the NCUA nor its inspector general names fraud or insider misconduct at {s}; {c['cause']}. We checked their published text, not court records or news reports.",
                     "sources": [{"label": "NCUA and inspector general text", "url": src}]})
    extra = []
    if fom["low_income"]: extra.append("a low-income designation")
    if fom["mdi"]: extra.append("minority depository institution status")
    fp = f"The call report codes {s} as a {{tom_label}} credit union, chartered in {{year_opened}}" + (", with " + " and ".join(extra) if extra else "") + ". Call reports do not say how many members come from one employer or town, so a true concentration figure is not available."
    lens.append({"key": "fom", "widget": "fom", "trust": "Call report codes; code meanings from one outside source", "h3": "Field of membership: who could join", "p": fp, "sources": [CALL, TOMSRC]})
    if est:
        fdp = f"Losses come out of the National Credit Union Share Insurance Fund, which insured credit unions fund themselves. The estimated {m('est_loss_m')} loss is {('{loss_share_of_fund:pct2}' if F['est_loss_m'] / F['fund_assets_m'] >= 0.00005 else 'less than one hundredth of a percent')} of the fund's {{fund_assets_m:usd}} in assets."
    else:
        fdp = "Losses come out of the National Credit Union Share Insurance Fund, which insured credit unions fund themselves. The NCUA has not published this merger's cost."
    if F["closed"][:4] == "2026":
        fdp += " The NCUA says {fund_ytd_failures:int} failures in 2026 so far cost the fund {fund_ytd_losses_m:usd}."
    else:
        fdp += f" The {{year_failures:int}} failures in {F['closed'][:4]} listed here cost the fund an estimated {{year_losses_m:{'usdk' if F['year_losses_m'] < 1 else 'usd'}}} in all."
    fdp += " If the fund's equity ratio falls below {ext.premium_floor}, the NCUA must charge every insured credit union a premium or adopt a restoration plan."
    lens.append({"key": "fund", "widget": "fund", "trust": ("Inspector general estimate plus NCUA briefing" if est else "NCUA briefing; no estimate for this merger"), "h3": "Cost to the credit unions' own insurance fund", "p": fdp, "sources": [BRIEF, EQUITY]})
    if merger:
        mp = f"{S} was one of them: rather than close it, the NCUA arranged its merger into {{acquirer}}" + (f" and paid {m('est_loss_m')} from the insurance fund to make the deal work." if est else ". Its cost is not yet published.")
    else:
        mp = f"{S} was liquidated, not merged."
    mp += " Forced mergers are easy to miss because the credit union simply disappears into another. The NCUA and its inspector general list {merger_count:int} in 2025 and 2026, and the ones with a published cost come to {merger_cost_m:usd}."
    lens.append({"key": "mergers", "widget": "mergers", "trust": "Inspector general estimates; one source each", "h3": "Forced mergers and what the NCUA paid", "p": mp, "sources": [{"label": "NCUA inspector general semiannual reports", "url": "https://ncua.gov/files/oig/semiannual-report-congress-september-2026.pdf"}]})
    top = (F.get("top_loan_label") or "").lower()
    lp = f"In {{before_worst_quarter}}, {{top_loan_share:pct0}} of its {m('loans_mix_total_m')} in loans were {top} loans." if top else ""
    lp += " Indirect loans made through dealers were {indirect_share_before:pct0} of the book, and loans bought from other lenders {participation_share_before:pct0}."
    biz = [r for r in L["loan_mix_before"]["rows"] if r["label"] == "Business" and r["share"] >= 1]
    lp += " Business loans, where taxi medallion loans would fall, were a real part of the book." if biz else " It reported little or no business lending."
    lens.append({"key": "loans", "widget": "loans", "trust": "Call report", "h3": f"Loan concentration: mostly {top} loans" if top else "Loan concentration", "p": lp.strip(), "sources": [CALL]})

    return {"title": f"How {name} failed", "headline": head, "dek": dek, "sections": sec, "annotations": [],
            "timeline_h2": "How regulators responded", "timeline": tl, "notes": notes,
            "external": {"premium_floor": FLOOR},
            "lenses_h2": "Credit union measures", "lenses_intro": "Six measures that matter for credit unions in particular. The tag on each says how well sourced it is here.",
            "lenses": lens}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--dir", required=True); ap.add_argument("--force", action="store_true")
    a = ap.parse_args(); out = os.path.join(a.dir, "narrative.json")
    if os.path.exists(out) and not a.force: raise SystemExit(f"{out} exists; pass --force to overwrite")
    n = draft(json.load(open(os.path.join(a.dir, "data.json"))))
    json.dump(n, open(out, "w"), indent=2, ensure_ascii=False); print(out)
