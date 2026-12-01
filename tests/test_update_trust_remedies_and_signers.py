"""Update trust: the held-update remedy must work when followed literally, and the update policy
must never resolve to a laxer setting than the one the operator wrote.

The pinned trust gate reads one allowlist: the pins environment variable and the pins file. The
held message used to tell the operator to edit `_framework.version` in the project adapter, which
the gate never reads, so following it held the same update again, forever.
"""

import re
import subprocess

import pytest


def _git(*args, cwd=None, env=None):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=env
    ).stdout.strip()


def _repo_with_upstream(tmp_path, upstream_version):
    """A checkout one commit behind its origin; the ahead commit carries VERSION."""
    upstream = tmp_path / "upstream.git"
    work = tmp_path / "work"
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "HOME": str(tmp_path),
        "PATH": subprocess.os.environ["PATH"],
    }
    _git("init", "--bare", "-b", "main", str(upstream), env=env)
    _git("init", "-b", "main", str(work), env=env)
    (work / "f.txt").write_text("one\n")
    _git("-C", str(work), "add", "-A", env=env)
    _git("-C", str(work), "commit", "-m", "one", env=env)
    _git("-C", str(work), "remote", "add", "origin", str(upstream), env=env)
    _git("-C", str(work), "push", "-u", "origin", "main", env=env)
    first = _git("-C", str(work), "rev-parse", "HEAD", env=env)
    (work / "f.txt").write_text("two\n")
    (work / "VERSION").write_text(f"{upstream_version}\n")
    _git("-C", str(work), "add", "-A", env=env)
    _git("-C", str(work), "commit", "-m", "two", env=env)
    _git("-C", str(work), "push", "origin", "main", env=env)
    second = _git("-C", str(work), "rev-parse", "HEAD", env=env)
    _git("-C", str(work), "reset", "--hard", first, env=env)
    return work, first, second


class _ReExecReached(Exception):
    pass


def test_the_printed_pinned_remedy_advances_the_next_sync_when_followed(cli, tmp_path, monkeypatch):
    work, first, second = _repo_with_upstream(tmp_path, "0.151.0")
    pins_file = tmp_path / "config" / "methodology.update-pins"
    monkeypatch.setattr(cli, "REPO_ROOT", work)
    monkeypatch.setattr(cli, "METHODOLOGY_UPDATE_PINS_FILE", pins_file)
    monkeypatch.setenv("MINERVIT_METHODOLOGY_UPDATE_POLICY", "pinned")
    monkeypatch.setenv("MINERVIT_METHODOLOGY_UPDATE_PINS", first)  # what install-cli writes
    monkeypatch.setattr(cli, "consume_methodology_reexec_token", lambda: None)
    monkeypatch.setattr(cli, "create_methodology_reexec_token", lambda head: "tok")
    monkeypatch.setattr(cli.os, "execve", lambda *a, **k: pytest.fail("must not re-exec on a hold"))

    status, detail = cli.update_methodology_repo(False)
    assert status == "held", detail
    assert "0.151.0 is available" in detail
    assert "_framework.version" not in detail, detail

    # Apply the printed remedy literally: add the named commit to the named file.
    match = re.search(r"add ([0-9a-f]{40}) on its own line to ([^\s,]+)", detail)
    assert match, detail
    assert match.group(1) == second
    assert match.group(2) == str(pins_file)
    named = cli.Path(match.group(2))
    named.parent.mkdir(parents=True, exist_ok=True)
    named.write_text(match.group(1) + "\n", encoding="utf-8")

    def _reached(*a, **k):
        raise _ReExecReached

    monkeypatch.setattr(cli.os, "execve", _reached)
    with pytest.raises(_ReExecReached):
        cli.update_methodology_repo(False)
    assert _git("-C", str(work), "rev-parse", "HEAD") == second


def test_pinned_offer_without_a_known_commit_still_names_the_pins_file(cli, monkeypatch, tmp_path):
    pins_file = tmp_path / "pins"
    monkeypatch.setattr(cli, "METHODOLOGY_UPDATE_PINS_FILE", pins_file)
    monkeypatch.setenv("TAUTLINE_METHODOLOGY_UPDATE_POLICY", "pinned")
    offer = cli._framework_update_version_offer({}, {}, {"channel": "stable"}, "0.99.0")
    assert "_framework.version" not in offer
    assert str(pins_file) in offer
    assert "UPDATE_PINS" not in offer  # a shell export is overwritten by the launcher's env file
    assert offer.endswith("tautline sync-methodology --target .")


def test_stable_offer_under_warn_names_the_pins_file_not_the_adapter(cli, monkeypatch, tmp_path):
    pins_file = tmp_path / "pins"
    monkeypatch.setattr(cli, "METHODOLOGY_UPDATE_PINS_FILE", pins_file)
    offer = cli._framework_update_version_offer(
        {}, {"availableSha": "c" * 40}, {"channel": "stable"}, "0.99.0"
    )
    assert "_framework.version" not in offer
    assert "install-cli --update-policy pinned" in offer
    assert f"add {'c' * 40} on its own line to {pins_file}" in offer


def test_install_cli_summary_names_the_pins_file(run_cli, tmp_path):
    res = run_cli(
        "install-cli",
        "--bin-dir",
        str(tmp_path / "bin"),
        "--config-env",
        str(tmp_path / "cfg" / "methodology.env"),
    )
    assert res.returncode == 0, res.stderr
    line = next(ln for ln in res.stdout.splitlines() if ln.startswith("update_policy: pinned"))
    assert "_framework.version" not in line
    assert "methodology.update-pins" in line


# --- Finding 94: the policy never silently resolves laxer than what the operator wrote ---------


def test_an_unrecognised_policy_value_holds_instead_of_warning(cli, monkeypatch, capsys):
    monkeypatch.setenv("TAUTLINE_METHODOLOGY_UPDATE_POLICY", "strict")
    monkeypatch.setattr(cli, "_POLICY_NOTICE_SHOWN", set())
    assert cli.methodology_update_policy() == "pinned"
    assert "not a recognised update policy" in capsys.readouterr().err
    monkeypatch.setenv("MINERVIT_METHODOLOGY_UPDATE_PINS", "b" * 40)
    monkeypatch.setattr(cli, "run_git", lambda root, args: "unavailable")
    allowed, msg = cli.verify_upstream_trust("a" * 40)
    assert allowed is False
    assert "not a recognised update policy" in msg


def test_a_stricter_legacy_spelling_is_not_overridden_by_a_laxer_new_one(cli, monkeypatch, capsys):
    monkeypatch.setenv("TAUTLINE_METHODOLOGY_UPDATE_POLICY", "warn")
    monkeypatch.setenv("MINERVIT_METHODOLOGY_UPDATE_POLICY", "pinned")
    monkeypatch.setattr(cli, "_POLICY_NOTICE_SHOWN", set())
    assert cli.methodology_update_policy() == "pinned"
    err = capsys.readouterr().err
    assert "MINERVIT_METHODOLOGY_UPDATE_POLICY" in err and "stricter" in err
    # Printed once per process, not on every read.
    assert cli.methodology_update_policy() == "pinned"
    assert capsys.readouterr().err == ""


def test_agreeing_or_single_spellings_resolve_as_before(cli, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_POLICY_NOTICE_SHOWN", set())
    for alias, legacy, expected in (
        (None, None, "warn"),
        ("signed", None, "signed"),
        (None, "unverified", "unverified"),
        ("pinned", "pinned", "pinned"),
        ("pinned", "warn", "pinned"),
        ("pinned", "signed", "pinned"),  # equally strict: the TAUTLINE_ spelling still wins
        ("UNVERIFIED", None, "unverified"),
        ("  ", "pinned", "pinned"),
    ):
        for name, value in (
            ("TAUTLINE_METHODOLOGY_UPDATE_POLICY", alias),
            ("MINERVIT_METHODOLOGY_UPDATE_POLICY", legacy),
        ):
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
        assert cli.methodology_update_policy() == expected, (alias, legacy)
    err = capsys.readouterr().err
    assert "stricter" not in err and "not a recognised" not in err


# --- Finding 97: the signer allowlist matches verified fingerprints, not the user ID -----------

ALLOWED_FPR = "A1B2C3D4E5F60718293A4B5C6D7E8F9012345678"
OTHER_FPR = "FFFFEEEEDDDDCCCCBBBBAAAA9999888877776666"


def _gpg_raw(signing_fpr, uid):
    return (
        f"[GNUPG:] NEWSIG\n"
        f"[GNUPG:] GOODSIG {signing_fpr[-16:]} {uid}\n"
        f"[GNUPG:] VALIDSIG {signing_fpr} 2026-12-01 1764547200 0 4 0 22 10 00 {signing_fpr}\n"
        "[GNUPG:] TRUST_FULLY 0 pgp\n"
    )


def _signed(cli, monkeypatch, raw, signers):
    monkeypatch.setenv("TAUTLINE_METHODOLOGY_UPDATE_POLICY", "signed")
    monkeypatch.setenv("TAUTLINE_METHODOLOGY_UPDATE_SIGNERS", signers)
    monkeypatch.setattr(cli, "run_command", lambda *a, **k: (0, "", raw))
    return cli.verify_upstream_trust("a" * 40)


def test_signer_allowlist_accepts_the_verified_fingerprint(cli, monkeypatch):
    allowed, msg = _signed(cli, monkeypatch, _gpg_raw(ALLOWED_FPR, "Alice <a@example.invalid>"),
                           ALLOWED_FPR.lower())
    assert allowed is True, msg


def test_signer_allowlist_rejects_a_key_whose_user_id_spoofs_the_fingerprint(cli, monkeypatch):
    raw = _gpg_raw(OTHER_FPR, f"Mallory <{ALLOWED_FPR}@example.invalid>")
    allowed, msg = _signed(cli, monkeypatch, raw, ALLOWED_FPR)
    assert allowed is False
    assert "signer not in allowlist" in msg


def test_signer_allowlist_rejects_a_matching_email_in_the_user_id(cli, monkeypatch):
    raw = _gpg_raw(OTHER_FPR, "evil-alice@example.invalid")
    allowed, _msg = _signed(cli, monkeypatch, raw, "alice@example.invalid")
    assert allowed is False


def test_signer_allowlist_accepts_an_ssh_key_fingerprint(cli, monkeypatch):
    raw = 'Good "git" signature for a@example.invalid with ED25519 key SHA256:AbC+/xyz123\n'
    allowed, msg = _signed(cli, monkeypatch, raw, "SHA256:AbC+/xyz123")
    assert allowed is True, msg
    allowed, _msg = _signed(cli, monkeypatch, raw, "SHA256:abc+/xyz123")
    assert allowed is False
