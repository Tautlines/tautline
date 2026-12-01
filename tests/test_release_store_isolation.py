"""A test run must never reach the machine's REAL release store, and `current` must never move onto
a tree that is not a release.

Incident (issue #755, change 3): on one machine a pytest run materialized 96 fixture snapshots into
the operator's real store and moved `current` to the last of them. The fixture trees had no
`methodology/` folder at all, so `tautline standards` then failed for every session on that
machine. Two faults: the suite could write the real store, and nothing refused a `current` that was
not a release.
"""
import importlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
STORE_KEYS = (
    "MINERVIT_METHODOLOGY_SNAPSHOT_STORE",
    "TAUTLINE_METHODOLOGY_SNAPSHOT_STORE",
)
# Managed keys that point a child at the operator's own machine state: the store, the checkout sync
# fetches/merges/resets (install-cli exports both spellings of each), and the session exec root.
POINTER_KEYS = tuple(
    f"{prefix}_METHODOLOGY_{suffix}"
    for prefix in ("MINERVIT", "TAUTLINE")
    for suffix in ("SNAPSHOT_STORE", "CANONICAL_REPO", "REPO", "EXEC_ROOT")
)
# The test that wrote into the real store on the reporting machine: it spawns the CLI with
# `{**os.environ, "HOME": <hermetic>}`, so anything an operator exported reaches the child.
VICTIM = "tests/test_update_channels.py::test_target_without_channel_inherits_machine"


def test_operator_store_variables_never_reach_a_test_subprocess(tmp_path):
    """Run the incident's test the way an operator's launcher environment would: with BOTH store
    spellings exported. Nothing may land in that store.

    The suite's own scrub used to drop only the TAUTLINE_ alias, so the MINERVIT_ spelling survived
    into every subprocess that copies os.environ, switched snapshot mode on in the child, and
    published into (and re-pointed `current` of) the store it named.
    """
    operator_store = tmp_path / "operator-store"
    home = tmp_path / "operator-home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    env.update({key: str(operator_store) for key in STORE_KEYS})
    env["HOME"] = str(home)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", VICTIM, "-p", "no:cacheprovider",
         "--basetemp", str(tmp_path / "nested-basetemp")],
        cwd=REPO_ROOT, env=env, text=True, capture_output=True, timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    # The victim really ran (some number passed, none failed): not a vacuous pass.
    assert re.search(r"\b[1-9]\d* passed\b", result.stdout), result.stdout
    assert " failed" not in result.stdout, result.stdout
    leaked = sorted(p.name for p in operator_store.iterdir()) if operator_store.exists() else []
    assert not leaked, f"a test run wrote into the operator's release store: {leaked}"


def test_the_pointer_variables_are_scrubbed_from_the_suite_environment():
    """The scrub is an autouse fixture, so a test that merely reads os.environ, and every child it
    copies the environment into, carries none of the keys that point at operator state."""
    carried = [key for key in POINTER_KEYS if key in os.environ]
    assert not carried, f"the suite environment carries operator pointers: {carried}"


# --- the write guard: it sees every module copy, but not subprocesses ---------------------------


@pytest.fixture
def fake_real_store(monkeypatch, tmp_path):
    """Stand in for the real default store: a directory under tmp_path, never the real one."""
    conftest = importlib.import_module("conftest")
    fake = tmp_path / "pretend-real-home" / "tautline-releases"
    fake.mkdir(parents=True)
    monkeypatch.setattr(conftest, "_REAL_DEFAULT_STORE", fake)
    return fake


def test_a_symlink_into_the_real_store_fails_the_test(fake_real_store, tmp_path):
    with pytest.raises(AssertionError, match="real release store"):
        os.symlink("whatever", fake_real_store / "current")
    assert not (fake_real_store / "current").is_symlink()


def test_a_replace_or_rename_into_the_real_store_fails_the_test(fake_real_store, tmp_path):
    source = tmp_path / "source"
    source.write_text("x")
    for move in (os.replace, os.rename):
        with pytest.raises(AssertionError, match="real release store"):
            move(source, fake_real_store / "current")
        assert source.exists()
    with pytest.raises(AssertionError, match="real release store"):
        Path(source).replace(fake_real_store / "via-pathlib")


def test_a_write_into_a_private_copy_of_the_cli_module_is_caught_too(fake_real_store, tmp_path):
    """Seven test files load their OWN copy of the CLI module, which a patch on the shared module
    cannot see. The guard sits on `os`, so the copy's swap is refused like any other."""
    import importlib.machinery
    import importlib.util

    path = REPO_ROOT / "src" / "tautline_methodology" / "cli.py"
    loader = importlib.machinery.SourceFileLoader("private_cli_copy", str(path))
    spec = importlib.util.spec_from_loader("private_cli_copy", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    snap = _snapshot(fake_real_store, "aaaaaaaaaaaa", shape="release")
    with pytest.raises(AssertionError, match="real release store"):
        module.swap_methodology_snapshot_current(snap)
    assert not (fake_real_store / "current").is_symlink()


def test_writes_elsewhere_are_not_guarded(fake_real_store, tmp_path):
    target = tmp_path / "ordinary"
    os.symlink("whatever", target)
    assert target.is_symlink()


# --- Fix B: what `current` may be moved onto ---------------------------------------------------


def _snapshot(store: Path, name: str, *, shape: str) -> Path:
    """`release`: a current tree (rules and standards). `stable`: the shape of `origin/main` before
    the standards file existed (rules only). `incident`: the fixture the suite published (no
    `methodology/` folder at all)."""
    snap = store / name
    (snap / "bin").mkdir(parents=True)
    (snap / "bin" / "tautline").write_text("#!/bin/sh\n")
    if shape in ("release", "stable"):
        (snap / "methodology").mkdir()
        (snap / "methodology" / "canonical-rules.md").write_text("# rules\n")
    if shape == "release":
        (snap / "methodology" / "design-standards.md").write_text("# standards\n")
    return snap


@pytest.fixture
def swap_cli(cli, monkeypatch, tmp_path):
    """The CLI with its write journal under tmp_path: a successful swap appends a record, and the
    session module bakes the operator's HOME at import, so the record would land in the real
    `~/.local/state/minervit/methodology-writes.jsonl` of whoever runs the suite."""
    monkeypatch.setattr(cli, "methodology_write_journal_path", lambda: tmp_path / "journal.jsonl")
    return cli


def test_current_refuses_the_incident_shape_and_stays_put(swap_cli, tmp_path):
    cli = swap_cli
    store = tmp_path / "store"
    good = _snapshot(store, "aaaaaaaaaaaa", shape="release")
    bad = _snapshot(store, "bbbbbbbbbbbb", shape="incident")
    swapped, detail = cli.swap_methodology_snapshot_current(good)
    assert swapped, detail
    swapped, detail = cli.swap_methodology_snapshot_current(bad)
    assert not swapped
    assert "methodology/canonical-rules.md" in detail
    assert "bbbbbbbbbbbb" in detail
    assert (store / "current").resolve() == good.resolve()  # `current` stayed where it was


def test_current_moves_onto_a_stable_channel_release_without_the_standards_file(swap_cli, tmp_path):
    """`origin/main` (the stable channel) has the rules and, until 2026-10-20, no
    design-standards.md. A machine that switches to stable, or rolls back, must still be able to
    run it: refusing it would leave `current` on the previous snapshot for good."""
    cli = swap_cli
    store = tmp_path / "store"
    experimental = _snapshot(store, "aaaaaaaaaaaa", shape="release")
    stable = _snapshot(store, "bbbbbbbbbbbb", shape="stable")
    assert cli.swap_methodology_snapshot_current(experimental)[0]
    swapped, detail = cli.swap_methodology_snapshot_current(stable)
    assert swapped, detail
    assert (store / "current").resolve() == stable.resolve()


def test_an_unreadable_methodology_dir_is_a_refusal_not_a_crash(swap_cli, tmp_path):
    """The probe sits outside the swap's OSError handler, so a snapshot whose `methodology/`
    cannot be read must come back as a failed swap, not abort heal or advance."""
    cli = swap_cli
    store = tmp_path / "store"
    good = _snapshot(store, "aaaaaaaaaaaa", shape="release")
    bad = _snapshot(store, "bbbbbbbbbbbb", shape="release")
    assert cli.swap_methodology_snapshot_current(good)[0]
    (bad / "methodology").chmod(0)
    try:
        swapped, detail = cli.swap_methodology_snapshot_current(bad)
    finally:
        (bad / "methodology").chmod(0o755)
    assert not swapped
    assert "methodology/canonical-rules.md" in detail
    assert (store / "current").resolve() == good.resolve()


def test_heal_reports_a_refused_swap_and_leaves_current(swap_cli, monkeypatch, tmp_path, capsys):
    """Caller level: heal prints the refusal and carries on instead of announcing a repair."""
    cli = swap_cli
    store = tmp_path / "store"
    good = _snapshot(store, "aaaaaaaaaaaa", shape="release")
    assert cli.swap_methodology_snapshot_current(good)[0]
    bad = _snapshot(store, "bbbbbbbbbbbb", shape="incident")
    monkeypatch.setenv("MINERVIT_METHODOLOGY_SNAPSHOT_STORE", str(store))
    monkeypatch.setattr(cli, "canonical_methodology_repo", lambda: tmp_path)
    monkeypatch.setattr(cli, "run_git", lambda *a, **k: "f" * 40)
    monkeypatch.setattr(cli, "prune_methodology_snapshots", lambda *a, **k: pytest.fail("pruned"))
    monkeypatch.setattr(
        cli, "materialize_methodology_snapshot", lambda *a, **k: (bad, "materialized bbbbbbbbbbbb")
    )
    cli.heal_methodology_snapshot_current()
    out = capsys.readouterr().out
    assert "heal failed" in out and "refusing to point current" in out, out
    assert (store / "current").resolve() == good.resolve()


def test_current_still_moves_onto_a_current_release(swap_cli, tmp_path):
    cli = swap_cli
    store = tmp_path / "store"
    first = _snapshot(store, "aaaaaaaaaaaa", shape="release")
    second = _snapshot(store, "bbbbbbbbbbbb", shape="release")
    assert cli.swap_methodology_snapshot_current(first)[0]
    assert cli.swap_methodology_snapshot_current(second)[0]
    assert (store / "current").resolve() == second.resolve()
