"""Protected release branches: a builder lane cannot deploy to production by accident.

Operator ruling 2026-10-03, about one product's production branch: from then on it is production
with real users, nothing is deployed there without a person's decision, every lane on every machine
working on that product must know it, and accidental deploys should be prevented by structure
rather than by care.

The rule belongs to the REPOSITORY a command acts on. A repository whose remote is in
`BUILTIN_PROTECTED_RELEASES` has its production branch protected whatever any checkout's adapter
says -- a lane on a branch cut from an old commit, or one that `cd`s into another clone, is held
all the same -- and a project's `.tautline.json` (`release.protectedBranches`,
`release.workflows`) can only add to that. The framework ships that table empty: an organisation's
own entries come from a file the public export never carries
(tests/test_builder_guard_operator_rules.py), so these tests run against an EXAMPLE table,
`example-org/storefront` with `storefront-prod`, and name no real repository.
When protected, a builder lane is denied every route this file names into the branch:
a `git push` in any spelling, dispatching or re-running a release workflow, approving a deployment
or changing the controls around production through `gh api`, and merging a pull request whose base
is protected. Reads, and pushes and pull requests to every other branch, stay allowed.

Several shapes cannot be judged from the command text alone -- an implicit `git push`, the
workflow behind a `gh run rerun <id>`, the base of `gh pr merge <n>`, and which repository a
directory is -- so the guard asks git and GitHub through a `facts` object. These tests use a fake
one; the end-to-end tests at the bottom run the real one against real git repositories and a fake
`gh`.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from types import MappingProxyType

import pytest

from tautline_methodology import builder_guard as bg
from tautline_methodology import lean

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI_PATH = REPO_ROOT / "bin" / "tautline"

PROD = "storefront-prod"
RELEASE_WORKFLOWS = ("promote-storefront", "build-storefront-candidate")
RELEASE_MESSAGE = (
    "storefront-prod is production with real users; a human decides every release. Ask the operator."
)
PROTECTED_SLUG = "example-org/storefront"
PROTECTED_URL = "https://github.com/example-org/storefront.git"
OTHER_URL = "git@github.com:example-org/other.git"
#: The example tables the in-process tests run against, in place of whatever an organisation's
#: own rules file holds in this checkout.
EXAMPLE_BUILTIN = MappingProxyType({PROTECTED_SLUG: ((PROD,), RELEASE_WORKFLOWS)})
EXAMPLE_DISPATCH = MappingProxyType({PROTECTED_SLUG: frozenset({"nightly-diagnostics.yml"})})
#: The same protection, declared the way any project declares it. The end-to-end tests run the
#: real hook in a subprocess, which reads the real tables, so their repositories carry this.
PROTECTING_ADAPTER = {
    "release": {"protectedBranches": [PROD], "workflows": list(RELEASE_WORKFLOWS)}
}


@pytest.fixture(autouse=True)
def _example_operator_rules(monkeypatch):
    monkeypatch.setattr(bg, "BUILTIN_PROTECTED_RELEASES", EXAMPLE_BUILTIN)
    monkeypatch.setattr(bg, "ALLOWED_GH_WORKFLOW_DISPATCH", EXAMPLE_DISPATCH)


class FakeFacts:
    """What git, GitHub and the adapter would answer, without any of them. `None` = "could not
    tell". `by_globals` answers for a different repository when git is given `-C`/`--git-dir`."""

    def __init__(
        self,
        *,
        branch: str | None = "feature",
        config: list[tuple[str, str]] | None = None,
        config_fails: bool = False,
        remote: str | None = PROTECTED_URL,
        toplevel: str | None = "/work/repo",
        adapter: object = None,
        local_branches: list[str] | None = None,
        runs: dict | None = None,
        prs: dict | None = None,
        dirs: dict[str, "FakeFacts"] | None = None,
        by_globals: dict[tuple, "FakeFacts"] | None = None,
    ) -> None:
        entries = list(config or [])
        if remote:
            entries.append(("remote.origin.url", remote))
        self.entries = None if config_fails else entries
        self.branch = branch
        self.top = toplevel
        self.adapter = adapter
        self.local = ["main", "feature"] if local_branches is None else local_branches
        self.runs = runs or {}
        self.prs = prs or {}
        self.dirs = dirs or {}
        self.by_globals = by_globals or {}
        self.calls: list[tuple] = []

    def _for(self, git_globals):
        return self.by_globals.get(tuple(git_globals))

    def current_branch(self, git_globals):
        self.calls.append(("current_branch", tuple(git_globals)))
        other = self._for(git_globals)
        return other.branch if other else self.branch

    def config_entries(self, git_globals):
        self.calls.append(("config_entries", tuple(git_globals)))
        other = self._for(git_globals)
        source = other.entries if other else self.entries
        return None if source is None else list(source)

    def toplevel(self, git_globals):
        other = self._for(git_globals)
        return other.top if other else self.top

    def adapter_release(self, toplevel):
        self.calls.append(("adapter_release", toplevel))
        if isinstance(self.adapter, dict) and "release" in self.adapter:
            return bg.release_from_adapter(self.adapter)
        return self.adapter

    def local_branches(self, git_globals):
        other = self._for(git_globals)
        return other.local if other else self.local

    def run_info(self, run_id, repo):
        self.calls.append(("run_info", run_id, repo))
        return self.runs.get(run_id)

    def pr_base(self, selector, repo):
        self.calls.append(("pr_base", selector, repo))
        return self.prs.get(selector)

    def at(self, directory):
        self.calls.append(("at", directory))
        return self.dirs.get(directory, self)


def rules(facts: FakeFacts | None = None) -> bg.ReleaseRules:
    return bg.ReleaseRules(facts or FakeFacts())


def denied(command: str, facts: FakeFacts | None = None) -> bool:
    decision = bg.decide(command, builder=True, release=rules(facts))
    return not decision.allowed


RUNS = {
    "111": {"name": "promote-storefront", "path": ".github/workflows/promote-storefront.yml",
            "head_branch": PROD},
    "222": {"name": "Candidate", "path": ".github/workflows/build-storefront-candidate.yml",
            "head_branch": PROD},
    "333": {"name": "test", "path": ".github/workflows/test.yml", "head_branch": PROD},
    "555": {"name": "test", "path": ".github/workflows/test.yml", "head_branch": "main"},
    "556": {"name": "deploy-storefront-cert", "path": ".github/workflows/deploy-storefront-cert.yml",
            "head_branch": "storefront-cert"},
}
PRS: dict[str | None, str | None] = {
    "77": PROD,
    "https://github.com/example-org/storefront/pull/77": PROD,
    "release-candidate": PROD,
    None: PROD,
    "78": "storefront-cert",
    "79": "main",
}


# ------------------------------------------------------------------- what a builder may not do

DENIED_RELEASE_COMMANDS = [
    # git push, every way a refspec can name the branch.
    "git push origin HEAD:storefront-prod",
    "git push origin 4f2c9e1:refs/heads/storefront-prod",
    "git push origin HEAD:heads/storefront-prod",
    "git push origin storefront-prod",
    "git push origin +HEAD:storefront-prod",
    "git push origin +storefront-cert:storefront-prod",
    "git push --force origin HEAD:storefront-prod",
    "git push -f origin storefront-cert:storefront-prod",
    "git push --force-with-lease origin HEAD:storefront-prod",
    "git push origin --delete storefront-prod",
    "git push -d origin storefront-prod",
    "git push origin :storefront-prod",
    "git push origin :refs/heads/storefront-prod",
    "git push origin HEAD:Storefront-Prod",
    "git push -u origin HEAD:storefront-prod",
    "git push --no-verify origin HEAD:storefront-prod",
    "git push -o ci.skip origin HEAD:storefront-prod",
    "git push origin feature HEAD:storefront-prod",
    "git push https://github.com/example-org/storefront.git HEAD:storefront-prod",
    # Every branch at once, which includes this one.
    "git push origin --all",
    "git push --all origin",
    "git push --branches origin",
    "git push --mirror origin",
    "git push origin 'refs/heads/*:refs/heads/*'",
    "git push origin 'refs/heads/store*:refs/heads/store*'",
    # The usual wrappers and payloads, and global options in front of the subcommand.
    "git -c push.default=current push origin HEAD:storefront-prod",
    "git --no-pager push origin HEAD:storefront-prod",
    "cd ../lane && git push origin HEAD:storefront-prod",
    "bash -c 'git push origin HEAD:storefront-prod'",
    "env GIT_TRACE=1 git push origin HEAD:storefront-prod",
    "/usr/bin/git push origin HEAD:storefront-prod",
    "for b in storefront-prod; do git push origin HEAD:storefront-prod; done",
    "git subtree push --prefix=dist origin storefront-prod",
    # The release workflows, by name, by file and by path -- and any workflow dispatched ON the
    # release branch, which is how nightly-diagnostics judges a release.
    "gh workflow run promote-storefront",
    "gh workflow run promote-storefront.yml",
    "gh workflow run promote-storefront.yml --ref storefront-prod",
    "gh workflow run .github/workflows/promote-storefront.yml",
    "gh workflow run build-storefront-candidate",
    "gh workflow run build-storefront-candidate.yaml -R example-org/storefront",
    "gh workflow enable promote-storefront.yml",
    "gh workflow disable build-storefront-candidate",
    "gh workflow run nightly-diagnostics.yml --ref storefront-prod",
    # The one dispatch the general rules admit (2026-11-04) still may not touch the release branch.
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront --ref storefront-prod",
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront --ref refs/heads/storefront-prod",
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront -f groups=a -r storefront-prod",
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront -f target=storefront-prod",
    # Glued short flags: judged by the value gh parses, not the raw token (Codex review, P1).
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront -rstorefront-prod",
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront -r=storefront-prod",
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront -rrefs/heads/storefront-prod",
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront -ftarget=storefront-prod",
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront -Ftarget=heads/storefront-prod",
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront --raw-field=target=storefront-prod",
    # Values are split the way a workflow might read a list, and a trailing slash is ignored.
    "gh workflow run nightly-diagnostics.yml -R example-org/storefront -f groups=a,storefront-prod",
    # Approving a deployment, and the controls around production.
    "gh api -X POST repos/example-org/storefront/actions/runs/1/pending_deployments "
    "-f state=approved -F environment_ids[]=1",
    "gh api repos/example-org/storefront/actions/runs/1/pending_deployments --input approve.json",
    "gh api --method PUT repos/example-org/storefront/environments/production --input env.json",
    "gh api -X DELETE repos/example-org/storefront/environments/production",
    "gh api -X POST repos/example-org/storefront/environments/production/deployment-branch-policies "
    "-f name=main",
    "gh api -X POST repos/example-org/storefront/rulesets --input ruleset.json",
    "gh api -X PUT repos/example-org/storefront/rulesets/5 --input ruleset.json",
    "gh api -X DELETE repos/example-org/storefront/rulesets/5",
    "gh api -X DELETE repos/example-org/storefront/branches/storefront-prod/protection",
    "gh api -X PUT repos/example-org/storefront/branches/main/protection --input protection.json",
    "gh api -X POST repos/example-org/storefront/deployments -f ref=storefront-prod",
    "gh api -X PATCH repos/example-org/storefront/git/refs/heads/storefront-prod -f sha=abc",
    "gh api -X POST repos/example-org/storefront/merges -f base=storefront-prod -f head=storefront-cert",
    # The same writes with the method or the field CLUSTERED behind `-i` (`--include`), which is
    # how gh's flag parser reads `-iXDELETE` and `-iFstate=approved`.
    "gh api -iXDELETE repos/example-org/storefront/branches/storefront-prod/protection",
    "gh api -iXPUT repos/example-org/storefront/environments/production --input env.json",
    "gh api repos/example-org/storefront/actions/runs/1/pending_deployments -iFstate=approved",
    # A shell option cluster carrying `-c`, and a wrapper's boolean flag in front of the command.
    "bash -ec 'git push origin HEAD:storefront-prod'",
    "caffeinate -i git push origin HEAD:storefront-prod",
    "sudo -n gh pr merge 77 --squash",
]


@pytest.mark.parametrize("command", DENIED_RELEASE_COMMANDS)
def test_a_builder_cannot_reach_the_protected_branch_and_is_told_why(command):
    decision = bg.decide(command, builder=True, release=rules())
    assert not decision.allowed, command
    assert decision.reason.startswith(RELEASE_MESSAGE), decision.reason
    assert len(decision.reason) <= bg.REASON_MAX_CHARS


@pytest.mark.parametrize("command", DENIED_RELEASE_COMMANDS)
def test_a_human_is_never_stopped_from_releasing(command):
    """The guard binds builder lanes only. A human decides releases, so a human must be able to
    make one -- and the facts are never consulted, because a human costs nothing to judge."""
    facts = FakeFacts()
    decision = bg.decide(command, builder=False, release=rules(facts))
    assert decision.allowed
    assert decision.reason == ""
    assert facts.calls == []


# ------------------------------------------------------------------- what a builder still does

ALLOWED_WITH_PROTECTION = [
    "git fetch origin",
    "git fetch origin storefront-prod",
    "git log origin/storefront-prod --oneline -5",
    "git diff origin/storefront-prod...HEAD",
    "git show origin/storefront-prod:package.json",
    "git checkout -b fix origin/storefront-cert",
    "git branch -u origin/storefront-prod",
    "git merge-base HEAD origin/storefront-prod",
    "git commit -m 'push to storefront-prod after review'",
    "echo git push origin HEAD:storefront-prod",
    "gh run list --branch storefront-prod",
    "gh run list --workflow promote-storefront.yml",
    "gh run view 111",
    "gh run view 111 --log-failed",
    "gh run watch 111",
    "gh workflow view promote-storefront.yml",
    "gh workflow list",
    "gh api repos/example-org/storefront/branches/storefront-prod",
    "gh api repos/example-org/storefront/actions/runs/1/pending_deployments",
    # Pushes to the other branches.
    "git push origin HEAD:storefront-cert",
    "git push origin HEAD:refs/heads/storefront-cert",
    "git push origin HEAD:main",
    "git push origin main",
    "git push -u origin feature",
    "git push --force-with-lease origin feature",
    "git push origin HEAD:feature",
    "git push origin --delete old-feature",
    "git push origin v1.2.3",
    "git push origin --tags",
    # Pull requests into the other branches -- and INTO the protected one: opening a release PR
    # is how a lane asks the human. Merging it is the release, and that is denied below.
    "gh pr create --base storefront-cert --fill",
    "gh pr create --base main --fill",
    "gh pr create --base storefront-prod --fill",
    "gh pr view 77",
    "gh pr merge 77 --disable-auto",
]


@pytest.mark.parametrize("command", ALLOWED_WITH_PROTECTION)
def test_a_builder_keeps_reads_and_every_other_branch(command):
    decision = bg.decide(command, builder=True, release=rules())
    assert decision.allowed, f"{command} -> {decision.reason}"


def test_the_diagnostics_dispatch_is_judged_against_the_repository_its_r_flag_names():
    """The dispatch allowance (2026-11-04) names its repository with `-R`, so the release rule must
    look THAT repository up, not the checkout the hook runs in: from a clone of some other project
    a dispatch onto the protected repository's production branch is still that repository's,
    and still denied. A lookup
    that cannot be made denies, because this is a shape the general rules let through."""
    command = "gh workflow run nightly-diagnostics.yml -R example-org/storefront --ref "
    elsewhere = FakeFacts(remote=OTHER_URL)
    assert denied(command + "storefront-prod", elsewhere)
    decision = bg.decide(command + "main", builder=True, release=rules(FakeFacts()))
    assert decision.allowed, decision.reason
    # Only a checkout of the `-R` repository carries its adapter, so from anywhere else the
    # dispatch is refused rather than judged by built-ins alone (Codex review, P1).
    decision = bg.decide(command + "main", builder=True, release=rules(elsewhere))
    assert not decision.allowed
    assert "example-org/storefront checkout" in decision.reason
    assert denied(command + "main", FakeFacts(config_fails=True))
    # GH_HOST sends the dispatch somewhere the lookup did not look -- inline, or inherited by the
    # process that runs the hook (Codex review, P2).
    assert denied("GH_HOST=ghe.example " + command + "main")
    inherited = bg.ReleaseRules(FakeFacts(), env={"GH_HOST": "ghe.example"})
    assert not bg.decide(command + "main", builder=True, release=inherited).allowed


def test_the_diagnostics_dispatch_reads_the_adapter_of_its_checkout():
    """An adapter's protected branches and inputs bind the dispatch (Codex review, P1)."""
    command = "gh workflow run nightly-diagnostics.yml -R example-org/storefront"
    guarded = FakeFacts(adapter=(("prod",), ()))
    assert denied(command + " --ref main -f target=prod", guarded)
    decision = bg.decide(command + " --ref main", builder=True, release=rules(guarded))
    assert decision.allowed, decision.reason


def test_a_dispatch_without_a_ref_is_judged_as_the_default_branch():
    """gh sends the default branch when `--ref` is left off, so a rule protecting `main` holds
    whether or not the ref is spelled (Codex review, P1)."""
    command = "gh workflow run nightly-diagnostics.yml -R example-org/storefront"
    protects_main = FakeFacts(adapter=(("main",), ()))
    assert denied(command, protects_main)
    assert denied(command + " --ref main", protects_main)
    decision = bg.decide(command, builder=True, release=rules(FakeFacts()))
    assert decision.allowed, decision.reason


def test_the_live_rules_carry_an_inherited_gh_host(monkeypatch, tmp_path):
    monkeypatch.setenv("GH_HOST", "ghe.example")
    monkeypatch.delenv("GH_REPO", raising=False)
    assert dict(bg.release_rules(tmp_path).env) == {"GH_HOST": "ghe.example"}
    monkeypatch.delenv("GH_HOST")
    monkeypatch.setenv("GH_REPO", "example-org/storefront")
    assert dict(bg.release_rules(tmp_path).env) == {"GH_REPO": "example-org/storefront"}


def test_a_repository_that_is_not_protected_keeps_exactly_the_guard_it_had():
    """Another project, no adapter rule: the #649 rerun allowance needs no GitHub lookup, a merge
    needs none, and a push names whatever branch it likes."""
    facts = FakeFacts(remote=OTHER_URL, runs=RUNS, prs=PRS)
    for command in (
        "git push origin HEAD:storefront-prod",
        "git push",
        "gh run rerun 111 --failed",
        "gh pr merge 77 --squash",
    ):
        assert not denied(command, facts), command
    assert not [call for call in facts.calls if call[0] in ("run_info", "pr_base")]
    # No rules at all is the same guard as before this change.
    assert bg.decide("git push origin HEAD:storefront-prod", builder=True).allowed
    # ...and the generic denials keep their generic reason.
    decision = bg.decide("gh workflow run deploy.yml", builder=True, release=rules())
    assert not decision.allowed
    assert "tautline board|issue|debt" in decision.reason


# ------------------------------------------------------- which repository, and which branches


def test_a_built_in_repository_is_protected_by_its_remote_whatever_the_checked_out_adapter_says():
    """Opus P1: protection read from the worktree's `.tautline.json` vanished on every branch
    that did not carry the key -- all three of the product's. The remote decides."""
    for adapter in (None, {"release": {"batched": False}}):
        facts = FakeFacts(remote=PROTECTED_URL, adapter=adapter)
        assert denied("git push origin HEAD:storefront-prod", facts)
    for url in (
        "git@github.com:example-org/storefront.git",
        "ssh://git@github.com/example-org/storefront",
        "https://github.com/Example-Org/Storefront",
    ):
        assert denied("git push origin HEAD:storefront-prod", FakeFacts(remote=url)), url
    # A fork or a second remote pointing at the protected repository counts too.
    upstream = FakeFacts(remote=OTHER_URL, config=[("remote.upstream.url", PROTECTED_URL)])
    assert denied("git push upstream HEAD:storefront-prod", upstream)


def test_the_adapter_adds_branches_and_workflows_and_never_removes_any():
    adds = FakeFacts(
        remote=OTHER_URL,
        adapter={"release": {"protectedBranches": ["refs/heads/live"], "workflows": ["ship"]}},
    )
    assert denied("git push origin HEAD:live", adds)
    assert denied("gh workflow run ship.yml", adds)
    assert not denied("git push origin HEAD:storefront-prod", adds)
    cannot_remove = FakeFacts(
        remote=PROTECTED_URL, adapter={"release": {"protectedBranches": ["other"]}}
    )
    assert denied("git push origin HEAD:storefront-prod", cannot_remove)
    assert denied("git push origin HEAD:other", cannot_remove)


def test_an_adapter_that_cannot_be_read_fails_closed():
    for adapter in (bg.ADAPTER_UNREADABLE, {"release": {"protectedBranches": "live"}}):
        facts = FakeFacts(remote=OTHER_URL, adapter=adapter, prs=PRS, runs=RUNS)
        for command in (
            "git push origin HEAD:feature",
            "gh pr merge 79 --squash",
            "gh run rerun 555 --failed",
        ):
            decision = bg.decide(command, builder=True, release=rules(facts))
            assert not decision.allowed, (adapter, command)
            assert decision.reason.startswith(bg.UNKNOWN_RELEASE_PREFIX)


def test_a_repository_the_guard_cannot_identify_fails_closed():
    assert denied("git push origin HEAD:feature", FakeFacts(config_fails=True))
    assert denied("git push origin HEAD:feature", FakeFacts(toplevel=None))


def test_the_repository_is_the_one_the_command_acts_on_not_the_hooks_directory():
    """Opus P1: the policy came from the hook's directory, so a lane in another checkout reached
    the protected repository with `cd` or `git -C` and was allowed."""
    protected = FakeFacts(remote=PROTECTED_URL)
    here = FakeFacts(
        remote=OTHER_URL,
        dirs={"../storefront": protected, "/work/storefront": protected},
        by_globals={
            ("-C", "../storefront"): protected,
            ("--git-dir", "../storefront/.git"): protected,
        },
    )
    for command in (
        "cd ../storefront && git push origin HEAD:storefront-prod",
        "cd /work/storefront; git push origin HEAD:storefront-prod",
        "git -C ../storefront push origin HEAD:storefront-prod",
        "git --git-dir ../storefront/.git push origin HEAD:storefront-prod",
        "GIT_DIR=../storefront/.git git push origin HEAD:storefront-prod",
    ):
        decision = bg.decide(command, builder=True, release=rules(here))
        assert not decision.allowed, command
        assert decision.reason.startswith(RELEASE_MESSAGE), (command, decision.reason)
    assert not denied("git push origin HEAD:storefront-prod", here)


def test_gh_acts_on_the_repository_it_is_told_to():
    """Codex P1: `GH_REPO=...` was dropped by the unwrap, so the lookup asked the wrong
    repository. `-R` and `GH_REPO` name the repository; from another repository's directory both
    still reach the protected one."""
    facts = FakeFacts(remote=OTHER_URL, prs=PRS, runs=RUNS)
    for command in (
        "GH_REPO=example-org/storefront gh pr merge 77 --squash",
        "env GH_REPO=example-org/storefront gh pr merge 77 --squash",
        "export GH_REPO=example-org/storefront; gh pr merge 77 --squash",
        "gh pr merge 77 --squash -R example-org/storefront",
        "gh pr merge 77 --squash -R github.com/example-org/storefront",
        "gh run rerun 111 --failed -R example-org/storefront",
    ):
        decision = bg.decide(command, builder=True, release=rules(facts))
        assert not decision.allowed, command
        assert decision.reason.startswith(RELEASE_MESSAGE), (command, decision.reason)
    assert ("pr_base", "77", "example-org/storefront") in facts.calls
    assert denied("GH_HOST=ghe.example.com gh pr merge 79 --squash", FakeFacts(prs=PRS))


# ------------------------------------------------------------------- pushes git decides for you


@pytest.mark.parametrize(
    "command", ["git push", "git push origin", "git push origin HEAD", "git push -u origin HEAD"]
)
def test_an_implicit_push_from_the_protected_branch_itself_is_denied(command):
    decision = bg.decide(command, builder=True, release=rules(FakeFacts(branch=PROD)))
    assert not decision.allowed, command
    assert decision.reason.startswith(RELEASE_MESSAGE)


TRACKS_PROD = [("branch.hotfix.remote", "origin"), ("branch.hotfix.merge", f"refs/heads/{PROD}")]


def test_a_bare_push_from_a_branch_that_tracks_the_protected_branch_is_denied():
    """`git checkout -b hotfix origin/storefront-prod` sets the upstream to storefront-prod, and a bare
    `git push` goes to the upstream under `simple` (the default) and `upstream`."""
    for push_default in (None, "simple", "upstream"):
        config = list(TRACKS_PROD) + ([("push.default", push_default)] if push_default else [])
        for command in ("git push", "git push origin"):
            assert denied(command, FakeFacts(branch="hotfix", config=config)), (push_default, command)


def test_a_push_that_names_its_branch_goes_to_that_name_unless_push_default_is_upstream():
    """Opus P2: `git push -u origin HEAD` and `git push origin hotfix` send `hotfix`, whatever it
    tracks -- except that `push.default=upstream` maps a named branch to its upstream."""
    simple = FakeFacts(branch="hotfix", config=list(TRACKS_PROD))
    for command in ("git push -u origin HEAD", "git push origin hotfix", "git push origin HEAD"):
        assert not denied(command, simple), command
    upstream = FakeFacts(branch="hotfix", config=[*TRACKS_PROD, ("push.default", "upstream")])
    for command in ("git push origin hotfix", "git push origin heads/hotfix",
                    "git push origin refs/heads/hotfix"):
        assert denied(command, upstream), command
    # HEAD always goes to the current branch's own name (checked against real git).
    assert not denied("git push origin HEAD", upstream)
    assert not denied("git push origin --delete hotfix", upstream)


def test_matching_pushes_send_a_local_protected_branch_so_they_are_denied():
    """Codex P1: `git push origin :` (and `+:`) push every matching branch, the local
    storefront-prod included, and had read as an explicit, harmless destination."""
    has_prod = FakeFacts(local_branches=["main", PROD])
    for command in ("git push origin :", "git push origin +:", "git push"):
        facts = FakeFacts(config=[("push.default", "matching")], local_branches=["main", PROD]) \
            if command == "git push" else has_prod
        assert denied(command, facts), command
    no_local = FakeFacts(local_branches=["main"])
    assert not denied("git push origin :", no_local)
    assert not denied("git push", FakeFacts(config=[("push.default", "matching")], local_branches=["main"]))


def test_a_remote_push_mapping_or_mirror_into_the_protected_branch_is_denied():
    mapped = FakeFacts(config=[("remote.origin.push", f"refs/heads/feature:refs/heads/{PROD}")])
    assert denied("git push", mapped)
    assert denied("git push origin feature", mapped)
    assert denied("git push", FakeFacts(config=[("remote.origin.push", "refs/heads/*:refs/heads/*")]))
    assert denied("git push origin", FakeFacts(config=[("remote.origin.mirror", "true")]))


def test_an_ordinary_implicit_push_is_allowed():
    facts = FakeFacts(
        branch="feature",
        config=[("branch.feature.remote", "origin"), ("branch.feature.merge", "refs/heads/feature")],
    )
    for command in ("git push", "git push origin", "git push -u origin HEAD", "git push origin feature"):
        assert not denied(command, facts), command


def test_global_options_reach_the_git_facts_so_they_describe_the_same_repository():
    facts = FakeFacts(branch=PROD)
    assert denied("git -C ../release push", facts)
    assert ("current_branch", ("-C", "../release")) in facts.calls


def test_a_git_alias_for_push_is_read_as_the_push_it_is():
    """Codex P1: `git p origin HEAD:storefront-prod` with `alias.p=push` names no `push` at all."""
    aliased = FakeFacts(config=[("alias.p", "push"), ("alias.pf", "push --force origin"),
                                ("alias.ship", "!git push origin HEAD:storefront-prod"),
                                ("alias.pp", "p")])
    for command in ("git p origin HEAD:storefront-prod", "git pf HEAD:storefront-prod", "git ship",
                    "git pp origin HEAD:storefront-prod"):
        decision = bg.decide(command, builder=True, release=rules(aliased))
        assert not decision.allowed, command
        assert decision.reason.startswith(RELEASE_MESSAGE)
    assert not denied("git p origin HEAD:feature", aliased)
    assert not denied("git st", FakeFacts(config=[("alias.st", "status")]))


@pytest.mark.parametrize(
    "command",
    [
        "git push origin $BRANCH",
        'git push origin "HEAD:$TARGET"',
        'git push origin "$(git branch --show-current)"',
        "git push origin `cat target`",
        "echo storefront-prod | xargs git push origin",
        "git $(echo push) origin",
    ],
)
def test_a_push_whose_target_is_only_known_at_run_time_is_denied(command):
    decision = bg.decide(command, builder=True, release=rules())
    assert not decision.allowed, command
    assert decision.reason.startswith(RELEASE_MESSAGE)


def test_a_push_the_guard_cannot_resolve_is_denied():
    assert denied("git push", FakeFacts(branch=None))
    assert not denied("git push origin HEAD:feature", FakeFacts(branch=None))


# ------------------------------------------------- the line moves before the lookup's answer applies


def test_a_push_after_a_cd_is_judged_in_the_directory_it_runs_in():
    hotfix = FakeFacts(branch=PROD)
    here = FakeFacts(branch="feature", dirs={"../hotfix": hotfix, "/work/hotfix": hotfix})
    for command in (
        "cd ../hotfix && git push",
        "cd /work/hotfix && git push -u origin HEAD",
        "cd ../hotfix; git push origin",
        "bash -c 'cd ../hotfix && git push'",
        "pushd ../hotfix && git push",
    ):
        decision = bg.decide(command, builder=True, release=rules(here))
        assert not decision.allowed, command
        assert decision.reason.startswith(RELEASE_MESSAGE)
    clean = FakeFacts(branch="feature", dirs={"/work/feature": FakeFacts(branch="feature")})
    assert not denied("cd /work/feature && git push -u origin HEAD", clean)


def test_a_line_that_moves_the_branch_or_an_unknown_directory_cannot_rely_on_a_lookup():
    for command in (
        "git checkout storefront-prod && git push",
        "git switch -c hotfix origin/storefront-prod && git push",
        "git branch -u origin/storefront-prod && git push",
        "git config push.default upstream && git push origin feature",
        'cd "$(git rev-parse --show-toplevel)" && git push',
        "cd $WORKTREE && git push -u origin HEAD:feature",
        "cd && git push",
        "popd && git push",
        "gh pr checkout 77 && gh pr merge --squash",
        "cd $WORKTREE && gh pr merge 79 --squash",
        "cd $WORKTREE && gh run rerun 555 --failed",
        "GIT_CONFIG_GLOBAL=/tmp/x git push",
    ):
        decision = bg.decide(command, builder=True, release=rules(FakeFacts(runs=RUNS, prs=PRS)))
        assert not decision.allowed, command
        assert decision.reason.startswith((RELEASE_MESSAGE, bg.UNKNOWN_RELEASE_PREFIX))
    for command in (
        "git checkout -b feature && git push -u origin HEAD:feature",
        "cd $WORKTREE && gh pr merge 79 --squash -R example-org/storefront",
        "cd $WORKTREE && gh run rerun 555 --failed -R example-org/storefront",
        "gh pr checkout 79 && gh pr merge 79 --squash",
    ):
        decision = bg.decide(command, builder=True, release=rules(FakeFacts(runs=RUNS, prs=PRS)))
        assert decision.allowed, f"{command} -> {decision.reason}"


def test_read_only_git_earlier_on_the_line_does_not_make_a_push_unknowable():
    """Opus P2: reads were counted as moves, so ordinary lines were denied."""
    for command in (
        "git checkout -b x && git add -A && git commit -m wip && git push -u origin x",
        "git branch --show-current && git push",
        "git branch && git push",
        "git remote -v && git push",
        "git config --get push.default && git push",
        "git config user.name && git push",
        "git worktree list && git push",
        "git checkout -- README.md && git push",
    ):
        assert not denied(command, FakeFacts()), command


def test_retargeting_a_pull_request_on_the_same_line_invalidates_the_base_lookup():
    """Codex P1: the base is read before `gh pr edit --base storefront-prod` runs."""
    for command in (
        "gh pr edit 79 --base storefront-prod && gh pr merge 79 --squash",
        "gh pr edit 79 -B storefront-prod; gh pr merge 79 --auto",
        "gh pr edit 79 --base=storefront-prod && gh pr merge 79 -s",
    ):
        assert denied(command, FakeFacts(prs=PRS)), command
    assert not denied("gh pr edit 79 --title x && gh pr merge 79 --squash", FakeFacts(prs=PRS))


# ------------------------------------------------- the scoped Codex re-review of the second commit


def test_an_inherited_gh_repo_names_the_repository():
    """A shimmed `gh` gets `GH_REPO` from its process environment, never from argv."""
    facts = FakeFacts(remote=OTHER_URL, prs=PRS, runs=RUNS)
    inherited = bg.ReleaseRules(facts, env={"GH_REPO": "example-org/storefront"})
    for command in ("gh pr merge 77 --squash", "gh run rerun 111 --failed"):
        assert not bg.decide(command, builder=True, release=inherited).allowed, command
    assert not denied("gh pr merge 77 --squash", facts)


def test_a_pull_request_url_names_its_repository():
    facts = FakeFacts(remote=OTHER_URL, prs=PRS)
    decision = bg.decide(
        "gh pr merge https://github.com/example-org/storefront/pull/77 --squash",
        builder=True,
        release=rules(facts),
    )
    assert not decision.allowed
    assert decision.reason.startswith(RELEASE_MESSAGE)


def test_push_default_tracking_is_upstream():
    tracking = FakeFacts(branch="hotfix", config=[*TRACKS_PROD, ("push.default", "tracking")])
    assert denied("git push", tracking)
    assert denied("git push origin hotfix", tracking)


def test_config_writes_that_move_the_push_are_mutations_and_others_are_not():
    for command in (
        "git config --unset push.default && git push",
        "git config unset push.default && git push",
        "git config --add remote.origin.push refs/heads/x:refs/heads/x && git push",
        "git config branch.feature.merge refs/heads/storefront-prod && git push",
    ):
        assert denied(command, FakeFacts()), command
    for command in ("git config user.email a@b.c && git push", "git config --get push.default && git push"):
        assert not denied(command, FakeFacts()), command


def test_url_rewrites_are_followed_to_the_repository_they_name():
    rewritten = FakeFacts(
        remote=None,
        config=[("remote.origin.url", "team:storefront"),
                ("url.https://github.com/example-org/.insteadof", "team:")],
    )
    assert denied("git push origin HEAD:storefront-prod", rewritten)
    push_only = FakeFacts(
        remote=OTHER_URL,
        config=[("remote.origin.pushurl", "ship:storefront"),
                ("url.git@github.com:example-org/.pushinsteadof", "ship:")],
    )
    assert denied("git push origin HEAD:storefront-prod", push_only)


def test_changing_the_remote_earlier_on_the_line_invalidates_the_identity():
    other = FakeFacts(remote=OTHER_URL)
    for command in (
        f"git remote set-url origin {PROTECTED_URL} && git push origin HEAD:storefront-prod",
        f"git remote add prod {PROTECTED_URL}; git push prod HEAD:storefront-prod",
        f"git config remote.origin.url {PROTECTED_URL} && git push origin HEAD:storefront-prod",
    ):
        assert denied(command, other), command


def test_read_only_git_with_an_unreadable_path_is_not_a_push():
    for command in ('git -C "$REPO" status --short', 'git -C "$REPO" log -5', "cd $X && git status"):
        assert not denied(command, FakeFacts(remote=OTHER_URL)), command
    assert denied('git -C "$REPO" push origin HEAD:feature', FakeFacts())


# ------------------------------------------------------------------- re-running CI


def test_a_failed_job_rerun_is_allowed_only_for_a_run_the_guard_resolved_as_not_a_release():
    facts = FakeFacts(runs=RUNS)
    for command in (
        "gh run rerun 111 --failed",
        "gh run rerun 222 --failed",
        "gh run rerun 333 --failed",
        "gh run rerun 404 --failed",
        "gh run rerun --failed",
        "gh run rerun 111 222 --failed",
        "echo 111 | xargs gh run rerun --failed",
    ):
        decision = bg.decide(command, builder=True, release=rules(facts))
        assert not decision.allowed, command
        assert decision.reason.startswith(RELEASE_MESSAGE), (command, decision.reason)
    assert denied(
        "gh run rerun $(gh run list -L1 --json databaseId -q '.[0].databaseId') --failed", facts
    )
    # An unquoted variable word-splits (RUN="555 --job 9"), so the general rule refuses it first.
    assert denied("gh run rerun $RUN --failed", facts)
    for command in (
        "gh run rerun 555 --failed",
        "gh run rerun 556 --failed",
        "gh run rerun 555 --failed -R example-org/storefront",
    ):
        assert not denied(command, facts), command


def test_the_rerun_lookup_names_the_repository_the_command_named():
    facts = FakeFacts(runs=RUNS)
    for command in (
        "gh -R example-org/storefront run rerun 555 --failed",
        "gh run rerun 555 --failed --repo=example-org/storefront",
        "gh run rerun 555 --failed",
    ):
        bg.decide(command, builder=True, release=rules(facts))
    assert ("run_info", "555", "example-org/storefront") in facts.calls
    assert ("run_info", "555", None) in facts.calls


def test_a_rerun_the_649_rule_already_denies_costs_no_lookup():
    facts = FakeFacts(runs=RUNS)
    assert denied("gh run rerun 555", facts)
    assert not [call for call in facts.calls if call[0] == "run_info"]


# ------------------------------------------------------------------- merging into production


def test_merging_a_pull_request_into_the_protected_branch_is_denied():
    facts = FakeFacts(prs=PRS)
    for command in (
        "gh pr merge 77 --squash",
        "gh pr merge 77 --auto --squash",
        "gh pr merge --squash",
        "gh pr merge https://github.com/example-org/storefront/pull/77 --merge",
        "gh pr merge release-candidate -s",
        "gh pr merge 77 --admin -s",
        "gh pr merge 404 --squash",
        "gh pr merge $PR --squash",
        "gh pr merge 77 78 --squash",
        "gh pr merge 77 --squash --unknown-flag",
        "echo 77 | xargs gh pr merge --squash",
        # Codex P2: pflag reads `--disable-auto=false` as OFF, so this is an ordinary merge.
        "gh pr merge 77 --disable-auto=false",
        "gh pr merge 77 --disable-auto --disable-auto=false",
    ):
        decision = bg.decide(command, builder=True, release=rules(facts))
        assert not decision.allowed, command
        assert decision.reason.startswith(RELEASE_MESSAGE), (command, decision.reason)
    for command in (
        "gh pr merge 78 --squash",
        "gh pr merge 79 --auto --squash",
        "gh pr merge 79 -s -d",
        "gh pr merge 79 --squash --subject 'storefront-prod later' --body 'not now'",
        "gh pr merge 77 --disable-auto",
        "gh pr merge 77 --disable-auto=true",
    ):
        assert not denied(command, facts), command


def test_the_merge_lookup_names_the_repository_and_the_pull_request():
    facts = FakeFacts(prs=PRS)
    for command in ("gh -R example-org/storefront pr merge 79 -s", "gh pr merge -R o/r 79 -s",
                    "gh pr merge --squash"):
        bg.decide(command, builder=True, release=rules(facts))
    assert ("pr_base", "79", "example-org/storefront") in facts.calls
    assert ("pr_base", "79", "o/r") in facts.calls
    assert ("pr_base", None, None) in facts.calls


# ------------------------------------------------------------------- the adapter keys


def test_the_lean_validator_and_schema_accept_and_normalise_the_release_keys():
    base = {
        "schemaVersion": "lean-1",
        "project": {"name": "Storefront", "repo": "example-org/storefront"},
        "integrationBranch": "main",
        "commands": {"test": "npm run test:pr"},
    }
    good = dict(base, release={"batched": False, "protectedBranches": [PROD, "refs/heads/live"],
                               "workflows": list(RELEASE_WORKFLOWS)})
    assert lean.lean_config_errors(good) == []
    assert bg.release_from_adapter(good) == ((PROD, "live"), RELEASE_WORKFLOWS)
    for bad in (
        {"protectedBranches": "storefront-prod"},
        {"protectedBranches": []},
        {"protectedBranches": [""]},
        {"protectedBranches": ["bad name"]},
        {"protectedBranches": ["origin/storefront-prod"]},
        {"protectedBranches": ["refs/remotes/origin/storefront-prod"]},
        {"protectedBranches": [7]},
        {"workflows": ["promote-storefront", ""]},
        {"workflows": "promote-storefront"},
    ):
        assert lean.lean_config_errors(dict(base, release=bad)), bad
    schema = json.loads((REPO_ROOT / "methodology" / "adapter-schema-lean.json").read_text())
    release = schema["properties"]["release"]["properties"]
    assert {"protectedBranches", "workflows"} <= set(release)


# ------------------------------------------------------------------- the live facts


def test_every_lookup_shares_a_budget_inside_the_hook_timeout(tmp_path):
    """Codex P1: a 20-second lookup outlived the 10-second hook, and a killed hook is an allow.
    The whole decision shares one budget, and an exhausted budget is a "could not tell"."""
    hooks = json.loads((REPO_ROOT / "plugins/tautline-core/hooks/hooks.json").read_text())
    timeouts = [
        hook["timeout"] for entry in hooks["hooks"]["PreToolUse"] for hook in entry["hooks"]
        if "builder-guard" in hook["command"]
    ]
    assert timeouts and bg.LOOKUP_BUDGET_SECONDS < min(timeouts) - 2
    spent = bg.LiveFacts(tmp_path, bg._Budget(0))
    assert spent.config_entries([]) is None
    assert spent.run_info("1", "o/r") is None
    assert spent.at("sub").budget is spent.budget


def test_an_unsearchable_path_entry_does_not_crash_the_lookup(monkeypatch, tmp_path):
    """Opus P1: `_real_binary` raised PermissionError outside any try."""
    real = Path.is_file

    def is_file(self):
        if "locked" in str(self):
            raise PermissionError("locked")
        return real(self)

    monkeypatch.setattr(Path, "is_file", is_file)
    monkeypatch.setattr(os, "get_exec_path", lambda *a: [str(tmp_path / "locked"), "/usr/bin", "/bin"])
    assert bg._real_binary("git") is not None


def test_an_error_in_argv_mode_is_a_deny_for_a_builder(monkeypatch, tmp_path):
    """Opus P1: an exception exited 1, which the shim reads as "not a deny" -- it then ran the real
    git and the push to production went through."""
    root = tmp_path / "lane"
    (root / ".ai-work").mkdir(parents=True)
    (root / ".ai-work" / "lane-role").write_text("builder\n", encoding="utf-8")

    def explode(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(bg, "decide_argv", explode)
    args = argparse.Namespace(
        target=root, hook=False, argv=True, shim_dir=False, report=False,
        command=["git", "push", "origin", "HEAD:storefront-prod"],
    )
    assert bg.builder_guard_command(args) == 2


def test_host_qualified_repository_selectors_are_looked_up_on_that_host(tmp_path):
    """Codex P2: `-R github.com/owner/repo` asked for `repos/github.com/owner/repo/...`."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "calls.txt"
    (bindir / "gh").write_text(
        "#!/bin/sh\nprintf '%s\\n' \"$*\" >> " + json.dumps(str(log)) + "\n"
        "printf '{\"name\":\"test\",\"path\":\".github/workflows/test.yml\",\"head_branch\":\"main\"}'\n",
        encoding="utf-8",
    )
    (bindir / "gh").chmod(0o755)
    old_path = os.environ["PATH"]
    os.environ["PATH"] = f"{bindir}:{old_path}"
    try:
        info = bg.LiveFacts(tmp_path).run_info("555", "github.com/example-org/storefront")
    finally:
        os.environ["PATH"] = old_path
    assert info == {"name": "test", "path": ".github/workflows/test.yml", "head_branch": "main"}
    assert "api --hostname github.com repos/example-org/storefront/actions/runs/555" in log.read_text()


# ------------------------------------------------------------------- end to end, real git


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(path: Path, branch: str, url: str, *, builder: bool = True, adapter: dict | None = None) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", branch)
    _git(path, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q",
         "--allow-empty", "-m", "base")
    _git(path, "remote", "add", "origin", url)
    if adapter is not None:
        (path / ".tautline.json").write_text(json.dumps(adapter), encoding="utf-8")
    if builder:
        (path / ".ai-work").mkdir()
        (path / ".ai-work" / "lane-role").write_text("builder\n", encoding="utf-8")
    return path


def _hook(root: Path, command: str, env: dict | None = None) -> subprocess.CompletedProcess:
    payload = json.dumps(
        {"session_id": "s1", "cwd": str(root), "tool_name": "Bash", "tool_input": {"command": command}}
    )
    return subprocess.run(
        [sys.executable, str(CLI_PATH), "builder-guard", "--hook"],
        input=payload,
        env=env or {"PATH": os.environ["PATH"], "HOME": str(root.parent / "home")},
        text=True,
        capture_output=True,
        timeout=60,
    )


def _protected_repo(path: Path, branch: str, *, builder: bool = True) -> Path:
    """A repository whose production branch is protected by its own adapter.

    The real hook runs in a subprocess and reads the real tables, which the framework ships empty,
    so an end-to-end test cannot lean on the example table the in-process tests swap in. The
    adapter is the route any project uses, and it drives the same lookups."""
    return _repo(path, branch, PROTECTED_URL, builder=builder, adapter=PROTECTING_ADAPTER)


def test_the_hook_protects_a_repository_whose_adapter_names_its_production_branch(tmp_path):
    root = _protected_repo(tmp_path / "storefront", "feature")
    denied_push = _hook(root, "git push origin HEAD:storefront-prod")
    assert denied_push.returncode == 2, (denied_push.stdout, denied_push.stderr)
    assert RELEASE_MESSAGE in denied_push.stderr
    reason = json.loads(denied_push.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason.startswith(RELEASE_MESSAGE)
    allowed = _hook(root, "git push -u origin HEAD")
    assert allowed.returncode == 0, (allowed.stdout, allowed.stderr)


def _no_built_in_protected_release(root: Path) -> None:
    """Skip in a public export, which never carries the rules file; fail anywhere else, because
    in the development repository that file is what protects a production branch."""
    from tautline_methodology import cli

    if cli.public_release_export_destination_is_prior_export(root):
        pytest.skip("a public export carries no built-in protected release")
    pytest.fail(
        f"{bg.OPERATOR_RULES_FILE.name} names no protected release branch in this checkout. "
        "Outside a public export it must: restore the file, or add the protected repository "
        "with its production branch to it."
    )


def test_a_missing_built_in_protected_release_fails_outside_a_public_export(tmp_path):
    with pytest.raises(pytest.fail.Exception, match=bg.OPERATOR_RULES_FILE.name):
        _no_built_in_protected_release(tmp_path)


def test_a_missing_built_in_protected_release_skips_in_a_public_export(tmp_path):
    from tautline_methodology import cli

    marker = {"schema": cli.PUBLIC_RELEASE_EXPORT_MARKER_SCHEMA}
    (tmp_path / cli.PUBLIC_RELEASE_EXPORT_MARKER).write_text(json.dumps(marker), encoding="utf-8")
    with pytest.raises(pytest.skip.Exception):
        _no_built_in_protected_release(tmp_path)


def test_the_hook_protects_a_built_in_repository_with_no_adapter_rule_on_the_branch(tmp_path):
    """The built-in table reaches the real hook: a repository it names is protected with no
    adapter at all, on whatever branch a checkout carries. The names come from this checkout's own
    rules file and are never spelled here, so there is nothing to run on in a public checkout,
    which has no such file."""
    real = bg.load_operator_rules().protected_releases
    assert not isinstance(real, str), f"{bg.OPERATOR_RULES_FILE.name} is tracked but cannot be read"
    entry = next(((slug, branches) for slug, (branches, _workflows) in real.items() if branches), None)
    if entry is None:
        _no_built_in_protected_release(REPO_ROOT)
    assert entry is not None
    slug, branches = entry
    root = _repo(tmp_path / "protected", "feature", f"https://github.com/{slug}.git")
    denied_push = _hook(root, f"git push origin HEAD:{branches[0]}")
    assert denied_push.returncode == 2, (denied_push.stdout, denied_push.stderr)
    message = "production with real users; a human decides every release. Ask the operator."
    assert message in denied_push.stderr
    reason = json.loads(denied_push.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason.startswith(", ".join(branches)) and message in reason
    allowed = _hook(root, "git push -u origin HEAD")
    assert allowed.returncode == 0, (allowed.stdout, allowed.stderr)


def test_the_hook_follows_cd_and_dash_c_into_the_protected_repository_from_another_one(tmp_path):
    _protected_repo(tmp_path / "storefront", "feature", builder=False)
    other = _repo(tmp_path / "other", "feature", OTHER_URL)
    for command in (
        "git -C ../storefront push origin HEAD:storefront-prod",
        "cd ../storefront && git push origin HEAD:storefront-prod",
    ):
        res = _hook(other, command)
        assert res.returncode == 2, (command, res.stdout, res.stderr)
        assert RELEASE_MESSAGE in res.stderr
    assert _hook(other, "git push origin HEAD:storefront-prod").returncode == 0


def test_the_hook_reads_the_real_branch_and_upstream_for_an_implicit_push(tmp_path):
    on_prod = _protected_repo(tmp_path / "a", PROD)
    assert _hook(on_prod, "git push").returncode == 2
    hotfix = _protected_repo(tmp_path / "b", "hotfix")
    _git(hotfix, "config", "branch.hotfix.remote", "origin")
    _git(hotfix, "config", "branch.hotfix.merge", f"refs/heads/{PROD}")
    assert _hook(hotfix, "git push").returncode == 2
    assert _hook(hotfix, "git push -u origin HEAD").returncode == 0
    _git(hotfix, "config", "branch.hotfix.merge", "refs/heads/hotfix")
    assert _hook(hotfix, "git push").returncode == 0


def test_the_hook_honours_an_adapter_that_adds_a_branch_and_fails_closed_on_a_broken_one(tmp_path):
    adds = _repo(tmp_path / "a", "feature", OTHER_URL,
                 adapter={"release": {"protectedBranches": ["live"]}})
    assert _hook(adds, "git push origin HEAD:live").returncode == 2
    assert _hook(adds, "git push origin HEAD:feature").returncode == 0
    broken = _repo(tmp_path / "b", "feature", OTHER_URL)
    (broken / ".tautline.json").write_text("{not json", encoding="utf-8")
    res = _hook(broken, "git push origin HEAD:feature")
    assert res.returncode == 2, (res.stdout, res.stderr)


def _fake_gh(tmp_path: Path, runs: dict, prs: dict) -> Path:
    """A `gh` that answers the two lookups the guard makes, and records every call."""
    bindir = tmp_path / "fakegh"
    bindir.mkdir()
    log = tmp_path / "gh-calls.txt"
    script = bindir / "gh"
    script.write_text(
        "#!" + sys.executable + "\n"
        "import json, sys\n"
        f"open({str(log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
        f"RUNS = {json.dumps(runs)!r}\n"
        f"PRS = {json.dumps(prs)!r}\n"
        "args = sys.argv[1:]\n"
        "if args[:1] == ['api']:\n"
        "    run_id = args[-1].rsplit('/', 1)[-1]\n"
        "    found = json.loads(RUNS).get(run_id)\n"
        "    if found is None:\n"
        "        sys.exit(1)\n"
        "    print(json.dumps(found))\n"
        "    sys.exit(0)\n"
        "if args[:2] == ['pr', 'view']:\n"
        "    rest = [a for a in args[2:] if not a.startswith('-')]\n"
        "    selector = rest[0] if rest and rest[0] != 'baseRefName' else ''\n"
        "    base = json.loads(PRS).get(selector)\n"
        "    if base is None:\n"
        "        sys.exit(1)\n"
        "    print(json.dumps({'baseRefName': base}))\n"
        "    sys.exit(0)\n"
        "sys.exit(3)\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bindir


def test_the_hook_looks_up_a_rerun_and_a_merge_with_the_real_gh_lookup(tmp_path):
    root = _protected_repo(tmp_path / "storefront", "feature")
    bindir = _fake_gh(tmp_path, {k: RUNS[k] for k in ("111", "555")}, {"77": PROD, "79": "main"})
    env = {"PATH": f"{bindir}:{os.environ['PATH']}", "HOME": str(tmp_path / "home")}
    for command, expected in (
        ("gh run rerun 111 --failed", 2),
        ("gh run rerun 555 --failed", 0),
        ("gh run rerun 999 --failed", 2),
        ("gh pr merge 77 --squash", 2),
        ("gh pr merge 79 --squash", 0),
        ("gh pr merge 99 --squash", 2),
    ):
        res = _hook(root, command, env)
        assert res.returncode == expected, (command, res.stdout, res.stderr)
        if expected == 2:
            assert RELEASE_MESSAGE in res.stderr, (command, res.stderr)
    calls = (tmp_path / "gh-calls.txt").read_text()
    assert "actions/runs/111" in calls
    assert "pr view 77" in calls


def test_argv_mode_judges_the_repository_it_runs_in(tmp_path):
    root = _protected_repo(tmp_path / "storefront", "feature")
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path / "home")}

    def argv(*tokens: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(CLI_PATH), "builder-guard", "--argv", "--", *tokens],
            cwd=root, env=env, text=True, capture_output=True, timeout=60,
        )

    res = argv("git", "push", "origin", "HEAD:storefront-prod")
    assert res.returncode == 2, (res.stdout, res.stderr)
    assert RELEASE_MESSAGE in res.stderr
    assert argv("git", "push", "origin", "HEAD:feature").returncode == 0


def test_the_shim_dir_carries_a_git_shim_that_consults_the_guard_for_a_push_or_an_alias(tmp_path):
    """Lanes without a PreToolUse hook (Codex and plain shells) are guarded by PATH shims. A `gh`
    shim cannot see `git push`, so the shim dir carries a `git` one. Only a push -- or a first word
    that is not one of git's own commands, which may be an alias for one -- reaches the guard."""
    root = _protected_repo(tmp_path / "storefront", "feature")
    shim_dir = bg.ensure_shim_dir(tmp_path / "shim")
    assert (shim_dir / "git").is_file()

    real_bin = tmp_path / "realbin"
    real_bin.mkdir()
    receipt = tmp_path / "real-git-ran.txt"
    real_git = subprocess.run(["sh", "-c", "command -v git"], capture_output=True, text=True).stdout.strip()
    (real_bin / "git").write_text(
        "#!/bin/sh\nprintf '%s\\n' \"$*\" >> " + json.dumps(str(receipt)) + "\n"
        'case "$1" in push|p) exit 0 ;; esac\n'
        f'exec {json.dumps(real_git)} "$@"\n',
        encoding="utf-8",
    )
    (real_bin / "git").chmod(0o755)
    guard_log = tmp_path / "guard-calls.txt"
    taut_bin = tmp_path / "tautbin"
    taut_bin.mkdir()
    (taut_bin / "tautline").write_text(
        "#!/bin/sh\nprintf '%s\\n' \"$*\" >> " + json.dumps(str(guard_log)) + "\n"
        f'exec {json.dumps(sys.executable)} {json.dumps(str(CLI_PATH))} "$@"\n',
        encoding="utf-8",
    )
    (taut_bin / "tautline").chmod(0o755)
    env = {"PATH": f"{shim_dir}:{taut_bin}:{real_bin}:/usr/bin:/bin", "HOME": str(tmp_path / "home")}

    def git(*argv: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *argv], cwd=root, env=env, text=True, capture_output=True, timeout=60
        )

    status = git("status", "--short")
    assert status.returncode == 0, status.stderr
    assert not guard_log.exists(), "a builtin git command that is not a push must not start the guard"

    res = git("push", "origin", "HEAD:storefront-prod")
    assert res.returncode == 2, (res.stdout, res.stderr)
    assert RELEASE_MESSAGE in res.stderr
    assert "push origin HEAD:storefront-prod" not in receipt.read_text()

    assert git("push", "origin", "HEAD:feature").returncode == 0
    assert "push origin HEAD:feature" in receipt.read_text()

    git("config", "alias.p", "push")
    res = git("p", "origin", "HEAD:storefront-prod")
    assert res.returncode == 2, (res.stdout, res.stderr)
    assert "p origin HEAD:storefront-prod" not in receipt.read_text()
