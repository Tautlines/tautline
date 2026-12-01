"""The notice for a `design-standards-ignored` item points at a procedure the installation has.

Where the design standards ship, the notice sends the agent to `tautline standards` for the
root-cause procedure. The public release holds the standards back, and there that command prints
only that none ship, so the notice must not send an agent to it.
"""

from __future__ import annotations

from tautline_methodology import backlog, lean


def test_with_the_standards_the_notice_points_at_their_procedure(monkeypatch, tmp_path):
    standards = tmp_path / "design-standards.md"
    standards.write_text("# Design standards\n", encoding="utf-8")
    monkeypatch.setattr(lean, "DESIGN_STANDARDS_PATH", standards)
    assert backlog.design_standards_ignored_notice() == backlog.DESIGN_STANDARDS_IGNORED_NOTICE
    assert "`tautline standards`" in " ".join(backlog.design_standards_ignored_notice())


def test_without_the_standards_the_notice_names_no_procedure_that_is_not_there(monkeypatch, tmp_path):
    monkeypatch.setattr(lean, "DESIGN_STANDARDS_PATH", tmp_path / "absent.md")
    notice = backlog.design_standards_ignored_notice()
    assert notice[0] == backlog.DESIGN_STANDARDS_IGNORED_NOTICE[0], "the item is still flagged"
    assert "tautline standards" not in " ".join(notice)
    assert all(line.startswith("design_standards_ignored: ") for line in notice)
