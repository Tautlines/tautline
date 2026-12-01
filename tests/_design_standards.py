"""The real design standards file: the development repository carries it, a public export does not.

The standards are one owner's, so the export holds them back (cli.PUBLIC_RELEASE_EXPORT_EXCLUDED_
PREFIXES). A test that reads the real file must still fail where the file belongs and is missing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELATIVE = Path("methodology") / "design-standards.md"


def real_design_standards(root: Path = ROOT) -> str:
    """The file's text. Skips in a public export, which never carries it; fails anywhere else,
    because outside an export a missing file is a broken checkout, not a public one."""
    try:
        return (root / RELATIVE).read_text(encoding="utf-8")
    except FileNotFoundError:
        from tautline_methodology import cli

        if cli.public_release_export_destination_is_prior_export(root):
            pytest.skip("a public export carries no design standards")
        pytest.fail(
            f"{RELATIVE} is missing from {root}. Outside a public export the checkout must carry "
            "it: `tautline standards` prints it and every generated adapter points at it."
        )
