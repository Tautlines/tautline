"""Sync must never tell the operator to run a verb the CLI does not have.

`install-claude-launcher` went with the 2026-08-28 demolition, but sync still printed "rerun
tautline install-claude-launcher" on every run for any machine without the launcher record, which
nothing writes any more: every new install.
"""

import re


def _registered_verbs(cli):
    source = open(cli.__file__, encoding="utf-8").read()
    return set(re.findall(r'add_parser\(\s*"([a-z][a-z0-9-]*)"', source))


def test_no_launcher_record_prints_nothing(cli, monkeypatch):
    monkeypatch.setattr(cli, "methodology_snapshot_store_enabled", lambda: True)
    monkeypatch.setattr(cli, "read_installed_launchers", lambda: None)
    assert cli.launcher_template_status_line() is None


def test_stale_recorded_launcher_names_the_real_remedy(cli, monkeypatch, tmp_path):
    launcher = tmp_path / "claude-old"
    launcher.write_text("#!/bin/sh\n# old launcher\n", encoding="utf-8")
    monkeypatch.setattr(cli, "methodology_snapshot_store_enabled", lambda: True)
    monkeypatch.setattr(cli, "read_installed_launchers", lambda: [launcher])
    line = cli.launcher_template_status_line()
    assert line is not None
    assert "install-claude-launcher" not in line
    assert cli.LAUNCHER_CUTOVER_REMEDY in line


def test_divergence_notice_names_no_removed_verb(cli, monkeypatch, tmp_path):
    launcher = tmp_path / "yolo"
    monkeypatch.setattr(cli, "read_installed_launcher_entries", lambda: [{"path": str(launcher)}])
    lines = cli.launcher_divergence_lines([(launcher, cli.LAUNCHER_DIVERGENCE_HAND_REPLACED)])
    body = "\n".join(lines)
    assert "install-claude-launcher" not in body
    assert cli.LAUNCHER_CUTOVER_REMEDY in body
    assert any(line.startswith("launcher_divergence: ") for line in lines)


def test_every_tautline_verb_in_these_remedies_exists(cli, monkeypatch, tmp_path):
    verbs = _registered_verbs(cli)
    assert {"sync-methodology", "install-cli"} <= verbs  # the scan itself works
    assert "install-claude-launcher" not in verbs
    launcher = tmp_path / "x"
    launcher.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(cli, "methodology_snapshot_store_enabled", lambda: True)
    monkeypatch.setattr(cli, "read_installed_launchers", lambda: [launcher])
    monkeypatch.setattr(cli, "read_installed_launcher_entries", lambda: [{"path": str(launcher)}])
    text = "\n".join(
        [cli.launcher_template_status_line() or ""]
        + cli.launcher_divergence_lines([(launcher, cli.LAUNCHER_DIVERGENCE_EDITED)])
    )
    for verb in re.findall(rf"\b{cli.CLI_NAME} ([a-z][a-z-]+)", text):
        assert verb in verbs, verb
