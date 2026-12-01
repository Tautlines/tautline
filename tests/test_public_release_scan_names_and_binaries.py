"""The public-release leak scan must not pass content it never read or names it never looked at.

Every term below is synthetic and assembled from fragments, so no real name is written here and
the scan of this repository does not find these terms in this file.
"""

from pathlib import Path

TERM_ONE = "Zor" + "blax"
TERM_TWO = "Qwyn" + "tor"
TWO_WORD = TERM_ONE + " " + "Indus" + "tries"
PUNCTUATED = "Foo" + "co Ltd."
ACCOUNT = "4829105" + "73816"  # a synthetic 12-digit id, split so this file passes the scan


def _codes(issues, path):
    return [(issue["code"], issue.get("line")) for issue in issues if issue["path"] == path]


def _scan(cli, tmp_path, monkeypatch, terms):
    monkeypatch.setenv(cli.PUBLIC_RELEASE_PRIVATE_TERMS_ENV, ",".join(terms))
    return cli.public_release_issues(tmp_path)


def test_a_private_term_in_a_file_name_is_reported(cli, tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / f"{TERM_TWO.lower()}-rollout.md").write_text("nothing to see\n", encoding="utf-8")
    (docs / f"client_{TERM_TWO.lower()}_notes.md").write_text("clean\n", encoding="utf-8")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM_TWO])
    for name in (f"{TERM_TWO.lower()}-rollout.md", f"client_{TERM_TWO.lower()}_notes.md"):
        assert ("private-product-reference", None) in _codes(issues, f"docs/{name}"), issues


def test_an_account_id_in_a_file_name_is_reported(cli, tmp_path, monkeypatch):
    (tmp_path / f"acct-{ACCOUNT}.md").write_text("clean\n", encoding="utf-8")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM_TWO])
    assert ("account-id", None) in _codes(issues, f"acct-{ACCOUNT}.md"), issues


def test_a_non_utf8_text_file_is_reported_and_still_scanned(cli, tmp_path, monkeypatch):
    (tmp_path / "latin1.md").write_bytes(f"caf\xe9 for {TERM_TWO}\n".encode("latin-1"))
    (tmp_path / "b.txt").write_bytes(f"acct {ACCOUNT} ".encode() + b"\xff bad byte\n")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM_TWO])
    assert ("unscannable-file", None) in _codes(issues, "latin1.md"), issues
    assert ("private-product-reference", 1) in _codes(issues, "latin1.md"), issues
    assert ("unscannable-file", None) in _codes(issues, "b.txt"), issues
    assert ("account-id", 1) in _codes(issues, "b.txt"), issues


def test_known_binary_assets_are_not_reported(cli, tmp_path, monkeypatch):
    assets = tmp_path / "docs" / "assets"
    assets.mkdir(parents=True)
    (assets / "demo.gif").write_bytes(b"GIF89a\x01\x00\x01\x00\x80\xff\x00")
    (assets / "social-preview.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\xff")
    issues = _scan(cli, tmp_path, monkeypatch, [TERM_TWO])
    assert not [issue for issue in issues if issue["path"].startswith("docs/assets/")], issues


def test_no_exported_file_is_unscannable(cli):
    issues = cli.public_release_issues()
    # Folders that are never exported (a private binary under .minervit/, say) are not this test's
    # business: only a file the export carries can leak.
    exported = [
        issue
        for issue in issues
        if issue["code"] == "unscannable-file"
        and cli.public_release_export_path_included(Path(issue["path"]))
    ]
    assert not exported, f"files that ship but are not UTF-8 text, so the scan cannot read them: {exported}"


def test_terms_wrapped_hyphenated_or_ending_in_punctuation_are_found(cli, tmp_path, monkeypatch):
    first, second = TWO_WORD.split(" ")
    (tmp_path / "wrapped.md").write_text(f"intro\nfor {first}\n{second} today\n", encoding="utf-8")
    (tmp_path / "hyphen.md").write_text(f"the {first}-{second} board\n", encoding="utf-8")
    (tmp_path / "punct.md").write_text(f"Signed by {PUNCTUATED} yesterday\n", encoding="utf-8")
    (tmp_path / "clean.md").write_text(f"a {first}ish word and {second}\n", encoding="utf-8")
    issues = _scan(cli, tmp_path, monkeypatch, [TWO_WORD, PUNCTUATED])
    assert ("private-product-reference", 2) in _codes(issues, "wrapped.md"), issues
    assert ("private-product-reference", 1) in _codes(issues, "hyphen.md"), issues
    assert ("private-product-reference", 1) in _codes(issues, "punct.md"), issues
    assert _codes(issues, "clean.md") == [], issues
