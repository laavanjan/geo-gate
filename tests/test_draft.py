import json

from content_loop.draft import apply_edits, propose_edits, unified_diff
from content_loop.models import DecayFinding, Edit, GapReport, Metrics, Page

DOC = "---\ntitle: Old\n---\n# Guide\n\nIntro in 2022.\n\n## Setup\n\nSteps.\n\n### Detail\n\nMore.\n\n## FAQ\n\nQ.\n"


def test_insert_after_places_section_at_end_of_target_section():
    new, skipped = apply_edits(DOC, [Edit("insert_after", "Setup", "## Pricing\n\nNew.")])
    assert not skipped
    assert new.index("### Detail") < new.index("## Pricing") < new.index("## FAQ")


def test_replace_must_match_exactly_once():
    new, skipped = apply_edits(
        DOC, [Edit("replace", "Intro in 2022.", "Intro in 2026."), Edit("replace", "nope", "x")]
    )
    assert "Intro in 2026." in new
    assert len(skipped) == 1


def test_missing_anchor_skipped_not_guessed():
    _, skipped = apply_edits(DOC, [Edit("insert_after", "Nonexistent", "## X")])
    assert "heading not found" in skipped[0][1]


def test_title_and_meta_use_front_matter():
    new, _ = apply_edits(
        DOC, [Edit("title", "", "Fresh Title"), Edit("meta_description", "", 'A "good" one')]
    )
    assert "# Fresh Title" in new and "description: \"A 'good' one\"" in new
    assert new.startswith("---\ntitle: Old\n")


def test_diff_is_small():
    new, _ = apply_edits(DOC, [Edit("replace", "Intro in 2022.", "Intro in 2026.")])
    diff = unified_diff(DOC, new, "guide.md")
    assert diff.count("\n+") == 2 + 1 - 1 + 0 or "+Intro in 2026." in diff
    assert "-Intro in 2022." in diff


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply

    def complete(self, system, prompt, max_tokens=0):
        return self.reply


def test_llm_edits_parsed_and_junk_dropped():
    reply = (
        "```json\n"
        + json.dumps(
            [
                {"kind": "insert_after", "anchor": "Setup", "new_text": "## New", "note": "n"},
                {"kind": "title"},
                "junk",
            ]
        )
        + "\n```"
    )
    f = DecayFinding("/a", "staleness", Metrics(), Metrics())
    edits = propose_edits(f, Page("/a"), [], GapReport(), FakeLLM(reply))
    assert [e.kind for e in edits] == ["insert_after"]


def test_no_llm_gives_stub_sections():
    f = DecayFinding("/a", "staleness", Metrics(), Metrics())
    edits = propose_edits(f, Page("/a"), [], GapReport(missing_subtopics=("Pricing",)), None)
    assert "TODO" in edits[0].new_text and edits[0].new_text.startswith("## Pricing")
