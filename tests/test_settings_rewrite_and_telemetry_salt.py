"""install-cli's Claude settings step and the telemetry salt: both must survive the file states a
real machine can leave behind, and the settings rewrite must keep the user's permissions."""

import json
import os
import stat

import pytest

from tautline_methodology.core import runtime


# --- Finding 85: an empty or oddly shaped settings.json ends in a message, not a traceback ------


@pytest.mark.parametrize("content", ["", '{"env": null}', '{"env": []}', "[]", "{not json"])
def test_install_cli_survives_an_unusable_settings_file(run_cli, tmp_path, content):
    settings = tmp_path / "home" / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(content, encoding="utf-8")
    res = run_cli(
        "install-cli",
        "--bin-dir",
        str(tmp_path / "bin"),
        "--config-env",
        str(tmp_path / "cfg" / "methodology.env"),
    )
    assert "Traceback" not in res.stderr, res.stderr
    assert res.returncode == 0, res.stderr
    assert "methodology_release_guard:" in res.stdout
    assert "shell_setup:" in res.stdout
    if content == '{"env": null}':
        assert "claude_autocompact_settings: installed" in res.stdout
    else:
        assert "claude_autocompact_settings: skipped" in res.stdout
        assert settings.read_text(encoding="utf-8") == content  # left as the user had it


def test_autocompact_rewrite_keeps_a_private_mode(cli, tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"env": {"SOME_TOKEN": "x"}}), encoding="utf-8")
    os.chmod(settings, 0o600)
    old = os.umask(0o022)
    try:
        cli.write_claude_autocompact_settings(settings)
    finally:
        os.umask(old)
    assert stat.S_IMODE(settings.stat().st_mode) == 0o600
    assert json.loads(settings.read_text(encoding="utf-8"))["env"]["SOME_TOKEN"] == "x"


def test_autocompact_rewrite_writes_through_a_symlink(cli, tmp_path):
    real = tmp_path / "dotfiles" / "settings.json"
    real.parent.mkdir()
    real.write_text("{}", encoding="utf-8")
    link = tmp_path / ".claude" / "settings.json"
    link.parent.mkdir()
    link.symlink_to(real)
    cli.write_claude_autocompact_settings(link)
    assert link.is_symlink()
    data = json.loads(real.read_text(encoding="utf-8"))
    assert set(cli.CLAUDE_AUTOCOMPACT_ENV_KEYS) <= set(data["env"])


# --- Finding 101: an empty salt file is recovered, not a permanent exit ------------------------


def test_an_empty_salt_file_is_replaced(tmp_path, monkeypatch):
    path = tmp_path / "state" / "telemetry-salt"
    path.parent.mkdir()
    path.write_bytes(b"")
    monkeypatch.setattr(runtime, "telemetry_salt_path", lambda: path)
    salt = runtime.telemetry_salt()
    assert len(salt) == 32
    assert path.read_bytes() == salt
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert runtime.telemetry_salt() == salt
    # no temp left; the recovery lock file stays so a later recovery locks the same inode
    assert sorted(p.name for p in path.parent.iterdir()) == [
        ".telemetry-salt.lock",
        "telemetry-salt",
    ]


def test_a_first_salt_is_created_whole(tmp_path, monkeypatch):
    path = tmp_path / "state" / "telemetry-salt"
    monkeypatch.setattr(runtime, "telemetry_salt_path", lambda: path)
    salt = runtime.telemetry_salt()
    assert len(salt) == 32 and path.read_bytes() == salt
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_lost_publish_race_reads_the_winners_salt(tmp_path, monkeypatch):
    path = tmp_path / "telemetry-salt"
    winner = b"w" * 32
    real_link = os.link

    def racing_link(src, dst, *a, **k):
        path.write_bytes(winner)  # another process published between our read and our link
        return real_link(src, dst, *a, **k)

    monkeypatch.setattr(runtime, "telemetry_salt_path", lambda: path)
    monkeypatch.setattr(runtime.os, "link", racing_link)
    assert runtime.telemetry_salt() == winner


# --- The Claude settings rewrite goes through the shared atomic writer -------------------------


def _watch_temp_modes(monkeypatch):
    """Record the mode of the temp file when it is opened and when it is renamed into place."""
    seen = []
    real_replace = os.replace
    real_fdopen = os.fdopen

    def watching_replace(src, dst, *a, **k):
        seen.append(stat.S_IMODE(os.stat(src).st_mode))
        return real_replace(src, dst, *a, **k)

    def watching_fdopen(fd, *a, **k):
        seen.append(stat.S_IMODE(os.fstat(fd).st_mode))
        return real_fdopen(fd, *a, **k)

    real_chmod = os.chmod

    def watching_chmod(path, mode, *a, **k):
        # The text is already in the temp file by the time its mode is changed.
        if str(path).endswith(".tmp"):
            seen.append(stat.S_IMODE(os.stat(path).st_mode))
        return real_chmod(path, mode, *a, **k)

    monkeypatch.setattr(os, "replace", watching_replace)
    monkeypatch.setattr(os, "fdopen", watching_fdopen)
    monkeypatch.setattr(os, "chmod", watching_chmod)
    return seen


def test_settings_rewrite_never_shows_a_private_files_text_at_a_wider_mode(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    os.chmod(settings, 0o600)
    seen = _watch_temp_modes(monkeypatch)
    old = os.umask(0o022)
    try:
        runtime.write_claude_settings(settings, {"env": {"SOME_TOKEN": "x"}})
    finally:
        os.umask(old)
    assert seen and all(mode == 0o600 for mode in seen), [oct(m) for m in seen]
    assert stat.S_IMODE(settings.stat().st_mode) == 0o600
    assert json.loads(settings.read_text(encoding="utf-8"))["env"]["SOME_TOKEN"] == "x"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["settings.json"]


def test_a_new_settings_file_is_world_readable_as_before(tmp_path):
    settings = tmp_path / ".claude" / "settings.json"
    old = os.umask(0o022)
    try:
        runtime.write_claude_settings(settings, {"a": 1})
    finally:
        os.umask(old)
    assert stat.S_IMODE(settings.stat().st_mode) == 0o644


def test_settings_rewrite_through_a_symlink_keeps_the_link(tmp_path):
    real = tmp_path / "dotfiles" / "settings.json"
    real.parent.mkdir()
    real.write_text("{}", encoding="utf-8")
    link = tmp_path / ".claude" / "settings.json"
    link.parent.mkdir()
    link.symlink_to(real)
    runtime.write_claude_settings(link, {"a": 1})
    assert link.is_symlink()
    assert json.loads(real.read_text(encoding="utf-8")) == {"a": 1}
    assert sorted(p.name for p in real.parent.iterdir()) == ["settings.json"]
    assert sorted(p.name for p in link.parent.iterdir()) == ["settings.json"]


def test_a_failed_settings_rewrite_leaves_the_file_and_no_temp(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    settings.write_text('{"keep": true}', encoding="utf-8")

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        runtime.write_claude_settings(settings, {"a": 1})
    assert settings.read_text(encoding="utf-8") == '{"keep": true}'
    assert sorted(p.name for p in tmp_path.iterdir()) == ["settings.json"]


# --- Recovering an empty salt cannot fork it between two processes -----------------------------


def test_recovering_an_empty_salt_keeps_a_salt_another_process_published_meanwhile(
    tmp_path, monkeypatch
):
    path = tmp_path / "telemetry-salt"
    path.write_bytes(b"")
    winner = b"w" * 32
    monkeypatch.setattr(runtime, "telemetry_salt_path", lambda: path)
    real_read = type(path).read_bytes
    calls = []

    def racing_read(self):
        data = real_read(self)
        if self == path and not calls:
            calls.append(1)
            # Another process recovered the same empty file right after our read.
            path.write_bytes(winner)
        return data

    monkeypatch.setattr(type(path), "read_bytes", racing_read)
    assert runtime.telemetry_salt() == winner
    assert path.read_bytes() == winner
