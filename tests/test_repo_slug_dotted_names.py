"""A repository's name may contain a dot, and a remote URL may end in a slash.

`normalize_repo_slug` read `socketio/socket.io` as no repository at all, because its pattern
stopped the name at the first dot. The adapter's repository check then had nothing to compare,
and a project whose repository name has a dot could not be matched to its own checkout.
`gitutil.infer_repo_slug` had the same pattern and is covered beside it in
tests/test_github_cache_permissions_and_slug.py.
"""

from __future__ import annotations

import pytest

from tautline_methodology import util


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://github.com/socketio/socket.io.git", "socketio/socket.io"),
        ("git@github.com:vuejs/vue.js", "vuejs/vue.js"),
        ("https://github.com/Example-Org/Storefront/", "example-org/storefront"),
        ("https://gitlab.com/group/my.project.git", "group/my.project"),
        ("example-org/some.repo", "example-org/some.repo"),
        # Unchanged: plain names, with and without the suffix.
        ("https://github.com/example-org/storefront.git", "example-org/storefront"),
        ("git@github.com:example-org/storefront", "example-org/storefront"),
        ("example-org/storefront", "example-org/storefront"),
    ],
)
def test_a_repository_name_may_contain_a_dot_or_end_in_a_slash(value, expected):
    assert util.normalize_repo_slug(value) == expected


@pytest.mark.parametrize("value", ["", "   ", "<owner>/<repo>", "not a slug", "justonename"])
def test_what_is_not_a_repository_is_still_refused(value):
    assert util.normalize_repo_slug(value) is None


@pytest.mark.parametrize(
    ("remote", "expected"),
    [
        ("https://github.com/socketio/socket.io.git", "socketio/socket.io"),
        ("git@github.com:vuejs/vue.js", "vuejs/vue.js"),
        ("https://github.com/example-org/storefront/", "example-org/storefront"),
        ("https://github.com/example-org/storefront.git", "example-org/storefront"),
    ],
)
def test_init_reads_a_dotted_repository_name_from_the_remote(tmp_path, remote, expected):
    """`tautline init` has its own copy of the pattern, used to prefill the repository."""
    import subprocess

    from tautline_methodology import lean

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", remote], check=True)
    assert lean._default_repo(tmp_path, None) == expected
