"""The policy documents must describe commands, files and links that exist today.

SECURITY.md, TERMS.md, CONTRIBUTING.md, ROADMAP.md, the governance page and the issue templates
once named verbs the CLI no longer has (`install-claude-launcher`, `update-repin`, the journal
and RCA publishers), a CONTRIBUTING section that was never written, and a missing reference
page. These checks pin the structure, not the wording: a named verb must be in the parser, a
named file must exist, and the pin allowlist the docs tell an operator to edit must be the one
the trust gate reads.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI = REPO_ROOT / "bin" / "tautline"

POLICY_DOCS = [
    "SECURITY.md",
    "TERMS.md",
    "CONTRIBUTING.md",
    "ROADMAP.md",
    "docs/governance/methodology-change-governance.md",
]
LINKED_DOCS = [*POLICY_DOCS, ".github/ISSUE_TEMPLATE/feature_request.yml",
               ".github/ISSUE_TEMPLATE/bug_report.yml"]

# Verbs the 2026-08-28 removal took out, plus the journal/RCA publishers and the launcher
# generator a policy page used to send people to.
REMOVED_NAMES = (
    "install-claude-launcher",
    "update-repin",
    "claude_launcher_content",
    "publish-rca-artifact",
    "prepare-session-journal",
    "validate-session-journal",
    "publish-instrumentation-record",
    "publish-session-journal",
)


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _parser_verbs() -> set[str]:
    result = subprocess.run(
        [sys.executable, str(CLI), "--help"], capture_output=True, text=True, check=True
    )
    match = re.search(r"\{([a-z0-9,-]+)\}", result.stdout)
    assert match, "could not read the verb list from `tautline --help`"
    return set(match.group(1).split(","))


@pytest.mark.parametrize("rel", POLICY_DOCS)
def test_policy_docs_name_no_removed_command(rel):
    text = _read(rel)
    present = [name for name in REMOVED_NAMES if name in text]
    assert present == [], f"{rel} names things that no longer exist: {present}"


@pytest.mark.parametrize("rel", POLICY_DOCS)
def test_policy_docs_only_name_verbs_the_parser_has(rel):
    verbs = _parser_verbs()
    named = set(re.findall(r"`tautline ([a-z][a-z0-9-]+)", _read(rel)))
    assert sorted(named - verbs) == [], f"{rel} names a tautline verb the CLI does not have"


def test_security_names_the_pin_allowlist_the_trust_gate_reads(cli):
    text = _read("SECURITY.md")
    assert cli.METHODOLOGY_UPDATE_PINS_ENV in text
    home = Path.home()
    file_form = "~/" + str(cli.METHODOLOGY_UPDATE_PINS_FILE.relative_to(home))
    assert file_form in text


@pytest.mark.parametrize("rel", LINKED_DOCS)
def test_relative_links_resolve(rel):
    base = (REPO_ROOT / rel).parent
    broken = []
    for target in re.findall(r"\]\(([^)\s]+)\)", _read(rel)):
        if re.match(r"[a-z]+:", target) or target.startswith("#"):
            continue
        if not (base / target.split("#", 1)[0]).resolve().exists():
            broken.append(target)
    assert broken == [], f"{rel} links to files that do not exist: {broken}"


def test_issue_templates_cite_only_contributing_sections_that_exist():
    headings = {
        line.lstrip("#").strip().lower()
        for line in _read("CONTRIBUTING.md").splitlines()
        if line.startswith("#")
    }
    cited = []
    for rel in (".github/ISSUE_TEMPLATE/feature_request.yml",
                ".github/ISSUE_TEMPLATE/bug_report.yml"):
        text = " ".join(_read(rel).split())
        cited += re.findall(r'the "([^"]+)" section of \[CONTRIBUTING', text)
        assert "layering model" not in text
    assert cited, "the feature template should point at a CONTRIBUTING section"
    assert [c for c in cited if c.lower() not in headings] == []


def test_bug_report_asks_for_the_command_a_pypi_user_has():
    text = _read(".github/ISSUE_TEMPLATE/bug_report.yml")
    assert "tautline version" in text
    assert "minervit-methodology" not in text
    assert "VERSION" not in text
