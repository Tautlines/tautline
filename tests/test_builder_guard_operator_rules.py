"""An organisation's own guard rules live outside the framework's source.

Two rules of the builder guard name repositories: which production branches are protected however
a checkout's adapter is configured, and which single workflow dispatch a builder lane may press. A
repository's name belongs to whoever owns it, not to the framework. The source used to carry one
organisation's entries, so the first public export attempted after they landed was blocked by the
release leak scan at 196 lines: the guard, its tests, the changelog and the builder-lane docs all
named a private repository and its production branch, and nothing in the gate had said so for two
months, because the scan that knows the private names only runs at release time.

The entries now come from `builder_guard_operator_rules.json`, a file beside the module that the
organisation tracks in its own private checkout and that the public export never carries. These
tests hold the properties that make that safe:

  * an absent file means no rules of this kind, which is what a public install has;
  * a file that exists and cannot be read is the same fact as an adapter that cannot be read: the
    protected branches are unknown, so every shape that needs them is denied and no dispatch is
    admitted;
  * the file never ships, and nothing that ships names a repository, branch or workflow from it.
    That last check runs in every gate of the private checkout, so the next mention is caught at
    the pull request instead of at the release.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from types import MappingProxyType

import pytest

from _private_names import operator_rule_names
from tautline_methodology import builder_guard as bg
from test_builder_guard_release import FakeFacts

REPO_ROOT = Path(__file__).resolve().parents[1]
RULES_FILE_IN_REPO = "src/tautline_methodology/builder_guard_operator_rules.json"

EXAMPLE_SLUG = "example-org/storefront"
EXAMPLE_URL = "https://github.com/example-org/storefront.git"
OTHER_URL = "git@github.com:example-org/other.git"
EXAMPLE = {
    "schema": bg.OPERATOR_RULES_SCHEMA,
    "protectedReleases": {
        "Example-Org/Storefront": {
            "branches": ["refs/heads/storefront-prod"],
            "workflows": ["promote-storefront", "build-storefront-candidate"],
        }
    },
    "workflowDispatch": {"Example-Org/Storefront": ["nightly-diagnostics.yml"]},
}


def _write(tmp_path: Path, payload: object) -> Path:
    path = tmp_path / "rules.json"
    path.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")
    return path


# ------------------------------------------------------------------------------- reading the file


def test_a_missing_file_means_no_rules_of_this_kind(tmp_path):
    rules = bg.load_operator_rules(tmp_path / "absent.json")
    assert rules.protected_releases == {}
    assert rules.workflow_dispatch == {}


def test_the_file_supplies_the_protected_releases_and_the_dispatch_allowance(tmp_path):
    """Repositories are matched the way GitHub spells them, case-insensitively, so the keys are
    folded; a branch written as a full ref is the branch."""
    rules = bg.load_operator_rules(_write(tmp_path, EXAMPLE))
    assert rules.protected_releases == {
        EXAMPLE_SLUG: (("storefront-prod",), ("promote-storefront", "build-storefront-candidate"))
    }
    assert rules.workflow_dispatch == {EXAMPLE_SLUG: frozenset({"nightly-diagnostics.yml"})}


def test_either_half_of_the_file_may_be_left_out(tmp_path):
    only_releases = {key: EXAMPLE[key] for key in ("schema", "protectedReleases")}
    rules = bg.load_operator_rules(_write(tmp_path, only_releases))
    assert EXAMPLE_SLUG in rules.protected_releases
    assert rules.workflow_dispatch == {}

    only_dispatch = {key: EXAMPLE[key] for key in ("schema", "workflowDispatch")}
    rules = bg.load_operator_rules(_write(tmp_path, only_dispatch))
    assert rules.protected_releases == {}
    assert rules.workflow_dispatch == {EXAMPLE_SLUG: frozenset({"nightly-diagnostics.yml"})}


MALFORMED = {
    "not json": "{ this is not json",
    "empty file": "",
    "not an object": ["protectedReleases"],
    "no schema": {"protectedReleases": EXAMPLE["protectedReleases"]},
    "another schema": {**EXAMPLE, "schema": "something-else/v9"},
    # A misspelt key must never read as "this organisation protects nothing".
    "unknown top-level key": {**EXAMPLE, "protectedRelease": EXAMPLE["protectedReleases"]},
    "releases not an object": {**EXAMPLE, "protectedReleases": ["example-org/storefront"]},
    "repository without an owner": {**EXAMPLE, "protectedReleases": {"storefront": {"branches": ["prod"]}}},
    "entry not an object": {**EXAMPLE, "protectedReleases": {EXAMPLE_SLUG: ["storefront-prod"]}},
    "unknown entry key": {
        **EXAMPLE,
        "protectedReleases": {EXAMPLE_SLUG: {"branch": ["storefront-prod"]}},
    },
    "branches not a list": {
        **EXAMPLE,
        "protectedReleases": {EXAMPLE_SLUG: {"branches": "storefront-prod"}},
    },
    "blank branch": {**EXAMPLE, "protectedReleases": {EXAMPLE_SLUG: {"branches": ["  "]}}},
    "an entry that protects nothing": {
        **EXAMPLE,
        "protectedReleases": {EXAMPLE_SLUG: {"branches": [], "workflows": []}},
    },
    "dispatch not an object": {**EXAMPLE, "workflowDispatch": ["nightly-diagnostics.yml"]},
    "dispatch not a list": {**EXAMPLE, "workflowDispatch": {EXAMPLE_SLUG: "nightly-diagnostics.yml"}},
    "dispatch names nothing": {**EXAMPLE, "workflowDispatch": {EXAMPLE_SLUG: []}},
    # A dispatch is admitted by exact, literal file name; a word a shell would expand is not one.
    "dispatch with a glob": {**EXAMPLE, "workflowDispatch": {EXAMPLE_SLUG: ["*.yml"]}},
    "dispatch with a path": {**EXAMPLE, "workflowDispatch": {EXAMPLE_SLUG: [".github/workflows/x.yml"]}},
    # Repositories are compared case-insensitively, so two keys that differ only in case are one
    # repository written twice, and keeping either one would drop the other's protection.
    "the same repository twice in another case": {
        **EXAMPLE,
        "protectedReleases": {
            "Example-Org/Storefront": {"branches": ["storefront-prod"]},
            "example-org/storefront": {"workflows": ["promote-storefront"]},
        },
    },
    "the same dispatch repository twice in another case": {
        **EXAMPLE,
        "workflowDispatch": {
            "Example-Org/Storefront": ["nightly-diagnostics.yml"],
            "example-org/storefront": ["weekly-diagnostics.yml"],
        },
    },
    # The lookup strips `.git` from a remote, so a key that keeps it could never match.
    "a repository ending in .git": {
        **EXAMPLE,
        "protectedReleases": {"example-org/storefront.git": {"branches": ["storefront-prod"]}},
    },
    "a repository ending in .GIT": {
        **EXAMPLE,
        "protectedReleases": {"example-org/storefront.GIT": {"branches": ["storefront-prod"]}},
    },
    "a dispatch repository ending in .git": {
        **EXAMPLE,
        "workflowDispatch": {"example-org/storefront.git": ["nightly-diagnostics.yml"]},
    },
}


def test_a_file_nested_too_deeply_to_parse_fails_closed_instead_of_raising(tmp_path):
    """A parser that runs out of stack raises RecursionError, which is not a ValueError. Raised
    at import, it would crash the hook, and a hook that crashes is read as an allow."""
    depth = 200_000
    path = _write(tmp_path, "[" * depth + "]" * depth)
    rules = bg.load_operator_rules(path)
    assert rules.protected_releases == bg.OPERATOR_RULES_UNREADABLE
    assert rules.workflow_dispatch == {}


@pytest.mark.parametrize("payload", MALFORMED.values(), ids=MALFORMED.keys())
def test_a_file_that_cannot_be_understood_fails_closed(tmp_path, payload):
    rules = bg.load_operator_rules(_write(tmp_path, payload))
    assert rules.protected_releases == bg.OPERATOR_RULES_UNREADABLE
    assert rules.workflow_dispatch == {}


_SCHEMA_LINE = f'"schema": "{bg.OPERATOR_RULES_SCHEMA}"'


@pytest.mark.parametrize(
    "body",
    [
        '"protectedReleases": {"example-org/storefront": {"branches": ["storefront-prod"]},'
        ' "example-org/storefront": {"branches": ["storefront-next"]}}',
        '"workflowDispatch": {"example-org/storefront": ["nightly-diagnostics.yml"],'
        ' "example-org/storefront": ["weekly-diagnostics.yml"]}',
        '"protectedReleases": {"example-org/storefront": {"branches": ["storefront-prod"],'
        ' "branches": ["storefront-next"]}}',
        '"protectedReleases": {"example-org/storefront": {"branches": ["storefront-prod"]}},'
        ' "protectedReleases": {}',
    ],
    ids=["a repository twice", "a dispatch repository twice", "branches twice", "a table twice"],
)
def test_a_key_written_twice_fails_closed(tmp_path, body):
    """A JSON parser keeps the last of two identical keys and says nothing, so the first one's
    branches would lose their protection without a word."""
    once = bg.load_operator_rules(_write(tmp_path, "{" + _SCHEMA_LINE + "}"))
    assert once.protected_releases == {}, "the schema line alone must be a readable file"
    rules = bg.load_operator_rules(_write(tmp_path, "{" + _SCHEMA_LINE + ", " + body + "}"))
    assert rules.protected_releases == bg.OPERATOR_RULES_UNREADABLE
    assert rules.workflow_dispatch == {}


def test_a_path_that_exists_but_cannot_be_read_is_unreadable_not_absent(tmp_path):
    """Absent and unreadable are different facts, and only one of them is safe to read as "no
    rules". A directory, a dangling link and undecodable bytes all exist."""
    directory = tmp_path / "as-directory.json"
    directory.mkdir()
    dangling = tmp_path / "dangling.json"
    os.symlink(tmp_path / "nowhere.json", dangling)
    binary = tmp_path / "binary.json"
    binary.write_bytes(b"\xff\xfe\x00{")
    for path in (directory, dangling, binary):
        rules = bg.load_operator_rules(path)
        assert rules.protected_releases == bg.OPERATOR_RULES_UNREADABLE, path.name
        assert rules.workflow_dispatch == {}, path.name


# ------------------------------------------------------------------------- what the guard decides


def test_rules_from_the_file_protect_that_repository_whatever_its_adapter_says(tmp_path):
    loaded = bg.load_operator_rules(_write(tmp_path, EXAMPLE))
    release = bg.ReleaseRules(FakeFacts(remote=EXAMPLE_URL, adapter=None), builtin=loaded.protected_releases)
    denied = bg.decide("git push origin storefront-prod", builder=True, release=release)
    assert not denied.allowed and denied.release
    assert "storefront-prod is production with real users" in denied.reason
    assert bg.decide("git push origin feature", builder=True, release=release).allowed

    elsewhere = bg.ReleaseRules(FakeFacts(remote=OTHER_URL, adapter=None), builtin=loaded.protected_releases)
    assert bg.decide("git push origin storefront-prod", builder=True, release=elsewhere).allowed


def test_unreadable_rules_deny_every_shape_that_needs_them_and_bind_no_human():
    release = bg.ReleaseRules(FakeFacts(remote=OTHER_URL), builtin=bg.OPERATOR_RULES_UNREADABLE)
    for command in ("git push origin feature", "git push", "gh pr merge 12 --squash"):
        decision = bg.decide(command, builder=True, release=release)
        assert not decision.allowed, command
        assert decision.release, command
        assert bg.OPERATOR_RULES_FILE.name in decision.reason, command
    # Reads never needed the rule, and a human is never parsed at all.
    assert bg.decide("git status", builder=True, release=release).allowed
    assert bg.decide("gh pr view 12", builder=True, release=release).allowed
    assert bg.decide("git push origin feature", builder=False, release=release).allowed


def test_the_default_rules_are_whatever_the_file_beside_the_module_holds(monkeypatch):
    """`ReleaseRules` reads the module's table when it is built, not when the class was defined,
    so the live hook and a test that swaps the table see the same thing."""
    table = MappingProxyType({EXAMPLE_SLUG: (("storefront-prod",), ())})
    monkeypatch.setattr(bg, "BUILTIN_PROTECTED_RELEASES", table)
    assert bg.ReleaseRules(FakeFacts()).builtin is table
    assert bg.OPERATOR_RULES_FILE == Path(bg.__file__).with_name("builder_guard_operator_rules.json")


def test_a_dispatch_is_admitted_only_for_what_the_file_names(monkeypatch, tmp_path):
    loaded = bg.load_operator_rules(_write(tmp_path, EXAMPLE))
    command = "gh workflow run nightly-diagnostics.yml -R example-org/storefront"
    monkeypatch.setattr(bg, "ALLOWED_GH_WORKFLOW_DISPATCH", MappingProxyType({}))
    assert not bg.decide(command, builder=True).allowed
    monkeypatch.setattr(bg, "ALLOWED_GH_WORKFLOW_DISPATCH", loaded.workflow_dispatch)
    assert bg.decide(command, builder=True).allowed
    assert not bg.decide("gh workflow run deploy.yml -R example-org/storefront", builder=True).allowed
    assert not bg.decide("gh workflow run nightly-diagnostics.yml -R example-org/other", builder=True).allowed


# ------------------------------------------------------------------- what reaches a public release


def test_the_public_export_never_carries_the_rules_file(cli):
    assert bg.OPERATOR_RULES_FILE == REPO_ROOT / RULES_FILE_IN_REPO
    assert RULES_FILE_IN_REPO in cli.PUBLIC_RELEASE_EXPORT_EXCLUDED_PREFIXES
    assert not cli.public_release_export_path_included(Path(RULES_FILE_IN_REPO))
    shipped = {rel.as_posix() for _source, rel in cli.public_release_export_files(REPO_ROOT)}
    assert RULES_FILE_IN_REPO not in shipped


def test_nothing_that_ships_names_a_repository_branch_or_workflow_from_the_rules(cli):
    """The check the release leak scan made two months too late, made at every gate.

    Derived from the rules file itself, so it needs no second list of private names and has
    nothing to check in a public checkout, where the file does not exist.
    """
    names = operator_rule_names()
    if not names:
        pytest.skip("no operator rules in this checkout; nothing private to look for")
    pattern = re.compile(
        "|".join(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])" for name in names),
        re.IGNORECASE,
    )
    hits: list[str] = []
    for source, rel in cli.public_release_export_files(REPO_ROOT):
        if pattern.search(rel.as_posix()):
            hits.append(f"{rel.as_posix()} (file name)")
        try:
            text = source.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{rel.as_posix()}:{number}")
    assert not hits, (
        f"{len(hits)} line(s) in files that ship publicly name a repository, branch or workflow "
        f"from {RULES_FILE_IN_REPO}; say it without the name. First: " + ", ".join(hits[:15])
    )
