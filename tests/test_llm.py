import json
from types import SimpleNamespace

import pytest

from geo_gate.claims import review_claims
from geo_gate.content import parse
from geo_gate.llm import LLM, LLMError
from tests.conftest import FakeClient, block, response


def test_json_call_sends_fallbacks_and_schema():
    client = FakeClient([response([block("text", text='{"a": 1}')])])
    llm = LLM(client=client, model="claude-opus-5-5")
    assert llm.json("sys", "prompt", {"type": "object"}) == {"a": 1}
    call = client.beta.messages.calls[0]
    assert call["fallbacks"] == "default"
    assert call["betas"] == ["server-side-fallback-2026-07-01"]
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert "thinking" not in call and "temperature" not in call


def test_provider_selection(monkeypatch):
    import anthropic

    from geo_gate.llm import make_client, provider

    monkeypatch.delenv("GEO_GATE_PROVIDER", raising=False)
    monkeypatch.delenv("ANTHROPIC_AWS_WORKSPACE_ID", raising=False)
    assert provider() == "anthropic"
    monkeypatch.setenv("ANTHROPIC_AWS_WORKSPACE_ID", "wrkspc_01Test")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    assert provider() == "aws"
    assert isinstance(make_client(), anthropic.AnthropicAWS)
    monkeypatch.setenv("ANTHROPIC_AWS_WORKSPACE_ID", "")
    assert provider() == "anthropic"  # an empty CloudFormation parameter means "not set"
    monkeypatch.setenv("GEO_GATE_PROVIDER", "none")
    with pytest.raises(LLMError, match="No model"):
        make_client()
    monkeypatch.setenv("GEO_GATE_PROVIDER", "bogus")
    with pytest.raises(LLMError):
        provider()


def test_no_model_keeps_rule_checks(monkeypatch):
    from geo_gate.service import check_content

    monkeypatch.setenv("GEO_GATE_PROVIDER", "none")
    result = check_content(content="# Title\n\nBody", use_llm=True)
    assert "No model" in result["claim_review"]["error"]
    assert result["findings"]


def test_refusal_raises():
    refusal = response([], stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"))
    llm = LLM(client=FakeClient([refusal]))
    with pytest.raises(LLMError, match="declined"):
        llm.json("s", "p", {})


def test_search_answer_collects_citations_and_continues_pause():
    cite = SimpleNamespace(type="web_search_result_location", url="https://h2o.ai/x")
    first = response(
        [
            block("server_tool_use", name="web_search"),
            block(
                "web_search_tool_result",
                content=[
                    SimpleNamespace(url="https://datarobot.com/a"),
                    SimpleNamespace(url="https://h2o.ai/x"),
                ],
            ),
            block("text", text="H2O.ai is one option. ", citations=[cite]),
        ],
        stop_reason="pause_turn",
    )
    second = response([block("text", text="DataRobot is another.", citations=None)])
    client = FakeClient([first, second])
    answer = LLM(client=client).search_answer("q?", "sys")
    assert answer.text == "H2O.ai is one option. DataRobot is another."
    assert answer.cited_urls == ["https://h2o.ai/x"]
    assert answer.source_urls == ["https://datarobot.com/a", "https://h2o.ai/x"]
    assert answer.searches == 1
    assert answer.input_tokens == 200
    second_call = client.beta.messages.calls[1]
    assert second_call["messages"][-1]["role"] == "assistant"
    assert second_call["tools"][0]["type"] == "web_search_20260209"


def test_search_error_result_is_tolerated():
    reply = response(
        [
            block(
                "web_search_tool_result", content=SimpleNamespace(error_code="max_uses_exceeded")
            ),
            block("text", text="Answer."),
        ]
    )
    answer = LLM(client=FakeClient([reply])).search_answer("q", "s")
    assert answer.text == "Answer." and answer.source_urls == []


def test_claim_review_drops_invented_quotes():
    doc = parse("---\ntitle: T\n---\n\nWe are the **fastest** platform. Revenue grew 300%.")
    payload = {
        "summary": "Two risky claims.",
        "claims": [
            {
                "quote": "We are the fastest platform",
                "kind": "superlative",
                "risk": "high",
                "issue": "Unproven",
                "suggestion": "Cite a benchmark",
            },
            {
                "quote": "Revenue grew 300%",
                "kind": "statistic",
                "risk": "medium",
                "issue": "No source",
                "suggestion": "Link the report",
            },
            {
                "quote": "Trusted by NASA",
                "kind": "customer_result",
                "risk": "high",
                "issue": "x",
                "suggestion": "y",
            },
        ],
    }
    llm = LLM(client=FakeClient([response([block("text", text=json.dumps(payload))])]))
    findings, summary = review_claims(doc, llm)
    assert summary == "Two risky claims."
    assert [f.severity for f in findings] == ["error", "warn"]
    assert all("NASA" not in f.message for f in findings)
