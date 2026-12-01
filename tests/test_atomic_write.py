"""arch-errors-5 (productization): write_text_atomic writes through a temp file + atomic rename, so a
crash mid-write never leaves a truncated generated file (which would wedge the next lane start). On
failure the temp file is cleaned up and the destination is left untouched.
"""

import os
import stat
from pathlib import Path

import pytest


def test_atomic_write_creates_file(cli, tmp_path):
    dest = tmp_path / "sub" / "CLAUDE.md"
    cli.write_text_atomic(dest, "hello")
    assert dest.read_text() == "hello"


def test_atomic_write_replaces_existing(cli, tmp_path):
    dest = tmp_path / "AGENTS.md"
    dest.write_text("old")
    cli.write_text_atomic(dest, "new content")
    assert dest.read_text() == "new content"


def test_atomic_write_leaves_no_temp_files(cli, tmp_path):
    dest = tmp_path / "f.md"
    cli.write_text_atomic(dest, "x")
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != "f.md"]
    assert leftovers == [], f"atomic write left temp files: {leftovers}"


def test_failed_write_preserves_original_and_cleans_temp(cli, tmp_path, monkeypatch):
    dest = tmp_path / "f.md"
    dest.write_text("original")

    def boom(*_a, **_k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(cli.os, "replace", boom)
    with pytest.raises(RuntimeError):
        cli.write_text_atomic(dest, "partial")
    assert dest.read_text() == "original", "destination must be untouched on failure"
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != "f.md"]
    assert leftovers == [], f"failed atomic write left temp files: {leftovers}"


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_atomic_write_replaces_a_symlink_unless_asked_to_follow_it(cli, tmp_path):
    # Generated instruction files keep this: a CLAUDE.md linked to AGENTS.md must not have one
    # file's text written through into the other.
    real = tmp_path / "real.md"
    real.write_text("real")
    link = tmp_path / "link.md"
    link.symlink_to(real)
    cli.write_text_atomic(link, "new")
    assert not link.is_symlink()
    assert link.read_text() == "new"
    assert real.read_text() == "real"


def test_atomic_write_follows_a_symlink_when_asked_and_keeps_the_targets_mode(cli, tmp_path):
    managed = tmp_path / "dotfiles"
    managed.mkdir()
    real = managed / "settings.json"
    real.write_text("old")
    real.chmod(0o600)
    link = tmp_path / "settings.json"
    link.symlink_to(real)
    cli.write_text_atomic(link, "new", follow_symlink=True)
    assert link.is_symlink(), "the link itself must survive"
    assert real.read_text() == "new"
    assert _mode(real) == 0o600
    assert [p.name for p in managed.iterdir()] == ["settings.json"], "no temp file left behind"


def test_atomic_write_follows_a_relative_and_a_dangling_symlink(cli, tmp_path):
    (tmp_path / "store").mkdir()
    link = tmp_path / "config.json"
    link.symlink_to(Path("store") / "config.json")  # relative, and its target does not exist yet
    cli.write_text_atomic(link, "first", follow_symlink=True)
    assert link.is_symlink()
    assert (tmp_path / "store" / "config.json").read_text() == "first"


def test_atomic_write_never_shows_a_private_files_text_at_a_wider_mode(cli, tmp_path, monkeypatch):
    """The temp file holds the whole new text. It must be owner-only from its first byte until it
    takes the destination's mode, whatever the umask: settings can hold tokens."""
    dest = tmp_path / "settings.json"
    dest.write_text("old")
    dest.chmod(0o600)
    seen = []
    real_replace = os.replace

    def watching_replace(src, dst, *a, **k):
        seen.append(_mode(src))
        return real_replace(src, dst, *a, **k)

    real_fdopen = os.fdopen

    def watching_fdopen(fd, *a, **k):
        seen.append(stat.S_IMODE(os.fstat(fd).st_mode))
        return real_fdopen(fd, *a, **k)

    monkeypatch.setattr(cli.os, "replace", watching_replace)
    monkeypatch.setattr(cli.os, "fdopen", watching_fdopen)
    old_umask = os.umask(0o022)
    try:
        cli.write_text_atomic(dest, "secret")
    finally:
        os.umask(old_umask)
    assert seen and all(mode == 0o600 for mode in seen), [oct(mode) for mode in seen]
    assert _mode(dest) == 0o600


def test_atomic_write_gives_a_new_file_the_mode_the_umask_asks_for(cli, tmp_path):
    """A new file gets what a plain write would have given it: a person who runs with a private
    umask must not find a new settings file readable by everyone."""
    for umask, expected in ((0o022, 0o644), (0o077, 0o600), (0o002, 0o664)):
        dest = tmp_path / f"new-{umask:03o}.json"
        old_umask = os.umask(umask)
        try:
            cli.write_text_atomic(dest, "{}")
            assert os.umask(umask) == umask, "the write must leave the umask as it found it"
        finally:
            os.umask(old_umask)
        assert _mode(dest) == expected, (oct(umask), oct(_mode(dest)))


def test_atomic_write_does_not_take_a_file_someone_else_left_beside_the_destination(cli, tmp_path):
    dest = tmp_path / ".tautline.json"
    draft = tmp_path / ".tautline.json.tmp"
    draft.write_text("a draft the user saved")
    cli.write_text_atomic(dest, "{}")
    assert draft.read_text() == "a draft the user saved"
