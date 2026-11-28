"""The MCP tools, called the way an MCP client would call them."""

import asyncio

import pytest

pytest.importorskip("mcp")

from geo_gate import mcp_server  # noqa: E402


def call(name, args):
    return asyncio.run(mcp_server.server.call_tool(name, args))


def test_lists_all_tools():
    names = {t.name for t in asyncio.run(mcp_server.server.list_tools())}
    assert names == {"check_draft", "check_file", "check_url", "weekly_report",
                     "visibility_gaps"}


def test_check_draft_tool():
    result = mcp_server.check_draft("# Title\n\nSome body text.")
    assert result["passed"] is False
    assert "seo.description" in {f["check"] for f in result["findings"]}


def test_check_file_stays_inside_the_project(monkeypatch, root):
    monkeypatch.setattr(mcp_server, "ROOT", root)
    ok = mcp_server.check_file("content/sovereign-ai-guide.md")
    assert ok["passed"]
    with pytest.raises(ValueError, match="inside the project"):
        mcp_server.check_file("../outside.md")


def test_report_tools_on_an_empty_database(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_server, "DB", str(tmp_path / "g.db"))
    assert "No tracker runs yet" in mcp_server.weekly_report()
    assert mcp_server.visibility_gaps() == []


def test_tools_are_callable_through_the_server(monkeypatch, root):
    monkeypatch.setattr(mcp_server, "ROOT", root)
    result = call("check_file", {"path": "content/sovereign-ai-guide.md"})
    assert result is not None
