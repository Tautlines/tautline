"""Small CLI defects: cut-release --force, git excludes in a linked worktree, the inbox and
decisions report with no loadable target, and the lane-status ignore check after init."""

import argparse
import subprocess


def _git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(path):
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "t@example.invalid")
    _git(path, "config", "user.name", "t")
    _git(path, "config", "commit.gpgsign", "false")
    _git(path, "config", "tag.gpgsign", "false")
    (path / "a.txt").write_text("one\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "one")
    return path


# --- Finding 81: cut-release --create-tag --force re-points an existing tag --------------------


def test_cut_release_force_repoints_an_existing_tag(cli, tmp_path, monkeypatch):
    repo = _repo(tmp_path / "repo")
    _git(repo, "tag", "-a", "v9.9.9", "-m", "old")
    old = _git(repo, "rev-parse", "v9.9.9^{commit}")
    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "two")
    head = _git(repo, "rev-parse", "HEAD")
    assert head != old
    monkeypatch.setattr(cli, "REPO_ROOT", repo)
    monkeypatch.setattr(cli, "require_dev_checkout", lambda verb: None)
    monkeypatch.setattr(cli, "plugin_version", lambda: "9.9.9")
    monkeypatch.setattr(cli, "RELEASE_ARTIFACT_PATHS", ["a.txt"])
    args = argparse.Namespace(create_tag=True, force=True, sign=False, dry_run=False)
    assert cli.cut_release(args) == 0
    assert _git(repo, "rev-parse", "v9.9.9^{commit}") == head


# --- Finding 82: excludes written from a linked worktree take effect there ---------------------


def test_git_excludes_from_a_linked_worktree_take_effect(cli, tmp_path):
    main = _repo(tmp_path / "main")
    worktree = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", str(worktree), "-b", "side")
    (worktree / ".tautline-lane").mkdir()
    (worktree / ".tautline-lane" / "state.json").write_text("{}", encoding="utf-8")
    assert "?? .tautline-lane/" in _git(worktree, "status", "--porcelain")
    cli.ensure_git_excludes(worktree, [".tautline-lane/"])
    assert ".tautline-lane" not in _git(worktree, "status", "--porcelain")
    # Idempotent: a second call adds nothing.
    exclude = main / ".git" / "info" / "exclude"
    before = exclude.read_text(encoding="utf-8")
    cli.ensure_git_excludes(worktree, [".tautline-lane/"])
    assert exclude.read_text(encoding="utf-8") == before


def test_git_excludes_in_a_plain_checkout_still_work(cli, tmp_path):
    repo = _repo(tmp_path / "repo")
    (repo / ".tautline-lane").mkdir()
    (repo / ".tautline-lane" / "x").write_text("x", encoding="utf-8")
    cli.ensure_git_excludes(repo, [".tautline-lane/"])
    assert ".tautline-lane/" in (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    assert ".tautline-lane" not in _git(repo, "status", "--porcelain")


# --- Finding 89: the ledger readers find the repository from a subdirectory and never report a
# false "empty" when nothing could be read ------------------------------------------------------


def test_inbox_from_a_subdirectory_reads_the_repository(cli, tmp_path, capsys, monkeypatch):
    from test_ledger_readers import _inbox_ns, _report_ns, _write_decision_line, _write_marker

    repo = tmp_path / "repo"
    data = _write_marker(repo, state_dir=tmp_path / "state")
    _write_decision_line(
        cli, data, repo, seq=1, ts="2026-08-29T09:00:00Z", summary="needs an answer",
        awaiting_operator=True,
    )
    sub = repo / "sub" / "dir"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    assert cli.inbox(_inbox_ns()) == 0
    assert "needs an answer" in capsys.readouterr().out
    assert cli.decisions_report(_report_ns()) == 0
    assert "needs an answer" in capsys.readouterr().out


def test_inbox_with_no_adapter_anywhere_fails_and_names_init(cli, tmp_path, capsys, monkeypatch):
    from test_ledger_readers import _inbox_ns

    empty = tmp_path / "plain"
    empty.mkdir()
    monkeypatch.chdir(empty)
    assert cli.inbox(_inbox_ns()) == 1
    captured = capsys.readouterr()
    assert "inbox is empty" not in captured.out
    assert "tautline init" in captured.err
    assert "..." not in captured.err  # the short hint, not the cut-off legacy block
    assert cli.inbox(_inbox_ns(json=True)) == 1
