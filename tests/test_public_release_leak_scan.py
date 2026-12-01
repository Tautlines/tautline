"""The release leak scan, run at the gate instead of at the release.

`tautline public-release-export` scans the tree it is about to publish for the names on a private
denylist, and refuses to publish while it finds any. That scan only ever ran when somebody cut a
release. Between 2026-09-29 and 2026-12-01 nobody did, 169 commits landed, and the first export
attempted afterwards was blocked at 196 lines in 18 files: the builder guard and its tests, the
changelog, the builder-lane docs and this repository's own backlog all named a private product.
Every one of those lines passed the gate on its way in, because the gate never asked.

The denylist is deliberately not in the repository, so the scan cannot run everywhere. It runs
where the names are known: on a machine that has the conventional untracked file, or wherever the
environment variable the scan already reads is set (a CI secret is enough). Elsewhere it skips,
and says so. `tests/test_builder_guard_operator_rules.py` holds the part that can run in every
gate of the private checkout without the denylist.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from _private_names import DENYLIST_FILE, denylist_names

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPORT_MARKER = REPO_ROOT / ".minervit-public-release-export.json"
#: The delivery-ledger gate: "has this release's update been announced?". A maintainer's
#: accountability check that is legitimately open between a version bump and its release, and
#: nothing to do with what the tree contains.
NOT_A_LEAK_PREFIXES = ("release-update",)


def test_the_tree_that_would_ship_passes_the_release_leak_scan(cli, tmp_path):
    if EXPORT_MARKER.exists():
        pytest.skip("this tree is itself a public export; the scan ran when it was made")
    if not denylist_names():
        pytest.skip(
            "the release denylist is not available here (no MINERVIT_PUBLIC_RELEASE_PRIVATE_TERMS "
            f"and no {DENYLIST_FILE}); the scan runs on a machine or CI job that has it"
        )
    terms_file = DENYLIST_FILE if DENYLIST_FILE.is_file() else None
    # The working tree as it stands, new files included: a leak is cheapest to fix before it is
    # committed, and a clean tree gives the same answer as the committed one.
    result = cli.public_release_export_repository(
        REPO_ROOT,
        tmp_path / "candidate",
        include_untracked=True,
        include_working_tree=True,
        private_terms_file=terms_file,
    )
    leaks = [
        issue for issue in result["issues"] if not issue["code"].startswith(NOT_A_LEAK_PREFIXES)
    ]
    # Where, never what: the matched text is the private name.
    where = [
        f"{issue['code']} {issue['path']}" + (f":{issue['line']}" if issue.get("line") else "")
        for issue in leaks
    ]
    assert not leaks, (
        f"the public export of this tree would be blocked by {len(leaks)} leak-scan finding(s); "
        "say it without the private name, or keep the file out of the export. First: "
        + "; ".join(where[:20])
    )
