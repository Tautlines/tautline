"""The guard reads an option cluster the way the real program does, letter by letter.

`bash`, `env`, `sudo`, `doas` and `timeout` all parse short options with getopt: in `-iu root`
the `i` is a boolean, the `u` takes a value, and because it is the last letter that value is the
next word. Reading `-iu` as one unknown boolean made `root` the command word, so the `gh` after it
was never looked at. The same holds for a lone `-` after `bash -c` (the end of options, so the
next word is the command string) and for `S` inside an `env` cluster (`env -vS '...'` splits the
string into a command line). Every shape below was checked against the real tool with an `echo`
payload where that tool is installed.

The allow table beside it is the half that keeps honest work moving: ordinary shapes a lane types
every day must not start failing because the guard reads clusters more closely.
"""

from __future__ import annotations

import pytest

from tautline_methodology import builder_guard as bg

DENIED_BEHIND_A_CLUSTER = (
    # A lone `-` (or `+`) ends the shell's options; the next word is the command string.
    "bash -c - 'gh issue create -t x'",
    "sh -c - 'gh issue create -t x'",
    "zsh -c - 'gh issue create -t x'",
    "bash -ce - 'gh issue create -t x'",
    "bash -c + 'gh issue create -t x'",
    # `S` inside an `env` cluster splits the string after it into a command line.
    "env -vS 'gh issue create -t x'",
    "env -iS 'gh issue create -t x'",
    "env -iS'gh issue create -t x'",
    "env -u FOO -vS 'gh issue create -t x'",
    "env --split 'gh issue create -t x'",
    # The last letter of a wrapper's cluster takes the next word as its value.
    "sudo -iu root gh issue create -t x",
    "sudo -Eu root gh issue create -t x",
    "env -iu FOO gh issue create -t x",
    "env -iC /tmp gh issue create -t x",
    "doas -nu root gh issue create -t x",
    "doas -a style gh issue create -t x",
    "env -a name gh issue create -t x",
    "env --u FOO -S 'gh issue create -t x'",
    "timeout -vs KILL 5 gh issue create -t x",
    "nice -n5 gh issue create -t x",
    # A value flag takes the next word whatever that word looks like, as getopt does. Leaving a
    # word that starts with `-` in place let it be read as a second value flag, which then took
    # `gh` as its value: `stdbuf -o -e echo HIT` really prints HIT.
    "stdbuf -o -e gh issue create -t x",
    "stdbuf -e -o gh issue create -t x",
    "stdbuf -i -o gh issue create -t x",
    "time -o -f gh issue create -t x",
    "env -u -u gh issue create -t x",
    "env -u -P gh issue create -t x",
    "env -iu -u gh issue create -t x",
    "sudo -u -u gh issue create -t x",
    "sudo -p -g gh issue create -t x",
    "nice -n -5 gh issue create -t x",
)

STILL_ALLOWED = (
    "gh pr view",
    'gh pr create -dt "title"',
    "gh api repos/example-org/storefront/pulls",
    "gh api -i repos/example-org/storefront/commits",
    "git push -u origin HEAD",
    "env FOO=1 gh pr view",
    "env -i gh pr view",
    "timeout 30 gh pr checks",
    "bash -lc 'gh pr view'",
    "sh -c 'git status'",
    "nice -n 5 git fetch",
    "sudo -n true",
    "sudo -iu root gh pr view",
    "env -iC /tmp gh pr view",
    "bash -c - 'gh pr view'",
    "env -vS 'gh pr view'",
    # `-S` after the command word belongs to that command, not to env.
    "env FOO=1 git log -S 'gh issue create'",
    # A value that starts with `-` is still only a value.
    "nice -n -5 git fetch",
    "stdbuf -o -e gh pr view",
    "env -u -i gh pr view",
)


@pytest.mark.parametrize("command", DENIED_BEHIND_A_CLUSTER)
def test_a_denied_command_behind_an_option_cluster_is_denied(command):
    decision = bg.decide(command, builder=True)
    assert not decision.allowed, command
    assert "gh issue create" in decision.matched


@pytest.mark.parametrize("command", DENIED_BEHIND_A_CLUSTER)
def test_a_human_is_still_allowed_every_cluster_shape(command):
    assert bg.decide(command, builder=False).allowed


@pytest.mark.parametrize("command", STILL_ALLOWED)
def test_ordinary_shapes_stay_allowed_for_a_builder(command):
    decision = bg.decide(command, builder=True)
    assert decision.allowed, (command, decision.reason)
