"""bin/tautline refuses to run on Python older than 3.12 with one clear line.

The README asks for Python 3.12+, but nothing checked it: on the macOS system python3 (3.9) the
CLI started and then core verbs such as ``work declare`` failed with an error that never named the
Python version. The shim now checks the interpreter before it imports the package.

The shim is held to "no top-level def or class" (tests/test_package_split_wave.py), so the check is
inline module code. These tests run the real shim file with ``sys.version_info`` swapped, and once
under the real system python3 when this machine has one older than 3.12.

Hook commands and ``builder-guard`` keep today's behaviour on every interpreter: the shim's own
fail-open contract says a hook command must never wedge a lane.
"""

from __future__ import annotations

import ast
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHIM = ROOT / "bin" / "tautline"
OLD_VERSION = (3, 9, 6, "final", 0)


def _run_shim(monkeypatch, version, argv):
    monkeypatch.setattr(sys, "version_info", version)
    monkeypatch.setattr(sys, "argv", [str(SHIM), *argv])
    # run_name is not "__main__", so a pass-through load imports the CLI but does not run it.
    return runpy.run_path(str(SHIM), run_name="tautline_shim_under_test")


@pytest.mark.parametrize(
    "argv",
    [["work", "status"], ["work", "declare", "x", "--path", "y"], ["version"], []],
)
def test_old_python_exits_with_one_clear_line(monkeypatch, capsys, argv):
    with pytest.raises(SystemExit) as caught:
        _run_shim(monkeypatch, OLD_VERSION, argv)
    message = str(caught.value.code)
    assert caught.value.code != 0
    assert "Python 3.12 or newer" in message
    assert "3.9.6" in message
    assert "python3.12" in message
    assert "\n" not in message
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "argv",
    [
        ["builder-guard", "--hook"],
        ["builder-guard"],
        ["some-hook"],
        ["lane-hook", "--target", "x"],
        ["--target", "x", "stop-hook"],
        ["something", "--hook"],
    ],
)
def test_hook_commands_skip_the_guard(monkeypatch, argv):
    namespace = _run_shim(monkeypatch, OLD_VERSION, argv)
    assert callable(namespace["main"])


@pytest.mark.parametrize("version", [(3, 12, 0, "final", 0), (3, 13, 1, "final", 0)])
def test_supported_python_passes_through(monkeypatch, version):
    namespace = _run_shim(monkeypatch, version, ["work", "status"])
    assert callable(namespace["main"])


@pytest.mark.parametrize("name", ["tautline", "minervit-methodology"])
def test_shims_parse_with_python_39_grammar(name):
    source = (ROOT / "bin" / name).read_text(encoding="utf-8")
    ast.parse(source, feature_version=(3, 9))


def _old_system_python() -> str | None:
    path = "/usr/bin/python3"
    if not os.path.exists(path):
        return None
    probe = subprocess.run(
        [path, "-c", "import sys; print(int(sys.version_info >= (3, 12)))"],
        capture_output=True,
        text=True,
        check=False,
    )
    return path if probe.returncode == 0 and probe.stdout.strip() == "0" else None


@pytest.mark.skipif(_old_system_python() is None, reason="no system python3 older than 3.12")
def test_real_old_interpreter_prints_message(tmp_path):
    python = _old_system_python()
    assert python is not None
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    result = subprocess.run(
        [python, str(SHIM), "work", "status"],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        check=False,
    )
    assert result.returncode != 0
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    assert len(lines) == 1
    assert "Python 3.12 or newer" in lines[0]
    assert "follow_symlinks" not in result.stderr


@pytest.mark.skipif(_old_system_python() is None, reason="no system python3 older than 3.12")
def test_real_old_interpreter_hook_does_not_get_the_message(tmp_path):
    python = _old_system_python()
    assert python is not None
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    result = subprocess.run(
        [python, str(SHIM), "builder-guard", "--hook"],
        input="",
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        check=False,
    )
    assert "Python 3.12 or newer" not in result.stderr
