# Tautline — fast, coordinated AI development

[![ci-python](https://github.com/tautlines/tautline/actions/workflows/ci-python.yml/badge.svg)](https://github.com/tautlines/tautline/actions/workflows/ci-python.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Tautline helps Claude Code and Codex agents work together on real repositories. Give each
project a small set of instructions, see what other agents are changing, keep useful proof of
what ran, and carry decisions into the next session.

The aim is more useful work with less coordination effort. Agents keep moving: work manifests,
status, and evidence are advisory. There are no mandatory planning rounds, review ledgers, or
completion hooks. Before merge, use the project's tests and CI plus [two bounded reviews](docs/reference/reviews.md):
one fresh-context adversarial self-review and one review from a different model family.
Both independent reviews may run in parallel.

## What you get

- **Shared work intent.** Share manifests of goals, scope, dependencies, blockers, and
  progress across local worktrees, or opt into a Git metadata branch across computers and
  teammates. Agents see peer work at startup and when taking a backlog item; the fleet view
  highlights stale declarations and possible overlaps. `work status --remote` adds observed
  PR state and CI for each PR head when requested.
- **Evidence you can inspect.** Wrap an existing test command with `tautline evidence run`
  to keep its exit status and code identity. `tautline health` shows current local facts;
  `--remote` adds on-demand GitHub facts. Unknown stays unknown.
- **Decisions that survive a session.** The operator inbox collects pending decisions,
  persists answers, and keeps answers available until the waiting agent acknowledges them.
  Optional handoffs preserve the next step across a restart.
- **One small project setup.** `tautline init` renders instructions for Claude Code and
  Codex. Choose a local queue, GitHub issues, or Jira for your backlog.
- **An optional scheduled builder.** A [Build Heartbeat](#build-heartbeat) starts a build
  session when no agent is working on a product and checks on one that is. It runs on your
  own computer and needs no hosted service.
- **Local by default, no analytics.** Evidence stays local. Work declarations stay local
  unless the project opts into sharing them through Git. Network access comes from the
  integrations you use; see [Privacy](PRIVACY.md).

## Quickstart

You need Python 3.12+ and git. Tautline supports Linux, macOS, and Windows through WSL2.
Clone the public release and install the checkout launcher:

```bash
git clone https://github.com/tautlines/tautline
cd tautline
bin/tautline install-cli --dry-run
bin/tautline install-cli
source ~/.config/tautline/tautline.env
```

`source` puts `tautline` on `PATH` for that shell only. Add the same line to your shell profile
(`~/.zshrc` or `~/.bashrc`) so new terminals, and the agent plugin's hooks, can find it.

The installer creates launchers, configuration, and a local runtime snapshot. It also ensures
Claude autocompact settings, and installs a `pre-commit` hook in this clone that refuses
commits on `main`, so the checkout your tools run from is not edited by accident: make local
changes on a branch. Its preview lists the affected paths; see
[install and removal](docs/product/support-sla-model.md) for the exact boundary. New checkout
installs pin trusted updates to the installed commit.

Checkout installations can follow `stable` (`main`, the default) or `experimental`.
Use `bin/tautline install-cli --channel experimental` to save the channel, or
`tautline sync-methodology --channel experimental` for one update. See
[update channels](docs/reference/update-channels.md) for automatic updates and trust settings.

Set up the repository where your agents will work:

```bash
cd <your-repo>
tautline init
tautline lane-status
```

`init` asks for the project, integration branch, test command, backlog, and handoff preference,
then writes `.tautline.json`, `CLAUDE.md`, and `AGENTS.md`. Every question has a flag;
`tautline init --yes` accepts the defaults. Existing configurations are preserved unless you
explicitly pass `--force`.

New projects enable work coordination. Existing projects can adopt it without rebuilding their
process; see [shared work](docs/reference/work.md). The older adapter workflow remains
available through `tautline init-project-adapter` and `tautline render-adapters`.
Use [`tautline slim`](docs/reference/lean-migration.md) to migrate a full legacy adapter to
small project instructions.

### Install from PyPI

```bash
pipx install tautline
```

The PyPI package includes the CLI, adapters, and plugin assets as a snapshot of one release.
Update it with `pipx upgrade tautline`; it does not update through the checkout launcher.
The npm package is a pointer to this Python installation, not another runtime.

## Everyday use

```bash
tautline work status                  # see peer agents and possible overlaps
tautline work status --remote         # request PR outcomes and exact-head CI
tautline work declare "Improve checkout" --path src/checkout
tautline backlog list                 # use your configured backlog
tautline evidence run -- scripts/test.sh
tautline evidence status              # see the result and whether the code still matches
tautline health                       # local facts; no network
tautline health --remote              # request current GitHub facts
tautline inbox                        # pending operator decisions
tautline version                      # what you are running
```

Declare and refresh work at meaningful boundaries, not on a timer. Read peer work when starting
or resuming a session and before picking the next item. Mark the declaration complete or
abandoned when it ends. A stale or overlapping declaration is information to act on, not a lock.

Manifests coordinate local worktrees by default. Set `"workCoordination": {"backend": "git"}`
in the project adapter to share them across clones and machines through `origin`'s dedicated
`tautline/work` branch. Reads use a cache, sync is bounded, and offline work keeps moving;
[shared work](docs/reference/work.md) explains configuration and visibility. Manifests do
not reserve files or guarantee that two agents cannot collide.
Evidence records what a command reported; it does not certify that a feature works or a
deployment is healthy. Inbox answers are delivered for an agent to interpret, not executed as
commands.

## Agent plugins

In Claude Code, after installing the CLI:

```text
/plugin marketplace add tautlines/tautline
/plugin install tautline-core@tautline
```

`tautline-core` supplies advisory startup context and skills for goal prompts, handoffs, and
clear operator instructions. Its builder hook restricts selected GitHub operations only in
explicitly configured builder lanes. [Builder lanes](docs/builder-lanes.md) explains the
boundary and GitHub App setup.

`tautline-ops` adds three skills. `build-heartbeat` and `heartbeat-mode` set up and steer the
scheduled builder described below. A database migration collision skill repairs migration
numbers that collide when parallel branches each add one. The plugin also carries
iteration-review rendering assets for a release recap; automated recap publishing is not part
of the current CLI. Install it with `/plugin install tautline-ops@tautline` when needed.

Codex uses the generated `AGENTS.md` and available skills. Claude-specific hooks do not run in
Codex. Both runtimes can use the same CLI and local records.

## Build Heartbeat

A Build heartbeat is a scheduled task in the Claude desktop app that stands in for the person
who would otherwise start each build session. It wakes every few hours. If no builder is
working on the product, it becomes the builder and follows the project's own instructions; if
one is, it checks that the builder is moving and that nothing waits on a person unasked, and
exits. Ask the `build-heartbeat` skill to set one up: before it creates the task, it audits
which steps of your process would stop an unattended run on a permission prompt.

It runs entirely on the computer that builds. You need the Claude desktop app, Tautline, and
`jq`, `curl` and `git`; you do not need a server, a Cloudflare account, or any hosted service.
The journal is kept on disk and can be mirrored to a Google Chat space if you supply a webhook.

A portal that gathers several computers into one dashboard is a separate, optional piece. It
does need a Cloudflare account, and it is not part of this release.
[Build Heartbeat](docs/reference/build-heartbeat.md) covers the requirements, what leaves the
computer, and what works without a portal.

## Upgrading from older Tautline

The lean release removes the old completion/review hooks, required planning rounds, and
publishing machinery. It restores coordination and visibility without restoring those gates.
Read the [migration guide](docs/reference/lean-migration.md), preview `tautline slim`, and keep
its backup until you have verified your project. Plans and process history from older versions
are not part of the released tree; where you meet them, they describe older behavior, not
current requirements.

A development branch can be ahead of public packages. Use [GitHub releases](https://github.com/Tautlines/tautline/releases)
and the installed `tautline version` to identify what you are running; the
[roadmap](ROADMAP.md) distinguishes current capability from future work.

## Learn more

- [Documentation](docs/README.md) and [capability reference](docs/reference/plugin-capability-catalog.md)
- [Build Heartbeat](docs/reference/build-heartbeat.md) and [builder lanes](docs/builder-lanes.md)
- [Product direction](docs/product/positioning.md) and [roadmap](ROADMAP.md)
- [Contributing](CONTRIBUTING.md), [governance](GOVERNANCE.md), and [AI contribution policy](.github/AI_CONTRIBUTION_POLICY.md)
- [Support and uninstall](docs/product/support-sla-model.md), [privacy](PRIVACY.md), and [security reporting](SECURITY.md)

Tautline is MIT-licensed and community-supported, with no support SLA. Maintained by
[Minervit](https://minervit.ai). General questions: `hello@minervit.ai`.
