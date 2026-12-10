import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from langchain_core.messages import HumanMessage, SystemMessage

from backend.llm import content_text, get_llm, parse_json
from backend.sources import format_for_prompt, make_source
from backend.state import AgentState
from backend.tools import sec

SYSTEM_PROMPT = """You are a VC data analyst extracting company facts from numbered sources.

Rules:
- "raised $330 million" -> total_funding_usd 330000000; "valued at $10 billion" -> last_valuation_usd 10000000000
- "about 3,000 employees" -> employee_count 3000; "$67M ARR" -> estimated_revenue_usd 67000000
- Only fill a field if a source states it. Otherwise use null. Do not guess.
- For every non-null field, list the source ids that state it in field_sources.

Return ONLY valid JSON with these exact keys:
{
  "company_name": string,
  "founded_year": number | null,
  "headquarters": string | null,
  "sector": string | null,
  "total_funding_usd": number | null,
  "last_valuation_usd": number | null,
  "last_funding_round": string | null,
  "last_funding_year": number | null,
  "estimated_revenue_usd": number | null,
  "revenue_growth_pct": number | null,
  "employee_count": number | null,
  "employee_growth_pct_6m": number | null,
  "key_investors": [string],
  "business_model": string | null,
  "stage": "seed" | "series_a" | "series_b" | "growth" | "public" | null,
  "field_sources": {"<field name>": ["D1"]}
}"""

YF_FIELDS = [
    "longName", "sector", "industry", "fullTimeEmployees", "totalRevenue", "revenueGrowth",
    "grossMargins", "marketCap", "enterpriseValue", "country", "city", "website", "longBusinessSummary",
]


def _fetch_wikipedia(company: str) -> dict | None:
    import wikipedia

    try:
        hits = wikipedia.search(f"{company} company", results=3) or wikipedia.search(company, results=3)
        for title in hits:
            try:
                page = wikipedia.page(title, auto_suggest=False)
            except wikipedia.DisambiguationError:
                continue
            if company.lower().split()[0] in page.title.lower():
                return {"title": f"Wikipedia: {page.title}", "url": page.url, "text": page.content[:4000]}
    except Exception:
        pass
    return None


def _fetch_yfinance(ticker: str | None) -> dict | None:
    if not ticker:
        return None
    try:
        import yfinance as yf

        info = yf.Ticker(ticker).info or {}
        data = {k: info.get(k) for k in YF_FIELDS if info.get(k) is not None}
        if not data:
            return None
        text = "\n".join(f"{k}: {v}" for k, v in data.items())
        return {"title": f"Yahoo Finance: {ticker}", "url": f"https://finance.yahoo.com/quote/{ticker}",
                "text": text, "raw": data}
    except Exception:
        return None


def _fetch_clearbit(company: str) -> dict | None:
    api_key = os.environ.get("CLEARBIT_API_KEY", "")
    if not api_key:
        return None
    try:
        domain = f"{company.lower().replace(' ', '')}.com"
        resp = requests.get(
            f"https://company.clearbit.com/v2/companies/find?domain={domain}",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10,
        )
        if resp.status_code == 200:
            return {"title": f"Clearbit: {domain}", "url": f"https://{domain}",
                    "text": json.dumps(resp.json())[:4000]}
    except Exception:
        pass
    return None


def run_data_agent(state: AgentState) -> dict:
    started = time.perf_counter()
    company = state["company"]
    errors: list[str] = []
    sources = []
    structured = None

    try:
        try:
            registrant = sec.resolve_company(company)
        except sec.SecLookupError:
            registrant = None  # the filing agent reports this error
        ticker = registrant["ticker"] if registrant else None

        with ThreadPoolExecutor(max_workers=3) as pool:
            wiki_f = pool.submit(_fetch_wikipedia, company)
            yf_f = pool.submit(_fetch_yfinance, ticker)
            cb_f = pool.submit(_fetch_clearbit, company)
            fetched = [
                ("wikipedia", wiki_f.result()),
                ("market_data", yf_f.result()),
                ("company_data", cb_f.result()),
            ]

        for kind, item in fetched:
            if item:
                sources.append(make_source(f"D{len(sources) + 1}", kind, item["title"], item["url"], item["text"]))

        if not sources:
            errors.append("Data agent: no structured data sources found")
            structured = {"company_name": company, "field_sources": {}}
        else:
            response = get_llm("fast").invoke([
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=f"Company: {company}\n\nSources:\n{format_for_prompt(sources, 4000)}"),
            ])
            try:
                structured = parse_json(content_text(response))
            except ValueError:
                structured = {"company_name": company, "field_sources": {}}
                errors.append("Data agent: JSON parse failure")

        if ticker:
            structured["ticker"] = ticker
        yf_raw = next((item.get("raw") for kind, item in fetched if kind == "market_data" and item), None)
        if yf_raw and not structured.get("sector"):
            structured["sector"] = yf_raw.get("sector")
    except Exception as e:
        errors.append(f"Data agent error: {e}")

    return {
        "structured_data": structured,
        "sources": sources,
        "errors": errors,
        "timings": {"data": round(time.perf_counter() - started, 2)},
    }
