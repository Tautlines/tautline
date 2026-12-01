# Current capability reference

The CLI and plugins provide a small set of tools for agent teamwork. This page describes the
current source; see [releases](https://github.com/Tautlines/tautline/releases) for package
availability. `tautline --help` and each command's `--help` supply the exact arguments.

## Workflows

| Workflow | Current tools and boundary |
| --- | --- |
| Project setup | `init`, `slim`, adapter validation/rendering, and checkout/PyPI installation. Lean instructions are the default. |
| Shared work | `work` manifests across local sibling worktrees, with an opt-in Git metadata branch for other clones, computers, and teammates. Startup and backlog pickup surface cached peer intent; bounded sync reports uncertainty when unavailable. Explicit `work status --remote` connects declarations to PR state and exact-head CI. Advisory overlap/staleness, no file locks or merge gates. [Configuration](work.md). |
| Backlog | `backlog list/add/take/done` with one configured local, GitHub, or Jira provider. No board mirrors or atomic agent reservation guarantee. Jira has not been validated against a live site. |
| Evidence | `evidence run -- <command>` records an execution and code identity; `evidence status` reports its relevance to the current tree. Optional and local. |
| Health | `health` reports local facts. `health --remote` requests GitHub facts. No automatic deployment, no inference that an unknown check passed. |
| Decisions | `decision-record` and `inbox` retain questions and answers. `inbox --answer ID --text TEXT`, `--answers`, and `--ack ID` support answer delivery and acknowledgement; answer text is not automatically executed. |
| Continuity | Optional `.ai-continuity/HANDOFF.md`, startup guidance, and a handoff skill. No compulsory journal or durable goal runner. |
| Diagnostics | `lane-status`, `doctor`, decision/event readers, GitHub budget/identity reporting, and security diagnostics. |
| Builder operations | Purpose-built GitHub verbs, lane roles, App credentials, a Claude Bash hook, and a shell `gh` shim. Scope and limits are in [builder lanes](../builder-lanes.md). |
| Release | Public export/sanitization, package generation, `release-tail`, and registry drift checks. [Release procedure](releases.md). |
| Build heartbeat | A scheduled task in the Claude desktop app that becomes the builder when none is working, and otherwise checks that the builder is moving. It journals to local files, with an optional Google Chat mirror. It needs no hosted service. [Build heartbeat](build-heartbeat.md). |

## Plugin packages

`tautline-core` contains goal-prompt, handoff, and verified-human-instructions skills. Its
Claude package installs an advisory SessionStart report and the specialized builder hook.
The Codex package exposes its skills; Claude hooks do not run in Codex.

`tautline-ops` holds four directories under `skills/`:

- `build-heartbeat`: sets up, checks, moves and retires a scheduled Build heartbeat, and ships the
  `build-journal` script the task calls. See [Build heartbeat](build-heartbeat.md).
- `heartbeat-mode`: switches a computer's heartbeat between live and standby and reads the switch
  back. Its command comes from a Build Heartbeat portal's collector, which is not part of the public
  release, so the command is absent without one and the heartbeat still works.
- `database-migration-collision`: repairs the numbering, snapshot and journal files when parallel
  lanes generate colliding database migrations.
- `iteration-review`: not a skill (it has no `SKILL.md`). It holds a standalone Remotion renderer
  kit, an example record and a release-notes page template. Nothing in the CLI renders or publishes
  a recap from them.

## Explicit limits

There is no Stop-time completion gate, review-evidence push gate, multi-round plan review,
automatic milestone advancement, event HTTP viewer, or automated release, deployment or recap
messaging in the current product. The one messaging path is the Build heartbeat's optional Google
Chat mirror of its own journal, and the usage accounting collector exists only inside a Build
Heartbeat portal, which is not part of the public release. Old design documents, schema fields,
and release notes do not establish current support for those workflows.

New coordination and evidence tools do not bring those requirements back. Use the project's
existing tests, CI, and review practice; record useful facts at work boundaries.
