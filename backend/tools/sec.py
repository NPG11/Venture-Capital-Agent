"""SEC EDGAR client: company lookup, XBRL financials, and recent filings.

SEC asks automated clients to identify themselves with a contact in the
User-Agent header. Set SEC_USER_AGENT in .env, e.g. "YourApp you@yourdomain.com".
"""

import os
import re
from datetime import date
from functools import lru_cache

import requests

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
LOOKUP_URL = "https://efts.sec.gov/LATEST/search-index?keysTyped={q}"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accn}/{doc}"
COMPANY_URL = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}"

TIMEOUT = 15
KEY_FORMS = {"10-K", "10-Q", "8-K", "S-1", "S-1/A", "20-F", "424B4"}

# XBRL concepts, in preference order. Companies tag the same idea differently.
FLOW_CONCEPTS = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "rd_expense": ["ResearchAndDevelopmentExpense"],
}
INSTANT_CONCEPTS = {
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ],
}

_SUFFIXES = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|llc|lp|holdings|group|the|class [a-z])\b"
)


def _headers() -> dict:
    return {"User-Agent": os.environ.get("SEC_USER_AGENT", "vc-agent research client")}


def _get_json(url: str):
    resp = requests.get(url, headers=_headers(), timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def normalize_name(name: str) -> str:
    n = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    n = _SUFFIXES.sub(" ", n)
    return re.sub(r"\s+", " ", n).strip()


@lru_cache(maxsize=1)
def _ticker_table() -> tuple:
    data = _get_json(TICKERS_URL)
    return tuple((int(r["cik_str"]), r["ticker"], r["title"]) for r in data.values())


def match_company(query: str, table) -> dict | None:
    """Pick the SEC registrant for a free-text company name or ticker.

    Order: exact normalized name, then exact ticker (only when typed in capitals,
    so "Ramp" does not resolve to ticker RAMP), then the shortest name that starts
    with the query as a whole word.
    """
    q = normalize_name(query)
    if not q:
        return None
    for cik, ticker, title in table:
        if normalize_name(title) == q:
            return {"cik": cik, "ticker": ticker, "name": title}
    raw = query.strip()
    if raw.isupper() and len(raw) <= 6:
        for cik, ticker, title in table:
            if ticker.upper() == raw:
                return {"cik": cik, "ticker": ticker, "name": title}
    prefix = [(len(title), cik, ticker, title) for cik, ticker, title in table
              if normalize_name(title).startswith(q + " ")]
    if prefix:
        _, cik, ticker, title = min(prefix)
        return {"cik": cik, "ticker": ticker, "name": title}
    return None


class SecLookupError(RuntimeError):
    """SEC could not be reached or refused the request (as opposed to: company not found)."""


def _clean_entity(name: str) -> str:
    # EDGAR autocomplete names look like "Snowflake Inc.  (SNOW)  (CIK 0001640147)"
    return re.sub(r"\s*\(.*$", "", name or "").strip()


def _lookup_fallback(query: str) -> dict | None:
    """EDGAR's company autocomplete, used if the ticker file is unavailable."""
    data = _get_json(LOOKUP_URL.format(q=requests.utils.quote(query)))
    hits = data.get("hits", {}).get("hits", [])
    table = []
    for h in hits:
        src = h.get("_source", {})
        tickers = src.get("tickers") or ""
        name = _clean_entity(src.get("entity") or (src.get("display_names") or [""])[0])
        if h.get("_id") and name:
            table.append((int(h["_id"]), tickers.split(",")[0].strip(), name))
    return match_company(query, table)


def resolve_company(query: str) -> dict | None:
    """Return {cik, ticker, name} for a public SEC registrant, or None if there is none.

    Raises SecLookupError if SEC could not be queried at all, so callers can tell
    "private company" apart from "lookup failed".
    """
    try:
        return match_company(query, _ticker_table())
    except Exception as primary:
        try:
            return _lookup_fallback(query)
        except Exception as fallback:
            raise SecLookupError(
                f"SEC company lookup failed ({primary}; fallback: {fallback}). "
                "Set SEC_USER_AGENT in .env to a contact string, e.g. 'VCAgent you@domain.com'."
            ) from fallback


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _annual_points(units: list[dict]) -> list[dict]:
    """Full-year values reported in 10-K/20-F filings, newest first, one per period end."""
    by_end: dict[str, dict] = {}
    for p in units:
        if p.get("form") not in ("10-K", "20-F", "10-K/A"):
            continue
        if not p.get("start") or not 330 <= _days(p["start"], p["end"]) <= 400:
            continue
        prev = by_end.get(p["end"])
        if prev is None or p.get("filed", "") > prev.get("filed", ""):
            by_end[p["end"]] = p
    return sorted(by_end.values(), key=lambda p: p["end"], reverse=True)


def _pick_flow(us_gaap: dict, concepts: list[str]) -> tuple[str, list[dict]] | None:
    best = None
    for concept in concepts:
        units = us_gaap.get(concept, {}).get("units", {}).get("USD")
        if not units:
            continue
        points = _annual_points(units)
        if points and (best is None or points[0]["end"] > best[1][0]["end"]):
            best = (concept, points)
    return best


def _pick_instant(us_gaap: dict, concepts: list[str]) -> dict | None:
    best = None
    for concept in concepts:
        for p in us_gaap.get(concept, {}).get("units", {}).get("USD", []):
            if p.get("form") in ("10-K", "10-Q", "20-F") and (best is None or p["end"] > best["end"]):
                best = {**p, "concept": concept}
    return best


def summarize_financials(facts: dict) -> dict:
    """Turn a companyfacts payload into the latest annual figures plus derived ratios."""
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    out: dict = {"metrics": {}}

    for key, concepts in FLOW_CONCEPTS.items():
        picked = _pick_flow(us_gaap, concepts)
        if not picked:
            continue
        concept, points = picked
        latest = points[0]
        entry = {
            "value": latest["val"],
            "fiscal_year": latest.get("fy"),
            "period_end": latest["end"],
            "form": latest.get("form"),
            "filed": latest.get("filed"),
            "accession": latest.get("accn"),
            "concept": concept,
        }
        if len(points) > 1:
            entry["prior_value"] = points[1]["val"]
            # Percent change is only meaningful against a positive base: a loss shrinking
            # from -1.46B to -1.44B is not "down 1.4%".
            if points[1]["val"] > 0:
                entry["yoy_growth_pct"] = round((latest["val"] / points[1]["val"] - 1) * 100, 1)
        out["metrics"][key] = entry

    cash = _pick_instant(us_gaap, INSTANT_CONCEPTS["cash"])
    if cash:
        out["metrics"]["cash"] = {
            "value": cash["val"], "period_end": cash["end"], "form": cash.get("form"),
            "filed": cash.get("filed"), "accession": cash.get("accn"), "concept": cash["concept"],
        }

    m = out["metrics"]
    derived = {}
    if "revenue" in m and "gross_profit" in m and m["revenue"]["value"]:
        derived["gross_margin_pct"] = round(m["gross_profit"]["value"] / m["revenue"]["value"] * 100, 1)
    if "revenue" in m and "operating_income" in m and m["revenue"]["value"]:
        derived["operating_margin_pct"] = round(m["operating_income"]["value"] / m["revenue"]["value"] * 100, 1)
    ocf = m.get("operating_cash_flow", {}).get("value")
    if ocf is not None and ocf < 0:
        monthly_burn = -ocf / 12
        derived["monthly_burn_usd"] = round(monthly_burn)
        if "cash" in m:
            derived["runway_months"] = round(m["cash"]["value"] / monthly_burn, 1)
    out["derived"] = derived
    return out


def recent_filings(submissions: dict, cik: int, limit: int = 6) -> list[dict]:
    recent = submissions.get("filings", {}).get("recent", {})
    rows = []
    for i, form in enumerate(recent.get("form", [])):
        if form not in KEY_FORMS:
            continue
        accn = recent["accessionNumber"][i]
        doc = recent["primaryDocument"][i]
        rows.append({
            "form": form,
            "filed": recent["filingDate"][i],
            "period": (recent.get("reportDate") or [""] * (i + 1))[i],
            "description": (recent.get("primaryDocDescription") or [""] * (i + 1))[i],
            "accession": accn,
            "url": ARCHIVE_URL.format(cik=cik, accn=accn.replace("-", ""), doc=doc),
        })
        if len(rows) >= limit:
            break
    return rows


def fetch_company_facts(cik: int) -> dict:
    return _get_json(FACTS_URL.format(cik=cik))


def fetch_submissions(cik: int) -> dict:
    return _get_json(SUBMISSIONS_URL.format(cik=cik))


def fmt_usd(v: float | int | None) -> str:
    if v is None:
        return "n/a"
    sign = "-" if v < 0 else ""
    v = abs(v)
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if v >= size:
            return f"{sign}${v / size:.2f}{suffix}"
    return f"{sign}${v:,.0f}"
