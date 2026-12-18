"""NCUA 5300 call report data: quarterly zip files from ncua.gov, cached locally.

Each quarter's file is https://ncua.gov/files/publications/analysis/call-report-data-YYYY-MM.zip.
Amounts are in whole dollars as filed. Income items are year to date.
"""
import csv
import glob
import io
import json
import os
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.environ.get("NCUA_CACHE", os.path.expanduser("~/.cache/ncua"))
URL = "https://ncua.gov/files/publications/analysis/call-report-data-{q}.zip"

# 5300 lines this site uses (see templates for definitions)
FIELDS = ["ACCT_010", "ACCT_018", "ACCT_025B", "ACCT_041B", "ACCT_719", "ACCT_AS0048", "ACCT_997", "ACCT_998",
          "ACCT_115", "ACCT_350", "ACCT_117", "ACCT_671", "ACCT_661A", "ACCT_300", "ACCT_IS0017",
          "ACCT_550", "ACCT_551", "ACCT_798A", "ACCT_083", "ACCT_860C", "ACCT_880", "ACCT_902",
          "ACCT_AS0009", "ACCT_AS0013", "ACCT_730A", "ACCT_730B", "ACCT_068",
          # loan mix (balances)
          "ACCT_385", "ACCT_370", "ACCT_396", "ACCT_397", "ACCT_397A", "ACCT_698A", "ACCT_703", "ACCT_703A",
          "ACCT_386A", "ACCT_386B", "ACCT_400A", "ACCT_400T1", "ACCT_618A", "ACCT_619",
          # intangibles, deducted in the CU Texas ratio
          "ACCT_009D2", "ACCT_AS0032"]
INFO = ["TOM_CODE", "LIMITED_INC", "ISMDI", "YEAR_OPENED"]
YTD = ["ACCT_115", "ACCT_350", "ACCT_117", "ACCT_671", "ACCT_661A", "ACCT_300", "ACCT_IS0017", "ACCT_550", "ACCT_551"]


def quarters_back(last, n):
    """'2026-06', 21 -> ['2021-06', ..., '2026-06']"""
    y, m = map(int, last.split("-"))
    out = []
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        m -= 3
        if m <= 0:
            m += 12; y -= 1
    return out[::-1]


def zip_path(q):
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, f"call-report-data-{q}.zip")
    if not os.path.exists(p):
        req = urllib.request.Request(URL.format(q=q), headers={"User-Agent": "us-credit-union-failures"})
        with urllib.request.urlopen(req, timeout=120) as r, open(p + ".part", "wb") as f:
            f.write(r.read())
        os.replace(p + ".part", p)
    return p


def read_quarter(q, charter):
    """One credit union's 5300 fields for one quarter, or None if it did not file."""
    row = {}
    with zipfile.ZipFile(zip_path(q)) as z:
        names = [n for n in z.namelist() if n.upper().startswith("FS220") or n.upper() == "FOICU.TXT"]
        for n in names:
            with z.open(n) as raw:
                rd = csv.DictReader(io.TextIOWrapper(raw, encoding="latin-1"))
                up = {c.upper().lstrip("\ufeff").strip(): c for c in rd.fieldnames}
                cols = [(k, up[k]) for k in FIELDS if k in up]
                info = n.upper() == "FOICU.TXT"
                if not cols and not info:
                    continue
                for r in rd:
                    if r[up["CU_NUMBER"]].strip() != str(charter):
                        continue
                    if info:
                        row.update(name=r[up["CU_NAME"]].strip(), city=r[up["CITY"]].strip(),
                                   state=r[up["STATE"]].strip(), cu_type=r[up["CU_TYPE"]].strip())
                        for k in INFO:
                            if k in up:
                                row[k.lower()] = (r[up[k]] or "").strip()
                    for k, c in cols:
                        v = (r[c] or "").strip()
                        try:
                            row[k] = float(v) if v else None
                        except ValueError:
                            row[k] = None
                    break
    return row if row.get("ACCT_010") is not None else None


def available_quarters():
    return sorted(os.path.basename(p)[17:24] for p in glob.glob(os.path.join(CACHE, "call-report-data-*.zip")))
