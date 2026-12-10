"""Filing agent: real reported financials from SEC EDGAR XBRL data.

No LLM here on purpose. Numbers come straight from the SEC's structured data,
so the filing section cannot hallucinate figures.
"""

import time
from concurrent.futures import ThreadPoolExecutor

from backend.sources import make_source
from backend.state import AgentState
from backend.tools import sec

LABELS = {
    "revenue": "Revenue",
    "gross_profit": "Gross profit",
    "operating_income": "Operating income",
    "net_income": "Net income",
    "operating_cash_flow": "Operating cash flow",
    "rd_expense": "R&D expense",
}


def financials_text(company: dict, fin: dict) -> str:
    lines = [
        f"{company['name']} (CIK {company['cik']}, ticker {company.get('ticker') or 'n/a'}). "
        "Figures are XBRL data reported in SEC filings."
    ]
    m = fin.get("metrics", {})
    for key, label in LABELS.items():
        e = m.get(key)
        if not e:
            continue
        line = (
            f"{label} for fiscal year {e.get('fiscal_year')} (period ended {e['period_end']}, "
            f"{e.get('form')} filed {e.get('filed')}): {sec.fmt_usd(e['value'])}"
        )
        if "yoy_growth_pct" in e:
            direction = "up" if e["yoy_growth_pct"] >= 0 else "down"
            line += (f", {direction} {abs(e['yoy_growth_pct'])}% from "
                     f"{sec.fmt_usd(e['prior_value'])} the prior year")
        elif "prior_value" in e:
            line += f", versus {sec.fmt_usd(e['prior_value'])} the prior year"
        lines.append(line + ".")
    if "cash" in m:
        c = m["cash"]
        lines.append(f"Cash and cash equivalents as of {c['period_end']} ({c.get('form')}): "
                     f"{sec.fmt_usd(c['value'])}.")
    d = fin.get("derived", {})
    if "gross_margin_pct" in d:
        lines.append(f"Gross margin: {d['gross_margin_pct']}%.")
    if "operating_margin_pct" in d:
        lines.append(f"Operating margin: {d['operating_margin_pct']}%.")
    if "monthly_burn_usd" in d:
        lines.append(f"Operating cash burn: {sec.fmt_usd(d['monthly_burn_usd'])} per month.")
    if "runway_months" in d:
        lines.append(f"Implied runway at that burn: {d['runway_months']} months.")
    return "\n".join(lines)


def run_filing_agent(state: AgentState) -> dict:
    started = time.perf_counter()
    company_name = state["company"]
    errors: list[str] = []
    sources = []
    sec_financials = None

    try:
        try:
            company = sec.resolve_company(company_name)
        except sec.SecLookupError as e:
            company = None
            errors.append(str(e))
            filing_data = f"SEC lookup was unavailable, so filings for {company_name} were not checked."
        if company is None and not errors:
            filing_data = (f"No SEC registrant found for {company_name}. It is likely a private "
                           "company, so there are no audited public financials.")
        elif company:
            with ThreadPoolExecutor(max_workers=2) as pool:
                facts_f = pool.submit(sec.fetch_company_facts, company["cik"])
                subs_f = pool.submit(sec.fetch_submissions, company["cik"])
                try:
                    fin = sec.summarize_financials(facts_f.result())
                except Exception as e:
                    fin = {"metrics": {}, "derived": {}}
                    errors.append(f"SEC XBRL fetch failed: {e}")
                try:
                    filings = sec.recent_filings(subs_f.result(), company["cik"])
                except Exception as e:
                    filings = []
                    errors.append(f"SEC submissions fetch failed: {e}")

            sec_financials = {"company": company, **fin, "filings": filings}
            parts = []
            if fin.get("metrics"):
                annual = next((e for e in fin["metrics"].values() if e.get("form") != "10-Q"), None)
                url = sec.COMPANY_URL.format(cik=company["cik"])
                if annual and annual.get("accession"):
                    url = (f"https://www.sec.gov/Archives/edgar/data/{company['cik']}/"
                           f"{annual['accession'].replace('-', '')}/")
                text = financials_text(company, fin)
                sources.append(make_source("F1", "sec_xbrl",
                                           f"{company['name']} reported financials (SEC XBRL)", url, text))
                parts.append(f"{text} [F1]")
            for i, f in enumerate(filings, start=len(sources) + 1):
                desc = f["description"] or f["form"]
                sources.append(make_source(
                    f"F{i}", "sec_filing", f"{company['name']} {f['form']} filed {f['filed']}", f["url"],
                    f"{company['name']} filed Form {f['form']} ({desc}) with the SEC on {f['filed']}"
                    + (f" for the period ending {f['period']}." if f["period"] else "."),
                ))
                parts.append(f"Form {f['form']} filed {f['filed']} [F{i}]")
            filing_data = "\n".join(parts) or f"{company['name']} is an SEC registrant but no data was retrieved."
    except Exception as e:
        errors.append(f"Filing agent error: {e}")
        filing_data = None

    return {
        "filing_data": filing_data,
        "sec_financials": sec_financials,
        "sources": sources,
        "errors": errors,
        "timings": {"filing": round(time.perf_counter() - started, 2)},
    }
