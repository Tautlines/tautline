"""Without --target, inbox and decisions-report look for the project in the checkout they run in.

A separate git checkout with no Tautline setup that sits below a managed project must not borrow
that project: an answer or acknowledgement written from there would land in the wrong lane.
"""

import argparse
import json
from pathlib import Path

EXAMPLE_ADAPTER = (
    Path(__file__).resolve().parents[1] / "adapters" / "projects" / "example-saas.json"
)


def _managed(root: Path, tmp_path: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    data = json.loads(EXAMPLE_ADAPTER.read_text(encoding="utf-8"))
    data["observabilityEvents"] = {
        **data.get("observabilityEvents", {}),
        "stateDir": str(tmp_path / "state"),
        "enabled": True,
    }
    (root / ".tautline.json").write_text(json.dumps(data), encoding="utf-8")


def _ns(**overrides) -> argparse.Namespace:
    base = dict(target=None, json=False, answer=None, answers=False, ack=None, text=None)
    base.update(overrides)
    return argparse.Namespace(**base)


def _nested_unmanaged_checkout(tmp_path):
    managed = tmp_path / "managed"
    _managed(managed, tmp_path)
    (managed / ".git").mkdir()
    nested = managed / "vendor" / "other"
    nested.mkdir(parents=True)
    (nested / ".git").mkdir()
    return managed, nested


def test_inbox_from_a_nested_unmanaged_checkout_does_not_use_the_enclosing_project(
    cli, tmp_path, capsys, monkeypatch
):
    _managed_root, nested = _nested_unmanaged_checkout(tmp_path)
    monkeypatch.chdir(nested)
    assert cli.inbox(_ns()) == 1
    err = capsys.readouterr().err
    assert f"{cli.LANE_ADAPTER_FILE} here" in err
    assert str(nested) in err


def test_inbox_answer_and_ack_from_a_nested_unmanaged_checkout_fail_without_writing(
    cli, tmp_path, capsys, monkeypatch
):
    managed, nested = _nested_unmanaged_checkout(tmp_path)
    monkeypatch.chdir(nested)
    assert cli.inbox(_ns(answer="a" * 20, text="yes")) == 1
    assert cli.inbox(_ns(ack="a" * 20)) == 1
    assert f"{cli.LANE_ADAPTER_FILE} here" in capsys.readouterr().err
    assert not (tmp_path / "state").exists()
    assert not (managed / ".ai-work").exists()


def test_decisions_report_from_a_nested_unmanaged_checkout_does_not_use_the_enclosing_project(
    cli, tmp_path, capsys, monkeypatch
):
    _managed_root, nested = _nested_unmanaged_checkout(tmp_path)
    monkeypatch.chdir(nested)
    ns = argparse.Namespace(
        target=None, since=None, until=None, reversibility=None, grep=None, goal=None, json=False
    )
    assert cli.decisions_report(ns) == 1


def test_a_subdirectory_of_the_managed_checkout_still_finds_the_project(cli, tmp_path, monkeypatch):
    managed = tmp_path / "managed"
    _managed(managed, tmp_path)
    (managed / ".git").mkdir()
    sub = managed / "src" / "pkg"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    assert cli._ledger_requested_targets(_ns()) == [managed.resolve()]


def test_without_any_git_the_walk_still_finds_the_adapter(cli, tmp_path, monkeypatch):
    managed = tmp_path / "managed"
    _managed(managed, tmp_path)
    sub = managed / "a" / "b"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    assert cli._ledger_requested_targets(_ns()) == [managed.resolve()]


def test_a_git_file_marks_a_checkout_boundary_too(cli, tmp_path, monkeypatch):
    managed = tmp_path / "managed"
    _managed(managed, tmp_path)
    worktree = managed / "wt"
    worktree.mkdir()
    (worktree / ".git").write_text("gitdir: /elsewhere\n", encoding="utf-8")
    monkeypatch.chdir(worktree)
    assert cli._ledger_requested_targets(_ns()) == [worktree.resolve()]


def test_an_explicit_target_still_names_another_project(cli, tmp_path, monkeypatch):
    managed, nested = _nested_unmanaged_checkout(tmp_path)
    monkeypatch.chdir(nested)
    assert cli._ledger_requested_targets(_ns(target=[str(managed)])) == [managed.resolve()]
