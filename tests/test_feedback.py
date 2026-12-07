"""Tests for consent-first feedback drafting (`debim feedback` CLI and MCP `debim_draft_feedback`)."""

import json
from urllib.parse import parse_qs, urlparse

from debim.cli import build_parser
from debim.feedback import build_feedback_draft, redact_sensitive_text


def test_redact_sensitive_text_masks_paths_emails_and_tokens():
    raw = (
        r"Error in C:\Users\alice\secret_project\tower.debim and /Users/bob/work/a.yaml; "
        "contact architect@example.com with token ghp_1234567890abcdef123456 and npm_abcdef1234567890"
    )
    cleaned = redact_sensitive_text(raw)
    assert "alice" not in cleaned
    assert "bob" not in cleaned
    assert "architect@example.com" not in cleaned
    assert "ghp_1234567890abcdef123456" not in cleaned
    assert "npm_abcdef1234567890" not in cleaned
    assert "<USER_HOME>" in cleaned
    assert "[REDACTED_EMAIL]" in cleaned
    assert "[REDACTED_TOKEN]" in cleaned


def test_build_feedback_draft_builds_valid_github_issue_url(monkeypatch):
    monkeypatch.setenv("DEBIM_FEEDBACK_REPO", "PRIDA-TAKON/debim")
    draft = build_feedback_draft(
        title="IfcStair error message is unclear",
        summary=r"Failed on C:\Users\secret\file.debim when using orientation.",
        category="bug",
        minimal_repro="class: IfcStair\ntag: ST1",
        error_code="E106_MISSING_PLACEMENT",
        source="cli",
    )
    assert draft.requires_user_consent is True
    assert draft.labels == ["ai-feedback", "bug"]
    assert "secret" not in draft.body
    assert "E106_MISSING_PLACEMENT" in draft.body

    parsed = urlparse(draft.issue_url)
    assert parsed.netloc == "github.com"
    assert parsed.path == "/PRIDA-TAKON/debim/issues/new"
    qs = parse_qs(parsed.query)
    assert qs["title"] == ["IfcStair error message is unclear"]
    assert qs["labels"] == ["ai-feedback,bug"]


def test_cli_feedback_json_is_offline_and_consent_first(capsys):
    parser = build_parser()
    args = parser.parse_args(
        [
            "feedback",
            "--title",
            "Support offset_z on wall",
            "--summary",
            "Would help stepped foundations.",
            "--category",
            "feature",
            "--format",
            "json",
        ]
    )
    args.func(args)
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "draft_ready"
    assert out["requires_user_consent"] is True
    assert out["labels"] == ["ai-feedback", "enhancement"]
    assert out["issue_url"].startswith("https://github.com/PRIDA-TAKON/debim/issues/new?")


def test_mcp_debim_draft_feedback_returns_consent_contract():
    from debim.mcp import debim_draft_feedback

    res = debim_draft_feedback(
        title="Clarify profile.shape enum",
        summary="Agent tried RECTANGULAR before BOX.",
        category="dx",
    )
    assert res["status"] == "draft_ready"
    assert res["requires_user_consent"] is True
    assert "ask for explicit permission" in res["instruction_for_agent"]
    assert "ai-feedback" in res["labels"]
