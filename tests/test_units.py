import pytest

from backend.llm import parse_json
from backend.scoring import compute_final_score
from backend.sources import cited_ids, make_source, public_view
from backend.verification import extract_claims, quote_in_source, split_sentences, summarize

# ---------- scoring ----------

ALL_EIGHT = {d: 8 for d in ("team", "market", "traction", "moat", "financial")}


def test_score_invest_when_strong_and_clean():
    score, verdict = compute_final_score(ALL_EIGHT, [], "seed")
    assert score == 8.0 and verdict == "Invest"


def test_two_critical_flags_force_pass():
    flags = [{"severity": "critical"}, {"severity": "Critical "}]
    score, verdict = compute_final_score(ALL_EIGHT, flags, "series_a")
    assert verdict == "Pass"
    assert score == pytest.approx(7.4)


def test_stage_weights_change_result():
    scores = {"team": 10, "market": 5, "traction": 2, "moat": 5, "financial": 5}
    seed, _ = compute_final_score(scores, [], "seed")
    series_b, _ = compute_final_score(scores, [], "series_b")
    assert seed > series_b  # team counts more at seed, traction more at series B


def test_score_clamped_to_zero():
    flags = [{"severity": "moderate"}] * 50
    assert compute_final_score({}, flags, "seed")[0] == 0.0


# ---------- JSON parsing ----------

@pytest.mark.parametrize("raw", [
    '{"a": 1}',
    '```json\n{"a": 1}\n```',
    'Here you go:\n{"a": 1}\nHope that helps.',
])
def test_parse_json_tolerates_wrapping(raw):
    assert parse_json(raw) == {"a": 1}


def test_parse_json_array():
    assert parse_json('Result: [{"id": 1}]') == [{"id": 1}]


def test_parse_json_raises_without_json():
    with pytest.raises(ValueError):
        parse_json("no json here")


# ---------- citations ----------

def test_cited_ids_order_and_dedupe():
    text = "Revenue was $2B [F1]. Growth 30% [W2, F1]. Team strong [D1]."
    assert cited_ids(text) == ["F1", "W2", "D1"]


def test_public_view_truncates_text():
    src = make_source("W1", "web", "Title", "https://x", "a" * 1000)
    view = public_view([src], snippet_chars=50)[0]
    assert len(view["snippet"]) == 50 and "text" not in view


# ---------- claim extraction ----------

MEMO = """## Executive Summary
Acme grew revenue 40% to $10M in 2024 [F1]. The team is strong.
Acme raised $50M from Sequoia. [W2]
- Gross margin was 72%.
## Recommendation
We recommend a Watch.
"""


def test_split_sentences_moves_trailing_citation_back():
    sents = split_sentences(MEMO)
    assert "Acme raised $50M from Sequoia. [W2]" in sents
    assert not any(s.startswith("[") for s in sents)
    assert not any("Executive Summary" in s for s in sents)


def test_extract_claims_flags_uncited_numbers_and_bad_ids():
    claims = extract_claims(MEMO + "Burn is $1M a month [W9].", valid_ids={"F1", "W2"})
    by_text = {c["text"]: c for c in claims}
    assert by_text["Acme grew revenue 40% to $10M in 2024."]["cited"] == ["F1"]
    assert by_text["Gross margin was 72%."]["cited"] == []
    assert by_text["Burn is $1M a month."]["invalid_ids"] == ["W9"]
    # opinion without numbers or citations is not a claim
    assert "The team is strong." not in by_text
    assert [c["id"] for c in claims] == list(range(1, len(claims) + 1))


# ---------- quote matching ----------

SOURCE = "Acme Corp announced it raised $50 million in a Series B led by Sequoia Capital, the company said."


def test_quote_exact_match():
    assert quote_in_source("raised $50 million in a Series B", SOURCE)


def test_quote_tolerates_case_and_spacing():
    assert quote_in_source("RAISED  $50 million in a series b led by", SOURCE)


def test_fabricated_quote_rejected():
    assert not quote_in_source("raised $500 million from Andreessen Horowitz", SOURCE)


def test_too_short_quote_rejected():
    assert not quote_in_source("Acme", SOURCE)


def test_summarize_counts():
    claims = [{"status": s} for s in ["supported", "supported", "partial", "uncited"]]
    s = summarize(claims)
    assert s["total_claims"] == 4 and s["supported"] == 2
    assert s["supported_pct"] == 50.0 and s["citation_coverage_pct"] == 75.0


def test_own_score_and_verdict_are_not_claims():
    memo = "Overall score is 6.7/10 and the verdict is Watch. Revenue was $4.7B [F1]."
    texts = [c["text"] for c in extract_claims(memo, {"F1"})]
    assert texts == ["Revenue was $4.7B."]
