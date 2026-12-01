"""The builder-lane GitHub guard: `tautline board|issue|debt` is the ONLY route to issues and the
project board for a BUILD AGENT, and no route at all is taken away from a HUMAN.

WHY THIS EXISTS. A raw `gh api graphql ... updateProjectV2Field` once rebuilt a project's whole
Status option set and orphaned every card on the board. The board is a stakeholder surface: the
damage is not a bad row, it is a director opening the board and finding the work gone. The verbs
(`builder_github`) put a narrow, reviewed, attributed path in front of every board and issue write;
this module is what makes that path the only one an agent can take, instead of the one it is asked
politely to prefer.

WHO IT BINDS, AND WHO IT MUST NOT. `builder.builder_role_active()` is the ONE role predicate in the
framework, and its default is HUMAN. The product director working in the product repo and the
operator on their own machine must see zero new friction -- not a prompt, not a slower `gh`, not a
line of output. So `decide(..., builder=False)` is unconditionally `allowed`, before any parsing
happens, and the test file's load-bearing case is the human one: every command the builder case
denies must come back allowed for a human, including the graphql call from the incident above.

HOW IT DECIDES. An ALLOW-LIST over `gh` subcommands, never a deny-list. The guard this replaces was
a deny-list, and `gh project` -- a verb GitHub shipped after it was written -- walked straight
through. An unknown verb is therefore denied by default; the cost of that is a builder lane that
has to ask for a new verb, which is a conversation, whereas the cost of the other direction is an
orphaned board.

Several subcommands carry a SECOND rule, because the subcommand itself is too coarse. The
authority for each is the constant named beside it, and `tests/test_builder_guard.py` derives this
table from those constants so the prose cannot drift away from the code:

  | subcommand  | rule                                | why the whole verb is not enough          |
  |-------------|-------------------------------------|-------------------------------------------|
  | `gh api`    | GET, read endpoints only            | the universal escape hatch; graphql never |
  | `gh search` | ALLOWED_GH_SEARCH_TARGETS           | `gh search issues` reaches issues         |
  | `gh repo`   | ALLOWED_GH_REPO_ACTIONS             | `delete`/`edit`/`rename`/`archive` do not |
  |             |                                     | come back, and `edit` reaches branch      |
  |             |                                     | protection -- the control fencing the     |
  |             |                                     | App's Contents write permission           |
  | `gh workflow`| ALLOWED_GH_WORKFLOW_ACTIONS, plus  | `enable`/`disable` change what CI does;   |
  |             | the dispatches named in             | `run` of any other workflow may deploy or |
  |             | ALLOWED_GH_WORKFLOW_DISPATCH        | spend CI nobody asked for                 |
  |             | (_dispatch_target)                  |                                           |
  | `gh run`    | ALLOWED_GH_RUN_ACTIONS, plus        | `delete` removes the logs a human was     |
  |             | `rerun --failed` (_gh_run_allowed)  | about to read; `cancel` stops CI somebody |
  |             |                                     | is waiting on; a bare `rerun` or `--job`  |
  |             |                                     | re-runs jobs that already passed          |
  | `gh auth`   | ALLOWED_GH_AUTH_ACTIONS             | `token` prints the operator's credential, |
  |             |                                     | `refresh -s project` re-scopes it to      |
  |             |                                     | write the board, `logout` destroys it     |
  | `gh pr`     | every action, minus the flags in    | a pull request IS a board item, so        |
  |             | _GH_PR_DENIED_FLAGS                 | `--add-project` is a board write          |

`gh release` is in no list at all: builders do not cut releases.

PROTECTED RELEASE BRANCHES. A second rule on top of the allow-lists, with its own reason
("<branch> is production with real users; a human decides every release. Ask the operator."). It
belongs to the REPOSITORY a command acts on -- found from the directory it runs in (following a
literal `cd`, `git -C`, `--git-dir`, `GIT_DIR=`, `-R`, `GH_REPO=`) by asking git for its remotes --
never to whatever adapter a checkout's branch happens to carry. A repository whose remote is in
`BUILTIN_PROTECTED_RELEASES` is protected however it is configured; its `.tautline.json`
(`release.protectedBranches`, `release.workflows`) can only add, and an adapter that cannot be
read fails closed. The framework ships no entry in that table: an organisation's own entries, and
the one workflow dispatch its lanes may press, come from `OPERATOR_RULES_FILE`, a file beside this
module in the organisation's private checkout that the public export never carries (see "an
organisation's own rules"). A builder lane may not push to a protected branch in any spelling
(explicit refspec, `--delete`, `--all`/`--mirror`, `:` matching, a glob, an alias for `push`, or
implicitly through the current branch, its upstream, `push.default` or `remote.*.push`); dispatch,
enable, disable or re-run a release workflow or a run on that branch; approve a deployment or
change environments, rulesets or branch protection through `gh api`; or merge a pull request whose
base is protected. The shapes the text cannot settle are LOOKED UP (`ReleaseFacts`), within a time
budget below the hook's timeout, and a lookup that fails denies. This is why the 2026-10-01
`gh run rerun <id> --failed` allowance survives in a protected repository only for a run the guard
resolved as not a release. An unprotected repository costs a push, merge or rerun two local git
reads and no GitHub lookup. See the "protected release branches" section.

WHERE IT RUNS. Two surfaces, one predicate:
  * `tautline builder-guard --hook` -- a Claude Code PreToolUse hook (matcher "Bash"). Exit 2 with
    the reason on stderr is the block, and the JSON deny object goes to stdout as well, so the
    decision lands whichever channel the harness reads. The shipped hook command CAPTURES both
    streams and replays them only after `builder-guard --help` has confirmed the 2 is a deny
    rather than an older CLI's argparse "invalid choice" -- otherwise a human on a CLI one release
    behind gets argparse noise on every Bash call -- and only when the guard wrote its deny object:
    a 2 with nothing on stdout came from somewhere else (dash exits 2 when it cannot create the
    temp file the stderr goes to), and must never block a human.
  * `tautline builder-guard --argv` behind generated `gh` and `git` shims (`--shim-dir`) -- the same
    decision for Codex and any other lane whose harness has no hook contract.

WHERE IT LOOKS. Not only at the top level. A denied command is found inside `bash -c '...'`, a
herestring (`bash <<< '...'`), `env -S '...'`, a `find ... -exec` command, a `printf`/`echo` LITERAL
piped into `sh`, a loop body, a command substitution, behind a leading redirection
(`2>/dev/null gh ...`) and behind `xargs`/`command`/`timeout`/`env`.

WHAT IT DOES NOT CLAIM. This is a guard rail, not a sandbox, and saying so is part of the control
paying its rent -- a control believed to be airtight is worse than one whose edges are written
down. The edges, named precisely:

  * A command word that only exists at run time (`GH=gh; $GH issue create`) is not recognised as
    `gh` at the hook.
  * A non-`gh` HTTP client is denied ONLY when the command TEXT contains `api.github.com` or
    `github.com/graphql`. That is a string match, not an understanding of the program: a
    `python -c` that assembles the host from two variables is not caught.
  * For a protected release branch: a push inside a script, `make` or `npm run` is not read at the
    hook; the `git` and `gh` PATH shims see it on lanes that put the shim dir on PATH. Lookups are
    made before the command runs, so a line that moves to a directory the guard cannot read, or
    changes the branch or push configuration first (`cd "$X" && git push`,
    `git checkout shop-prod && git push`), must name its destination. GitHub-side branch
    protection is the layer that holds against evasion, as for the board.
  * A payload this module cannot see as literal text is not caught: `python gen.py | sh`, a script
    written to a file and then run, a here-DOC body (as opposed to a here-STRING). That shape is deliberate
evasion rather than habit, and the threat this guard is sized for is habit: an agent reaching for
`gh issue` because that is what it has always typed. Two things narrow the gap anyway -- the PATH
shim catches the resolved binary however the command word was spelled, and `builder_github`'s own
verbs are where a lane's attention is pointed. An agent determined to get out has easier routes
than this one (its own HTTP client, for a start), and chasing them here would cost humans
precision the guard has no budget to spend.

Import rule, inherited from `builder`: nothing here imports `cli` at module scope. The event-log
write and the report reader import it lazily, so `cli` can import this module for its registrar.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Iterable, Mapping, Protocol, Sequence

from tautline_methodology.builder import builder_role_active

# --------------------------------------------------------------------------------- the vocabulary

#: Named verbs, not a vague prohibition. An agent that is told "denied" and not told WHERE the door
#: is will try the next spelling; this sentence is the door.
REASON_PREFIX = (
    "Builder lanes reach issues and the board only through `tautline board|issue|debt` "
    "(see `tautline issue --help`). Denied: "
)
#: Hook reasons are fed back to a model verbatim; a reason that runs to a page buries its own point.
REASON_MAX_CHARS = 300
MATCHED_MAX_CHARS = 160
#: What the ledger keeps of the offending command. Bounded so one denial cannot fill the log.
EVENT_COMMAND_MAX_CHARS = 500

DENIAL_EVENT = "builder_guard_denied"
DENIAL_EVENT_NAME = "builder-guard.denied"
REPORT_LIMIT = 20

#: The `gh` subcommands a builder lane may reach: pull requests, CI, auth and READS of the repo.
#: `issue`, `project`, `label`, `milestone`, `gist` and everything unknown are denied by omission.
#:
#: `release` was here and is gone: builders never cut releases. Cutting one is a stakeholder-facing
#: act with its own verb (`tautline cut-release`) and its own human, and `gh release create` on a
#: builder lane is either a mistake or an escape hatch around that -- neither of which is worth the
#: subcommand. `gh release delete` in the same allow-list would have let a lane remove a published
#: artifact, which is the `updateProjectV2Field` defect with a wider blast radius.
ALLOWED_GH_SUBCOMMANDS = frozenset({"pr", "run", "workflow", "auth", "repo", "status", "search"})
#: `gh search issues` reaches issues; `gh search prs` does not.
ALLOWED_GH_SEARCH_TARGETS = frozenset({"prs"})
#: `gh repo` is a subcommand with a destructive half. A lane needs to LOOK at the repository and to
#: get a copy of it; it never needs to delete, rename, archive, transfer, sync or re-settings one.
#: `gh repo delete o/r --yes` is not recoverable by the operator who notices it, and `gh repo edit`
#: reaches branch protection -- the control that the residual Contents write permission is fenced
#: by (see docs/builder-lanes.md), so a lane able to edit it could unfence itself.
ALLOWED_GH_REPO_ACTIONS = frozenset({"view", "clone"})
#: `gh workflow run|enable|disable` changes what CI does; a lane only ever needs to look.
ALLOWED_GH_WORKFLOW_ACTIONS = frozenset({"view", "list"})
#: `run` is not in that set; `_dispatch_target` admits exactly the dispatches named in
#: ALLOWED_GH_WORKFLOW_DISPATCH, keyed by the repository as `owner/name`. Operator decision
#: 2026-11-04: one product's diagnostic suite had gone months without anyone looking at it, so an
#: AI now presses its dispatch button and owns the run -- polls it, reads the results, fixes the
#: reds and re-runs them on its fix branch. Nothing else may be dispatched. The repository must be
#: named with `-R` on the command itself, so the rule never depends on which checkout the lane
#: happens to run in. The release rule still applies on top: a dispatch whose ref or inputs name a
#: protected branch is denied.
#:
#: The table itself names repositories, so the framework ships it empty and an organisation's
#: entries come from OPERATOR_RULES_FILE; it is bound in "an organisation's own rules" below.
#:
#: The refs a dispatch may run on: main (also gh's default when `--ref` is absent) and lane
#: branches. An allow-list, not the release rule alone, because the release rule reads a
#: project's adapter from the checkout the hook runs in, and the dispatch names its repository
#: with `-R`: a product's promotion refs can live in its adapter alone, so a lane in another
#: checkout, or on an older adapter, would not see them (adversarial review, 2026-11-04).
_DISPATCH_REF_RE = re.compile(r"(?:refs/heads/)?(?:main|(?:fix|work)/[A-Za-z0-9._/-]+)")
#: The ref a dispatch with no `--ref` runs on: gh sends the repository's default branch, which is
#: `main` for every repository ALLOWED_GH_WORKFLOW_DISPATCH names. The release rule judges that
#: ref, so leaving `--ref` off cannot slip past a rule that protects the default branch.
_DISPATCH_DEFAULT_REF = "main"
#: `gh workflow run` flags, read the way `gh`'s flag parser (pflag) reads them; every one takes a
#: value. Anything else -- `--json`, which reads the inputs from stdin, above all -- is an argument
#: shape the rule has not understood, and is denied.
#: The words an allowance that widens a verb will read, and nothing else. The tokenizer drops
#: quoting, so a word carrying shell syntax the guard does not expand -- a brace list `{a,b}`, a
#: glob `*`/`?`/`[`, a tilde, zsh's leading `=` -- can arrive at `gh` as SEVERAL words: `--ref
#: {shop-prod,promote-shop.yml,-R}` is one word here and three flags and a workflow there.
#: An allowance therefore admits only words made of these characters, which no shell expands.
#: (Adversarial review of the dispatch allowance, 2026-11-04; the rerun allowance had the same gap.)
_LITERAL_WORD_RE = re.compile(r"[A-Za-z0-9._/,-][A-Za-z0-9._/,=-]*")
_GH_WORKFLOW_RUN_VALUE_FLAGS: Mapping[str, str] = MappingProxyType(
    {
        "-R": "repo",
        "--repo": "repo",
        "-r": "ref",
        "--ref": "ref",
        "-f": "raw-field",
        "--raw-field": "raw-field",
        "-F": "field",
        "--field": "field",
    }
)
#: `gh auth` was allow-listed whole, and the whole verb is three separate liberties. `gh auth
#: token` PRINTS the operator's credential to stdout, from where it reaches a log or a comment.
#: `gh auth refresh -s project` RE-SCOPES that credential to write the project board -- and the
#: App's Projects-read permission is not in that path at all, because `gh` authenticates as a
#: person, so this is the board write the App was supposed to make impossible. `gh auth logout`
#: destroys a login on the operator's own machine. `status` is the only one a lane needs.
ALLOWED_GH_AUTH_ACTIONS = frozenset({"status"})
#: `gh run` is how a lane reads its own CI, and three of its actions are not reads. `gh run delete`
#: removes a run and its logs -- the evidence a human was about to look at, and the one kind of
#: deletion nobody notices until they go looking. `cancel` stops a run somebody is waiting on.
#:
#: `rerun` is not in this set; `_gh_run_allowed` admits exactly ONE shape of it. Operator decision
#: 2026-10-01: a builder lane may re-run the FAILED jobs of a run (`gh run rerun <id> --failed`),
#: because a lane that sees a flaky red otherwise stalls waiting for a human to press the button.
#: `--failed` is the line because it only ever touches jobs that are already red, so it cannot
#: turn a passing job's verdict into anything. A bare `rerun` re-runs every job, the passing ones
#: included -- the dice-rolling case -- and `--job <id>` re-runs whichever job it names, which may
#: be a green one the guard cannot tell apart without a network read. Both stay denied.
ALLOWED_GH_RUN_ACTIONS = frozenset({"list", "view", "watch", "download"})
#: `gh run rerun` flags, read the way `gh`'s flag parser (pflag) reads them. Anything else --
#: `--job`/`-j` included -- is an argument shape the rule has not understood, and is denied.
_GH_RUN_RERUN_BOOL_FLAGS = frozenset({"--failed", "--debug", "-d"})
#: The only flags `gh` declares as booleans on the commands cobra routes THROUGH: help everywhere,
#: `--version` on the root alone. Every other flag is, to the router, one that takes a value.
_GH_ROUTING_BOOL_FLAGS = frozenset({"--help", "-h"})
_GH_ROOT_BOOL_FLAGS = _GH_ROUTING_BOOL_FLAGS | {"--version"}
_GH_RUN_RERUN_VALUE_FLAGS = frozenset({"-R", "--repo"})
#: The spellings Go's `strconv.ParseBool` reads as true -- what `--failed=<value>` accepts.
_GO_TRUE = frozenset({"1", "t", "T", "true", "TRUE", "True"})
_GO_FALSE = frozenset({"0", "f", "F", "false", "FALSE", "False"})

#: A pull request IS a board item, so `gh pr` -- the subcommand a lane uses constantly -- is too
#: coarse to be the unit of the decision. `--add-project` puts a PR on the project board, which is
#: the write this whole module exists to prevent, and milestones and labels are the same class:
#: stakeholder-visible fields somebody else curates.
#:
#: Denied on EVERY `gh pr` action, read ones included. A lane that wants PRs with a label can
#: filter them itself, and a per-action flag table would drift the first time `gh` moved a flag.
_GH_PR_DENIED_FLAGS = frozenset(
    {
        "--add-project",
        "--remove-project",
        "--project",
        "--milestone",
        "--add-label",
        "--remove-label",
        "--label",
    }
)
#: The SHORT spellings of the three above, denied only where they mean what they mean. `-m` on
#: `gh pr merge` is the MERGE-COMMIT strategy, not a milestone: denying it everywhere would break
#: an allowed verb on a spelling that means something else entirely.
_GH_PR_DENIED_SHORT_FLAGS = ("-p", "-m", "-l")
_GH_PR_FLAG_WRITING_ACTIONS = frozenset({"create", "edit"})

#: `gh api` is NOT in the subcommand allow-list -- it is the universal escape hatch, so it gets its
#: own read-only allow-list: these top-level endpoints, these repo sections, GET only.
GH_API_READ_ROOTS = frozenset({"rate_limit", "user"})
GH_API_READ_REPO_SECTIONS = frozenset(
    {"pulls", "commits", "actions", "check-runs", "branches", "contents"}
)

#: Any HTTP client naming one of these is reaching the API directly, whatever it is called.
GITHUB_ENDPOINT_MARKERS = ("api.github.com", "github.com/graphql")

_NET_TOOLS = frozenset({"curl", "wget", "http", "https", "xh", "httpie", "aria2c", "lwp-request"})
_SCRIPT_RUNNERS = ("python", "node", "ruby", "perl", "php", "deno", "bun", "irb", "osascript")
_SHELL_RUNNERS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "fish", "eval"})

#: Wrappers that stand in FRONT of the real command word. Unwrapped so `command gh`, `env ... gh`,
#: `xargs gh` and `timeout 30 gh` are all just `gh`.
_WRAPPERS = frozenset(
    {
        "command",
        "builtin",
        "exec",
        "nohup",
        "time",
        "sudo",
        "doas",
        "env",
        "nice",
        "stdbuf",
        "timeout",
        "xargs",
        "setsid",
        "caffeinate",
    }
)
#: Wrappers that supply the command's ARGUMENTS from somewhere this module cannot read. `echo
#: "issue create" | xargs gh` runs `gh issue create` while leaving the guard holding one token, so
#: a bare `gh` behind one of these is unknown rather than harmless -- the same fact as a command
#: substitution, and it fails closed the same way.
_ARG_FEEDING_WRAPPERS = frozenset({"xargs"})
#: The flags EACH wrapper reads a value for as the next word. Every other flag is a boolean of that
#: wrapper, so the word after it is the command. One table shared by all of them once read `-i`
#: the way xargs reads `-I` for `env`, `sudo` and `caffeinate` too, where it is a boolean, and
#: `env -i gh issue create` lost its `gh` as the flag's "value". A short cluster is read letter by
#: letter (`_cluster_value_letter`): `sudo -iu root` is `-i -u root`. A letter missing here reads
#: as a boolean and its value as the command word, so a value flag any version has belongs here.
_WRAPPER_VALUE_FLAGS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "exec": frozenset({"-a"}),
        "time": frozenset({"-o", "-f", "--output", "--format"}),
        "sudo": frozenset(
            {"-a", "-C", "-c", "-D", "-g", "-p", "-R", "-r", "-T", "-t", "-U", "-u",
             "--auth-type", "--close-from", "--login-class", "--chdir", "--group", "--host",
             "--prompt", "--chroot", "--role", "--command-timeout", "--type", "--other-user",
             "--user"}
        ),
        "doas": frozenset({"-a", "-C", "-u"}),
        "env": frozenset({"-a", "-u", "-C", "-P", "-L", "-U", "--argv0", "--unset", "--chdir"}),
        "nice": frozenset({"-n", "--adjustment"}),
        "stdbuf": frozenset({"-i", "-o", "-e", "--input", "--output", "--error"}),
        "timeout": frozenset({"-s", "-k", "--signal", "--kill-after"}),
        "xargs": frozenset(
            {"-a", "-d", "-E", "-I", "-J", "-L", "-n", "-P", "-R", "-S", "-s", "--arg-file",
             "--delimiter", "--max-args", "--max-chars", "--max-procs", "--process-slot-var"}
        ),
        "caffeinate": frozenset({"-t", "-w"}),
    }
)
_TIMED_WRAPPERS = frozenset({"timeout", "nice", "caffeinate"})

#: `env -S "gh issue create"` splits a STRING into a command line and runs it -- `-c` under another
#: name, and the first read of it saw one long word that was not `gh`.
_ENV_SPLIT_FLAGS = ("--split-string", "-S")
#: `find . -exec gh issue create \;` runs a command word the segment's head is not.
_FIND_EXEC_FLAGS = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
#: A herestring is a payload in different punctuation: `bash <<< "gh issue create"`.
_HERESTRING = "<<<"
#: `printf 'gh issue create\n' | sh` is the payload arriving through stdin. Only a LITERAL is read
#: -- see `_segment_denial` for exactly how far this goes and where it stops.
_LITERAL_PRINTERS = frozenset({"echo", "printf"})

#: Shell keywords that sit where a command word would, and mean nothing on their own. Without
#: these, `for i in 1 2; do gh issue close $i; done` reads as a segment whose command is `do` --
#: the loop body's real command word is one token further in, and the guard waved it through.
_SHELL_KEYWORDS = frozenset(
    {"do", "done", "then", "else", "elif", "fi", "if", "while", "until", "for", "case", "esac",
     "in", "select", "function", "{", "}", "!", "coproc"}
)

_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
#: A token the tokenizer emitted for a REDIRECTION OPERATOR, optionally with its file-descriptor
#: prefix (`2>`, `2>&`). Word tokens can never match: the tokenizer splits at these characters, so
#: no ordinary argument reaches this regex.
_REDIRECT_RE = re.compile(r"^\d*(?:&>>|&>|>>|>&|>\||<<<|<<-|<<|<&|<>|<|>)$")
_DURATION_RE = re.compile(r"^[0-9]+(\.[0-9]+)?[smhd]?$")
_API_HOST_RE = re.compile(r"^(?:https?://)?api\.github\.com/?", re.IGNORECASE)

#: `gh api` flags that consume the following token. Anything not listed is treated as a bare flag,
#: which at worst makes the guard read one extra token as the endpoint -- the conservative miss.
_GH_API_VALUE_FLAGS = frozenset(
    {"-H", "--header", "-X", "--method", "-f", "--field", "-F", "--raw-field", "--input",
     "-q", "--jq", "-t", "--template", "--cache", "--hostname", "-p", "--preview"}
)
#: Flags that make a `gh api` call a WRITE, whatever the endpoint says.
_GH_API_WRITE_FLAGS = frozenset({"-f", "--field", "-F", "--raw-field", "--input"})
#: `gh api`'s one-letter flags, for reading a CLUSTER the way gh's flag parser (pflag) does:
#: `-iXDELETE` is `--include --method DELETE`, and `-ifref=x` is `--include --raw-field ref=x`.
#: A boolean letter lets the walk go on to the next letter; a value letter takes the rest of the
#: word, or the next word when nothing is left, as its value. Any other letter is a shape the
#: guard has not understood, and denies.
_GH_API_BOOL_SHORTHANDS = frozenset("ih")
_GH_API_VALUE_SHORTHANDS = frozenset("XfFHqtp")

MAX_RECURSION = 4


@dataclass(frozen=True)
class Decision:
    """What the guard decided, and the exact fragment it decided on.

    `matched` is kept separate from `reason` because the ledger stores it as its own field: a
    report that says WHICH command shape keeps being attempted is the evidence this control has to
    produce to keep paying rent, and digging it back out of a prose sentence is not evidence.
    """

    allowed: bool
    reason: str = ""
    matched: str = ""
    #: The denial protects a release branch (see `ReleaseRules`) rather than the board.
    release: bool = False


def _deny(matched: str, prefix: str = REASON_PREFIX, *, release: bool = False) -> Decision:
    fragment = " ".join(str(matched).split())
    if len(fragment) > MATCHED_MAX_CHARS:
        fragment = fragment[: MATCHED_MAX_CHARS - 3].rstrip() + "..."
    return Decision(False, (prefix + fragment)[:REASON_MAX_CHARS], fragment, release)


ALLOWED = Decision(True)


# ------------------------------------------------------------------------------------ tokenization


@dataclass(frozen=True)
class Segment:
    """One command position in the shell text.

    `substituted` marks a segment whose remaining arguments were eaten by a command substitution --
    `gh $(echo issue) create` leaves the tokens `["gh"]` and nothing else this module can read. That
    is NOT the same fact as a bare `gh`, and conflating the two let a `gh` with unknowable
    arguments read as a harmless help invocation.
    """

    tokens: list[str]
    substituted: bool = False
    #: This segment's stdout goes to the NEXT segment. `printf 'gh issue create' | sh` runs the
    #: text on the left, so the two segments are one invocation; `printf ... ; sh` and
    #: `printf ... || sh` are two, and reading a payload out of those would deny a lane for
    #: printing a sentence that merely mentions a verb.
    piped: bool = False


class _Scanner:
    """Accumulates tokens into segments, marking the ones a substitution truncated."""

    def __init__(self) -> None:
        self.segments: list[Segment] = []
        self.tokens: list[str] = []
        self._buf: list[str] = []
        self._started = False

    def put(self, text: str) -> None:
        self._buf.append(text)
        self._started = True

    def end_token(self) -> None:
        if self._started:
            self.tokens.append("".join(self._buf))
        self._buf = []
        self._started = False

    def end_segment(self, *, substituted: bool = False, piped: bool = False) -> None:
        self.end_token()
        if self.tokens:
            self.segments.append(Segment(self.tokens, substituted, piped))
        self.tokens = []

    def split_before_operator(self) -> str:
        """End the pending word at a redirection operator, returning its file-descriptor prefix.

        `2>file` is one string of characters and three shell things: the fd `2`, the operator `>`
        and the target `file`. An all-digit pending word is that fd and belongs to the operator
        token; anything else is a word of its own (`log2>x` redirects a command called `log2`).
        """
        pending = "".join(self._buf)
        if self._started and pending.isdigit():
            self._buf = []
            self._started = False
            return pending
        self.end_token()
        return ""


def tokenize(command: str) -> list[Segment] | None:
    """Split shell text into command segments, or None when it cannot be parsed.

    Conservative by construction, and only in one direction: EVERY control operator starts a new
    segment, so a `gh` hidden behind `&&`, `|`, `;`, a newline, a subshell, `$(...)` or backticks
    still lands in the first position of a segment of its own. Quoted text is consumed as literal
    token content, which is why `echo "gh issue create"` is not a `gh` invocation -- and why a
    command substitution INSIDE double quotes still breaks the segment, because the shell would
    still run it.

    Redirection operators (`<`, `>`, `>>`, `2>`, `2>&`, `&>`, `<<<`) are OPERATORS here too, each
    emitted as a token of its own, so `effective_tokens` can step over a leading one the way the
    shell does and `_shell_payloads` can read a herestring's payload.

    None (unparseable -- an unterminated quote) is a DENY for builders and a no-op for humans; see
    `decide`. Guessing at broken shell is the one place where being clever is being wrong.
    """
    scan = _Scanner()
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if ch == "\\":
            if i + 1 < n:
                scan.put(command[i + 1])
                i += 2
            else:
                i += 1
            continue
        if ch == "'":
            close = command.find("'", i + 1)
            if close < 0:
                return None
            scan.put(command[i + 1 : close])
            i = close + 1
            continue
        if ch == '"':
            i += 1
            closed = False
            while i < n:
                c = command[i]
                if c == "\\" and i + 1 < n:
                    scan.put(command[i + 1])
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    closed = True
                    break
                if c == "`":
                    scan.end_segment(substituted=True)
                    i += 1
                    continue
                if c == "$" and command[i + 1 : i + 2] == "(":
                    scan.end_segment(substituted=True)
                    i += 2
                    continue
                scan.put(c)
                i += 1
            if not closed:
                return None
            scan.put("")  # an empty quoted word is still a word
            continue
        if ch == "`":
            scan.end_segment(substituted=True)
            i += 1
            continue
        if ch in "()":
            scan.end_segment(substituted=ch == "(")
            i += 1
            continue
        if ch == "$" and command[i + 1 : i + 2] == "(":
            scan.end_segment(substituted=True)
            i += 2
            continue
        if ch in "<>" or (ch == "&" and command[i + 1 : i + 2] == ">"):
            # A REDIRECTION OPERATOR, and it is an operator rather than word characters. The shell
            # steps over a leading redirection to find the command word, so `2>/dev/null gh issue
            # create` IS `gh issue create`; a tokenizer that read `2>/dev/null` as the segment's
            # head token found a word that was not `gh` and allowed the whole line. Splitting here
            # rather than stripping later is what keeps `2>/dev/nullgh` from being reassembled into
            # a `gh`: the target word is `/dev/nullgh`, exactly as the shell reads it.
            fd = scan.split_before_operator()
            operator = ch
            i += 1
            if ch == "&":
                operator += ">"  # `&>` -- the peek above already proved this character
                i += 1
                if command[i : i + 1] == ">":
                    operator += ">"
                    i += 1
            elif ch == ">":
                if command[i : i + 1] in (">", "&", "|"):
                    operator += command[i]
                    i += 1
            else:  # "<"
                if command[i : i + 1] in ("<", "&", ">"):
                    operator += command[i]
                    i += 1
                    if operator == "<<" and command[i : i + 1] in ("<", "-"):
                        operator += command[i]
                        i += 1
            scan.put(fd + operator)
            scan.end_token()
            continue
        if ch in ";&|\n\r":
            # A single `|` PIPES this segment into the next; `||` is a logical OR and pipes
            # nothing. The distinction is what keeps `echo 'gh issue create' || sh` allowed.
            scan.end_segment(piped=ch == "|" and command[i + 1 : i + 2] != "|")
            i += 1
            continue
        if ch.isspace():
            scan.end_token()
            i += 1
            continue
        scan.put(ch)
        i += 1
    scan.end_segment()
    return scan.segments


def _basename(token: str) -> str:
    return token.rsplit("/", 1)[-1]


def _is_redirection(token: str) -> bool:
    return bool(_REDIRECT_RE.match(token))


def _drop_redirection(rest: list[str]) -> list[str]:
    """Drop a redirection operator AND its target word -- the shell consumes both before the
    command word, so leaving the target behind would make `/dev/null` read as a command."""
    return rest[2:] if len(rest) > 1 else []


def effective_tokens(tokens: Sequence[str]) -> list[str]:
    """Strip shell keywords, inline assignments, redirections and wrapper commands so the head
    token is the REAL command word.

    `GH_TOKEN=x env -u FOO command gh issue create`, `do gh issue create` (a loop body),
    `2>/dev/null gh issue create` and `gh issue create` are the same invocation, and a guard that
    only recognised the last would be an inconvenience rather than a control.
    """
    return _unwrap(tokens)[0]


def _unwrap(tokens: Sequence[str]) -> tuple[list[str], bool]:
    """`effective_tokens`, plus whether an ARG-FEEDING wrapper was one of the ones removed.

    The second half is a fact the head token cannot carry: `xargs gh` and `gh` are the same one
    token, and only one of them is an invocation whose arguments the guard has read.
    """
    rest = list(tokens)
    arg_fed = False
    for _ in range(8):
        while rest and (
            _ASSIGNMENT_RE.match(rest[0]) or rest[0] in _SHELL_KEYWORDS or _is_redirection(rest[0])
        ):
            rest = _drop_redirection(rest) if _is_redirection(rest[0]) else rest[1:]
        if not rest:
            return [], arg_fed
        wrapper = _basename(rest[0])
        if wrapper not in _WRAPPERS:
            return rest, arg_fed
        arg_fed = arg_fed or wrapper in _ARG_FEEDING_WRAPPERS
        rest = rest[1:]
        while rest:
            token = rest[0]
            if _ASSIGNMENT_RE.match(token) or token in _SHELL_KEYWORDS:
                rest = rest[1:]
                continue
            if _is_redirection(token):
                rest = _drop_redirection(rest)
                continue
            if token == "--":
                rest = rest[1:]
                break
            if wrapper == "env" and token == "-":
                rest = rest[1:]  # `env -` is `env -i`
                continue
            if token.startswith("-") and token != "-":
                takes_value = _flag_takes_next_word(
                    token, _WRAPPER_VALUE_FLAGS.get(wrapper, frozenset())
                )
                rest = rest[1:]
                # The value is the next word whatever it looks like, as getopt reads it. A value
                # left in place because it starts with `-` would be read as a flag of its own, and
                # could then take the command word as ITS value (`stdbuf -o -e gh ...`).
                if takes_value and rest:
                    rest = rest[1:]
                continue
            if wrapper in _TIMED_WRAPPERS and _DURATION_RE.match(token):
                rest = rest[1:]
                continue
            if wrapper == "xargs" and token in ("{}", "%"):
                rest = rest[1:]
                continue
            break
    return rest, arg_fed


def _cluster_value_letter(token: str, value_flags: frozenset[str]) -> tuple[str, str] | None:
    """The first letter of a short-option cluster that takes a value, and what follows it in the
    word ('' when the value is the next word); None when every letter is a boolean.

    getopt reads `-iu root` as `-i -u root`: the walk stops at the first value letter, because
    the rest of the word, or the next word, is that letter's value.
    """
    for position, letter in enumerate(token[1:], start=1):
        if "-" + letter in value_flags:
            return letter, token[position + 1 :]
    return None


def _flag_takes_next_word(token: str, value_flags: frozenset[str]) -> bool:
    """Does this wrapper option consume the following word as its value?"""
    if token.startswith("--"):
        return token in value_flags
    found = _cluster_value_letter(token, value_flags)
    return found is not None and not found[1]


# ------------------------------------------------------------------------------------- the rules


def _traverses(part: str) -> bool:
    """Is this path segment a `.` or `..`, in any spelling this module can see?

    The allow-list is POSITIONAL -- `repos/o/r/<section>` -- so a traversal segment does not
    reach a new path, it makes the positions lie: `repos/o/r/pulls/../issues` presents `pulls` at
    the position the guard reads and resolves to `repos/o/r/issues` at the other end. Percent
    encoding is the same trick with one extra hop, so `%2e` is folded before the comparison.
    """
    return part.lower().replace("%2e", ".") in (".", "..")


def _endpoint_allowed(endpoint: str) -> bool:
    value = _API_HOST_RE.sub("", endpoint.strip(), count=1)
    value = value.split("?", 1)[0].split("#", 1)[0]
    parts = [part for part in value.split("/") if part]
    if not parts:
        return False
    if any(_traverses(part) for part in parts):
        return False
    root = parts[0].lower()
    if root == "graphql":
        return False
    if root in GH_API_READ_ROOTS:
        # EXACTLY the root, with no sub-path. `user` answers "who am I"; `user/issues` is the
        # issue list, reached through a root that looks like identity -- the same section this
        # allow-list refuses two lines down when it is spelled `repos/o/r/issues`.
        return len(parts) == 1
    if root == "repos" and len(parts) >= 4 and parts[3].lower() in GH_API_READ_REPO_SECTIONS:
        return True
    return False


def _parse_gh_api(rest: Sequence[str]) -> tuple[str, str | None, bool]:
    """`(method, endpoint, writes a field)` for a `gh api` argument list."""
    method = "GET"
    endpoint: str | None = None
    writes = False
    index = 0
    total = len(rest)
    while index < total:
        token = rest[index]
        if token == "--":
            index += 1
            continue
        if token.startswith("-") and not token.startswith("--") and token != "-":
            letters = token[1:]
            for position, letter in enumerate(letters):
                after = letters[position + 1 :]
                if letter in _GH_API_BOOL_SHORTHANDS:
                    if after.startswith("="):
                        break  # `-i=true`: the rest of the word is the boolean's value
                    continue
                if letter not in _GH_API_VALUE_SHORTHANDS:
                    writes = True  # not a flag of `gh api`: a shape the guard has not understood
                    break
                if after:
                    value = after[1:] if after.startswith("=") else after
                else:
                    value = rest[index + 1] if index + 1 < total else ""
                    index += 1
                if letter == "X":
                    method = value
                elif letter in "fF":
                    writes = True
                break
            index += 1
            continue
        if token.startswith("-") and token != "-":
            name, sep, inline = token.partition("=")
            if name in _GH_API_WRITE_FLAGS:
                writes = True
            if name in ("-X", "--method"):
                if sep:
                    method = inline
                    index += 1
                else:
                    method = rest[index + 1] if index + 1 < total else ""
                    index += 2
                continue
            if name in _GH_API_VALUE_FLAGS and not sep:
                index += 2
            else:
                index += 1
            continue
        if endpoint is None:
            endpoint = token
        index += 1
    return method, endpoint, writes


def _gh_api_allowed(rest: Sequence[str]) -> bool:
    """`gh api` is allowed only as a GET against the read allow-list. graphql is never allowed.

    Both halves matter. The endpoint list keeps `repos/o/r/issues` out even on a GET, because a
    read that an agent can do through `tautline issue` gains nothing by going around it; the method
    and field checks keep a WRITE out even when the path looks like a read.
    """
    method, endpoint, writes = _parse_gh_api(rest)
    if writes or endpoint is None:
        return False
    if method.strip().upper() != "GET":
        return False
    return _endpoint_allowed(endpoint)


def _split_at_command_word(
    args: Sequence[str], bool_flags: frozenset[str] = _GH_ROUTING_BOOL_FLAGS
) -> tuple[list[str], str | None, list[str]]:
    """`(flags before, command word, everything after)`, found the way cobra ROUTES `gh`.

    cobra's router (`stripFlags`) treats every flag it does not know as one that takes a value, so
    in `gh --title status issue create` the word `status` is `--title`'s value and the command is
    `issue`. On the commands it routes through -- the root and the subcommand groups -- the only
    flags `gh` declares as booleans are `bool_flags` (`_GH_ROOT_BOOL_FLAGS` at the root). So, as in
    cobra: a `--flag` or a two-character `-f` written without `=` swallows the next token, unless
    it is one of those.

    Whatever stood before the command word is NOT dropped by `gh`: cobra hands it, in order, to the
    flag parser of the command it routed to. Callers therefore judge `before + after`, never
    `after` alone -- `gh --job=456 run rerun 1 --failed` selects job 456.
    Reading an unknown flag as ONE token, as this guard used to, let a flag hide the real command
    word behind an allowed one (`gh --title status issue create ...` read as `gh status`).

    Two deliberate departures, both towards seeing MORE command words, never fewer: cobra stops
    routing at `--` and this keeps going, and `-` and `''` count as words here (no allow-list
    contains them, so they deny) where cobra skips them.
    """
    index = 0
    total = len(args)
    while index < total:
        token = args[index]
        index += 1
        if token == "--":
            continue
        if token.startswith("-") and token != "-":
            if "=" not in token and token not in bool_flags:
                if token.startswith("--") or len(token) == 2:
                    index += 1
            continue
        return list(args[: index - 1]), token, list(args[index:])
    return list(args), None, []


def _gh_allowed(tokens: Sequence[str], *, substituted: bool = False, arg_fed: bool = False) -> bool:
    leading, subcommand, after = _split_at_command_word(tokens[1:], _GH_ROOT_BOOL_FLAGS)
    if subcommand is None:
        # A bare `gh`, `gh --help` or `gh --version` reaches nothing. Denying it would spend the
        # lane's attention on a command that cannot cause the defect this guard exists for.
        #
        # A SUBSTITUTED segment is the opposite fact and must not share this exit: in
        # `gh $(echo issue) create` the subcommand is computed at run time, so the guard has not
        # read a harmless invocation -- it has read nothing. Unknown arguments to `gh` fail closed.
        #
        # `xargs gh` is the same fact through a different door: `echo "issue create" | xargs gh`
        # runs `gh issue create`, and the arguments arrive from a stream this module never sees.
        return not (substituted or arg_fed)
    # What cobra hands the subcommand: the flags that stood before it, then everything after it.
    rest = leading + after
    name = subcommand.lower()
    if name == "api":
        return _gh_api_allowed(rest)
    if name not in ALLOWED_GH_SUBCOMMANDS:
        return False
    if name == "search":
        return _action_allowed(rest, ALLOWED_GH_SEARCH_TARGETS)
    if name == "repo":
        return _action_allowed(rest, ALLOWED_GH_REPO_ACTIONS)
    if name == "workflow":
        if _action_allowed(rest, ALLOWED_GH_WORKFLOW_ACTIONS):
            return True
        # A dispatch is only ever the literal one: no argument may arrive at run time.
        return not (substituted or arg_fed) and _dispatch_target(rest) is not None
    if name == "auth":
        return _action_allowed(rest, ALLOWED_GH_AUTH_ACTIONS)
    if name == "run":
        return _gh_run_allowed(rest)
    if name == "pr":
        return _gh_pr_allowed(rest)
    return True


def _gh_pr_allowed(rest: Sequence[str]) -> bool:
    """`gh pr` minus the flags that reach the board, the milestone list and the label set.

    The subcommand stays allowed -- opening, reading and merging pull requests is most of what a
    builder lane does -- and only the flags that write somebody else's surface are refused.
    """
    action = (_split_at_command_word(rest)[1] or "").lower()
    for token in rest:
        if not token.startswith("-") or token == "-":
            continue
        flag = token.partition("=")[0]
        if flag in _GH_PR_DENIED_FLAGS:
            return False
        if action in _GH_PR_FLAG_WRITING_ACTIONS and not flag.startswith("--"):
            # A short flag, possibly with its value glued on (`-lblocked`) or behind booleans in
            # a cluster (`-dp Roadmap` is `--draft --project Roadmap`), which is how the `gh`
            # flag parser reads it and therefore how the guard has to read it too.
            if _pr_cluster_denied(token[1:]):
                return False
    return True


#: The one-letter BOOLEANS of `gh pr create`/`edit` (`--draft`, `--editor`, `--fill`, `--web`,
#: `--help`). In a cluster the walk goes on past these; any other letter takes the rest of the
#: word as its value, or is not a flag at all and makes gh refuse the command.
_GH_PR_BOOL_SHORTHANDS = frozenset("defwh")


def _pr_cluster_denied(letters: str) -> bool:
    """Does this short-flag cluster reach a project, milestone or label, as pflag reads it?"""
    for position, letter in enumerate(letters):
        if "-" + letter in _GH_PR_DENIED_SHORT_FLAGS:
            return True
        if letter not in _GH_PR_BOOL_SHORTHANDS or letters[position + 1 : position + 2] == "=":
            return False
    return False


def _gh_run_allowed(args: Sequence[str]) -> bool:
    """`gh run`: the read actions, plus `rerun` only when it re-runs nothing but FAILED jobs."""
    before, action, after = _split_at_command_word(args)
    if action is None:
        return False
    if action.lower() in ALLOWED_GH_RUN_ACTIONS:
        return True
    return action == "rerun" and _rerun_is_failed_only(before + after)


def _rerun_is_failed_only(flags: Sequence[str]) -> bool:
    """Every argument `gh run rerun` receives, read the way its flag parser (pflag) reads them.

    A guard that read them any other way would be allowing a command `gh` does not run:
      * the LAST `--failed[=bool]` wins, so `--failed --failed=false` is a full re-run;
      * `-R`/`--repo` swallows the next token even when it looks like a flag, so in
        `-R --failed` the `--failed` is a repository name, not the flag;
      * nothing after `--` is a flag.
    Any flag outside the known set -- `--job`/`-j` above all -- denies.
    """
    if not all(_LITERAL_WORD_RE.fullmatch(token) for token in flags):
        return False  # a brace list or glob becomes several flags (`{--job=9,}`) after the guard
    failed = False
    index = 0
    total = len(flags)
    while index < total:
        token = flags[index]
        index += 1
        if token == "--":
            break
        if not token.startswith("-") or token == "-":
            continue  # the run id
        flag, has_value, value = token.partition("=")
        if flag in _GH_RUN_RERUN_VALUE_FLAGS:
            if not has_value:
                index += 1  # pflag takes the next token as the value, whatever it looks like
            continue
        if flag.startswith("-R") and not flag.startswith("--"):
            continue  # `-Ro/r`: the short flag with its value glued on
        if flag not in _GH_RUN_RERUN_BOOL_FLAGS:
            return False
        if has_value and value not in _GO_TRUE | _GO_FALSE:
            return False
        if flag == "--failed":
            failed = not has_value or value in _GO_TRUE
    return failed


def _action_allowed(rest: Sequence[str], allowed: frozenset[str]) -> bool:
    """The action cobra routes to after a subcommand, checked against a second allow-list.

    `gh` puts the action before its flags (`gh repo delete o/r --yes`), so the first command word
    -- read with cobra's value-taking flags, see `_split_at_command_word` -- is the action. A
    missing one -- bare `gh repo` -- is denied rather than waved through: the
    subcommand-level exit for a bare `gh` exists because `gh --help` reaches nothing, but `gh repo`
    with an action this function could not read is an argument shape we have not understood, and
    the direction to fail in is closed.
    """
    action = _split_at_command_word(rest)[1]
    return action is not None and action.lower() in allowed


def _dispatch_target(rest: Sequence[str]) -> tuple[str, tuple[str, ...]] | None:
    """`(repository, values)` of a `gh workflow run` that ALLOWED_GH_WORKFLOW_DISPATCH admits, else
    None. `values` are the ref and input values AS GH READS THEM, the parsed values and not the raw
    tokens, so the release rule judges `-rshop-prod` as the ref `shop-prod` it is.

    Read the way `gh`'s flag parser (pflag) reads it, because a guard that read it any other way
    would be allowing a command `gh` does not run:
      * every flag takes a value, glued (`-Ro/r`, `-R=o/r`, `--repo=o/r`) or as the next token,
        whatever that token looks like;
      * the LAST `-R`/`--repo` wins, so every one of them must name the same allowed repository;
      * nothing after `--` is a flag;
      * `-F key=@file` reads a file the guard never sees, so it is denied; `-f` is always literal.
    Exactly one workflow, spelled as its file name, and no word whose value exists only at run time.
    """
    if not all(_LITERAL_WORD_RE.fullmatch(token) for token in rest):
        return None
    before, action, after = _split_at_command_word(rest)
    if action != "run":
        return None
    # Before the action, cobra's router reads a glued short flag (`-Ro/r`) as taking the NEXT word
    # and stops routing at `--`, so `run` would not be the action gh runs. Only spaced flags here.
    if any(
        token == "--" or (token.startswith("-") and not token.startswith("--") and len(token) > 2)
        for token in before
    ):
        return None
    flags = before + after
    positionals: list[str] = []
    repos: list[str] = []
    values: list[str] = []
    saw_ref = False
    index = 0
    total = len(flags)
    while index < total:
        token = flags[index]
        index += 1
        if _unreadable(token):
            return None
        if token == "--":
            positionals += flags[index:]
            break
        if not token.startswith("-") or token == "-":
            positionals.append(token)
            continue
        if token.startswith("--"):
            flag, has_value, value = token.partition("=")
        else:
            flag, glued = token[:2], token[2:]
            has_value = bool(glued)
            value = glued[1:] if glued.startswith("=") else glued
        kind = _GH_WORKFLOW_RUN_VALUE_FLAGS.get(flag)
        if kind is None:
            return None
        if not has_value:
            if index >= total:
                return None
            value = flags[index]
            index += 1
            if _unreadable(value):
                return None
        if kind == "repo":
            repos.append(value)
        elif kind == "ref":
            if not _DISPATCH_REF_RE.fullmatch(value):
                return None
            saw_ref = True
            values.append(value)
        else:
            key, equals, field = value.partition("=")
            if not key or not equals or (kind == "field" and field.startswith("@")):
                return None
            values.append(field)
    if len(positionals) != 1 or any(_unreadable(item) for item in positionals) or not repos:
        return None
    slugs = {_dispatch_repo(repo) for repo in repos}
    if len(slugs) != 1:
        return None
    slug = slugs.pop()
    if slug is None or positionals[0] not in ALLOWED_GH_WORKFLOW_DISPATCH.get(slug, frozenset()):
        return None
    if not saw_ref:
        values.append(_DISPATCH_DEFAULT_REF)
    return slug, tuple(values)


def _dispatch_repo(repo: str) -> str | None:
    """`owner/name` of a `-R` value naming github.com (`[github.com/]OWNER/REPO`), else None."""
    parts = repo.strip().casefold().split("/")
    if len(parts) == 3 and parts[0] == "github.com":
        parts = parts[1:]
    if len(parts) != 2 or not all(parts):
        return None
    return "/".join(parts)


# ------------------------------------------------------------------- protected release branches
#
# Operator ruling 2026-10-03, about one product's production branch: from then on it is production
# with real users, nothing is deployed there without a person's decision, every lane on every
# machine working on that product must know it, and accidental deploys should be prevented by
# structure rather than by care.
#
# WHICH REPOSITORY, AND WHICH BRANCHES. The rule belongs to the repository a command ACTS ON, not to
# the checkout the hook happens to run in, and not to whatever a branch's own `.tautline.json`
# says: a lane on a branch cut from an old commit, or one that `cd`s into another clone, must be
# held all the same. So for every directory the command may run in (the hook's directory, each
# literal `cd`, `git -C`, `--git-dir`, `GIT_DIR=`), the guard asks git which remotes that
# repository has. A repository whose remote is one of `BUILTIN_PROTECTED_RELEASES` is protected
# whatever its adapter says; its adapter (`release.protectedBranches` / `release.workflows` in
# `.tautline.json` at the top of that worktree) can only ADD branches and workflows. An adapter
# that exists but cannot be read is a denial for the shapes that need the rule.
#
# WHAT IS DENIED, for a builder lane, into a protected branch: a `git push` in any spelling;
# `gh workflow run|enable|disable` of a release workflow; `gh run rerun` of a release run; a `gh api`
# write that approves a deployment or changes the controls around production; `gh pr merge` of a
# pull request whose base is protected. Several of these cannot be read off the text -- where an
# implicit push goes, which workflow a run id belongs to, a pull request's base -- so the guard ASKS
# (`ReleaseFacts`), inside a time budget the hook's own timeout cannot cut short, and denies when
# it cannot get an answer.

#: BUILTIN_PROTECTED_RELEASES holds the repositories whose production branches are protected however
#: their adapter is configured, keyed by `owner/name` as GitHub spells it (compared
#: case-insensitively), each with its protected branches and the workflows that release them. It
#: names repositories, so the framework ships it empty; it is bound in "an organisation's own
#: rules" below, from OPERATOR_RULES_FILE.

#: Where a project adds to the rule, at the top of the worktree.
RELEASE_ADAPTER_FILE = ".tautline.json"

#: `gh api` path segments that approve a deployment or change the controls around production.
#: Every `gh api` write is already denied (GET-only, above); these make the reason the release one.
_RELEASE_API_SEGMENTS = frozenset(
    {
        "pending_deployments",
        "environments",
        "deployment-branch-policies",
        "deployment_protection_rules",
        "deployments",
        "rulesets",
        "protection",
        "merges",
    }
)

#: `git` options that come before the subcommand and take the next token as their value.
_GIT_GLOBAL_VALUE_OPTIONS = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env",
     "--attr-source"}
)
#: The ones that change WHICH repository (or configuration) git reads, passed on to the lookups
#: so they describe the repository the push would actually use.
_GIT_REPOSITORY_OPTIONS = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--bare"}
)
_GIT_PUSH_VALUE_FLAGS = frozenset({"--repo", "--receive-pack", "--exec", "-o", "--push-option"})
_GIT_PUSH_EVERY_BRANCH_FLAGS = frozenset({"--all", "--branches", "--mirror"})
#: git's own commands. An alias can never shadow one of these, so only another subcommand word is
#: looked up as a possible alias for `push`.
#: Two literals on purpose: as one run of words, two of these command names read to
#: tests/test_round_semantics_conformance.py as a claim about the review-round counter.
_GIT_BUILTINS = frozenset(
    """add am annotate apply archive bisect blame branch bundle cat-file check-ignore checkout
    cherry cherry-pick clean clone commit commit-tree config count-objects describe diff
    diff-files diff-index diff-tree difftool fetch for-each-ref format-patch fsck gc grep
    hash-object help init log ls-files ls-remote ls-tree maintenance merge merge-base merge-file
    mergetool mv name-rev notes pull push range-diff read-tree rebase reflog remote""".split()
    + """repack replace reset restore rev-list rev-parse revert rm shortlog show show-branch
    show-ref sparse-checkout stash status submodule switch symbolic-ref tag update-index
    update-ref var verify-commit version whatchanged worktree write-tree""".split()
)

#: Inline environment that changes which repository or configuration a lookup would read.
#: `GIT_DIR` and `GIT_WORK_TREE` are followed (as `--git-dir` / `--work-tree`); the others make an
#: implicit lookup unknowable. `GH_REPO` names the repository `gh` acts on.
_GIT_ENV_FOLLOWED = {"GIT_DIR": "--git-dir", "GIT_WORK_TREE": "--work-tree"}
_GIT_ENV_UNKNOWABLE_PREFIXES = (
    "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_CONFIG", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
)
_ENV_ASSIGNMENT_RE = re.compile(r"^(GH_REPO|GH_HOST|GIT_[A-Z0-9_]+)=(.*)$", re.DOTALL)

#: `gh pr merge` flags, read the way pflag reads them. Anything else denies on a protected project.
_GH_PR_MERGE_BOOL_FLAGS = frozenset(
    {"--admin", "--auto", "--delete-branch", "--disable-auto", "--merge", "--rebase", "--squash",
     "--help"}
)
_GH_PR_MERGE_VALUE_FLAGS = frozenset(
    {"--body", "--body-file", "--subject", "--author-email", "--match-head-commit", "--repo"}
)
_GH_PR_MERGE_SHORT_BOOL = frozenset("dmrsh")
_GH_PR_MERGE_SHORT_VALUE = frozenset("bFtAR")
#: Flags that make `gh pr merge` do something other than only switching auto-merge off.
_GH_PR_MERGE_ACTING_FLAGS = frozenset(
    {"--admin", "--auto", "--merge", "--rebase", "--squash", "-m", "-r", "-s"}
)
_GH_RUN_RERUN_SKIP_VALUE_FLAGS = frozenset({"--job", "-j"})

#: The hook's harness kills it after 10 seconds, and a killed hook is an ALLOW. Every lookup one
#: decision makes shares this budget; a lookup that would outlive it is a "could not tell".
LOOKUP_BUDGET_SECONDS = 6.0
_LOOKUP_TIMEOUT_GIT = 3.0
_LOOKUP_TIMEOUT_GH = 5.0
#: The first line every generated shim carries, so a lookup never runs a shim instead of the tool.
SHIM_MARKER = "# Generated by `tautline builder-guard --shim-dir`."
#: What an adapter that exists but cannot be read resolves to.
ADAPTER_UNREADABLE = "unreadable"


class ReleaseFacts(Protocol):
    """What the release rule asks git and GitHub. `None` always means "could not tell"."""

    def current_branch(self, git_globals: Sequence[str]) -> str | None:
        """The checked-out branch's short name, "" on a detached HEAD."""

    def config_entries(self, git_globals: Sequence[str]) -> list[tuple[str, str]] | None:
        """`(key, value)` for the push, branch, remote and alias configuration (`_CONFIG_RE`)."""

    def toplevel(self, git_globals: Sequence[str]) -> str | None:
        """The worktree root, "" when there is none (a bare repository), None when unknown."""

    def adapter_release(self, toplevel: str) -> tuple[tuple[str, ...], tuple[str, ...]] | str | None:
        """`(branches, workflows)` the adapter there adds, None for no adapter, or
        `ADAPTER_UNREADABLE`."""

    def local_branches(self, git_globals: Sequence[str]) -> list[str] | None:
        """Every local branch's short name."""

    def run_info(self, run_id: str, repo: str | None) -> dict | None:
        """`{"name", "path", "head_branch"}` of an Actions run."""

    def pr_base(self, selector: str | None, repo: str | None) -> str | None:
        """The base branch of a pull request (the current branch's when `selector` is None)."""

    def at(self, directory: str) -> "ReleaseFacts":
        """The same questions, asked in `directory` (relative to where these are asked)."""


@dataclass(frozen=True)
class ReleaseRules:
    """How to find the protected release branches of whatever repository a command acts on."""

    facts: ReleaseFacts
    #: The built-in table, or OPERATOR_RULES_UNREADABLE. Read from the module when the rules are
    #: built rather than when this class was defined, so the live hook and a test that swaps the
    #: table see the same thing.
    builtin: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]] | str = field(
        default_factory=lambda: BUILTIN_PROTECTED_RELEASES
    )
    #: The repository selector the command inherits from its environment (`GH_REPO`): a shimmed
    #: `gh` gets it from the process, never from argv. Lookups inherit the rest of the
    #: environment themselves, so they already read what the command will.
    env: Mapping[str, str] = MappingProxyType({})


@dataclass(frozen=True)
class _Protected:
    """The rule for one repository: its protected branches and release workflows."""

    branches: tuple[str, ...]
    workflows: tuple[str, ...]

    def reason_prefix(self) -> str:
        names = ", ".join(self.branches)
        verb = "is" if len(self.branches) == 1 else "are"
        return (
            f"{names} {verb} production with real users; a human decides every release. "
            "Ask the operator. Denied: "
        )


class _Unknown(Exception):
    """A lookup the decision needed could not be answered; the message says which."""


@dataclass
class _LineContext:
    """What the EARLIER segments of one command line did to the state a lookup reads.

    Lookups run before the command does, in the directory the hook was given. In
    `cd ../hotfix && git push` the push runs in another directory; in
    `git checkout shop-prod && git push` it pushes a branch that is not checked out yet. A
    literal `cd` is followed (every directory the line may be in is asked, which over-approximates a
    `cd` inside a subshell rather than guessing); anything else that moves the directory, the
    checked-out branch, or the push configuration makes the lookups that depend on it unknowable.
    """

    dirs: list[str]
    unknown_dir: bool = False
    moved_head: bool = False
    moved_upstream: bool = False
    moved_config: bool = False
    retargeted_pr: bool = False
    env: dict[str, str] | None = None

    def facts(self, rules: ReleaseRules) -> list[ReleaseFacts]:
        return [rules.facts if not d else rules.facts.at(d) for d in self.dirs]


_LINE_MAX_DIRS = 8
_DIRECTORY_COMMANDS = frozenset({"cd", "pushd", "popd"})
_GIT_BRANCH_READ_FLAGS = frozenset(
    {"--show-current", "--list", "-l", "-a", "--all", "-r", "--remotes", "-v", "-vv", "--verbose",
     "--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--format",
     "--sort", "--column", "--no-column", "--color", "--no-color"}
)
_GIT_CONFIG_WRITE_FLAGS = frozenset(
    {"--unset", "--unset-all", "--add", "--replace-all", "--rename-section", "--remove-section",
     "-e", "--edit"}
)
#: Configuration a push, or the repository's identity, depends on.
_GIT_CONFIG_PUSH_KEYS = ("remote.", "url.", "push.", "branch.", "alias.", "include")
_GIT_CONFIG_READ_FLAGS = frozenset(
    {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--list", "-l", "--show-origin",
     "--show-scope", "--name-only", "--get-color", "--get-colorbool"}
)


_GIT_BRANCH_WRITE_FLAGS = frozenset(
    {"-u", "--set-upstream-to", "--unset-upstream", "-t", "--track", "-m", "-M", "--move", "-c",
     "-C", "--copy", "-d", "-D", "--delete", "-f", "--force", "--edit-description"}
)


def _git_segment_moves(subcommand: str, rest: Sequence[str]) -> tuple[bool, bool, bool]:
    """`(moves HEAD, moves a branch or its upstream, moves push configuration)` for one git
    segment. Reads -- `git branch --show-current`, `git remote -v`, `git config --get` -- move
    nothing."""
    words = [token for token in rest if not token.startswith("-")]
    flags = {token.partition("=")[0] for token in rest if token.startswith("-")}
    if subcommand in ("checkout", "switch"):
        if subcommand == "checkout" and "--" in rest:
            return False, False, False  # `git checkout [<tree>] -- <paths>` restores files
        creating = bool(flags & {"-b", "-B", "-c", "-C", "--create", "--force-create", "--orphan"})
        # A start point can set an upstream (`-b x origin/y`), and so can `git checkout y` when
        # only `origin/y` exists; a new branch from HEAD has none.
        upstream = bool(flags & {"-t", "--track"}) or len(words) > (1 if creating else 0)
        return True, upstream, False
    if subcommand == "branch":
        if not (flags & _GIT_BRANCH_WRITE_FLAGS) and (not words or flags & _GIT_BRANCH_READ_FLAGS):
            return False, False, False
        return False, True, False
    if subcommand == "config":
        writes = bool(flags & _GIT_CONFIG_WRITE_FLAGS) or words[:1] in (
            ["set"], ["unset"], ["rename-section"], ["remove-section"], ["edit"]
        )
        if not writes and (
            flags & _GIT_CONFIG_READ_FLAGS or words[:1] in (["get"], ["list"]) or len(words) <= 1
        ):
            return False, False, False
        keys = words[1:2] if words[:1] in (["set"], ["unset"], ["rename-section"], ["remove-section"]) else words[:1]
        if keys and not keys[0].lower().startswith(_GIT_CONFIG_PUSH_KEYS) and "--edit" not in flags and "-e" not in flags:
            return False, False, False  # `git config user.email x` moves nothing a push reads
        return False, True, True
    if subcommand == "remote":
        if not words or words[0] in ("show", "get-url"):
            return False, False, False
        return False, False, True
    if subcommand == "symbolic-ref":
        return len(words) > 1, False, False
    if subcommand == "update-ref":
        return False, True, False
    return False, False, False


def _track_line(context: _LineContext, effective: Sequence[str]) -> None:
    """Fold one segment's effect on the directory, branch, config and environment into `context`."""
    if not effective:
        return
    head = _basename(effective[0]).lower()
    if head in _DIRECTORY_COMMANDS:
        targets = [token for token in effective[1:] if not token.startswith("-")]
        target = targets[0] if targets else ""
        other_users_home = target.startswith("~") and target != "~" and not target.startswith("~/")
        if head == "popd" or not target or _unreadable(target) or other_users_home:
            context.unknown_dir = True
            return
        try:
            target = str(Path(target).expanduser())
        except (RuntimeError, OSError):  # no HOME to expand `~` against
            context.unknown_dir = True
            return
        moved = {os.path.normpath(os.path.join(directory, target)) for directory in context.dirs}
        moved.add(os.path.normpath(target))
        merged = list(dict.fromkeys([*context.dirs, *sorted(moved)]))
        if len(merged) > _LINE_MAX_DIRS:
            context.unknown_dir = True
        context.dirs = merged[:_LINE_MAX_DIRS]
        return
    if head in ("export", "declare", "typeset"):
        for token in effective[1:]:
            match = _ENV_ASSIGNMENT_RE.match(token)
            if match:
                context.env = {**(context.env or {}), match.group(1): match.group(2)}
        return
    if head == "git":
        _globals, subcommand, rest = _split_git(effective[1:])
        if subcommand is None:
            return
        moves_head, moves_upstream, moves_config = _git_segment_moves(subcommand, rest)
        context.moved_head = context.moved_head or moves_head
        context.moved_upstream = context.moved_upstream or moves_upstream
        context.moved_config = context.moved_config or moves_config
        return
    if head == "gh":
        leading, subcommand, after = _split_at_command_word(effective[1:], _GH_ROOT_BOOL_FLAGS)
        if (subcommand or "").lower() == "pr":
            before, action, tail = _split_at_command_word(leading + after)
            if action == "checkout":
                context.moved_head = True
            if action == "edit" and any(
                token in ("--base", "-B") or token.startswith(("--base=", "-B"))
                for token in before + tail
            ):
                context.retargeted_pr = True


def _is_shim(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            head = handle.read(256)
    except OSError:
        return False
    return SHIM_MARKER.encode("utf-8") in head


def _real_binary(name: str) -> str | None:
    """The first `name` on PATH that is not one of our own shims -- a lookup through the `gh`
    shim would ask the guard about its own question, and through the `git` shim it would recurse.
    """
    try:
        entries = os.get_exec_path()
    except (OSError, ValueError):
        return None
    for entry in entries:
        try:
            candidate = Path(entry or ".") / name
            if candidate.is_file() and os.access(candidate, os.X_OK) and not _is_shim(candidate):
                return str(candidate)
        except (OSError, ValueError):
            continue  # an unsearchable PATH entry is not where the tool is
    return None


_CONFIG_RE = (
    r"^(branch\..*\.(merge|remote|pushremote)|remote\..*\.(push|mirror|url|pushurl)"
    r"|push\.default|remote\.pushdefault|alias\..*|url\..*\.(insteadof|pushinsteadof))$"
)


class _Budget:
    def __init__(self, seconds: float) -> None:
        self.deadline = time.monotonic() + seconds

    def timeout(self, cap: float) -> float | None:
        remaining = self.deadline - time.monotonic()
        return None if remaining <= 0.05 else min(cap, remaining)


class LiveFacts:
    """`ReleaseFacts` from the real git, gh and filesystem, run in the directory the command runs in.

    Never raises: a lookup that fails is a `None`, and a `None` is a denial for the shape that
    needed it. All lookups made for one decision share one `_Budget`, sized below the hook's
    timeout, because a hook the harness kills is an allow.
    """

    def __init__(self, root: Path, budget: _Budget | None = None) -> None:
        self.root = Path(root)
        self.budget = budget or _Budget(LOOKUP_BUDGET_SECONDS)

    def at(self, directory: str) -> "LiveFacts":
        try:
            return LiveFacts(self.root / Path(directory).expanduser(), self.budget)
        except (RuntimeError, OSError):
            return LiveFacts(self.root / directory, self.budget)

    def _run(
        self, tool: str, args: Sequence[str], cap: float
    ) -> subprocess.CompletedProcess | None:
        try:
            timeout = self.budget.timeout(cap)
            binary = _real_binary(tool)
            if timeout is None or binary is None:
                return None
            return subprocess.run(
                [binary, *args],
                cwd=self.root if self.root.is_dir() else None,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            return None

    def current_branch(self, git_globals: Sequence[str]) -> str | None:
        res = self._run(
            "git", [*git_globals, "symbolic-ref", "--quiet", "--short", "HEAD"], _LOOKUP_TIMEOUT_GIT
        )
        if res is None:
            return None
        if res.returncode == 0:
            return res.stdout.strip()
        return "" if res.returncode == 1 else None  # 1: detached HEAD

    def config_entries(self, git_globals: Sequence[str]) -> list[tuple[str, str]] | None:
        res = self._run(
            "git", [*git_globals, "config", "-z", "--get-regexp", _CONFIG_RE], _LOOKUP_TIMEOUT_GIT
        )
        if res is None or res.returncode not in (0, 1):
            return None
        entries: list[tuple[str, str]] = []
        for record in res.stdout.split("\0"):
            if record:
                key, _sep, value = record.partition("\n")
                entries.append((key, value))
        return entries

    def toplevel(self, git_globals: Sequence[str]) -> str | None:
        res = self._run("git", [*git_globals, "rev-parse", "--show-toplevel"], _LOOKUP_TIMEOUT_GIT)
        if res is None:
            return None
        if res.returncode == 0:
            return res.stdout.strip()
        # Not a worktree: a bare repository, or no repository at all (git push then fails).
        return "" if "work tree" in res.stderr or "not a git repository" in res.stderr else None

    def adapter_release(
        self, toplevel: str
    ) -> tuple[tuple[str, ...], tuple[str, ...]] | str | None:
        adapter = Path(toplevel) / RELEASE_ADAPTER_FILE
        try:
            if not adapter.exists():
                return None
            data = json.loads(adapter.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ADAPTER_UNREADABLE
        return release_from_adapter(data)

    def local_branches(self, git_globals: Sequence[str]) -> list[str] | None:
        res = self._run(
            "git", [*git_globals, "for-each-ref", "--format=%(refname)", "refs/heads/"],
            _LOOKUP_TIMEOUT_GIT,
        )
        if res is None or res.returncode != 0:
            return None
        return [line.removeprefix("refs/heads/") for line in res.stdout.splitlines() if line]

    def _gh_json(self, args: Sequence[str]) -> dict | None:
        res = self._run("gh", args, _LOOKUP_TIMEOUT_GH)
        if res is None or res.returncode != 0:
            return None
        try:
            parsed = json.loads(res.stdout)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None

    def run_info(self, run_id: str, repo: str | None) -> dict | None:
        args = ["api"]
        slug = "{owner}/{repo}"
        if repo is not None:
            parts = repo.strip("/").split("/")
            if len(parts) == 3:  # HOST/OWNER/REPO, as `-R` accepts it
                args += ["--hostname", parts[0]]
                parts = parts[1:]
            if len(parts) != 2:
                return None
            slug = "/".join(parts)
        found = self._gh_json([*args, f"repos/{slug}/actions/runs/{run_id}"])
        if found is None:
            return None
        return {key: found.get(key) for key in ("name", "path", "head_branch")}

    def pr_base(self, selector: str | None, repo: str | None) -> str | None:
        args = ["pr", "view"]
        if selector is not None:
            args.append(selector)
        if repo is not None:
            args += ["--repo", repo]
        found = self._gh_json([*args, "--json", "baseRefName"])
        base = found.get("baseRefName") if found else None
        return base if isinstance(base, str) and base else None


def _branch_name(name: str) -> str:
    """`refs/heads/x` and `heads/x` are `x`."""
    value = name.strip()
    for prefix in ("refs/heads/", "heads/"):
        if value.startswith(prefix):
            return value[len(prefix) :]
    return value


def release_from_adapter(data: object) -> tuple[tuple[str, ...], tuple[str, ...]] | str | None:
    """What an adapter's `release` block adds: `(branches, workflows)`, None for nothing, or
    `ADAPTER_UNREADABLE` when the block is there but malformed (which fails closed)."""
    if not isinstance(data, dict):
        return ADAPTER_UNREADABLE
    release = data.get("release")
    if release is None:
        return None
    if not isinstance(release, dict):
        return ADAPTER_UNREADABLE
    out: list[tuple[str, ...]] = []
    for key in ("protectedBranches", "workflows"):
        value = release.get(key, [])
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item.strip() for item in value
        ):
            return ADAPTER_UNREADABLE
        out.append(tuple(_branch_name(item) if key == "protectedBranches" else item.strip()
                         for item in value))
    if not out[0] and not out[1]:
        return None
    return out[0], out[1]


# ------------------------------------------------------------------ an organisation's own rules
#
# Two rules name repositories: which production branches are protected however a checkout's
# adapter is configured (BUILTIN_PROTECTED_RELEASES), and which single workflow dispatch a builder
# lane may press (ALLOWED_GH_WORKFLOW_DISPATCH). A repository's name belongs to whoever owns it,
# not to the framework, so the framework ships neither table with an entry. An organisation keeps
# its entries in OPERATOR_RULES_FILE, beside this module, tracked in its own private checkout of
# the framework. The public export never carries that file (it is listed in cli.py's
# PUBLIC_RELEASE_EXPORT_EXCLUDED_PREFIXES), so no private repository name is published with the
# framework, and tests/test_builder_guard_operator_rules.py fails the gate if anything that does
# ship names one.
#
# Beside the module rather than in configuration, on purpose: it travels with the guard into every
# checkout and runtime snapshot of that private repository, it cannot be redirected by an
# environment variable a lane might set, and it is exactly as hard for a lane to change as the
# guard itself.
#
# ABSENT and UNREADABLE are different facts. No file means "no rules of this kind", which is what
# a public install has. A file that exists and cannot be read or understood is the same fact as an
# adapter that cannot be read: the protected branches are unknown, so every shape that needs them
# is denied (OPERATOR_RULES_UNREADABLE), and no dispatch is admitted. A key this reader does not
# know is unreadable too, so a misspelt key can never read as "protects nothing".
#
# The file:
#
#   {"schema": "tautline-builder-guard-operator-rules/v1",
#    "protectedReleases": {"owner/name": {"branches": ["..."], "workflows": ["..."]}},
#    "workflowDispatch": {"owner/name": ["workflow-file.yml"]}}
#
# A dispatch that leaves `--ref` off is judged as running on `main` (_DISPATCH_DEFAULT_REF); a
# repository whose default branch has another name and is production must protect it by name.

OPERATOR_RULES_FILE = Path(__file__).with_name("builder_guard_operator_rules.json")
OPERATOR_RULES_SCHEMA = "tautline-builder-guard-operator-rules/v1"
#: What built-in rules that exist but cannot be read resolve to.
OPERATOR_RULES_UNREADABLE = "operator-rules-unreadable"

_OPERATOR_RULES_KEYS = frozenset({"schema", "protectedReleases", "workflowDispatch"})
_OPERATOR_RELEASE_KEYS = frozenset({"branches", "workflows"})
_OPERATOR_SLUG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9._-]+")
#: A dispatch is admitted by exact, literal workflow file name: no directory, nothing a shell
#: would expand.
_OPERATOR_WORKFLOW_FILE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class OperatorRules:
    """An organisation's built-in release protections and its dispatch allowance."""

    #: `{owner/name: (branches, workflows)}`, or OPERATOR_RULES_UNREADABLE.
    protected_releases: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]] | str
    #: `{owner/name: workflow file names}`; empty when the file is absent or unreadable.
    workflow_dispatch: Mapping[str, frozenset[str]]


_NO_OPERATOR_RULES = OperatorRules(MappingProxyType({}), MappingProxyType({}))
_UNREADABLE_OPERATOR_RULES = OperatorRules(OPERATOR_RULES_UNREADABLE, MappingProxyType({}))


def _operator_names(value: object) -> tuple[str, ...] | None:
    """A list of non-blank strings, stripped; None when it is anything else."""
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        return None
    return tuple(item.strip() for item in value)


def _operator_slug_new(slug: str, seen: Mapping[str, object]) -> bool:
    """Can this repository key be stored without losing anything?

    Keys are compared case-insensitively, so one that differs from an earlier key only in case
    would overwrite it, and a remote's `.git` is stripped before the lookup, so a key that keeps
    it could never match. Either way a rule would quietly protect nothing.
    """
    folded = slug.casefold()
    return folded not in seen and not folded.endswith(".git")


def _operator_rules_from(payload: object) -> OperatorRules | None:
    """The rules a parsed file holds, or None when any part of it is not understood."""
    if not isinstance(payload, dict) or not set(payload) <= _OPERATOR_RULES_KEYS:
        return None
    if payload.get("schema") != OPERATOR_RULES_SCHEMA:
        return None
    releases: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}
    raw_releases = payload.get("protectedReleases", {})
    if not isinstance(raw_releases, dict):
        return None
    for slug, entry in raw_releases.items():
        if not isinstance(slug, str) or not _OPERATOR_SLUG_RE.fullmatch(slug):
            return None
        if not isinstance(entry, dict) or not set(entry) <= _OPERATOR_RELEASE_KEYS:
            return None
        branches = _operator_names(entry.get("branches", []))
        workflows = _operator_names(entry.get("workflows", []))
        if branches is None or workflows is None or not (branches or workflows):
            return None
        if not _operator_slug_new(slug, releases):
            return None
        releases[slug.casefold()] = (tuple(_branch_name(name) for name in branches), workflows)
    dispatch: dict[str, frozenset[str]] = {}
    raw_dispatch = payload.get("workflowDispatch", {})
    if not isinstance(raw_dispatch, dict):
        return None
    for slug, entry in raw_dispatch.items():
        if not isinstance(slug, str) or not _OPERATOR_SLUG_RE.fullmatch(slug):
            return None
        names = _operator_names(entry)
        if not names or not all(_OPERATOR_WORKFLOW_FILE_RE.fullmatch(name) for name in names):
            return None
        if not _operator_slug_new(slug, dispatch):
            return None
        dispatch[slug.casefold()] = frozenset(names)
    return OperatorRules(MappingProxyType(releases), MappingProxyType(dispatch))


def load_operator_rules(path: Path = OPERATOR_RULES_FILE) -> OperatorRules:
    """The organisation's own rules at `path`. Never raises: a guard that crashed while importing
    would be a hook that exits without a verdict, which the harness reads as an allow."""
    if not os.path.lexists(path):
        return _NO_OPERATOR_RULES
    try:
        payload = json.loads(
            Path(path).read_text(encoding="utf-8"), object_pairs_hook=_operator_object
        )
        return _operator_rules_from(payload) or _UNREADABLE_OPERATOR_RULES
    except Exception:  # noqa: BLE001 - a nesting too deep to parse raises RecursionError
        return _UNREADABLE_OPERATOR_RULES


def _operator_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """One JSON object of the rules file. A key written twice is an error: the parser would keep
    the last one and the first one's branches would lose their protection without a word."""
    keys = [key for key, _value in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("a key is written twice")
    return dict(pairs)


_OPERATOR_RULES = load_operator_rules()
BUILTIN_PROTECTED_RELEASES: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]] | str = (
    _OPERATOR_RULES.protected_releases
)
ALLOWED_GH_WORKFLOW_DISPATCH: Mapping[str, frozenset[str]] = _OPERATOR_RULES.workflow_dispatch


def release_rules(root: Path) -> ReleaseRules:
    """The live rules for a command running in `root` (the hook's directory or the shim's cwd)."""
    # GH_REPO names the repository a `gh` command acts on; GH_HOST sends it to another GitHub
    # altogether, which the lookups that need it refuse (an inherited one as much as an inline one).
    inherited: dict[str, str] = {}
    repo = os.environ.get("GH_REPO", "").strip()
    if repo:
        inherited["GH_REPO"] = repo
    host = os.environ.get("GH_HOST", "").strip()
    if host:
        inherited["GH_HOST"] = host
    return ReleaseRules(LiveFacts(Path(root).expanduser()), env=MappingProxyType(inherited))


_GITHUB_SLUG_RE = re.compile(r"github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/*$", re.IGNORECASE)


def _repo_slug(url: str) -> str | None:
    """`owner/name` of a GitHub remote URL or `[HOST/]OWNER/REPO` selector, lower-cased."""
    value = url.strip()
    match = _GITHUB_SLUG_RE.search(value)
    if match:
        return f"{match.group(1)}/{match.group(2)}".casefold()
    parts = [part for part in value.split("/") if part]
    if "://" not in value and ":" not in value and len(parts) in (2, 3):
        return "/".join(parts[-2:]).removesuffix(".git").casefold()
    return None


def _protected_for(
    rules: ReleaseRules,
    facts: ReleaseFacts,
    git_globals: Sequence[str],
    *,
    extra_slugs: Iterable[str] = (),
) -> tuple[_Protected | None, list[tuple[str, str]]]:
    """The rule for the repository `facts`/`git_globals` describe, and its config entries.

    Raises `_Unknown` when the repository cannot be identified or its adapter cannot be read.
    """
    entries = facts.config_entries(git_globals)
    if entries is None:
        raise _Unknown("could not read which repository this is")
    slugs = _checkout_slugs(entries)
    slugs.update(slug.casefold() for slug in extra_slugs)
    return _protected_from(rules, facts, git_globals, slugs, entries)


def _checkout_slugs(entries: Sequence[tuple[str, str]]) -> set[str]:
    """Every `owner/name` the checkout's remotes may reach, each URL rewrite followed."""
    rewrites = [
        (name[len("url.") :].rsplit(".", 1)[0], value)
        for name, value in entries
        if name.lower().startswith("url.") and name.lower().endswith(("insteadof", "pushinsteadof"))
    ]
    urls = [
        value
        for name, value in entries
        if name.lower().startswith("remote.") and name.lower().endswith((".url", ".pushurl"))
    ]
    # Every rewrite git might apply is followed as well as the raw value: over-matching an identity
    # costs a false protection, under-matching one costs production.
    urls += [base + url[len(prefix) :] for url in urls for base, prefix in rewrites if url.startswith(prefix)]
    return {slug.casefold() for url in urls for slug in [_repo_slug(url)] if slug}


def _protected_from(
    rules: ReleaseRules,
    facts: ReleaseFacts,
    git_globals: Sequence[str],
    slugs: set[str],
    entries: list[tuple[str, str]],
) -> tuple[_Protected | None, list[tuple[str, str]]]:
    branches: list[str] = []
    workflows: list[str] = []
    if isinstance(rules.builtin, str):
        raise _Unknown(
            f"{OPERATOR_RULES_FILE.name} cannot be read, so the built-in protected branches are "
            "unknown"
        )
    for slug, (builtin_branches, builtin_workflows) in rules.builtin.items():
        if slug.casefold() in slugs:
            branches += builtin_branches
            workflows += builtin_workflows
    top = facts.toplevel(git_globals)
    if top is None:
        raise _Unknown("could not find the top of this worktree")
    if top:
        added = facts.adapter_release(top)
        if added == ADAPTER_UNREADABLE:
            raise _Unknown(f"{RELEASE_ADAPTER_FILE} cannot be read, so its protected branches are unknown")
        if isinstance(added, tuple):
            branches += added[0]
            workflows += added[1]
    if not branches and not workflows:
        return None, entries
    return _Protected(tuple(dict.fromkeys(branches)), tuple(dict.fromkeys(workflows))), entries


def _names_protected(ref: str, branches: Sequence[str]) -> bool:
    """Does a ref spelling name (or, as a glob, cover) one of the protected branches?

    `shop-prod`, `heads/shop-prod`, `refs/heads/shop-prod` all do, in any case: git
    resolves the first two to the third on the remote, and a false deny on a case variant costs a
    lane nothing. A trailing-component match also catches `refs/remotes/x/shop-prod`, which
    is harmless to deny.
    """
    value = ref.strip().casefold()
    if not value:
        return False
    for branch in branches:
        name = branch.casefold()
        if value == name or value.endswith("/" + name):
            return True
        if any(char in value for char in "*?["):
            for spelling in (name, f"heads/{name}", f"refs/heads/{name}"):
                if fnmatch.fnmatchcase(spelling, value):
                    return True
    return False


def _workflow_key(token: str) -> str:
    base = token.strip().split("@", 1)[0].rsplit("/", 1)[-1].casefold()
    for suffix in (".yml", ".yaml"):
        if base.endswith(suffix):
            return base[: -len(suffix)]
    return base


def _names_release_workflow(token: str, protected: _Protected) -> bool:
    key = _workflow_key(token)
    return bool(key) and key in {_workflow_key(name) for name in protected.workflows}


def _unreadable(token: str) -> bool:
    """A word whose value only exists at run time: `$BRANCH`, `${X}`, a backtick."""
    return "$" in token or "`" in token


def _split_git(args: Sequence[str]) -> tuple[list[str], str | None, list[str]]:
    """`(repository options, subcommand, the rest)` for a git argument list."""
    passed: list[str] = []
    index = 0
    total = len(args)
    while index < total:
        token = args[index]
        if token.startswith("-") and token != "-":
            name, eq, _value = token.partition("=")
            if name in _GIT_GLOBAL_VALUE_OPTIONS and not eq:
                value = args[index + 1] if index + 1 < total else ""
                if name in _GIT_REPOSITORY_OPTIONS:
                    passed += [token, value]
                index += 2
                continue
            if name in _GIT_REPOSITORY_OPTIONS:
                passed.append(token)
            index += 1
            continue
        return passed, token, list(args[index + 1 :])
    return passed, None, []


@dataclass
class _Push:
    """A `git push` command line, read without asking git anything."""

    remote: str | None
    refspecs: list[str]
    every_branch: bool = False
    tags_only: bool = False
    delete: bool = False


def _parse_push(rest: Sequence[str]) -> _Push:
    positionals: list[str] = []
    push = _Push(None, [])
    options_done = False
    index = 0
    while index < len(rest):
        token = rest[index]
        index += 1
        if not options_done and token == "--":
            options_done = True
            continue
        if not options_done and token.startswith("-") and token != "-":
            name, eq, _value = token.partition("=")
            if name in _GIT_PUSH_EVERY_BRANCH_FLAGS:
                push.every_branch = True
            elif name == "--tags":
                push.tags_only = True
            elif name == "--delete" or (
                not name.startswith("--") and "d" in name[1:] and "o" not in name[1:]
            ):
                push.delete = True
            if name in _GIT_PUSH_VALUE_FLAGS and not eq:
                index += 1
            continue
        positionals.append(token)
    push.remote = positionals[0] if positionals else None
    push.refspecs = positionals[1:]
    return push


def _config_values(entries: Sequence[tuple[str, str]], key: str) -> list[str]:
    folded = key.casefold()
    return [value for name, value in entries if name.casefold() == folded]


def _upstream_of(entries: Sequence[tuple[str, str]], branch: str) -> list[str]:
    """`branch.<name>.merge` values. The subsection is case-sensitive; git lower-cases the rest."""
    return [
        value
        for name, value in entries
        if name.startswith("branch.") and name.lower().endswith(".merge")
        and name[len("branch.") : -len(".merge")] == branch
    ]


def _push_finding_in(
    text: str,
    push: _Push,
    git_globals: list[str],
    protected: _Protected,
    entries: list[tuple[str, str]],
    facts: ReleaseFacts,
    context: _LineContext,
    env_unknowable: bool,
) -> str | None:
    """Would this push reach one of `protected.branches` in the repository `facts` describe?"""
    branches = protected.branches
    if push.every_branch:
        return f"{text} (pushes every branch, {branches[0]} included)"
    unknowable = (
        f"{text} (an earlier command on this line, or the environment, changes the branch or "
        "push configuration; push on its own, or name the destination: HEAD:<branch>)"
    )

    matching_spec = False
    named: list[str] = []  # refspecs without a `:`, whose destination git chooses
    for spec in push.refspecs:
        if spec.startswith("^"):
            continue  # a negative refspec excludes, it never pushes
        body = spec[1:] if spec.startswith("+") else spec
        if body == ":":
            matching_spec = True  # `git push origin :` pushes every matching branch
            continue
        if ":" in body:
            source, dest = body.split(":", 1)
            if _names_protected(dest or source, branches):
                return text
            continue
        if _names_protected(body, branches):
            return text
        named.append(body)
    if push.refspecs and not named and not matching_spec:
        return None
    if not push.refspecs and push.tags_only:
        return None

    # From here git chooses the destination, from its configuration and the checked-out branch.
    if env_unknowable or context.moved_config:
        return unknowable  # push.default or a remote push mapping may have changed on this line
    for name, value in entries:
        lowered = name.lower()
        if lowered.startswith("remote.") and lowered.endswith(".push"):
            mapping = value.strip().lstrip("+")
            if mapping == ":":
                matching_spec = matching_spec or not push.refspecs
            elif _names_protected(mapping.split(":", 1)[-1], branches):
                return f"{text} ({name} maps a push to {branches[0]})"
        if (
            lowered.startswith("remote.") and lowered.endswith(".mirror") and not push.refspecs
            and value.strip().lower() in ("true", "yes", "on", "1")
        ):
            return f"{text} ({name} mirrors every branch)"
    defaults = _config_values(entries, "push.default")
    push_default = defaults[-1].strip().lower() if defaults else "simple"
    if push_default == "tracking":
        push_default = "upstream"  # the deprecated synonym git still accepts

    for spec in named:
        if spec in ("HEAD", "@"):
            # `git push origin HEAD` sends the current branch to the same name, whatever
            # push.default says.
            if context.moved_head:
                return unknowable
            current = facts.current_branch(git_globals)
            if current is None:
                return f"{text} (could not read the current branch)"
            if _names_protected(current, branches):
                return f"{text} (HEAD is {current})"
            continue
        if push.delete or push_default != "upstream":
            continue  # the destination is the name itself
        if context.moved_upstream:
            return unknowable
        for upstream in _upstream_of(entries, _branch_name(spec)):
            if _names_protected(upstream, branches):
                return f"{text} ({spec} tracks {_branch_name(upstream)}, push.default=upstream)"

    if matching_spec or (not push.refspecs and push_default == "matching"):
        if context.moved_head or context.moved_upstream:
            return unknowable
        local = facts.local_branches(git_globals)
        if local is None:
            return f"{text} (could not list the local branches a matching push sends)"
        if any(_names_protected(name, branches) for name in local):
            return f"{text} (a matching push sends the local {branches[0]})"
    if not push.refspecs and not push.tags_only:
        if context.moved_head or context.moved_upstream:
            return unknowable
        current = facts.current_branch(git_globals)
        if current is None:
            return f"{text} (could not read the current branch)"
        if current and _names_protected(current, branches):
            return f"{text} (the current branch is {current})"
        if current and push_default in ("simple", "upstream"):
            for upstream in _upstream_of(entries, current):
                if _names_protected(upstream, branches):
                    return f"{text} ({current} tracks {_branch_name(upstream)})"
    return None


def _segment_env(
    segment_tokens: Sequence[str],
    effective: Sequence[str],
    context: _LineContext,
    rules: ReleaseRules,
) -> dict[str, str]:
    """The repository-relevant environment the command runs with: inherited, then `export`ed
    earlier on the line, then assigned inline in front of the command word (`GH_REPO=o/r gh ...`,
    `env GIT_DIR=x git`)."""
    env = {**rules.env, **(context.env or {})}
    prefix = list(segment_tokens[: max(0, len(segment_tokens) - len(effective))])
    for token in prefix:
        match = _ENV_ASSIGNMENT_RE.match(token)
        if match:
            env[match.group(1)] = match.group(2)
    return env


def _git_release_finding(
    effective: Sequence[str],
    *,
    unknown: bool,
    rules: ReleaseRules,
    context: _LineContext,
    env: Mapping[str, str],
) -> tuple[str, _Protected | None] | None:
    git_globals, subcommand, rest = _split_git(effective[1:])
    text = " ".join(effective)
    if subcommand is None and not unknown:
        return None
    # The environment the push runs with: `GIT_DIR`/`GIT_WORK_TREE` are followed, the rest of the
    # repository-changing variables make git's own choices unknowable.
    extra_globals: list[str] = []
    env_unknowable = False
    for name, value in env.items():
        if name in _GIT_ENV_FOLLOWED:
            if _unreadable(value):
                env_unknowable = True
            extra_globals += [_GIT_ENV_FOLLOWED[name], value]
        elif name.startswith(_GIT_ENV_UNKNOWABLE_PREFIXES):
            env_unknowable = True
    git_globals = extra_globals + git_globals
    if subcommand is not None and subcommand in _GIT_BUILTINS and subcommand != "push":
        return None  # a builtin that is not push reaches no branch; `git -C "$R" status` is fine
    if any(_unreadable(token) for token in git_globals):
        return f"{text} (repository not readable here; spell the path literally)", None
    if context.unknown_dir:
        if subcommand is None or subcommand == "push" or subcommand not in _GIT_BUILTINS:
            return (
                f"{text} (an earlier command on this line moves to a directory the guard cannot "
                "read; use a literal path or `git -C <path>`)",
                None,
            )
        return None

    for facts in context.facts(rules):
        sub, sub_rest, sub_globals = subcommand, list(rest), list(git_globals)
        try:
            if sub is None:
                # `git $(...)` / `xargs git`: the subcommand itself arrives at run time.
                protected, _entries = _protected_for(rules, facts, sub_globals)
                if protected is not None and protected.branches:
                    return f"{text} $(...) (subcommand not readable here)", protected
                continue
            # An alias can stand for `push` (`git p origin HEAD:x`); git expands it internally, so
            # neither the text nor the PATH shim ever sees the word. Look it up, two levels deep.
            for _level in range(2):
                if sub == "push" or sub in _GIT_BUILTINS:
                    break
                entries = facts.config_entries(sub_globals)
                if entries is None:
                    raise _Unknown(f"could not read whether `{sub}` is an alias for push")
                aliases = _config_values(entries, f"alias.{sub}")
                if not aliases:
                    break
                expansion = aliases[-1].strip()
                if expansion.startswith("!"):
                    if re.search(r"\bpush\b", expansion):
                        protected, _entries = _protected_for(rules, facts, sub_globals)
                        if protected is not None:
                            return f"{text} (alias {sub} runs a shell push)", protected
                    break
                try:
                    alias_tokens = shlex.split(expansion)
                except ValueError:
                    raise _Unknown(f"could not read alias {sub}") from None
                more_globals, sub, alias_rest = _split_git(alias_tokens)
                sub_globals += more_globals
                sub_rest = alias_rest + sub_rest
                if sub is None:
                    break
            if sub == "subtree" and "push" in sub_rest:
                protected, _entries = _protected_for(rules, facts, sub_globals)
                if protected is not None and any(
                    _names_protected(token, protected.branches) for token in sub_rest
                ):
                    return text, protected
                continue
            if sub != "push":
                continue
            push = _parse_push(sub_rest)
            remote_slug = _repo_slug(push.remote) if push.remote and (
                "://" in push.remote or "@" in push.remote
            ) else None
            protected, entries = _protected_for(
                rules, facts, sub_globals, extra_slugs=[remote_slug] if remote_slug else []
            )
            if protected is None or not protected.branches:
                if context.moved_config:
                    # `git remote set-url origin <protected> && git push ...`: the identity read
                    # above is the one from before the line ran.
                    return (
                        f"{text} (an earlier command on this line changes the remote or push "
                        "configuration; push on its own)",
                        None,
                    )
                continue
            if unknown:
                return f"{text} $(...) (target not readable here; name the branch literally)", protected
            if any(_unreadable(token) for token in [push.remote or "", *push.refspecs]):
                return f"{text} (target not readable here; name the branch literally)", protected
            hit = _push_finding_in(
                text, push, sub_globals, protected, entries, facts, context, env_unknowable
            )
            if hit:
                return hit, protected
        except _Unknown as exc:
            return f"{text} ({exc})", None
    return None


def _rerun_target(flags: Sequence[str]) -> tuple[list[str], str | None]:
    """`(run ids, repository)` named by a `gh run rerun`, read the way `_rerun_is_failed_only`
    reads its flags."""
    ids: list[str] = []
    repo: str | None = None
    index = 0
    while index < len(flags):
        token = flags[index]
        index += 1
        if token == "--":
            ids.extend(flags[index:])
            break
        if not token.startswith("-") or token == "-":
            ids.append(token)
            continue
        flag, has_value, value = token.partition("=")
        if flag in _GH_RUN_RERUN_VALUE_FLAGS or flag in _GH_RUN_RERUN_SKIP_VALUE_FLAGS:
            if not has_value:
                value = flags[index] if index < len(flags) else ""
                index += 1
            if flag in _GH_RUN_RERUN_VALUE_FLAGS:
                repo = value
            continue
        if flag.startswith("-R") and not flag.startswith("--"):
            repo = token[2:]
    return ids, repo


def _pr_merge_target(flags: Sequence[str]) -> tuple[list[str], str | None, set[str]] | None:
    """`(selectors, repository, boolean flags in effect)` of a `gh pr merge`, or None for a flag
    this rule has not read (which denies on a protected project). A boolean flag is read the way
    pflag reads it: `--disable-auto=false` is OFF, and the last spelling wins."""
    selectors: list[str] = []
    repo: str | None = None
    seen: set[str] = set()
    index = 0
    while index < len(flags):
        token = flags[index]
        index += 1
        if token == "--":
            selectors.extend(flags[index:])
            break
        if not token.startswith("-") or token == "-":
            selectors.append(token)
            continue
        if token.startswith("--"):
            flag, has_value, value = token.partition("=")
            if flag in _GH_PR_MERGE_BOOL_FLAGS:
                if has_value and value not in _GO_TRUE | _GO_FALSE:
                    return None
                if has_value and value in _GO_FALSE:
                    seen.discard(flag)
                else:
                    seen.add(flag)
                continue
            if flag in _GH_PR_MERGE_VALUE_FLAGS:
                if not has_value:
                    value = flags[index] if index < len(flags) else ""
                    index += 1
                if flag == "--repo":
                    repo = value
                continue
            return None
        cluster = token[1:]
        for position, char in enumerate(cluster):
            if char in _GH_PR_MERGE_SHORT_BOOL:
                seen.add(f"-{char}")
                continue
            if char in _GH_PR_MERGE_SHORT_VALUE:
                value = cluster[position + 1 :].removeprefix("=")
                if not value:
                    value = flags[index] if index < len(flags) else ""
                    index += 1
                if char == "R":
                    repo = value
                break
            return None
    return selectors, repo, seen


def _is_release_run(info: dict, protected: _Protected) -> bool:
    for key in ("name", "path"):
        value = info.get(key)
        if isinstance(value, str) and value and _names_release_workflow(value, protected):
            return True
    branch = info.get("head_branch")
    return isinstance(branch, str) and _names_protected(branch, protected.branches)


def _gh_protected(
    rules: ReleaseRules, context: _LineContext, repo: str | None
) -> list[tuple[ReleaseFacts, _Protected | None]]:
    """The rule for every directory a `gh` command may run in, given the repository it names.

    `-R`/`GH_REPO` decide which repository `gh` acts on; the directory supplies the adapter (and,
    without them, the repository too). Raises `_Unknown`.
    """
    slug = _repo_slug(repo) if repo else None
    if repo and slug is None:
        raise _Unknown(f"could not read the repository {repo}")
    return [
        (facts, _protected_for(rules, facts, [], extra_slugs=[slug] if slug else [])[0])
        for facts in context.facts(rules)
    ]


def _entries_or_unknown(facts: ReleaseFacts) -> list[tuple[str, str]]:
    entries = facts.config_entries([])
    if entries is None:
        raise _Unknown("could not read which repository this is")
    return entries


def _merge_protected(found: Iterable[_Protected | None]) -> _Protected | None:
    branches: list[str] = []
    workflows: list[str] = []
    for item in found:
        if item is not None:
            branches += item.branches
            workflows += item.workflows
    if not branches and not workflows:
        return None
    return _Protected(tuple(dict.fromkeys(branches)), tuple(dict.fromkeys(workflows)))


def _gh_release_finding(
    effective: Sequence[str],
    *,
    unknown: bool,
    generally_allowed: bool,
    rules: ReleaseRules,
    context: _LineContext,
    env: Mapping[str, str],
) -> tuple[str, _Protected | None] | None:
    """The offending text when this `gh` call releases to a protected branch, else None.

    A shape the general rules already deny is only re-labelled here, best effort (no GitHub lookup
    is spent on it); a shape they allow -- a failed-jobs re-run, a merge -- is looked up before it
    is let through, and denied when the lookup cannot be made.
    """
    text = " ".join(effective)
    leading, subcommand, after = _split_at_command_word(effective[1:], _GH_ROOT_BOOL_FLAGS)
    if subcommand is None:
        return None
    rest = leading + after
    name = subcommand.lower()
    env_repo = env.get("GH_REPO") or None
    if name in ("workflow", "api"):
        # The one dispatch the general rules ADMIT (ALLOWED_GH_WORKFLOW_DISPATCH) is looked up
        # before it is let through, against the repository its `-R` names, and denied when the
        # lookup cannot be made. Every other workflow action is denied anyway and only relabelled.
        dispatch = _dispatch_target(rest) if name == "workflow" and generally_allowed else None
        if name == "workflow":
            action = _split_at_command_word(rest)[1]
            if action is None or action.lower() in ALLOWED_GH_WORKFLOW_ACTIONS:
                return None
        elif generally_allowed:
            return None
        if dispatch is not None:
            if "GH_HOST" in env:
                return f"{text} (GH_HOST changes where the dispatch would go; drop it)", None
            # Only a checkout of the `-R` repository carries that repository's adapter, and so its
            # protected branches: run from anywhere else, a dispatch would be judged by built-ins
            # alone (Codex review, P1). The nightly dispatches from a checkout of that repository.
            try:
                elsewhere = [
                    facts
                    for facts in context.facts(rules)
                    if dispatch[0] not in _checkout_slugs(_entries_or_unknown(facts))
                ]
            except _Unknown as exc:
                return f"{text} ({exc})", None
            if elsewhere:
                return (
                    f"{text} (run it from a {dispatch[0]} checkout, so that repository's protected "
                    "branches apply)",
                    None,
                )
            try:
                protected = _merge_protected(
                    found for _facts, found in _gh_protected(rules, context, dispatch[0])
                )
            except _Unknown as exc:
                return f"{text} ({exc})", None
            if protected is not None:
                for value in dispatch[1]:
                    for part in re.split(r"[,\s]+", value):
                        part = part.rstrip("/")
                        if part and (
                            _names_release_workflow(part, protected)
                            or _names_protected(part, protected.branches)
                        ):
                            return text, protected
        else:
            if context.unknown_dir:
                return None  # denied anyway by the general rules; no rule to name
            try:
                protected = _merge_protected(
                    found for _facts, found in _gh_protected(rules, context, env_repo)
                )
            except _Unknown:
                return None
        if protected is None:
            return None
        if name == "workflow":
            before, _action, tail = _split_at_command_word(rest)
            for token in before + tail:
                glued = token[2:] if token.startswith("-") and not token.startswith("--") else ""
                for part in [*token.split("="), *glued.split("=")]:
                    if _names_release_workflow(part, protected) or _names_protected(
                        part, protected.branches
                    ):
                        return text, protected
            return None
        _method, endpoint, _writes = _parse_gh_api(rest)
        parts = [part.casefold() for part in (endpoint or "").split("?", 1)[0].split("/") if part]
        if any(part in _RELEASE_API_SEGMENTS for part in parts) or any(
            _names_protected(part, protected.branches) for part in parts
        ):
            return text, protected
        return None
    if not generally_allowed or name not in ("run", "pr"):
        return None
    before, action, tail = _split_at_command_word(rest)
    if name == "run" and action != "rerun":
        return None
    if name == "pr" and action != "merge":
        return None
    target: tuple[list[str], str | None, set[str]] | None = None
    ids: list[str] = []
    selectors: list[str] = []
    seen: set[str] = set()
    if name == "run":
        ids, repo = _rerun_target(before + tail)
    else:
        target = _pr_merge_target(before + tail)
        if target is None:
            selectors, repo, seen = [], None, set()
        else:
            selectors, repo, seen = target
            if "--disable-auto" in seen and not (seen & _GH_PR_MERGE_ACTING_FLAGS):
                return None  # switching auto-merge OFF releases nothing
    if repo is None and name == "pr" and selectors and selectors[0].startswith(("https://", "http://")):
        repo = _repo_slug(selectors[0].split("/pull/", 1)[0])  # the URL names the repository
    repo = repo or env_repo
    directory_matters = repo is None
    if (repo is not None and _unreadable(repo)) or (directory_matters and context.unknown_dir):
        return f"{text} (the repository is not readable here; pass -R owner/repo)", None
    if "GH_HOST" in env:
        return f"{text} (GH_HOST changes where the lookup would go; drop it)", None
    try:
        rules_by_dir = _gh_protected(rules, context, repo)
    except _Unknown as exc:
        return f"{text} ({exc})", None
    protected = _merge_protected(found for _facts, found in rules_by_dir)
    if protected is None or not protected.branches:
        return None  # an unprotected repository keeps the general rules, with no GitHub lookup
    if name == "run":
        if unknown or len(ids) != 1 or not ids[0].isdigit():
            return f"{text} (needs one literal run id to check it is not a release run)", protected
        lookups = [rules.facts] if repo is not None else [facts for facts, _found in rules_by_dir]
        for facts in lookups:
            info = facts.run_info(ids[0], repo)
            if info is None:
                return f"{text} (could not look up which workflow run {ids[0]} belongs to)", protected
            if _is_release_run(info, protected):
                return (
                    f"{text} ({info.get('name') or info.get('path')} on {info.get('head_branch')})",
                    protected,
                )
        return None
    if target is None:
        return f"{text} (a flag the release rule has not read)", protected
    if unknown or len(selectors) > 1 or any(_unreadable(item) for item in selectors):
        return f"{text} (needs a literal pull request to check its base)", protected
    selector = selectors[0] if selectors else None
    if context.retargeted_pr or (selector is None and context.moved_head):
        return (
            f"{text} (an earlier command on this line changes the pull request or branch; merge "
            "on its own, naming the pull request)",
            protected,
        )
    by_url = (selector or "").startswith(("https://", "http://"))
    lookups = [rules.facts] if repo is not None or by_url else [f for f, _found in rules_by_dir]
    for facts in lookups:
        base = facts.pr_base(selector, repo)
        if base is None:
            return f"{text} (could not read the pull request's base branch)", protected
        if _names_protected(base, protected.branches):
            return f"{text} (base is {base})", protected
    return None


def _names_the_github_api(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in GITHUB_ENDPOINT_MARKERS)


def _shell_payloads(tokens: Sequence[str]) -> list[str]:
    """The inner command text a shell runner would execute.

    `bash -c 'gh issue create'` puts the whole inner command in ONE token, so a tokenizer that
    stopped at the top level would wave it through. `decide` recurses into these instead.
    """
    name = _basename(tokens[0]).lower()
    if name == "eval":
        return [" ".join(tokens[1:])] if len(tokens) > 1 else []
    payloads: list[str] = []
    index = 1
    total = len(tokens)
    while index < total:
        token = tokens[index]
        index += 1
        if token != "--command" and not _SHELL_COMMAND_CLUSTER_RE.fullmatch(token):
            continue
        # The command string is the first word after this that is not an option. `-o name` and
        # `-O name` take the next word as their value, in a cluster too (`-oc pipefail`), and
        # after `--` the next word is the command string whatever it looks like.
        skip = _option_values(token)
        while index < total:
            word = tokens[index]
            index += 1
            if skip:
                skip -= 1
                continue
            # A lone `-` or `+` ends the options too, in bash, sh, zsh, dash and ksh alike.
            if word in ("--", "-", "+"):
                if index < total:
                    payloads.append(tokens[index])
                    index += 1
                break
            if _is_redirection(word):
                index += 1  # and its target
                continue
            if len(word) > 1 and word[0] in "-+":
                skip = _option_values(word)
                continue
            payloads.append(word)
            break
    return payloads


#: A shell's short-option cluster that carries `-c`: `-c`, `-lc`, `-ec`, `-euxc`.
_SHELL_COMMAND_CLUSTER_RE = re.compile(r"-[A-Za-z]*c[A-Za-z]*")


def _option_values(word: str) -> int:
    """How many following words a shell option cluster takes as values (one per `o` or `O`)."""
    letters = word[1:]
    return sum(letter in "oO" for letter in letters) if letters.isalpha() else 0


def _herestring_payloads(tokens: Sequence[str]) -> list[str]:
    """The word after a `<<<`, which the shell feeds to the command as its stdin.

    A herestring is a `-c` payload in different punctuation: `bash <<< "gh issue create"` and
    `bash -c "gh issue create"` run the same thing, and only one of them used to be read.
    """
    return [
        tokens[index + 1]
        for index, token in enumerate(tokens[:-1])
        if token == _HERESTRING
    ]


def _env_split_payloads(tokens: Sequence[str]) -> list[str]:
    """The string `env -S` would split into a command line -- `-c` under a third name.

    Read from the RAW segment tokens rather than the unwrapped ones, because `env` is a wrapper:
    unwrapping it leaves the payload sitting where a command word should be, as one long word that
    is not `gh`, which is exactly how this shape got through.
    """
    payloads: list[str] = []
    value_flags = _WRAPPER_VALUE_FLAGS["env"] | {"-S"}
    total = len(tokens)
    for start, word in enumerate(tokens):
        if _basename(word).lower() != "env":
            continue
        # env's options are the words straight after it, up to the first one that is not an
        # option, the way getopt reads them: a `-S` after the command word is that command's.
        index = start + 1
        while index < total:
            token = tokens[index]
            index += 1
            if token == "-":
                continue  # `env -` is `env -i`
            if not token.startswith("-") or token == "--":
                break
            if token.startswith("--"):
                name, sep, inline = token.partition("=")
                # getopt_long takes any unambiguous prefix: `--s` and `--split` are `--split-string`.
                if len(name) > 2 and _ENV_SPLIT_FLAGS[0].startswith(name):
                    if sep:
                        payloads.append(inline)
                    elif index < total:
                        payloads.append(tokens[index])
                        index += 1
                elif not sep and any(
                    flag.startswith("--") and flag.startswith(name) for flag in value_flags
                ):
                    index += 1
                continue
            # A short cluster, letter by letter: `-vS '...'`, `-iS'...'`, `-u FOO`.
            found = _cluster_value_letter(token, value_flags)
            if found is None:
                continue
            letter, glued = found
            if not glued and index < total:
                glued = tokens[index]
                index += 1
            if letter == "S" and glued:
                payloads.append(glued)
    return payloads


def _find_exec_payloads(tokens: Sequence[str]) -> list[str]:
    """The command `find -exec` runs, which is a command word the segment's head is not."""
    payloads: list[str] = []
    index = 0
    while index < len(tokens):
        if tokens[index] not in _FIND_EXEC_FLAGS:
            index += 1
            continue
        index += 1
        argv: list[str] = []
        while index < len(tokens) and tokens[index] not in (";", "+"):
            argv.append(tokens[index])
            index += 1
        if argv:
            payloads.append(shlex.join(argv))
    return payloads


def _literal_text(tokens: Sequence[str]) -> str:
    """What a `printf`/`echo` segment would put on its stdout, as far as this module can tell."""
    return " ".join(token for token in tokens[1:] if not token.startswith("-"))


def _nested_payloads(segment: Segment, effective: Sequence[str], name: str) -> list[str]:
    """Every inner command TEXT this segment would run through another program.

    Each entry is gated on the head command word, so a `grep -e "..."` or an `echo -exec ..."` is
    not read as an invocation of something. What is NOT here is as load-bearing as what is: a
    payload this module cannot see as literal text -- `python gen.py | sh`, a file written then
    sourced, an HTTP client of the lane's own -- is not caught, and the module docstring says so
    rather than implying a completeness the design does not have.
    """
    payloads: list[str] = []
    if name in _SHELL_RUNNERS:
        payloads.extend(_shell_payloads(effective))
        payloads.extend(_herestring_payloads(segment.tokens))
    if name == "env" or any(_basename(token).lower() == "env" for token in segment.tokens):
        payloads.extend(_env_split_payloads(segment.tokens))
    if name == "find":
        payloads.extend(_find_exec_payloads(segment.tokens))
    return payloads


@dataclass(frozen=True)
class _Finding:
    """What a scan found: the offending text and, for a release-branch finding, its rule."""

    matched: str
    release: bool = False
    #: The rule of the repository the finding is about; None when it could not be identified.
    protected: _Protected | None = None


#: The release reason when the repository (and so its branch names) could not be identified.
UNKNOWN_RELEASE_PREFIX = (
    "This may reach a protected production branch with real users; a human decides every "
    "release. Ask the operator. Denied: "
)


def _segment_denial(
    segment: Segment,
    depth: int,
    *,
    upstream: Segment | None = None,
    release: ReleaseRules | None = None,
    context: _LineContext | None = None,
) -> _Finding | None:
    """The offending text of this segment, or None when the segment reaches nothing guarded.

    `upstream` is the segment PIPED into this one, and it is read for exactly one shape: a
    `printf`/`echo` literal piped into a shell (`printf 'gh issue create\\n' | sh`), where the
    payload arrives through stdin instead of through `-c`. Only a literal is read; a generated
    payload is text this module never sees.

    `release` finds the protected release branches of whatever repository the segment acts on. It
    is checked BEFORE the general rules give their verdict, so a release denial carries the release
    reason, and only on `gh` and `git`: those are the two command words that move a branch or a
    deployment.
    """
    effective, arg_fed = _unwrap(segment.tokens)
    # An EMPTY unwrap is not "nothing to check": `env -S "gh issue create"` unwraps to nothing at
    # all, because the payload sits in a flag rather than in a command word. The payload pass below
    # reads the raw tokens, so it still sees it.
    name = _basename(effective[0]).lower() if effective else ""
    text = " ".join(effective)
    unknown = segment.substituted or arg_fed
    line = context or _LineContext([""])
    if name == "gh":
        allowed = _gh_allowed(effective, substituted=segment.substituted, arg_fed=arg_fed)
        if release is not None:
            hit = _gh_release_finding(
                effective,
                unknown=unknown,
                generally_allowed=allowed,
                rules=release,
                context=line,
                env=_segment_env(segment.tokens, effective, line, release),
            )
            if hit:
                return _Finding(hit[0], release=True, protected=hit[1])
        if allowed:
            return None
        if len(effective) == 1:
            return _Finding(
                f"{text} $(...)" if segment.substituted else f"{text} (arguments from stdin)"
            )
        return _Finding(text)
    if name == "git" and release is not None:
        hit = _git_release_finding(
            effective,
            unknown=unknown,
            rules=release,
            context=line,
            env=_segment_env(segment.tokens, effective, line, release),
        )
        if hit:
            return _Finding(hit[0], release=True, protected=hit[1])
    if name in _NET_TOOLS or name.startswith(_SCRIPT_RUNNERS):
        return _Finding(text) if _names_the_github_api(text) else None
    if name in _SHELL_RUNNERS and _names_the_github_api(text):
        return _Finding(text)
    if depth >= MAX_RECURSION:
        return None
    payloads = _nested_payloads(segment, effective, name)
    if name in _SHELL_RUNNERS and upstream is not None:
        upstream_effective, _ = _unwrap(upstream.tokens)
        if upstream_effective and _basename(upstream_effective[0]).lower() in _LITERAL_PRINTERS:
            payloads.append(_literal_text(upstream_effective))
    for payload in payloads:
        inner = _scan(payload, depth + 1, release, line)
        if inner is not None:
            return inner
    return None


def _scan(
    command: str,
    depth: int,
    release: ReleaseRules | None = None,
    context: _LineContext | None = None,
) -> _Finding | None:
    segments = tokenize(command)
    if segments is None:
        return _Finding(f"unparseable shell (a builder lane fails closed): {command}")
    if context is None:
        context = _LineContext([""])
    for index, segment in enumerate(segments):
        previous = segments[index - 1] if index else None
        found = _segment_denial(
            segment,
            depth,
            upstream=previous if previous is not None and previous.piped else None,
            release=release,
            context=context,
        )
        if found:
            return found
        if release is not None:
            _track_line(context, _unwrap(segment.tokens)[0])
    return None


def decide(command: str, *, builder: bool, release: ReleaseRules | None = None) -> Decision:
    """The whole predicate. A human is allowed everything, before any parsing happens.

    That ordering is deliberate, not an optimisation: it means there is no shell text a human can
    type that this module can get wrong, so the guard cannot regress the people it was never meant
    to bind -- and the human case in the test file is an assertion about this line. It also means
    a human never pays for a release lookup: `release.facts` is only consulted for a builder.

    `release` finds the protected release branches of the repository each command acts on
    (`release_rules`); None leaves the release rule out entirely.
    """
    if not builder:
        return ALLOWED
    if not isinstance(command, str) or not command.strip():
        return ALLOWED
    found = _scan(command, 0, release)
    if found is None:
        return ALLOWED
    if found.release:
        prefix = found.protected.reason_prefix() if found.protected else UNKNOWN_RELEASE_PREFIX
        return _deny(found.matched, prefix, release=True)
    return _deny(found.matched)


def decide_argv(
    argv: Iterable[str], *, builder: bool, release: ReleaseRules | None = None
) -> Decision:
    """The same predicate over an ALREADY-SPLIT argv (the `gh` and `git` shims' path).

    Re-quoted rather than space-joined: the caller's shell already did the splitting, so a plain
    join would re-interpret a PR body that merely MENTIONS `gh issue create` as shell syntax and
    deny a perfectly good `gh pr create`.
    """
    return decide(shlex.join(list(argv)), builder=builder, release=release)


# ----------------------------------------------------------------------------- the ledger evidence


def _lane_data(target: Path):
    """The lane's adapter view, or None when this tree has no adapter to write a ledger into."""
    from tautline_methodology import cli as cli_module

    namespace = argparse.Namespace(target=Path(target), project=None)
    data, _project_path, resolved = cli_module.lane_project(namespace, lean_ok=True)
    return data, resolved


def record_denial(
    target: Path, command: str, matched: str, cwd: str, *, release: bool = False
) -> None:
    """Append the denial to the lane's event log. NEVER raises, NEVER prints.

    Never raises because a ledger failure must not turn a deny into a crash (or, worse, into an
    allow). Never prints because the hook's stdout is a JSON channel the harness parses -- a
    stray warning line there would corrupt the decision it is carrying.
    """
    try:
        from tautline_methodology import cli as cli_module

        data, resolved = _lane_data(target)
        safe_command = cli_module.redact_secrets(command)[:EVENT_COMMAND_MAX_CHARS]
        cli_module.write_event(
            data,
            resolved,
            event=DENIAL_EVENT_NAME,
            severity="block",
            plain=(
                f"builder guard denied a release to a protected branch: {matched}"
                if release
                else f"builder guard denied a GitHub command: {matched}"
            )[:200],
            next_action=(
                "a human decides every release; ask the operator"
                if release
                else "use `tautline board|issue|debt` for issues and the board"
            ),
            refs={
                "command": safe_command,
                "matched": matched[:MATCHED_MAX_CHARS],
                "cwd": str(cwd)[:200],
                "rule": "release" if release else "board",
            },
        )
    except BaseException:  # noqa: BLE001 - the ledger is evidence, never a gate on the decision
        return


def _denial_rows(target: Path) -> list[dict]:
    from tautline_methodology import cli as cli_module

    data, resolved = _lane_data(target)
    _human, jsonl, _lock = cli_module.observability_event_paths(data, resolved)
    rows: list[dict] = []
    try:
        text = jsonl.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return rows
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("event") == DENIAL_EVENT:
            rows.append(row)
    return rows


# --------------------------------------------------------------------------------------- the shim

SHIM_DIR = Path("~/.config/minervit/builder-shim")

#: POSIX sh, and SHELL BUILTINS ONLY after the guard call: `cd`, `pwd`, `test`, `printf` and
#: `command` are builtins, so the shim still works on a PATH that has no /usr/bin on it.
#:
#: Its own directory is BAKED IN at generation time rather than derived from `$0`. The first
#: version derived it with `dirname`, which is an external binary: on a PATH without one, `$0`'s
#: directory came out as the CWD, the "skip my own directory" test never matched, and the shim
#: exec'd ITSELF -- a fork bomb, found by the test below that now pins exit 127. `$0` is no better
#: a source: a shell that finds this script through PATH sets it to the bare word `gh`.
_SHIM_TEMPLATE = """#!/bin/sh
{marker} Do not edit; it is rewritten on every call.
#
# Prepend this directory to PATH in a builder lane whose harness has no PreToolUse hook (Codex and
# friends). A HUMAN shell is unaffected even with the shim on PATH: the guard is a no-op unless
# `builder_role_active()` says builder, so every command falls straight through to the real `{tool}`.
shim_dir={shim_dir}
shim_dir_real=$(CDPATH= cd -- "$shim_dir" 2>/dev/null && pwd -P)
{gate_setup}
if {gate}command -v tautline >/dev/null 2>&1; then
    # The guard's stderr is CAPTURED, not passed through, and its exit 2 is not trusted on its own.
    # An installed `tautline` older than the `builder-guard` verb answers argparse's "invalid
    # choice" with exit 2 for every argv -- indistinguishable from a deny unless something asks.
    # A human is told to leave this shim on PATH, so trusting that 2 bricked their `gh`: every
    # invocation exit 2 with argparse noise on stderr, from a control whose whole premise is that
    # humans never notice it. So: probe `--help`, exactly as the PreToolUse hook does, and print
    # the captured reason only when the CLI that produced the 2 actually has the verb.
    guard_stderr=$(tautline builder-guard --argv -- {tool} "$@" 2>&1 >/dev/null)
    guard_status=$?
    if [ "$guard_status" -eq 2 ] && tautline builder-guard --help >/dev/null 2>&1; then
        printf '%s\n' "$guard_stderr" >&2
        exit 2
    fi
fi

real_tool=""
IFS=:
for entry in $PATH; do
    [ -n "$entry" ] || entry=.
    if [ "$entry" = "$shim_dir" ]; then
        continue
    fi
    resolved=$(CDPATH= cd -- "$entry" 2>/dev/null && pwd -P)
    if [ -n "$resolved" ] && [ -n "$shim_dir_real" ] && [ "$resolved" = "$shim_dir_real" ]; then
        continue
    fi
    if [ -f "$entry/{tool}" ] && [ -x "$entry/{tool}" ]; then
        real_tool="$entry/{tool}"
        break
    fi
done
unset IFS

if [ -z "$real_tool" ]; then
    echo "{tool}: not found on PATH outside the tautline builder shim ($shim_dir)" >&2
    exit 127
fi
exec "$real_tool" "$@"
"""

#: `git` runs constantly -- editors, test suites and `tautline` itself call it -- and the guard has
#: an opinion about one of its subcommands. So the `git` shim asks the guard only when a word of
#: the command line is `push`, or when the first word that is not an option is not one of git's own
#: commands (an alias such as `git p` -- git expands it internally, so no later shim call would see
#: the push). Shell builtins alone: an ordinary git call costs one loop over its arguments, and the
#: guard's own git lookups (never a push, always a builtin) cannot recurse.
_GIT_SHIM_GATE_SETUP = """
needs_guard=0
seen_word=0
for arg in "$@"; do
    if [ "$arg" = push ]; then
        needs_guard=1
    fi
    if [ "$seen_word" -eq 0 ]; then
        case "$arg" in
            -*) ;;
            {builtins}) seen_word=1 ;;
            *) seen_word=1; needs_guard=1 ;;
        esac
    fi
done
"""


def _shim_text(directory: Path, tool: str) -> str:
    gated = tool == "git"
    return _SHIM_TEMPLATE.format(
        marker=SHIM_MARKER,
        shim_dir=shlex.quote(str(directory)),
        tool=tool,
        gate_setup=(
            _GIT_SHIM_GATE_SETUP.replace("{builtins}", "|".join(sorted(_GIT_BUILTINS)))
            if gated
            else ""
        ),
        gate='[ "$needs_guard" -eq 1 ] && ' if gated else "",
    )


#: The `gh` shim's template, with only `{shim_dir}` left to fill (what `shim_script` renders).
GH_SHIM_TEMPLATE = _SHIM_TEMPLATE.format(
    marker=SHIM_MARKER, shim_dir="{shim_dir}", tool="gh", gate_setup="", gate=""
)
#: The tools a shim directory carries: `gh` for the board and CI, `git` for pushes to a protected
#: release branch (see `ReleaseRules`).
SHIM_TOOLS = ("gh", "git")


def shim_script(directory: Path, tool: str = "gh") -> str:
    return _shim_text(directory, tool)


def ensure_shim_dir(root: Path | None = None) -> Path:
    """Create or refresh the shim directory idempotently and return it."""
    directory = Path(root).expanduser() if root is not None else SHIM_DIR.expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    for tool in SHIM_TOOLS:
        script = directory / tool
        wanted = shim_script(directory, tool)
        try:
            current = script.read_text(encoding="utf-8")
        except OSError:
            current = ""
        if current != wanted:
            script.write_text(wanted, encoding="utf-8")
        script.chmod(0o755)
    return directory


# ------------------------------------------------------------------------------------- the surface

DENY_HOOK_EVENT = "PreToolUse"
MALFORMED_MATCHED = "malformed PreToolUse payload"


def _deny_object(reason: str) -> str:
    return json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": DENY_HOOK_EVENT,
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    )


def _block(target: Path, command: str, decision: Decision, *, cwd: str, emit_json: bool) -> int:
    record_denial(target, command, decision.matched, cwd, release=decision.release)
    if emit_json:
        print(_deny_object(decision.reason))
    print(decision.reason, file=sys.stderr)
    return 2


def _role(target: Path, environ: Mapping[str, str] | None = None) -> bool:
    """Is THIS process a builder lane? One predicate, and the environment is never read here.

    `environ=None` is passed straight through to `builder_role_active`, whose `resolve_env` is the
    framework's single environment chokepoint (and the reason it handles the TAUTLINE_/MINERVIT_
    alias pair). Reading the process environment directly in this module would put a second reader
    of the same fact beside it -- which is what `tests/test_env_reads_use_resolver.py` polices.
    """
    try:
        return builder_role_active(target, environ)
    except Exception:  # noqa: BLE001 - an unreadable marker is not a builder marker
        return False


UNEXPECTED_MATCHED = "the guard could not evaluate this command"


def _hook(args: argparse.Namespace) -> int:
    """Contained: an unexpected error here resolves to the SAME answer as a malformed payload.

    `builder-guard` does not end in `-hook`, so `dispatch_command`'s fail-open contract does not
    cover it -- and that is correct, because failing open is only right for humans. Without this
    wrapper an unexpected exception would print a traceback and exit 1, which a harness reads as
    ALLOW: the guard would fail open for a BUILDER, quietly, on the one path where it matters.
    """
    try:
        return _hook_decision(args)
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - the direction of the failure is what is load-bearing
        if not _role(Path(args.target)):
            return 0
        return _block(
            Path(args.target),
            "",
            _deny(UNEXPECTED_MATCHED),
            cwd=str(args.target),
            emit_json=True,
        )


def _hook_decision(args: argparse.Namespace) -> int:
    target = Path(args.target)
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    payload: dict | None = None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            payload = parsed
    except ValueError:
        payload = None

    cwd_text = ""
    if payload is not None:
        candidate = payload.get("cwd")
        if isinstance(candidate, str) and candidate.strip():
            cwd_text = candidate.strip()
    root = Path(cwd_text) if cwd_text else target

    if not _role(root):
        # THE HUMAN PATH, and it is the first exit for a reason: silent, exit 0, nothing parsed.
        return 0

    if payload is None:
        # Fail-open is the priority for humans, and we already know this is not one. A builder lane
        # whose payload we cannot read is a builder lane whose command we cannot check.
        return _block(
            root, "", _deny(MALFORMED_MATCHED), cwd=str(root), emit_json=True
        )

    if payload.get("tool_name") != "Bash":
        return 0

    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return _block(root, "", _deny(MALFORMED_MATCHED), cwd=str(root), emit_json=True)

    decision = decide(command, builder=True, release=release_rules(root))
    if decision.allowed:
        return 0
    return _block(root, command, decision, cwd=str(root), emit_json=True)


def _argv_mode(args: argparse.Namespace) -> int:
    """Contained like `_hook`: the shims read any exit other than 2 as "not a deny" and exec the
    real tool, so an unexpected error here must be a DENY for a builder, never a traceback."""
    target = Path(args.target)
    argv = list(args.command or [])
    if not argv:
        return 0
    if not _role(target):
        return 0
    try:
        # The shimmed command runs in this process's directory, so that is where the repository
        # it acts on is found -- not `--target`.
        decision = decide_argv(argv, builder=True, release=release_rules(Path.cwd()))
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - the direction of the failure is what is load-bearing
        decision = _deny(UNEXPECTED_MATCHED)
    if decision.allowed:
        return 0
    return _block(target, shlex.join(argv), decision, cwd=str(target), emit_json=False)


def _shim_mode(args: argparse.Namespace) -> int:
    print(ensure_shim_dir())
    return 0


def _report_mode(args: argparse.Namespace) -> int:
    from tautline_methodology import cli as cli_module

    target = Path(args.target)
    rows = _denial_rows(target)
    print(f"builder_guard_denials: {len(rows)}")
    if not rows:
        print("builder_guard_note: no denial recorded on this lane -- the guard has caught nothing")
        return 0
    for row in rows[-REPORT_LIMIT:]:
        refs = row.get("refs") if isinstance(row.get("refs"), dict) else {}
        stamp = cli_module._ledger_safe(row.get("ts", "?"), 40)
        matched = cli_module._ledger_safe(refs.get("matched", ""), MATCHED_MAX_CHARS)
        command = cli_module._ledger_safe(refs.get("command", ""), EVENT_COMMAND_MAX_CHARS)
        print(f"{stamp} denied: {matched} | command: {command}")
    return 0


def builder_guard_command(args: argparse.Namespace) -> int:
    """`tautline builder-guard`: one predicate, four surfaces."""
    modes = [bool(args.hook), bool(args.argv), bool(args.shim_dir), bool(args.report)]
    if sum(modes) != 1:
        raise SystemExit(
            "builder-guard needs exactly one of --hook, --argv, --shim-dir, --report"
        )
    if args.shim_dir:
        return _shim_mode(args)
    if args.report:
        return _report_mode(args)
    if args.argv:
        return _argv_mode(args)
    return _hook(args)


__all__ = [
    "ADAPTER_UNREADABLE",
    "ALLOWED_GH_AUTH_ACTIONS",
    "ALLOWED_GH_REPO_ACTIONS",
    "ALLOWED_GH_RUN_ACTIONS",
    "ALLOWED_GH_SEARCH_TARGETS",
    "ALLOWED_GH_SUBCOMMANDS",
    "ALLOWED_GH_WORKFLOW_ACTIONS",
    "BUILTIN_PROTECTED_RELEASES",
    "DENIAL_EVENT",
    "DENIAL_EVENT_NAME",
    "Decision",
    "EVENT_COMMAND_MAX_CHARS",
    "GH_SHIM_TEMPLATE",
    "LOOKUP_BUDGET_SECONDS",
    "LiveFacts",
    "MATCHED_MAX_CHARS",
    "OPERATOR_RULES_FILE",
    "OPERATOR_RULES_SCHEMA",
    "OPERATOR_RULES_UNREADABLE",
    "OperatorRules",
    "REASON_PREFIX",
    "RELEASE_ADAPTER_FILE",
    "ReleaseFacts",
    "ReleaseRules",
    "SHIM_DIR",
    "SHIM_MARKER",
    "SHIM_TOOLS",
    "Segment",
    "UNKNOWN_RELEASE_PREFIX",
    "builder_guard_command",
    "decide",
    "decide_argv",
    "effective_tokens",
    "ensure_shim_dir",
    "load_operator_rules",
    "record_denial",
    "release_from_adapter",
    "release_rules",
    "shim_script",
    "tokenize",
]
