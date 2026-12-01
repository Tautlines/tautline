"""`tautline init`: the integration branch it records, how it writes the config, and how
`--force` repairs a config it cannot carry over whole."""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
from tautline_methodology import lean  # noqa: E402

_FLAG_DEFAULTS = dict(
    name=None,
    repo=None,
    branch=None,
    test_cmd=None,
    backlog=None,
    backlog_path=None,
    backlog_repo=None,
    backlog_label=None,
    backlog_site=None,
    backlog_project=None,
    backlog_board=None,
    handoffs=None,
    rules=None,
    yes=False,
    force=False,
)


def _ns(target: Path, **overrides) -> argparse.Namespace:
    return argparse.Namespace(**dict(_FLAG_DEFAULTS, target=target, **overrides))


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def _git(target: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(target), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        check=True,
        capture_output=True,
    )


def _repo(tmp_path: Path, initial: str, *, commit: bool = True) -> Path:
    target = tmp_path / "repo"
    target.mkdir()
    subprocess.run(["git", "init", "-q", "-b", initial, str(target)], check=True)
    if commit:
        _git(target, "commit", "-q", "--allow-empty", "-m", "first")
    return target


def _read(target: Path) -> dict:
    return json.loads((target / ".tautline.json").read_text(encoding="utf-8"))


# --- the integration branch -----------------------------------------------------------------


def test_a_repository_whose_only_branch_is_develop_records_develop(tmp_path):
    target = _repo(tmp_path, "develop")
    assert lean._default_branch(target, None) == "develop"


def test_a_repository_with_no_commit_records_the_branch_head_names(tmp_path):
    target = _repo(tmp_path, "trunk", commit=False)
    assert lean._default_branch(target, None) == "trunk"
    assert lean.init_command(_ns(target, yes=True)) == 0
    assert _read(target)["integrationBranch"] == "trunk"


def test_a_remote_only_main_counts_as_existing(tmp_path):
    target = _repo(tmp_path, "work")
    _git(target, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(target, "branch", "other")
    assert lean._default_branch(target, None) == "main"


def test_main_wins_over_a_checked_out_feature_branch(tmp_path):
    target = _repo(tmp_path, "main")
    _git(target, "checkout", "-q", "-b", "fix/short")
    assert lean._default_branch(target, None) == "main"


def test_an_existing_configs_branch_is_never_second_guessed(tmp_path):
    target = _repo(tmp_path, "develop")
    assert lean._default_branch(target, {"integrationBranch": "gone"}) == "gone"


def test_yes_refuses_when_it_cannot_tell_the_integration_branch(tmp_path, capsys):
    target = _repo(tmp_path, "alpha")
    _git(target, "branch", "beta")
    with pytest.raises(SystemExit) as excinfo:
        lean.init_command(_ns(target, yes=True))
    assert excinfo.value.code == 1
    err = capsys.readouterr().err
    assert "--branch" in err and "alpha" in err and "beta" in err
    assert not (target / ".tautline.json").exists()


def test_the_refusal_names_at_most_five_branches(tmp_path, capsys):
    target = _repo(tmp_path, "b0")
    for index in range(1, 8):
        _git(target, "branch", f"b{index}")
    with pytest.raises(SystemExit):
        lean.init_command(_ns(target, yes=True))
    err = capsys.readouterr().err
    assert sum(f"b{index}" in err for index in range(8)) == 5


def test_branch_flag_overrides_an_unguessable_repository(tmp_path):
    target = _repo(tmp_path, "alpha")
    _git(target, "branch", "beta")
    assert lean.init_command(_ns(target, yes=True, branch="beta")) == 0
    assert _read(target)["integrationBranch"] == "beta"


def test_interactive_init_offers_the_guess_instead_of_refusing(tmp_path, monkeypatch):
    target = _repo(tmp_path, "alpha")
    _git(target, "branch", "beta")
    prompts: list[str] = []

    def fake_input(prompt: str = "") -> str:
        prompts.append(prompt)
        return ""

    monkeypatch.setattr("builtins.input", fake_input)
    assert lean.init_command(_ns(target)) == 0
    assert any("Integration branch [main]" in prompt for prompt in prompts)


def test_a_directory_that_is_not_a_repository_keeps_main(tmp_path):
    target = tmp_path / "plain"
    target.mkdir()
    assert lean.init_command(_ns(target, yes=True)) == 0
    assert _read(target)["integrationBranch"] == "main"


# --- writing the config ---------------------------------------------------------------------


def _first_run(target: Path) -> None:
    assert lean.init_command(_ns(target, yes=True)) == 0


def test_init_leaves_a_draft_named_like_the_old_temp_file_alone(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    draft = target / ".tautline.json.tmp"
    draft.write_text("my draft\n", encoding="utf-8")
    _first_run(target)
    assert draft.read_text(encoding="utf-8") == "my draft\n"
    assert (target / ".tautline.json").is_file()


def test_force_keeps_a_private_config_private_and_keeps_a_copy(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    _first_run(target)
    config = target / ".tautline.json"
    data = json.loads(config.read_text(encoding="utf-8"))
    data["projectRules"] = ["one"]
    config.write_text(json.dumps(data), encoding="utf-8")
    config.chmod(0o600)
    assert lean.init_command(_ns(target, yes=True, force=True, rules=[])) == 0
    assert config.stat().st_mode & 0o777 == 0o600
    assert (target / ".tautline.json.before-tautline-init").is_file()


def test_force_writes_through_a_symlinked_config(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    real = tmp_path / "dotfiles" / "tautline.json"
    real.parent.mkdir()
    real.write_text(
        json.dumps({"schemaVersion": "lean-1", "project": {"name": "Old"}, "projectRules": ["x"]}),
        encoding="utf-8",
    )
    link = target / ".tautline.json"
    link.symlink_to(real)
    assert lean.init_command(_ns(target, yes=True, force=True, name="New", rules=[])) == 0
    assert link.is_symlink()
    assert json.loads(real.read_text(encoding="utf-8"))["project"]["name"] == "New"
    assert (target / ".tautline.json.before-tautline-init").is_file()


# --- --force repairs what the interview does not own ----------------------------------------

_BASE = {
    "schemaVersion": "lean-1",
    "project": {"name": "Shop", "repo": "example-org/storefront"},
    "integrationBranch": "main",
    "commands": {"test": "make test"},
    "security": {"secretScan": True},
}


def _seed(target: Path, extra: dict) -> bytes:
    cfg = json.loads(json.dumps(_BASE))
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key].update(value)
        else:
            cfg[key] = value
    (target / ".tautline.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return (target / ".tautline.json").read_bytes()


@pytest.mark.parametrize(
    "extra, gone",
    [
        ({"bogusKey": 1}, "bogusKey"),
        ({"review": {"focus": 5}}, "review"),
        ({"project": {"nickname": "x"}}, "project.nickname"),
        ({"commands": {"lint": 5}}, "commands.lint"),
    ],
)
def test_force_drops_only_the_carried_setting_that_does_not_validate(tmp_path, capsys, extra, gone):
    target = tmp_path / "proj"
    target.mkdir()
    before = _seed(target, extra)
    assert lean.init_command(_ns(target, yes=True, force=True)) == 0
    out = capsys.readouterr().out
    assert "not carried over from the previous config" in out and gone in out
    cfg = _read(target)
    assert lean.lean_config_errors(cfg) == []
    assert cfg["security"] == {"secretScan": True}
    assert cfg["project"]["name"] == "Shop"
    assert cfg["commands"]["test"] == "make test"
    copy = target / ".tautline.json.before-tautline-init"
    assert copy.read_bytes() == before


def test_the_note_says_why_a_setting_was_dropped(tmp_path, capsys):
    target = tmp_path / "proj"
    target.mkdir()
    _seed(target, {"bogusKey": 1})
    assert lean.init_command(_ns(target, yes=True, force=True)) == 0
    assert "unknown property" in capsys.readouterr().out


def test_an_error_in_what_the_user_answered_still_refuses(tmp_path, capsys):
    target = tmp_path / "proj"
    target.mkdir()
    before = _seed(target, {"bogusKey": 1})
    with pytest.raises(SystemExit) as excinfo:
        lean.init_command(_ns(target, yes=True, force=True, name="n" * 60))
    assert excinfo.value.code == 1
    assert (target / ".tautline.json").read_bytes() == before
    assert "nothing was written" in capsys.readouterr().err


# --- the printed validation command ---------------------------------------------------------


def test_the_validate_command_is_quoted_for_a_path_with_a_space(tmp_path, capsys):
    target = tmp_path / "my project"
    target.mkdir()
    assert lean.init_command(_ns(target, yes=True)) == 0
    line = next(
        entry for entry in capsys.readouterr().out.splitlines() if "validate anytime" in entry
    )
    words = shlex.split(line.split("with:", 1)[1])
    assert words[-1] == str(target.resolve() / ".tautline.json")
