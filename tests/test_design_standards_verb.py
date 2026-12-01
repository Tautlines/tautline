"""`tautline standards`: build agents read the design standards from the running CLI.

The standards used to live only as issues in a private repo no builder lane could read. The file
ships with an installation made from the development repository and the verb prints it, so every
such install reads the same copy no matter which project the agent is standing in. The public
release holds the file back (operator, 2026-12-01): there the verb says so in one line.
"""

import json
from pathlib import Path

import pytest

from _design_standards import real_design_standards

ROOT = Path(__file__).resolve().parents[1]
STANDARDS_REL = "methodology/design-standards.md"


def test_standards_prints_the_shipped_file_from_any_directory(run_cli, tmp_path):
    expected = real_design_standards()
    elsewhere = tmp_path / "some-adopter-project"
    elsewhere.mkdir()

    result = run_cli("standards", cwd=elsewhere)

    assert result.returncode == 0, result.stderr
    assert result.stdout == expected


def test_standards_prints_every_standard_and_the_rca_procedure(run_cli):
    real_design_standards()
    result = run_cli("standards")

    assert result.returncode == 0, result.stderr
    for n in range(1, 16):
        assert f"## DS-{n}:" in result.stdout
    assert "When an item is labelled `design-standards-ignored`" in result.stdout


def test_standards_accepts_target_like_other_verbs_but_ignores_it(run_cli, tmp_path):
    expected = real_design_standards()
    result = run_cli("standards", "--target", str(tmp_path))

    assert result.returncode == 0, result.stderr
    assert result.stdout == expected


def test_standards_without_the_file_says_this_installation_ships_none_and_succeeds(
    cli, monkeypatch, tmp_path, capsys
):
    # The public release carries no standards; an agent sent here is told so, not handed an error.
    monkeypatch.setattr(cli, "DESIGN_STANDARDS_PATH", tmp_path / "gone" / "design-standards.md")

    assert cli.main(["standards"]) == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out.count("\n") == 1
    assert "ships no design standards" in captured.out


def test_standards_with_the_file_present_but_unreadable_is_one_actionable_line_not_a_traceback(
    cli, monkeypatch, tmp_path
):
    unreadable = tmp_path / "design-standards.md"
    unreadable.mkdir()  # a directory at the path: it exists, and reading it fails
    monkeypatch.setattr(cli, "DESIGN_STANDARDS_PATH", unreadable)

    # SystemExit(<str>) is the codebase's one-line error: the interpreter prints the string to
    # stderr and exits 1, with no traceback.
    with pytest.raises(SystemExit) as raised:
        cli.main(["standards"])

    message = str(raised.value.code)
    assert "\n" not in message
    assert "design-standards.md" in message and "reinstall the Tautline CLI" in message


def test_the_standards_file_is_held_back_from_the_public_release(cli):
    """One owner's standards: the export leaves them out (operator, 2026-12-01). So `cut-release`
    must not require them, and the public contract manifest, which describes what the public tree
    carries, must not list them; installs from the development repository keep the file."""
    assert not cli.public_release_export_path_included(Path(STANDARDS_REL))
    # The tests that quote the standards' titles and rules stay with them; this file ships, so it
    # quotes none of them.
    assert not cli.public_release_export_path_included(Path("tests/test_design_standards_content.py"))
    assert STANDARDS_REL not in cli.RELEASE_ARTIFACT_PATHS
    manifest = json.loads(
        (ROOT / "methodology" / "public-contract-manifest.json").read_text(encoding="utf-8")
    )
    assert {"name": "standards", "status": "experimental"} in manifest["commands"]
    assert STANDARDS_REL not in {module["path"] for module in manifest["policyModules"]}


def test_a_missing_standards_file_fails_outside_a_public_export(tmp_path):
    with pytest.raises(pytest.fail.Exception, match="design-standards.md"):
        real_design_standards(tmp_path)


def test_a_missing_standards_file_skips_in_a_public_export(cli, tmp_path):
    marker = {"schema": cli.PUBLIC_RELEASE_EXPORT_MARKER_SCHEMA}
    (tmp_path / cli.PUBLIC_RELEASE_EXPORT_MARKER).write_text(json.dumps(marker), encoding="utf-8")
    with pytest.raises(pytest.skip.Exception):
        real_design_standards(tmp_path)
