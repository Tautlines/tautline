"""The leak scan must look at a link's own name and stored target, and at terms that start or end
in punctuation.

Every term below is synthetic and assembled from fragments, so no real name is written here and
the scan of this repository does not find these terms in this file.
"""

import os
import subprocess

TERM = "Zor" + "blax"
EMAIL_TERM = "@" + TERM.lower() + ".example"
PUNCTUATED = "Foo" + "co Ltd."
ACCOUNT = "4829105" + "73816"


def _codes(issues, path):
    return [(issue["code"], issue.get("line")) for issue in issues if issue["path"] == path]


def _scan(cli, root, monkeypatch, terms):
    monkeypatch.setenv(cli.PUBLIC_RELEASE_PRIVATE_TERMS_ENV, ",".join(terms))
    return cli.public_release_issues(root)


def _git(root, *args):
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
        check=True,
        capture_output=True,
    )


def test_a_link_named_after_a_private_term_is_reported_in_a_plain_directory(
    cli, tmp_path, monkeypatch
):
    (tmp_path / "clean.md").write_text("clean\n", encoding="utf-8")
    os.symlink("clean.md", tmp_path / f"{TERM.lower()}-notes.md")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM])
    assert ("private-product-reference", None) in _codes(issues, f"{TERM.lower()}-notes.md"), issues


def test_a_dangling_link_named_after_a_private_term_is_reported(cli, tmp_path, monkeypatch):
    os.symlink("missing.md", tmp_path / f"{TERM.lower()}-gone.md")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM])
    assert ("private-product-reference", None) in _codes(issues, f"{TERM.lower()}-gone.md"), issues


def test_a_link_whose_target_text_holds_a_private_term_is_reported(cli, tmp_path, monkeypatch):
    os.symlink(f"../{TERM.lower()}/notes.md", tmp_path / "innocent.md")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM])
    assert ("private-product-reference", None) in _codes(issues, "innocent.md"), issues


def test_a_link_whose_target_text_holds_an_account_id_is_reported(cli, tmp_path, monkeypatch):
    os.symlink(f"acct-{ACCOUNT}.md", tmp_path / "innocent.md")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM])
    assert ("account-id", None) in _codes(issues, "innocent.md"), issues


def test_a_link_with_clean_name_and_target_is_not_reported(cli, tmp_path, monkeypatch):
    (tmp_path / "clean.md").write_text("clean\n", encoding="utf-8")
    os.symlink("clean.md", tmp_path / "alias.md")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM])
    assert [i for i in issues if i["path"] != "."] == []


def test_a_tracked_link_named_after_a_private_term_is_reported_in_a_git_checkout(
    cli, tmp_path, monkeypatch
):
    _git(tmp_path, "init", "-q")
    (tmp_path / "clean.md").write_text("clean\n", encoding="utf-8")
    os.symlink("clean.md", tmp_path / f"{TERM.lower()}-notes.md")
    os.symlink("missing.md", tmp_path / f"{TERM.lower()}-gone.md")
    os.symlink(f"{TERM.lower()}/x.md", tmp_path / "innocent.md")
    _git(tmp_path, "add", "-A")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM])
    assert ("private-product-reference", None) in _codes(issues, f"{TERM.lower()}-notes.md"), issues
    assert ("private-product-reference", None) in _codes(issues, f"{TERM.lower()}-gone.md"), issues
    assert ("private-product-reference", None) in _codes(issues, "innocent.md"), issues


def test_a_term_starting_with_punctuation_is_found_next_to_a_word_character(
    cli, tmp_path, monkeypatch
):
    (tmp_path / "mail.md").write_text(f"write to name{EMAIL_TERM} today\n", encoding="utf-8")
    issues = _scan(cli, tmp_path, monkeypatch, [EMAIL_TERM])
    assert ("private-product-reference", 1) in _codes(issues, "mail.md"), issues


def test_a_term_ending_in_punctuation_is_found_before_a_space_and_at_line_end(
    cli, tmp_path, monkeypatch
):
    (tmp_path / "a.md").write_text(f"by {PUNCTUATED} and more\n{PUNCTUATED}\n", encoding="utf-8")
    issues = _scan(cli, tmp_path, monkeypatch, [PUNCTUATED])
    assert [c for c in _codes(issues, "a.md") if c[0] == "private-product-reference"], issues


def test_a_term_made_of_word_characters_is_not_found_inside_a_longer_word(
    cli, tmp_path, monkeypatch
):
    (tmp_path / "a.md").write_text(f"x{TERM}y and {TERM}s and pre{TERM}\n", encoding="utf-8")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM])
    assert [i for i in issues if i["path"] != "."] == []
