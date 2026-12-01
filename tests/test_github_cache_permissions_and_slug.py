"""Owner-only GitHub cache files, and repository names that contain a dot."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

from tautline_methodology import ghutil, gitutil

ARGS = ["issue", "view", "7"]


@pytest.fixture
def open_umask():
    old = os.umask(0o022)
    yield
    os.umask(old)


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    root = tmp_path / "cache" / "github"
    monkeypatch.setenv("MINERVIT_GITHUB_CACHE_DIR", str(root))
    monkeypatch.delenv("MINERVIT_GITHUB_TELEMETRY_DIR", raising=False)
    monkeypatch.setenv("MINERVIT_GITHUB_CACHE_TTL_SECONDS", "300")
    return root


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_cache_entry_and_directory_are_owner_only(cache_dir, open_umask):
    ghutil.github_cache_write(ARGS, {"body": "private issue text"})
    assert _mode(cache_dir) == 0o700
    assert _mode(ghutil.github_cache_path(ARGS)) == 0o600


def test_existing_open_cache_directory_is_tightened_on_next_write(cache_dir, open_umask):
    cache_dir.mkdir(parents=True)
    cache_dir.chmod(0o755)
    ghutil.github_cache_write(ARGS, {"body": "x"})
    assert _mode(cache_dir) == 0o700


def test_an_old_world_readable_entry_is_tightened_when_rewritten(cache_dir, open_umask):
    ghutil.github_cache_write(ARGS, {"body": "one"})
    path = ghutil.github_cache_path(ARGS)
    path.chmod(0o644)
    ghutil.github_cache_write(ARGS, {"body": "two"})
    assert _mode(path) == 0o600


def test_an_entry_written_by_an_older_version_still_reads(cache_dir, open_umask):
    cache_dir.mkdir(parents=True)
    path = ghutil.github_cache_path(ARGS)
    import time

    path.write_text(
        json.dumps({"stored_at": time.time(), "args": ARGS, "payload": {"n": 1}}), encoding="utf-8"
    )
    path.chmod(0o644)
    payload, _ = ghutil.github_cache_read(ARGS)
    assert payload == {"n": 1}


def test_telemetry_file_and_directory_are_owner_only(cache_dir, open_umask):
    ghutil.github_record_provider_call(
        operation="x", args=ARGS, target=Path("/work"), resource="core", outcome="ok"
    )
    assert _mode(cache_dir) == 0o700
    assert _mode(ghutil.github_telemetry_path()) == 0o600
    assert len(ghutil.github_recent_provider_calls()) == 1


def test_telemetry_appends_keep_the_existing_file_mode_readable(cache_dir, open_umask):
    for _ in range(2):
        ghutil.github_record_provider_call(
            operation="x", args=ARGS, target=Path("/work"), resource="core", outcome="ok"
        )
    assert len(ghutil.github_recent_provider_calls()) == 2


def _repo_with_origin(tmp_path, url):
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(root), "remote", "add", "origin", url], check=True, capture_output=True
    )
    return root


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://github.com/socketio/socket.io.git", "socketio/socket.io"),
        ("git@github.com:vuejs/vue.js", "vuejs/vue.js"),
        ("https://github.com/acme/widgets/", "acme/widgets"),
        ("https://github.com/acme/widgets.git/", "acme/widgets"),
        ("https://github.com/acme/widgets.git", "acme/widgets"),
        ("git@ghe.corp.example:acme/my.repo.git", "acme/my.repo"),
        ("https://github.com/acme/widgets", "acme/widgets"),
    ],
)
def test_infer_repo_slug_accepts_dotted_names_and_trailing_slash(tmp_path, url, expected):
    assert gitutil.infer_repo_slug(_repo_with_origin(tmp_path, url)) == expected
