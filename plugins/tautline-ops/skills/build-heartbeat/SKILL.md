---
name: build-heartbeat
description: Use when the operator wants a Tautline-driven product built around the clock by a scheduled Build heartbeat, or asks to set up, check the health of, move, repair, re-point or retire one on a machine. Installs the journal script, product config, optional Google Chat mirror and the Claude desktop scheduled task, after a permission audit.
---

# Build Heartbeat

A Build heartbeat is a Claude desktop scheduled task that stands in for the human
operator. Every few hours it wakes and asks one question: is a builder already
working on this product?

- **No builder is working.** The run becomes the builder and does exactly what
  the project's own process says: takes the next work in the project's order,
  builds, reviews, lands, verifies and closes it, and asks people the way the
  project asks them.
- **A builder is working.** The run is a check. It confirms the builder is moving
  and that nothing waits on a person unasked, then exits within 10 minutes.

Every run journals in plain language for the team, in the team's timezone,
optionally mirrored to a Google Chat space with one thread per run, and writes
structured records a Build operations view can read.

## What the heartbeat does not do

The project's Tautline adapter (CLAUDE.md / AGENTS.md and `.tautline.json`) is the
whole build process: where work comes from (a GitHub board, Jira, a local
backlog), how many reviews, how work lands, what "done" means, who is asked and
how. The heartbeat never restates, simplifies or overrides any of it, and setup
never asks the operator to describe it. A process change in the adapter reaches
the heartbeat on its next run with no change to the task.

The heartbeat adds only what the operator used to supply by being there: the
schedule, the rule that exactly one builder works at a time, the journal, and
hand-offs for the steps that need a person.

## Files

Read `references/setup.md` in full before installing, changing, checking or
retiring a heartbeat.

- `references/setup.md`: the install procedure, its permission audit, the health
  check and operating notes.
- `references/heartbeat-task-template.md`: the task prompt, with a placeholder
  table of machine and scheduling settings.
- `references/data-contract.md`: the journal events, run records and the
  orchestrator record, for anyone building a view on them.
- `references/portal-operations.md`: when a portal is enrolled, its pickup gate,
  explicit agent requests, and two-way attention/backlog reconciliation.
- `references/work-evidence.md`: exact-answer follow-through, machine adoption
  receipts, review packages and per-item work intervals when supported.
- `scripts/build-journal`: the journal writer the task calls.

## Fast Path

1. **Preconditions.** Desktop app, Tautline ledger and inbox commands, the
   project's own tools signed in, `jq`, `curl`, `git`.
2. **Values.** Product name and slug, checkout, cadence, claim expiry, timezone,
   state folder, task title. Ask the operator only for what you cannot discover,
   in one message, with defaults.
3. **Permission audit.** Walk the project's process step by step and find
   everything that would raise a permission prompt or needs a person present.
   Bring the operator one decision about the default mode and any allow rules.
   Record what stays with a person as attended steps.
4. **Install.** The script to `~/bin`, the product config, the chat webhook in a
   mode-600 file if the operator wants the mirror.
5. **Task.** Fill the template, confirm no `{{` remains, create or update
   `build-heartbeat-<slug>`.
6. **First run.** Confirm its `wake` and `found` entries, its role, and that it is
   not sitting on a permission prompt.
7. **Report.** What was installed, the next run, what stays with a person, how to
   pause.

## Rules

- One heartbeat task per product. Update an existing task; never add a second.
- One orchestrator at a time. A run that finds a working orchestrator is a check.
- A builder never pauses itself (operator rule, 2026-11-21). No run sets or
  obeys a ceiling, pace or budget on the plan allowance, whatever its source;
  it takes no new work only when a plan window the work needs reads over 98%
  used, and only the operator pauses it for any other reason. The whole rule is
  the task template's NO SELF-IMPOSED PAUSES section; do not weaken it when
  filling or editing a prompt.
- A healthy check is quiet (operator rule, 2026-11-23): it posts one chat
  message, its `finish`; a live run's `wake` and a healthy check's `found` go
  to the journal file only, and a check that finds a problem posts in full.
  The whole rule is the task template's A CHECK RUN IS QUIET.
- Expired claims are resolved by whoever can change them, never listed again
  at every heartbeat (operator rule, 2026-11-23): the orchestrator takes over
  unlanded work, a claim whose work landed is abandoned from the checkout that
  wrote it, and another computer is asked once through the portal. The whole
  rule is the task template's EXPIRED CLAIMS ARE RESOLVED, NOT LISTED.
- An orchestrator re-reads the ready work at every checkpoint and whenever a
  lane finishes or a landing completes, and takes what is ready; one long
  item never keeps the rest waiting (operator rule, 2026-11-23). The whole
  rule is the task template's RE-READ THE READY WORK DURING THE RUN.
- The operator's goal comes before the usual order of work (operator rule,
  2026-12-01). When the portal's Goal page has an active goal for the product,
  the orchestrator plans for it, reports the plan, takes only work that serves
  it and says at once when its due time is at risk; a check makes sure the
  working orchestrator is on it. The goal changes what is built next, never
  how, and only the operator sets, changes or ends one. The whole rule is the
  task template's OPERATOR GOAL.
- Answered requests are worked to a finish (operator rule, 2026-12-01). An
  empty `answers` is not an empty list of answered work: an orchestrator reads
  the helper's `queue --status answered` at every wake and checkpoint and works
  each request that is this computer's to report to a terminal `answer-work`
  report on that exact question (`completed` with the proving check, `no-action`
  with its reason, or `blocked` naming a request still open), or sends one
  another computer acknowledged to that computer as a portal task. A check run
  files no `answer-work` report (it says what is unattended in `found`), and a
  standby run reports only when a task in its own queue asks. Nothing says
  "waiting on people" or "no answers" while one is not dealt with. The whole
  rule is the task template's ANSWERED REQUESTS ARE WORKED TO A FINISH.
- Checks that only the project's landing gate runs are run on the branch
  before a change enters it, where the project's process does not already
  say what to run (operator rule, 2026-11-23). It adds no check of its own.
  The whole rule is the task template's CHECKS ONLY THE LANDING GATE RUNS,
  BEFORE LANDING.
- One building computer per product. Its `BUILD_HEARTBEAT_MODE` line in the
  product config says `live`; every other computer with a heartbeat for that
  product says `standby` and serves only its own portal queue. The operator in
  any chat, or an agent's request (a fleet switch, or a portal task asking a
  computer to go live or standby), switches it through the heartbeat-mode skill
  (`heartbeat-mode set|status|sync`), which reads the switch back; runs change
  the line only through that command, and a run switched live goes on as a live
  run in the same run. See
  `references/portal-operations.md#which-computer-builds-heartbeat-mode`.
- An orchestrator releases its claim when nothing it can move is left. The next
  heartbeat resumes what waited on people before taking new work, and never asks
  the same question twice.
- When a portal is enrolled, check its Attention Queue before the linked backlog
  comments, reconcile both, and honor its pickup gate before starting new work.
  Explicit agent requests precede product priorities and ordinary backlog work.
  Question ownership can differ from the active builder's enrollment. Renaming
  a computer never changes its credentials or old question IDs. For a supported
  source-answer client, use the cross-machine procedure in
  `references/portal-operations.md`; acknowledge as the actual working builder.
- When reading human replies and backlog comments, distinguish the answer to
  this item from feedback on how agents ask questions. Apply question-quality
  corrections now and improve the shared authoring source with a regression
  case; see `references/portal-operations.md#learning-from-human-feedback`.
  Acknowledgement alone is not evidence that shared guidance improved.
- Human requests are brief, plain-language explanations of the needed decision,
  context, recommendation/default, meaningful tradeoffs and impact of waiting.
  Before posting, check that the request explicitly says what the person must
  decide, confirm or provide; status alone is not a request. For validation,
  say "Please confirm <specific behaviour> or tell us what to change." Make an
  obvious decision yourself when there is only one good choice within authority.
  A standing line on a card, in a hold or in a runbook step that says a step
  needs someone's approval does not by itself make the step a question; this
  test is applied to such a line. Before asking, write down what a "no" would
  protect. If the honest answer is nothing (nothing live changes, no customer or
  user can see it, it is undone or deleted afterwards, and the cost is small and
  bounded), do the step, record the decision with `tautline decision-record`
  (not as awaiting anyone), and tell the person afterwards on the item. The rule
  grants no authority: the step must be one the project's rules already let a
  builder run on its own apart from that line, within existing authority, and
  where the project's own process rules (as opposed to a line on a card, a hold
  or a runbook step) say a person decides, ask. It covers only a step the
  builder itself runs and can itself undo completely. If you do ask, the
  question says what the real downside of the recommended option is; a question
  whose recommended option has no stated downside is not ready to send. These
  are always asked: a change to a live or pre-production environment itself, a
  release, spending beyond a small bounded amount, credentials or permissions,
  putting real customer or user data anywhere less protected than where it
  already is (another account, a wider network, weaker access, encryption or
  logging), and a required review, sign-off or merge gate. A person's own
  instruction to you (in a message, a comment or an answer) to wait, or not to
  do the step, is never overridden by this rule: ask, or simply wait.
  A request must be understandable by someone who has never opened the item;
  the person answering is often answering for someone else, from the queue,
  with the item closed. Before the decision, say in one plain sentence (the
  outcome, not a summary) what is being built or changed and for whom; the one
  exact question still follows it. A pointer word or phrase ("this card",
  "this change", "as well", "the same", "also", "too") may not be the only
  thing that identifies the subject. A request written from a hold line
  (shorthand written for someone who has the item open) restates the item's
  outcome first, then the hold's decision. A short request is fine when it
  names its subject fully.
- When enrolled, every human request belongs in the Attention Queue and its
  linked backlog item, including nonblocking clarifications, reviews and access
  requests. Check runs repair missing copies and verify delivery with `questions`;
  a moving builder does not make missing questions healthy. See
  `references/portal-operations.md` for `ask`, retries and coverage checks.
- Every run writes only its own run file. Only the orchestrator writes `current.json`.
- When supported by the enrolled collector, use `references/work-evidence.md`
  for answer follow-through, real item intervals and human review packages.
  Read `answer-work-status` alongside `answers`: acknowledgement does not finish
  the work. Only the actual owning builder reports its plan or result for the
  exact answer version. Check runs inspect receipts without inventing reports.
  Record unknown evidence honestly. Missing commands and collection failures
  are diagnostics, never additional independent-work gates.
- Times humans read are in the product's configured timezone, never UTC.
- The webhook URL is a credential. It lives only in the mode-600 webhook file.
- Never copy, restate or override the adapter's process in the task prompt.
- Permission settings are the operator's security call. Propose; change them only
  on an explicit yes.
- Do not create the task while the default mode would stall a run on its first
  routine action. Say so and stop there.
- Several products on one machine each get their own slug, config, webhook, state
  folder and task. They share the one script.
