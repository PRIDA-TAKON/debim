"""Consent-first, privacy-safe feedback drafting and submission for users and AI agents."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional
from urllib.parse import urlencode

from debim.version import __version__

FeedbackCategory = Literal["bug", "dx", "schema", "feature"]

DEFAULT_FEEDBACK_REPO = "PRIDA-TAKON/debim"
MAX_ISSUE_URL_LEN = 6000

_CATEGORY_LABELS: Dict[str, List[str]] = {
    "bug": ["ai-feedback", "bug"],
    "dx": ["ai-feedback", "enhancement"],
    "schema": ["ai-feedback", "enhancement"],
    "feature": ["ai-feedback", "enhancement"],
}

_REDACTION_PATTERNS = [
    # Windows user home paths (e.g. C:\Users\alice\...)
    (re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+"), "<USER_HOME>"),
    # Unix / macOS user home paths
    (re.compile(r"/(?:Users|home)/[^/\s\"']+"), "<USER_HOME>"),
    # Email addresses
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    # Common secret / API token prefixes
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat|npm|cio|sk|AIza)[A-Za-z0-9_\-]{12,}\b"), "[REDACTED_TOKEN]"),
]


def redact_sensitive_text(text: str) -> str:
    """Remove local user home paths, emails, and token-like secrets before drafting feedback."""
    cleaned = text
    for pattern, replacement in _REDACTION_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def collect_environment_metadata() -> Dict[str, str]:
    """Collect minimal, non-identifying runtime metadata."""
    rust_ver = "unavailable"
    try:
        from debim import _core  # type: ignore

        rust_ver = str(_core.core_version())
    except Exception:
        pass

    return {
        "debim_version": __version__,
        "rust_core_version": rust_ver,
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "os": f"{platform.system()} ({platform.machine()})",
    }


@dataclass
class FeedbackDraft:
    repo: str
    title: str
    category: str
    labels: List[str]
    body: str
    issue_url: str
    requires_user_consent: bool = True
    metadata: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "status": "draft_ready",
            "requires_user_consent": self.requires_user_consent,
            "instruction_for_agent": (
                "Show this sanitized draft to the user and ask for explicit permission "
                "before opening the URL or running `debim feedback --submit`."
            ),
            "repo": self.repo,
            "title": self.title,
            "category": self.category,
            "labels": self.labels,
            "body": self.body,
            "issue_url": self.issue_url,
            "metadata": self.metadata,
        }


def build_feedback_draft(
    title: str,
    summary: str,
    category: str = "dx",
    minimal_repro: Optional[str] = None,
    error_code: Optional[str] = None,
    source: str = "cli",
    repo: Optional[str] = None,
) -> FeedbackDraft:
    """Build a sanitized feedback draft and pre-filled GitHub Issue URL without any network calls."""
    target_repo = repo or os.environ.get("DEBIM_FEEDBACK_REPO") or DEFAULT_FEEDBACK_REPO
    cat = category.lower().strip()
    if cat not in _CATEGORY_LABELS:
        cat = "dx"
    labels = list(_CATEGORY_LABELS[cat])

    clean_title = redact_sensitive_text(title.strip())
    clean_summary = redact_sensitive_text(summary.strip())
    clean_repro = redact_sensitive_text(minimal_repro.strip()) if minimal_repro else None
    clean_err = redact_sensitive_text(error_code.strip()) if error_code else None
    meta = collect_environment_metadata()

    sections = [
        f"## Summary ({cat.upper()})\n{clean_summary}",
    ]
    if clean_err:
        sections.append(f"## Error / Diagnostic Code\n`{clean_err}`")
    if clean_repro:
        sections.append(f"## Minimal Repro\n```yaml\n{clean_repro}\n```")

    sections.append(
        "## Environment\n"
        f"- **deBIM**: `{meta['debim_version']}` (Rust core: `{meta['rust_core_version']}`)\n"
        f"- **Python**: `{meta['python_version']}`\n"
        f"- **OS**: `{meta['os']}`\n"
        f"- **Reported via**: `{source}` (user-approved sanitized draft)"
    )

    body = "\n\n".join(sections) + "\n"

    # Build pre-filled GitHub Issue URL (truncate body inside query param if overly long)
    url_body = body
    params = {
        "title": clean_title,
        "labels": ",".join(labels),
        "body": url_body,
    }
    base_url = f"https://github.com/{target_repo}/issues/new"
    issue_url = f"{base_url}?{urlencode(params)}"
    if len(issue_url) > MAX_ISSUE_URL_LEN:
        trimmed = url_body[:2500] + "\n\n...(truncated for URL length; paste full draft if needed)\n"
        params["body"] = trimmed
        issue_url = f"{base_url}?{urlencode(params)}"

    return FeedbackDraft(
        repo=target_repo,
        title=clean_title,
        category=cat,
        labels=labels,
        body=body,
        issue_url=issue_url,
        requires_user_consent=True,
        metadata=meta,
    )


def submit_feedback_via_gh(draft: FeedbackDraft) -> str:
    """Submit an explicitly user-approved feedback draft via the user's authenticated `gh` CLI."""
    gh_bin = shutil.which("gh")
    if not gh_bin:
        raise RuntimeError(
            "GitHub CLI (`gh`) is not installed. Please open the pre-filled URL in your browser:\n"
            f"{draft.issue_url}"
        )

    cmd = [
        gh_bin,
        "issue",
        "create",
        "--repo",
        draft.repo,
        "--title",
        draft.title,
        "--body",
        draft.body,
    ]
    for lbl in draft.labels:
        cmd.extend(["--label", lbl])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(
            f"Failed to submit issue via `gh`: {err}\n"
            f"You can submit manually via: {draft.issue_url}"
        )
    return proc.stdout.strip()
