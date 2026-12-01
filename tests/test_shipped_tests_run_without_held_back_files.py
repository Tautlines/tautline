"""Shipped tests must pass in a public checkout, which lacks every file the export holds back.

The export leaves out the Build Heartbeat portal source (`.minervit/build-heartbeat-dashboard/`) and
the design standards (`methodology/design-standards.md`). A shipped test that reads one of them
passes in the development repository and fails in the public one, where nothing runs the suite
until after a release has been published. Three such tests reached the integration branch that way.
This runs every shipped test file that names a held-back file inside a copy of exactly what the
export ships, marked as an export the way the real one is, so the pull request that adds an
unguarded read is the one that goes red.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
# What a shipped test names when it reads a held-back file: the portal folder, the standards file,
# or the constants that point at it.
HELD_BACK_NAMES = ("build-heartbeat-dashboard", "design-standards", "DESIGN_STANDARDS")


def _export_copy(cli, destination: Path) -> list[Path]:
    """Copy what the export would ship into `destination`, with its marker; return the shipped
    paths."""
    try:
        pairs = cli.public_release_export_files(REPO_ROOT, include_untracked=True)
    except SystemExit as exc:  # not a git checkout (an unpacked source archive)
        pytest.skip(f"cannot list the export from this tree: {exc}")
    for source, rel in pairs:
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target, follow_symlinks=False)
    # The marker is how a test tells a public export (skip what it lacks) from a broken
    # development checkout (fail).
    marker = {"schema": cli.PUBLIC_RELEASE_EXPORT_MARKER_SCHEMA}
    (destination / cli.PUBLIC_RELEASE_EXPORT_MARKER).write_text(json.dumps(marker), encoding="utf-8")
    return [rel for _source, rel in pairs]


def test_shipped_tests_that_name_a_held_back_file_pass_without_it(cli, tmp_path):
    export = tmp_path / "export"
    shipped = _export_copy(cli, export)
    assert not (export / ".minervit").exists(), "the portal source must not be in the export"
    assert not (export / "methodology" / "design-standards.md").exists(), (
        "the design standards must not be in the export"
    )
    selected = sorted(
        rel.as_posix()
        for rel in shipped
        if rel.parts[:1] == ("tests",)
        and rel.name.startswith("test_")
        and rel.suffix == ".py"
        and rel.name != Path(__file__).name
        and any(name in (export / rel).read_text(encoding="utf-8") for name in HELD_BACK_NAMES)
    )
    if not selected:
        return
    env = {
        key: value
        for key, value in os.environ.items()
        # The parent run's options (workers, coverage) and import path belong to this checkout.
        if key not in {"PYTEST_ADDOPTS", "PYTHONPATH", "PYTEST_XDIST_WORKER", "PYTEST_CURRENT_TEST"}
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    run = subprocess.run(
        [sys.executable, "-m", "pytest", *selected, "-p", "no:cacheprovider", "-n", "0"],
        cwd=export,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert run.returncode == 0, (
        "these shipped tests fail in a public checkout, which lacks the files the export holds "
        "back (the portal source, the design standards); guard each read of one on it being "
        "present (skip in a public export, fail anywhere else):\n"
        + "\n".join((run.stdout + run.stderr).splitlines()[-40:])
    )
