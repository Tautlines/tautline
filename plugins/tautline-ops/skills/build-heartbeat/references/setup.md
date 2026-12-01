# Build heartbeat: setup procedure

Follow every step in order. Each step ends with a check; do not move on until it
passes. Discover values from the project before asking the operator, and ask for
everything you could not discover in one message, with a proposed default for each.

The heartbeat does not change how the product is built. The project's Tautline
adapter already defines that: where work comes from, how it is built, reviewed,
landed, verified and closed, and how people are asked. Setup never reads that
process into the task prompt and never asks the operator to restate it. It only
installs the scheduling, the journal and the hand-offs around it.

## What gets installed

| Piece | Where | Purpose |
|---|---|---|
| Journal script | `~/bin/build-journal` (or another folder on PATH) | Writes the journal, events and chat posts |
| Product config | `~/.config/build-heartbeat/<slug>.env` | Journal folder, timezone and this computer's heartbeat mode (`live` or `standby`) for this product |
| Mode switch (portal only) | `heartbeat-mode` command (`~/.local/bin`) and the heartbeat-mode skill in `~/.claude/skills` / `~/.codex/skills` | Lets any chat switch which computer builds the product, with a read-back; placed by the portal collector's installer, so present only on a computer enrolled in a portal |
| Chat webhook | `~/.config/build-heartbeat/<slug>.webhook`, mode 600 | Optional Google Chat mirror |
| State folder | `<STATE_DIR>/` with `runs/` and `journal/` | Per-run records, orchestrator record, journal |
| Scheduled task | Claude desktop app, id `build-heartbeat-<slug>` | Wakes every few hours and runs the task prompt |

One machine can host several products. Each has its own slug, config, webhook,
state folder and task. They share the one script.

A portal is optional, and nothing in Steps 1 to 9 needs one except the two
checks marked "when enrolled". A portal and its collector are not part of the
public Tautline release; without them the heartbeat runs complete on this
computer, and `heartbeat-mode` does not exist here. The task prompt already
treats that command as absent (its MODE GATE notes it and goes on).

If the product is enrolled in a Build Heartbeat portal, also read
`portal-operations.md`. Locate its existing collector, tracker bridge, control
helper and enrollment before editing the task. Verify `ask`, `questions`, `refresh`, `answers`,
`status --observe`, request pickup and exact-version acknowledgement commands
against that installed helper. Record the command locally. Update the helper
and bridge before a prompt begins relying on them; do not enroll another
product using this product's credentials or people.
Update the project's canonical adapter rules too: a new shared skill or
scheduled prompt alone does not update ordinary lanes, installed skills or
already running sessions. Preserve any hand-maintained adapter content using
the project's own update procedure.
For the answer-follow-through/adoption/review/interval workflow, also read
`work-evidence.md`, verify its installed commands including `answer-work` and
`answer-work-status`, and register the actual scheduled prompt and setup copy
after editing with marker `build-heartbeat-workflow: 2026-12-01-answered-requests-v1`.
A cloud deployment is separate from collector installation and actual prompt
refresh on each machine. Preserve credentials, retry journals, enrollment,
product configuration and progressing builders. Unsupported reporting commands
are a diagnostic for an older collector, never a new independent-work gate.

## Step 1: Preconditions

Check each; stop and tell the operator exactly what is missing if one fails.

- **Claude desktop app.** Scheduled tasks are a desktop-app feature (Code tab).
  They run only while the app is open; a run missed while the machine slept fires
  on wake as a catch-up. The `create_scheduled_task` tool must be available.
- **Tautline.** `tautline version` works, and the product checkout has a lean
  adapter (`.tautline.json`) plus `CLAUDE.md` / `AGENTS.md`. `tautline work status
  --remote --json` and `tautline inbox --json` succeed from the checkout; the
  heartbeat uses these to see whether a builder is already working.
- **The project's own tools.** Whatever the adapter's process uses (a code host
  CLI, a tracker such as Jira, test runners) is installed and signed in for this
  machine's account, the same as for an attended builder session.
- **Tools.** `jq`, `curl`, `git` on PATH. On Linux, the `tzdata` package.

## Step 2: Gather the values

Fill the placeholder table at the end of `heartbeat-task-template.md`. These are
machine and scheduling settings only: product name and slug, the primary
checkout, cadence, claim expiry, timezone, state folder and task title. Discover
what you can from the folder and adapter, then ask the operator the rest in one
message. Always confirm the product name, slug, timezone, cadence and whether to
mirror to Google Chat. `ATTENDED_STEPS` comes from Step 3.

Check: every placeholder except `ATTENDED_STEPS` has a value, and the slug
matches `^[A-Za-z0-9._-]+$`.

## Step 3: Permission audit

A scheduled run is unattended. Any permission prompt stalls it until a person
answers, which can be hours. Find every prompt before the first run.

1. **Default mode.** Scheduled tasks start in the user's DEFAULT permission mode
   from `~/.claude/settings.json` (`permissions.defaultMode`); a project-level
   setting is ignored. If it is unset, the default asks before most actions, and
   the first prompt stalls every run. Read it and tell the operator what it is.
2. **List the heartbeat's own actions.** Every run does these before any project
   work, so each must run without a prompt or the task stalls on its first step:
   - writing files in `<STATE_DIR>` (outside the checkout) and running `date`;
   - running `build-journal`, which reads `~/.config/build-heartbeat/` and posts
     with `curl`;
   - `git fetch` and `git show` in the primary checkout;
   - `tautline work status|declare|update|finish|abandon` and `tautline inbox`;
   - when the product is enrolled in a portal, every command of the control
     helper the prompt uses, each by name where rules are per command:
     `refresh`, `status --observe`, `list`, `answers`, `questions`, `ask`,
     `queue`, `request-work`, `requests`, `answer-work`, `answer-work-status`,
     `goal` and `goal-report` among them (a helper command added later, as
     `goal` was, stalls the first unattended run that meets it if no rule
     covers it);
   - listing the app's sessions, and stopping a stuck one;
   - arming a Monitor and scheduling a wake-up;
   - launching subagents.
3. **Walk the process.** Read the adapter's process and every document it links,
   and list each step a builder performs with the tool it uses: shell commands,
   file edits, the code host, the tracker, MCP tools, browsers (the built-in one
   or the user's own), uploads, exports, desktop apps, sign-ins. Open any script
   the process runs and note whether it drives a browser, uploads or signs in
   itself: a prompt raised inside a script is still a prompt.
4. **Classify each step** as one of:
   - *Runs unattended now*: already allowed in the default mode or by an allow
     rule in the user, project or local settings (`~/.claude/settings.json`,
     `.claude/settings.json`, `.claude/settings.local.json`).
   - *Can be allowed*: a specific allow rule would cover it (for example one
     command, one tool, one site in the built-in browser).
   - *Needs a person*: it uses the operator's own browser, a desktop app, a
     sign-in or a code from a phone, an upload to a document store, or anything
     the operator would not want an unattended agent to do.
5. **Bring the operator one decision.** List the steps in each class. For the
   default mode and each proposed allow rule, say what it lets an unattended run
   do and what it costs in safety. A default mode that asks before every action
   cannot run a heartbeat; one that lets routine commands and edits run (with a
   safety classifier, or with explicit allow rules for the heartbeat's own
   actions and the project's routine commands) can. Settings are the operator's
   security call: change them only on their explicit yes, one rule at a time.
6. **Record the rest.** Every *Needs a person* step, and every step whose rule
   the operator declined, goes into `ATTENDED_STEPS` in the project's own words
   (for example "uploading the BRD export to SharePoint", "browser walks of the
   staging site"). The heartbeat does everything around those steps and hands
   them off the way the project asks people for things.

If the default mode still asks before any of the heartbeat's own actions or the
project's routine actions, say plainly that a scheduled run will stall on its
first action, and recommend not creating the task until that is settled.

Check: the operator has seen the list and answered, and `ATTENDED_STEPS` is
filled (`none found` if the audit found none).

## Step 4: Install the journal script

Copy `scripts/build-journal` from this skill to `~/bin/build-journal` and make it
executable. If `~/bin/build-journal` already exists, compare it first: an older
copy that lacks `--product` must be replaced, and any product that used it needs
a config file (Step 5) before its next run.

Check: `command -v build-journal` resolves in a fresh login shell
(`zsh -lc 'command -v build-journal'` or `bash -lc ...`), because scheduled runs
start new shells. Add `~/bin` to PATH in the shell profile if it does not.

## Step 5: Write the product config

Create `<STATE_DIR>/runs` and `<STATE_DIR>/journal`. Write
`~/.config/build-heartbeat/<slug>.env`:

```
BUILD_JOURNAL_DIR=<STATE_DIR>/journal
BUILD_JOURNAL_TZ=<TZ>
BUILD_HEARTBEAT_MODE=live
```

The last line is the setting the task's MODE GATE reads. Write
`BUILD_HEARTBEAT_MODE=live` only on the one computer that should build this
product, and `BUILD_HEARTBEAT_MODE=standby` on every other computer that runs a
heartbeat for it (a standby computer serves only its own targeted portal queue).
Anything but exactly `live` is standby. After setup, a request from the operator
or an agent changes it, always through `heartbeat-mode set` (task template, WHO
CHANGES THE MODE); no run edits the line any other way.

Put the state folder outside the git checkout, so lane worktrees and cleans never
touch it, and never commit it. Each product gets its own state folder: before
using one, check that no other product's config under `~/.config/build-heartbeat/`
names it (`grep -l <STATE_DIR> ~/.config/build-heartbeat/*.env`). The config
takes absolute paths only; `~` is not expanded.

Check: `build-journal --product <slug> --run setup --kind note --no-chat "Setup check"`
prints `journaled:` and the day file and `events/<day>.jsonl` exist.

Check the mode switch, when enrolled: `heartbeat-mode status --product <slug>` (or
`~/.local/bin/heartbeat-mode`) ends with a `STATUS` line showing the value you
wrote, and the heartbeat-mode skill is installed (`~/.claude/skills/heartbeat-mode/SKILL.md`
for Claude, `~/.codex/skills/heartbeat-mode/SKILL.md` for Codex). The portal
collector's installer places both; if either is missing on an enrolled
computer, update the collector from the checkout that carries it
(`portal-operations.md`) before creating the task: without them no chat can
switch this computer. A switch made from another computer reaches this one
through its collector, which applies it to the line within about ten minutes.
The MODE GATE itself decides only on the line it reads.

Without a portal there is nothing to check here: the line you just wrote is the
whole setting. Tell the operator that on this computer the mode is changed by
editing that one line (set the old builder to `standby` first, let its running
session finish handing over, then set the new one to `live`), and go on to
Step 6.

## Step 6: Connect the chat space (optional)

Google Chat is the supported mirror. The operator creates the webhook: in the
space, open the space menu, choose Apps & integrations, then Webhooks, add one
named "Build heartbeat", and copy its URL. They paste it in chat.

Write the URL to `~/.config/build-heartbeat/<slug>.webhook` with mode 600, without
echoing it to the terminal or any log. The URL is a credential: never put it in
the repo, the task prompt, memory, the journal or a commit.

Check: post one real entry,
`build-journal --product <slug> --run setup-<date> --kind note "Build journal connected for <product>. Heartbeat runs post here, one thread per run."`
It prints `posted to Google Chat`, and `<STATE_DIR>/journal/.chat.log` has a
`posted` line. Ask the operator to confirm they see it in the space.

Without a webhook the journal still works on disk; the script says
`chat not configured` and carries on.

## Step 7: Fill and create the scheduled task

Fill the template between its BEGIN and END markers. Check: the filled text
contains no `{{`, no secret, no rule copied from the adapter, and every path
exists.

Create the task with `create_scheduled_task`:
- `taskId`: `build-heartbeat-<slug>`
- `title`: the `TASK_TITLE` value
- `description`: `Build heartbeat (<PRODUCT_NAME>): every <N> hours, check the running builder or take the next work the way the project says.`
- `cronExpression` in LOCAL time. Every 4 hours: `0 0,4,8,12,16,20 * * *`. The app
  adds a few minutes of dispatch jitter, so runs start a little after the hour.
- `notifyOnCompletion`: false, so finished runs do not interrupt the setup session.

If a task with that id exists, read its prompt first and update it with
`update_scheduled_task` instead of creating a second one. Two heartbeat tasks for
one product will both orchestrate.

For an authorized prompt-only update, editing the existing task's `SKILL.md`
body is also supported and applies to the next run. Preserve the YAML
frontmatter and keep a backup plus the matching local setup prompt. Cadence,
model, working folder and enabled state are separate settings; do not change
them or interrupt a running session for a prompt update. See
`portal-operations.md` for the documented next-wake update procedure.

Check: `list_scheduled_tasks` shows the task enabled with the expected next run
and, when enrolled, `heartbeat-mode sync --product <slug>` reports
`"gate": {"found": true, ...}` for the task's prompt. Without a portal, check
instead that the saved prompt still begins with its MODE GATE section.

## Step 8: First run

The first run should be supervised. Recommend firing it now
(`run_scheduled_task`) while the operator is around, rather than waiting for a
scheduled run in the night. A first run with an empty ledger becomes the
orchestrator and starts real work, so it is their call. Either way, watch it:

- Within 5 minutes the journal file has a `wake` entry, and the run file exists
  in `<STATE_DIR>/runs/`. A live run's `wake` is not posted to chat (the task
  template's A CHECK RUN IS QUIET), so read the day file, not the chat space.
- Within 10 minutes there is a `found` entry and the run has chosen its role.
- Keep watching until its first 60-minute checkpoint, and look again after its
  first hand-off or landing: a prompt can wait hours into the process (an upload,
  a browser walk). Check the session's recent events in the app each time.
- A run sitting on a permission prompt means the audit in Step 3 missed a step:
  add it to `ATTENDED_STEPS` or bring the operator the allow rule, then update
  the task.
- Run the health check below after the first orchestrator run finishes.

## Step 9: Record and report

Journal a `note` saying what was installed and when the next heartbeat fires.
Refresh the continuity handoff the way the project keeps it. Report to the
operator, in plain language and in the product's timezone: what was installed and
where, the cadence and the next run time, where to read the journal, which steps
stay with a person, how to pause (`update_scheduled_task` with `enabled: false`),
and anything left for them.

## Health check

Use this when the operator asks whether a heartbeat is working, and after any
change to it. Read; change nothing unless a finding calls for it.

1. **Schedule.** `list_scheduled_tasks`: the task is enabled, its next run is
   within one cadence, and its last run is not older than one cadence (plus a few
   minutes of jitter, or a catch-up after the machine slept).
2. **Runs.** `list_task_runs` for the task, newest first. Expect a pattern of
   checks that last about two minutes and orchestrators that last hours. Two runs
   both active for more than 10 minutes at once is a second orchestrator: find
   which one lost and why.
3. **Run files.** `<STATE_DIR>/runs/`: one file per run, each with a role, a
   status and a finish time, except the orchestrator still running. A file stuck
   at role `undecided` means a run died before deciding.
4. **Orchestrator record.** `<STATE_DIR>/current.json` `updatedAt` is within 60
   minutes while an orchestrator runs, and its `run` matches the active session.
5. **Ledger.** `tautline work status --remote --json`: one live build-heartbeat
   claim at most, not expiring before the next heartbeat while work continues.
6. **Journal.** The day file has `wake` and `found` for every run, `finish` for
   every finished run, and an entry at least every 2 hours from a running
   orchestrator. If the chat mirror is configured (a webhook file exists for the
   product), `.chat.log` shows `posted` for each entry that was meant for chat,
   with no `FAILED` lines: a live run's `wake` and a healthy check's `found` are
   written with `--no-chat` and never appear there, so a healthy check shows
   one post, its `finish` (the task template's A CHECK RUN IS QUIET); a
   disk-only install has no `.chat.log` and that is healthy.
7. **People.** Every human request has an ask posted the way the project asks,
   including nonblocking clarifications, reviews, approvals, access and evidence
   requests; flag any that waited longer than the team expects. When enrolled,
   compare `questions` with run records, lane inboxes and tracker comments and
   repair missing requests or copies. Verify both Attention Queue and backlog links,
   answer reconciliation, assignment and exact-version acknowledgement. A
   delivered answer is not yet proof that a builder incorporated it. Incomplete
   or unverified coverage is degraded, even when the builder is moving.
   Read each open request: it must explicitly ask what the human should decide,
   confirm or provide, with concise context, recommendation/default, meaningful
   tradeoffs and impact of waiting. Repair a status-only or implicit ask in the
   existing request only through a supported edit path. Preserve its ID,
   tracker comment and any answer. If no edit path exists, report the exact
   quality gap to the owning lane/operator; never use a rewritten `ask` to make
   a duplicate, claim it repaired, or invent an approval.
8. **Prompts.** Open the latest run's recent events in the app. A run waiting on
   a permission prompt means the audit missed a step.
9. **Mode.** When enrolled, `heartbeat-mode status --product <slug>`: exactly one
   computer is live for the product and confirmed, this computer's line matches
   what the portal shows for it, and its JSON `gate.found` is true. Two live
   computers, or a switch that stays unconfirmed past one cadence, is a finding.
   Without a portal, read the `BUILD_HEARTBEAT_MODE` line in each computer's
   product config: exactly one says `live`.
10. **Adoption and evidence.** Compare Fleet's installed runtime, registered
   prompt and real agent receipt separately. Verify real start/stop intervals
   and any genuine review packages; unknown provider mappings stay unavailable.
   Where supported, read `answer-work-status` alongside `answers`; inspect
   exact-version follow-through and separate cloud/backlog-copy receipts.
   Acknowledgement alone does not prove the answer was implemented. Never submit
   a builder's report, adoption receipt or human request merely for a setup check.

Report in plain language: healthy or not, what the runs did since the last
check (items done, in flight, waiting on whom), and each problem with its fix.

## Operating notes

- **Overlap is normal.** Most heartbeats find an orchestrator still working and
  exit as a check in about two minutes. A check that runs long is a defect. A
  healthy check posts one chat message; three posts from a check mean it found
  a problem or its prompt predates A CHECK RUN IS QUIET.
- **A dead orchestrator** (no motion for three hours with no blocker, or its
  session gone) is taken over by the next heartbeat. An expired claim that is
  still moving is not dead.
- **Usage limits.** A run never paces itself against the plan allowance, and
  setup writes no ceiling, pace or budget into the prompt, the adapter or a
  handoff: the task template's NO SELF-IMPOSED PAUSES section is the whole rule.
  A run takes no new work only when a plan window the work needs reads over 98%
  used; only the operator pauses the builder for any other reason. Below that
  line an orchestrator keeps working until it is cut off, never stopping
  politely. When a usage limit cuts a turn off, the app resumes the session
  after the reset. A turn that ends on its own is not resumed.
- **A goal** set on the portal's Goal page reaches a working builder at its
  next checkpoint (within about an hour) and an idle one at its next wake. It
  needs a collector whose helper has `goal` and `goal-report` and a prompt that
  carries the task template's OPERATOR GOAL section; a computer missing either
  works in the normal order, and the Goal page keeps saying that no builder
  has reported a plan. Setup writes no goal anywhere: only the operator sets,
  changes or ends one, on the portal.
- **Process changes** need no heartbeat change: each run reads the adapter fresh.
- **Chat failures** never fail a run. Read `.chat.log`; the script redacts the
  webhook key and token from it.
- **Changing cadence** is `update_scheduled_task` with a new cron, plus the
  `CADENCE_HOURS` text in the prompt. Keep the claim expiry longer than a batch.
- **Retiring** a product: disable the task, then delete it once the last run has
  finished. Keep the state folder; it is the history.
- **Building a UI** on this data: see `data-contract.md`.
