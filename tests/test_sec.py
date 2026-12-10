from backend.agents.filing import financials_text
from backend.tools import sec

TABLE = [
    (1640147, "SNOW", "Snowflake Inc."),
    (1609351, "RAMP", "LiveRamp Holdings, Inc."),
    (320193, "AAPL", "Apple Inc."),
    (999, "APLX", "Apple Hospitality Partners Holdings Corp"),
]


def test_match_exact_name_ignores_suffix():
    assert sec.match_company("snowflake", TABLE)["cik"] == 1640147
    assert sec.match_company("Apple", TABLE)["ticker"] == "AAPL"


def test_lowercase_name_does_not_match_ticker():
    # "Ramp" the private fintech must not resolve to LiveRamp's ticker RAMP
    assert sec.match_company("Ramp", TABLE) is None


def test_uppercase_ticker_matches():
    assert sec.match_company("RAMP", TABLE)["name"] == "LiveRamp Holdings, Inc."


def test_private_company_returns_none():
    assert sec.match_company("Notion", TABLE) is None


def _pt(val, start, end, fy, form="10-K", filed=None, accn="0001-24-000001"):
    return {"val": val, "start": start, "end": end, "fy": fy, "fp": "FY", "form": form,
            "filed": filed or end, "accn": accn}


FACTS = {
    "facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [
            _pt(800, "2022-02-01", "2023-01-31", 2023),
            _pt(1000, "2023-02-01", "2024-01-31", 2024, filed="2024-03-20"),
            _pt(260, "2023-11-01", "2024-01-31", 2024, form="10-Q"),  # quarter: ignored
        ]}},
        "GrossProfit": {"units": {"USD": [_pt(700, "2023-02-01", "2024-01-31", 2024)]}},
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
            _pt(-120, "2023-02-01", "2024-01-31", 2024)]}},
        "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [
            {"val": 300, "end": "2024-01-31", "form": "10-K", "filed": "2024-03-20", "accn": "x"},
            {"val": 240, "end": "2024-04-30", "form": "10-Q", "filed": "2024-06-01", "accn": "y"},
        ]}},
    }}
}


def test_summarize_financials_annual_and_derived():
    fin = sec.summarize_financials(FACTS)
    rev = fin["metrics"]["revenue"]
    assert rev["value"] == 1000 and rev["prior_value"] == 800 and rev["yoy_growth_pct"] == 25.0
    assert fin["metrics"]["cash"]["value"] == 240  # latest instant, even from a 10-Q
    d = fin["derived"]
    assert d["gross_margin_pct"] == 70.0
    assert d["monthly_burn_usd"] == 10
    assert d["runway_months"] == 24.0


def test_financials_text_is_citable():
    fin = sec.summarize_financials(FACTS)
    text = financials_text({"name": "Snowflake Inc.", "cik": 1640147, "ticker": "SNOW"}, fin)
    assert "Revenue for fiscal year 2024" in text
    assert "up 25.0% from $800 the prior year" in text
    assert "Gross margin: 70.0%." in text


def test_recent_filings_keeps_key_forms_with_links():
    subs = {"filings": {"recent": {
        "form": ["4", "10-Q", "8-K", "10-K"],
        "filingDate": ["2024-06-02", "2024-06-01", "2024-05-01", "2024-03-20"],
        "accessionNumber": ["a-1", "0001640147-24-000010", "b-2", "c-3"],
        "primaryDocument": ["f4.xml", "snow-q1.htm", "8k.htm", "10k.htm"],
        "primaryDocDescription": ["", "10-Q", "8-K", "10-K"],
        "reportDate": ["", "2024-04-30", "", "2024-01-31"],
    }}}
    rows = sec.recent_filings(subs, 1640147)
    assert [r["form"] for r in rows] == ["10-Q", "8-K", "10-K"]
    assert rows[0]["url"] == "https://www.sec.gov/Archives/edgar/data/1640147/000164014724000010/snow-q1.htm"


def test_fmt_usd():
    assert sec.fmt_usd(2_500_000_000) == "$2.50B"
    assert sec.fmt_usd(-12_000_000) == "-$12.00M"
    assert sec.fmt_usd(None) == "n/a"


def test_no_percent_change_against_a_loss():
    facts = {"facts": {"us-gaap": {"OperatingIncomeLoss": {"units": {"USD": [
        _pt(-1460, "2023-02-01", "2024-01-31", 2024),
        _pt(-1440, "2024-02-01", "2025-01-31", 2025),
    ]}}}}}
    fin = sec.summarize_financials(facts)
    entry = fin["metrics"]["operating_income"]
    assert "yoy_growth_pct" not in entry and entry["prior_value"] == -1460
    text = financials_text({"name": "X", "cik": 1, "ticker": "X"}, fin)
    assert "versus -$1.46K the prior year" in text and "down" not in text


def test_lookup_failure_is_reported_not_treated_as_private(monkeypatch):
    from backend.agents.filing import run_filing_agent

    def boom(q):
        raise sec.SecLookupError("SEC company lookup failed (403)")

    monkeypatch.setattr(sec, "resolve_company", boom)
    out = run_filing_agent({"company": "Snowflake"})
    assert out["errors"] == ["SEC company lookup failed (403)"]
    assert "not checked" in out["filing_data"] and "private" not in out["filing_data"]


def test_clean_entity_name():
    assert sec._clean_entity("Snowflake Inc.  (SNOW)  (CIK 0001640147)") == "Snowflake Inc."
