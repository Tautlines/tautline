"""Private names a shipped file must not contain, read from where they legitimately live.

Several tests assert that something public (a skill, the design standards) names no private
product. They used to hold the private names as string literals, and a test file ships too: the
check published exactly what it was written to keep out. A list of private names cannot live in a
file that ships, however it is spelled; earlier attempts at splitting, hashing and configuration
lookup are recorded beside `tests/test_public_boundary_scan.py` in the export exclusion list.

So the names are read at run time from the two places that hold them for their own reasons, and
neither place ships:

  * the organisation's own builder-guard rules (`builder_guard.OPERATOR_RULES_FILE`), tracked in
    the private checkout: its repositories, their bare names, protected branches and workflows;
  * the release leak scan's denylist, on a machine that has it (the environment variable the scan
    reads, or the conventional untracked file).

In a public checkout neither exists, there is nothing private to look for, and the helpers answer
"no". A failure message never repeats a name: where a match was found is enough to fix it, and the
denylist's values must not reach a terminal or a CI log.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

from tautline_methodology import builder_guard, public_release

#: Where the release leak scan's denylist conventionally lives on a release machine.
DENYLIST_FILE = Path.home() / ".config" / "minervit" / "public-release-private-terms.txt"
DENYLIST_ENVS = ("TAUTLINE_PUBLIC_RELEASE_PRIVATE_TERMS", "MINERVIT_PUBLIC_RELEASE_PRIVATE_TERMS")
#: Shorter than this, a name is an ordinary word (`main`, `prod`, `api`), not an identifier.
MIN_NAME_LENGTH = 5


def operator_rule_names() -> list[str]:
    """Repositories, bare repository names, branches and workflows from the guard's rules file."""
    rules = builder_guard.load_operator_rules()
    names: set[str] = set()
    releases = rules.protected_releases if isinstance(rules.protected_releases, Mapping) else {}
    for slug, (branches, workflows) in releases.items():
        names.update((slug, *branches, *workflows))
    for slug, workflows in rules.workflow_dispatch.items():
        names.update((slug, *workflows))
    # Prose says "the storefront's nightly run", not the full `owner/name`.
    names.update(name.split("/", 1)[1] for name in list(names) if "/" in name)
    return sorted(name for name in names if len(name) >= MIN_NAME_LENGTH)


def denylist_names() -> list[str]:
    """The release leak scan's terms, when this machine has them; otherwise nothing."""
    env_value = next((os.environ[name] for name in DENYLIST_ENVS if os.environ.get(name, "").strip()), "")
    terms_file = DENYLIST_FILE if DENYLIST_FILE.is_file() else None
    try:
        terms = public_release.configured_private_terms(env_value=env_value, private_terms_file=terms_file)
    except SystemExit:
        return []
    return sorted({term for term in terms if len(term) >= 4})


@lru_cache(maxsize=1)
def _pattern() -> re.Pattern[str] | None:
    names = sorted(set(operator_rule_names()) | set(denylist_names()), key=len, reverse=True)
    if not names:
        return None
    return re.compile(
        "|".join(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])" for name in names),
        re.IGNORECASE,
    )


def have_private_names() -> bool:
    """Is there anything private to look for in this checkout, on this machine?"""
    return _pattern() is not None


def private_name_lines(text: str) -> list[int]:
    """The 1-based numbers of the lines of `text` that contain a private name."""
    pattern = _pattern()
    if pattern is None:
        return []
    return [number for number, line in enumerate(text.splitlines(), 1) if pattern.search(line)]


def names_something_private(text: str) -> bool:
    return bool(private_name_lines(text))
