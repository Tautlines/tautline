"""Checkout auto-update channels, including the launcher path with no project target."""
import argparse
import json
import os
import subprocess

import pytest

from test_sync_methodology_cli import _git, _make_methodology_fixture, _run_cli


def _experimental_fixture(tmp_path):
    source, clone, lane = _make_methodology_fixture(tmp_path)
    _git(source, "switch", "-c", "experimental")
    _git(source, "push", "-u", "origin", "experimental")
    _git(clone, "fetch", "origin", "experimental")
    _git(clone, "switch", "--track", "origin/experimental")
    (source / "experimental-change").write_text("new commit, same version\n")
    _git(source, "add", ".")
    _git(source, "commit", "-m", "experimental advance without version bump")
    _git(source, "push", "origin", "experimental")
    return source, clone, lane


@pytest.mark.parametrize("selection", ["env", "flag", "config"])
def test_experimental_updates_without_bypass(tmp_path, selection):
    source, clone, lane = _experimental_fixture(tmp_path)
    env = {"TAUTLINE_METHODOLOGY_UPDATE_POLICY": "unverified"}
    args = ["sync-methodology", "--no-remote"]
    if selection == "env":
        env["TAUTLINE_METHODOLOGY_CHANNEL"] = "experimental"
    elif selection == "flag":
        args += ["--channel", "experimental"]
    else:
        config = lane / ".test-home/.config/tautline/tautline.env"
        config.parent.mkdir(parents=True)
        config.write_text("export TAUTLINE_METHODOLOGY_CHANNEL=experimental\n")
    result = _run_cli(clone / "bin/tautline", *args, cwd=lane, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _git(clone, "branch", "--show-current") == "experimental"
    assert _git(clone, "rev-parse", "HEAD") == _git(source, "rev-parse", "HEAD")
    assert "methodology_channel: experimental (experimental)" in result.stdout


@pytest.mark.parametrize("starting_branch", ["experimental", "main"])
def test_experimental_dirty_rescue_preserves_branch_and_work(tmp_path, starting_branch):
    source, clone, lane = _experimental_fixture(tmp_path)
    _git(clone, "switch", starting_branch)
    original_main = _git(clone, "rev-parse", "main")
    (clone / "VERSION").write_text("local work\n")
    result = _run_cli(clone / "bin/tautline", "sync-methodology", "--channel", "experimental",
                      "--no-remote", cwd=lane,
                      env={"TAUTLINE_METHODOLOGY_UPDATE_POLICY": "unverified"})
    assert result.returncode == 0, result.stdout + result.stderr
    assert _git(clone, "branch", "--show-current") == "experimental"
    assert _git(clone, "rev-parse", "HEAD") == _git(source, "rev-parse", "HEAD")
    assert _git(clone, "rev-parse", "main") == original_main
    rescue = _git(clone, "for-each-ref", "--format=%(refname:short)", "refs/heads/tautline-local-rescue/")
    assert _git(clone, "show", f"{rescue}:VERSION") == "local work"


@pytest.mark.parametrize("starting_branch", ["experimental", "main"])
def test_experimental_keeps_trust_hold(tmp_path, starting_branch):
    _source, clone, lane = _experimental_fixture(tmp_path)
    _git(clone, "switch", starting_branch)
    old = _git(clone, "rev-parse", "HEAD")
    result = _run_cli(clone / "bin/tautline", "sync-methodology", "--channel", "experimental",
                      "--no-remote", cwd=lane, env={
                          "TAUTLINE_METHODOLOGY_UPDATE_POLICY": "pinned",
                          "TAUTLINE_METHODOLOGY_UPDATE_PINS": old,
                      })
    assert result.returncode == 0, result.stdout + result.stderr
    assert "methodology_update: held" in result.stdout
    assert _git(clone, "rev-parse", "HEAD") == old
    assert _git(clone, "branch", "--show-current") == starting_branch


def test_channel_change_invalidates_launcher_freshness(cli, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "methodology_sync_stamp_path", lambda: tmp_path / "stamp")
    monkeypatch.setattr(cli, "methodology_snapshot_store_enabled", lambda: False)
    cli.write_methodology_sync_stamp("a" * 40, "", "ok", channel="experimental")
    assert cli.launcher_gate_skip_reason("experimental") is not None
    assert cli.launcher_gate_skip_reason("stable") is None
    assert json.loads((tmp_path / "stamp").read_text())["channel"] == "experimental"


def test_machine_channel_is_stable_by_default_and_rejects_typo(cli, monkeypatch):
    assert cli.methodology_update_channel() == "stable"
    monkeypatch.setenv("TAUTLINE_METHODOLOGY_CHANNEL", "experimntal")
    with pytest.raises(SystemExit, match="stable or experimental"):
        cli.methodology_update_channel()


def test_explicit_sync_channel_overrides_project_pin(cli, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "lane_project", lambda args, **kwargs: ({}, None, tmp_path))
    monkeypatch.setattr(cli, "effective_framework_pin", lambda data, target: (
        {"channel": "stable"}, "adapter"))
    pin, _source = cli.sync_framework_pin(argparse.Namespace(target=tmp_path, channel="experimental"))
    assert pin["channel"] == "experimental"


def test_install_persists_channel_and_keeps_it_on_reinstall(tmp_path):
    _source, clone, lane = _experimental_fixture(tmp_path)
    config = lane / ".test-home/.config/tautline/tautline.env"
    args = ["install-cli", "--bin-dir", str(lane / "bin"), "--config-env", str(config)]
    for extra in (["--channel", "experimental"], []):
        result = _run_cli(clone / "bin/tautline", *args, *extra, cwd=lane)
        assert result.returncode == 0, result.stdout + result.stderr
        text = config.read_text()
        assert text.count("export TAUTLINE_METHODOLOGY_CHANNEL=experimental") == 1
        assert text.count("export MINERVIT_METHODOLOGY_CHANNEL=experimental") == 1
    # Native opt-in must not weaken the independent trust policy.
    assert "export TAUTLINE_METHODOLOGY_UPDATE_POLICY=pinned" in text
    # The installed shell shim must not overwrite a live one-shot choice when sourcing config.
    result = subprocess.run(
        [str(lane / "bin/tautline"), "sync-methodology", "--skip-update", "--no-remote"],
        cwd=lane, capture_output=True, text=True, timeout=30,
        env={"HOME": str(lane / ".test-home"), "PATH": os.environ["PATH"],
             "TAUTLINE_METHODOLOGY_CHANNEL": "stable"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "methodology_channel: stable (main)" in result.stdout
    result = _run_cli(clone / "bin/tautline", *args, "--channel", "stable", cwd=lane)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "export TAUTLINE_METHODOLOGY_CHANNEL=stable" in config.read_text()
    assert "CHANNEL=experimental" not in config.read_text()


def test_stable_default_does_not_take_experimental_commits(tmp_path):
    _source, clone, lane = _experimental_fixture(tmp_path)
    main = _git(clone, "rev-parse", "main")
    _git(clone, "switch", "main")
    result = _run_cli(clone / "bin/tautline", "sync-methodology", "--no-remote", cwd=lane)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _git(clone, "rev-parse", "HEAD") == main
    assert _git(clone, "branch", "--show-current") == "main"


def test_explicit_channel_switch_ignores_other_channels_fresh_stamp(tmp_path):
    source, clone, lane = _experimental_fixture(tmp_path)
    _git(clone, "switch", "main")
    env = {"TAUTLINE_METHODOLOGY_UPDATE_POLICY": "unverified"}
    for channel in ("stable", "experimental"):
        result = _run_cli(clone / "bin/tautline", "sync-methodology", "--channel", channel,
                          "--launcher-gate", "--no-remote", cwd=lane, env=env)
        assert result.returncode == 0, result.stdout + result.stderr
    assert _git(clone, "branch", "--show-current") == "experimental"
    assert _git(clone, "rev-parse", "HEAD") == _git(source, "rev-parse", "HEAD")
    assert "synced " not in result.stdout


def test_experimental_missing_remote_branch_does_not_fall_back_to_main(tmp_path):
    source, clone, lane = _make_methodology_fixture(tmp_path)
    original = _git(clone, "rev-parse", "HEAD")
    _git(clone, "switch", "-c", "experimental")
    result = _run_cli(clone / "bin/tautline", "sync-methodology", "--channel", "experimental",
                      "--no-remote", cwd=lane)
    assert result.returncode != 0
    assert _git(clone, "rev-parse", "HEAD") == original
    assert _git(clone, "branch", "--show-current") == "experimental"


@pytest.mark.parametrize("channel_args", [["--channel", "stable"], ["--channel=stable"]])
def test_switch_back_to_stable_without_new_parser_flag(tmp_path, channel_args):
    source, clone, lane = _experimental_fixture(tmp_path)
    _git(source, "switch", "main")
    cli_path = source / "src/tautline_methodology/cli.py"
    # Model the released parser's compatibility boundary: it has no --channel option.
    cli_path.write_text("\n".join(line for line in cli_path.read_text().splitlines()
                                  if 'sync_p.add_argument("--channel"' not in line) + "\n")
    _git(source, "add", ".")
    _git(source, "commit", "-m", "stable parser predates channel flag")
    _git(source, "push", "origin", "main")
    result = _run_cli(clone / "bin/tautline", "sync-methodology", *channel_args,
                      "--no-remote", cwd=lane, env={
                          "TAUTLINE_METHODOLOGY_CHANNEL": "experimental",
                          "TAUTLINE_METHODOLOGY_UPDATE_POLICY": "unverified",
                      })
    assert result.returncode == 0, result.stdout + result.stderr
    assert _git(clone, "branch", "--show-current") == "main"
    assert _git(clone, "rev-parse", "HEAD") == _git(source, "rev-parse", "HEAD")


def test_experimental_snapshot_and_freshness_follow_updated_commit(tmp_path):
    source, clone, lane = _experimental_fixture(tmp_path)
    store = tmp_path / "snapshot-store"
    env = {"TAUTLINE_METHODOLOGY_CHANNEL": "experimental",
           "TAUTLINE_METHODOLOGY_UPDATE_POLICY": "unverified",
           "TAUTLINE_METHODOLOGY_SNAPSHOT_STORE": str(store)}
    args = ["sync-methodology", "--launcher-gate", "--no-remote"]
    result = _run_cli(clone / "bin/tautline", *args, cwd=lane, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    head = _git(source, "rev-parse", "HEAD")
    assert (store / "current").resolve().name == head[:12]
    manifest = json.loads((store / "current/.snapshot-meta.json").read_text())
    assert manifest["commit"] == head
    assert manifest["channel"] == "experimental"
    result = _run_cli(clone / "bin/tautline", *args, cwd=lane, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ago by another lane" in result.stdout


def test_experimental_repair_dirty_fallback_keeps_channel(cli, monkeypatch, tmp_path):
    source, clone, _lane = _experimental_fixture(tmp_path)
    main = _git(clone, "rev-parse", "main")
    (clone / "VERSION").write_text("preserve repair work\n")
    monkeypatch.setattr(cli, "canonical_methodology_repo", lambda: clone)
    monkeypatch.setenv("TAUTLINE_METHODOLOGY_UPDATE_POLICY", "unverified")
    success, detail = cli.repair_methodology_release_main_checkout("experimental")
    assert success, detail
    assert _git(clone, "branch", "--show-current") == "experimental"
    assert _git(clone, "rev-parse", "HEAD") == _git(source, "rev-parse", "HEAD")
    assert _git(clone, "rev-parse", "main") == main


def test_reexec_channel_overrides_target_pin(cli, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "lane_project", lambda args, **kwargs: ({}, None, tmp_path))
    monkeypatch.setattr(cli, "effective_framework_pin", lambda data, target: (
        {"channel": "stable"}, "adapter"))
    monkeypatch.setenv(cli.METHODOLOGY_REEXEC_TOKEN_ENV, "predecessor-token")
    monkeypatch.setenv("TAUTLINE_METHODOLOGY_CHANNEL", "experimental")
    pin, _source = cli.sync_framework_pin(argparse.Namespace(target=tmp_path))
    assert pin["channel"] == "experimental"


@pytest.mark.parametrize("profile", ["legacy", "lean"])
def test_target_without_channel_inherits_machine(tmp_path, profile):
    source, clone, lane = _experimental_fixture(tmp_path)
    args = ["sync-methodology", "--target", str(lane), "--no-remote"]
    if profile == "legacy":
        args += ["--project", str(clone / "adapters/projects/example-saas.json")]
    else:
        (lane / ".tautline.json").write_text(json.dumps({
            "schemaVersion": "lean-1", "project": {"name": "Example", "repo": "example/project"},
            "integrationBranch": "main",
            "commands": {"test": "pytest"},
        }))
    result = _run_cli(clone / "bin/tautline", *args, cwd=lane, env={
        "TAUTLINE_METHODOLOGY_CHANNEL": "experimental",
        "TAUTLINE_METHODOLOGY_UPDATE_POLICY": "unverified",
    })
    assert result.returncode == 0, result.stdout + result.stderr
    assert _git(clone, "branch", "--show-current") == "experimental"
    assert _git(clone, "rev-parse", "HEAD") == _git(source, "rev-parse", "HEAD")


@pytest.mark.parametrize("location", ["adapter", "file", "legacy-file"])
def test_explicit_target_channel_wins_over_machine(cli, monkeypatch, tmp_path, location):
    adapter = tmp_path / "adapter.json"
    adapter.write_text(json.dumps({"_framework": {"channel": "stable"}} if location == "adapter" else {}))
    monkeypatch.setattr(cli, "lane_project", lambda args, **kwargs: ({}, adapter, tmp_path))
    monkeypatch.setenv("TAUTLINE_METHODOLOGY_CHANNEL", "experimental")
    if location != "adapter":
        path = cli.framework_pin_path(tmp_path) if location == "file" else cli.legacy_framework_pin_path(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text('{"channel":"stable"}')
    pin, _source = cli.sync_framework_pin(argparse.Namespace(target=tmp_path))
    assert pin["channel"] == "stable"
