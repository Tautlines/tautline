"""Nothing that ships to the public repository and the packages swears.

A prompt template once carried a verbatim chat quote with a swear word in it, and it would have
been copied into every user's scheduled task. The release leak scan looks for private names, not
for tone, so nothing stopped it. The words below are assembled from fragments so this file does
not match its own check.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

WORDS = (
    "f" + "uck",
    "bull" + "sh" + "it",
    "sh" + "it",
    "ass" + "hole",
    "god" + "damn",
)
# A word, or the start of one ("f...ing" counts); never a match inside a longer innocent word.
PATTERN = re.compile(r"(?<![A-Za-z])(?:" + "|".join(WORDS) + r")", re.I)


def _shipped_text_files(cli) -> list[tuple[str, str]]:
    try:
        pairs = cli.public_release_export_files(REPO_ROOT, include_untracked=True)
    except SystemExit as exc:  # not a git checkout (an unpacked source archive)
        pytest.skip(f"cannot list the export from this tree: {exc}")
    texts = []
    for source, rel in pairs:
        if source.is_symlink() or rel.suffix.lower() in cli.PUBLIC_RELEASE_BINARY_SUFFIXES:
            continue
        try:
            texts.append((rel.as_posix(), source.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue
    return texts


def test_the_pattern_finds_what_it_is_for_and_nothing_else():
    for word in WORDS:
        assert PATTERN.search(f"well, {word} happens"), word
        assert PATTERN.search(f"{word.upper()}!"), word
    for innocent in ("shift", "shipped", "unshipped", "assholder", "bash -c 'git push'"):
        assert not PATTERN.search(innocent), innocent


def test_nothing_that_ships_swears(cli):
    files = _shipped_text_files(cli)
    assert len(files) > 100, "the export listing came back nearly empty"
    found = []
    for rel, text in files:
        for number, line in enumerate(text.splitlines(), 1):
            if PATTERN.search(line):
                found.append(f"{rel}:{number}")
    assert not found, (
        "these lines would be published with a swear word in them; say the same thing plainly: "
        + ", ".join(found[:20])
    )
