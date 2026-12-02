"""Scoring for the claim-review eval: matching, metrics and the bundled labelled set."""

from __future__ import annotations

import pytest

from geo_gate.claims import Claim
from geo_gate.evaluation import (
    Case,
    Expected,
    format_report,
    load_cases,
    match,
    overlap,
    run_eval,
    score_case,
)
from geo_gate.llm import LLMError


def claim(quote, kind="statistic", risk="medium"):
    return Claim(quote, kind, risk, "issue", "fix")


def test_overlap():
    assert overlap("cut time by 73%", "Teams cut time by 73% on average") == 1.0
    assert overlap("the fastest engine on the market", "fastest engine in the market") >= 0.6
    assert overlap("HIPAA certified", "available today") == 0.0
    assert overlap("", "x") == 0.0


def test_matching_is_one_to_one_and_best_first():
    expected = (Expected("saved $12 million", "customer_result", "medium"),)
    predicted = [claim("A bank saved $12 million in a year"), claim("saved $12 million")]
    assert match(expected, predicted) == [(0, 0)] or match(expected, predicted) == [(0, 1)]
    assert len(match(expected, predicted)) == 1


def test_score_case_counts_kind_and_risk():
    case = Case(
        "c",
        "# T\n\nx",
        (
            Expected("cut deployment time by 73%", "statistic", "medium"),
            Expected("HIPAA certified", "security_compliance", "high"),
        ),
    )
    predicted = [
        claim("cut deployment time by 73% on average", "statistic", "high"),
        claim("the only platform", "superlative", "high"),
    ]
    result = score_case(case, predicted)
    assert (result.expected, result.predicted, result.matched) == (2, 2, 1)
    assert result.kind_correct == 1 and result.risk_correct == 0
    assert result.missed == ["HIPAA certified"] and result.extra == ["the only platform"]


def test_report_metrics_and_errors():
    cases = [
        Case(
            "a",
            "# A\n\nx",
            (Expected("one", "statistic", "low"), Expected("two words", "statistic", "low")),
        ),
        Case("clean", "# Clean\n\nx", ()),
        Case("broken", "# Broken\n\nx", (Expected("q", "other", "low"),)),
    ]

    def reviewer(doc):
        if doc.title == "Broken":
            raise LLMError("rate limited")
        if doc.title == "Clean":
            return [claim("a false alarm")]
        return [claim("one"), claim("unrelated")]

    report = run_eval(cases, reviewer)
    assert report.precision == pytest.approx(1 / 3)  # 1 match out of 3 predictions
    assert report.recall == pytest.approx(1 / 2)
    assert report.f1 == pytest.approx(0.4)
    assert report.clean_false_positives == 1
    data = report.to_dict()
    assert data["errors"] == 1 and data["f1"] == 0.4
    text = format_report(report)
    assert "ERROR rate limited" in text and "missed: two words" in text


def test_empty_report_is_not_a_division_error():
    report = run_eval([Case("clean", "# C\n\nx", ())], lambda doc: [])
    assert report.precision == 1.0 and report.recall == 1.0 and report.kind_accuracy == 0.0


def test_bundled_cases_are_well_formed(root):
    cases = load_cases(root / "evals" / "claims.yaml")
    assert len(cases) >= 8
    kinds = {e.kind for c in cases for e in c.expected}
    assert {
        "statistic",
        "superlative",
        "comparison",
        "security_compliance",
        "customer_result",
        "capability",
    } <= kinds
    assert any(not c.expected for c in cases)  # clean drafts measure false positives
    for case in cases:
        for e in case.expected:
            assert e.risk in ("high", "medium", "low")
            # Labels must quote the draft, like the reviewer is required to.
            assert " ".join(e.quote.split()) in " ".join(case.draft.split()), (case.id, e.quote)


def test_load_cases_rejects_duplicates_and_empty_files(tmp_path):
    dup = tmp_path / "dup.yaml"
    dup.write_text("cases:\n- {id: a, draft: x}\n- {id: a, draft: y}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(dup)
    empty = tmp_path / "empty.yaml"
    empty.write_text("cases: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no cases"):
        load_cases(empty)
