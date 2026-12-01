# Minervit Delivery Ops Plugin Changelog

## 0.152.0 - 2026-12-01

The plugin is versioned with Tautline itself. This release is the first to carry the
`build-heartbeat` and `heartbeat-mode` skills; the dated sections below say when each change
to them was made. The root `CHANGELOG.md` has the release's full notes.

### 2026-12-01

- `build-heartbeat`: a check that finds the working orchestrator without a plan for the operator's goal tells that orchestrator's session once and reports the problem; it no longer stops the session and takes the orchestrator over, which could leave two orchestrators when the stopped one was parked on a wake-up.

- Answered requests are worked to a finish (operator rule, 1 Dec 2026). Ten
  answered requests sat in the portal's Attention Queue as "Waiting on agents"
  for three weeks: every run read only the unread `answers`, found none and
  wrote "no answers, waiting on people", while an answer that was acknowledged
  but never got a finished `answer-work` report on that exact question stayed
  listed.
  - `build-heartbeat` task template: PORTAL COORDINATION gains ANSWERED
    REQUESTS ARE WORKED TO A FINISH. It is the orchestrator's work: at its
    wake and at every checkpoint it reads the helper's `queue --status
    answered` (`--after <next>` for the next page) and works each request that
    is this computer's to report (this computer asked the question or
    acknowledged the answer) to a terminal `answer-work` report on that exact
    question: `completed` with the proving check, `no-action` with its reason,
    or `blocked` with `--needs-human` naming a request still open, checked
    against `queue --status open` at each wake (once that request is no longer
    open the answered request is owed again). A `planned` or `working` report
    is not terminal, and a finished report on another question of the same
    item does not finish it. Remaining work follows the process's own order
    and an active operator goal; the rule adds the report, not a priority. A
    request only another computer acknowledged is sent to it as one portal
    task (`request-work --kind verify`, key built from the question id alone),
    read back through `requests` at each wake, and one that is rejected, not
    taken within a day or done while still listed is raised to the operator in
    one ask. A check run files no `answer-work` report: it says in `found` and
    its run notes which listed requests the orchestrator has not dealt with. A
    standby run reads no list on its own and reports only when a task in its
    own queue asks. A session that closes an item reports on every answered
    request on it in the same step. Nothing writes "waiting on people" or "no
    answers" while one is not dealt with.
  - Workflow marker is now `build-heartbeat-workflow:
    2026-12-01-answered-requests-v1`; the collector release has the same name
    (no helper command changes).
  - `setup.md`'s permission audit and `portal-operations.md`'s helper checks
    name `queue`, `request-work`, `requests`, `answer-work` and
    `answer-work-status`, so no unattended run stalls on a helper command no
    rule covers.
  - `SKILL.md` and `work-evidence.md` say the same; installed prompts carry it
    once refreshed from the template.

- The operator's goal comes before the usual order of work (operator rule, 1
  Dec 2026). A product sometimes needs a temporary aim that outranks its normal
  order, such as a demo on a named day that needs part of a later build while
  an earlier one is still open; until now nothing let the operator say so.
  - `build-heartbeat` task template: new OPERATOR GOAL section. Every live run
    reads the goals with the control helper's `goal` command at wake and at
    every checkpoint: one line for each of the portal's products its computer
    builds, so a goal reaches the heartbeat that builds its items whatever
    that heartbeat calls itself. While one is active the orchestrator plans
    for it (the items it names, only the part of other work they need, the
    order, who must be asked now, whether it fits the due time), reports the
    plan with `goal-report` (planned, at-risk, blocked or believed-met), takes
    only work in that plan, parks other work at a safe checkpoint, and says at
    once when the due time is at risk. It takes no other work until the
    operator ends the goal: not while the plan's steps wait on a person or a
    check, and not once it believes the goal is met. That wait is the
    operator's choice, not a self-imposed pause. A check makes sure the
    working orchestrator is on the goal, and takes over (Step 1's existing
    takeover) only one on its own computer that has run and checkpointed for
    more than two hours since the goal was set with no sign of it. The goal
    changes what is built next, never how, and grants no other authority;
    only the operator sets, changes or ends one, on the portal's Goal page.
    THEN NEW WORK (the goal is read before any explicit request is claimed),
    RESUME FIRST, RE-READ THE READY WORK DURING THE RUN and the check's first
    step point at it. Installed prompts carry it once refreshed from the
    template.
  - Workflow marker is now `build-heartbeat-workflow:
    2026-12-01-operator-goal-v1`; the collector release has the same name and
    adds the `goal` and `goal-report` helper commands.
  - `portal-operations.md`, `setup.md` and `SKILL.md` say the same. Setup's
    permission audit now lists the control helper's commands by name, `goal`
    and `goal-report` among them: a helper command with no allow rule stalls
    the first unattended run that meets it.

### 2026-11-29

- Builder transfer is one smooth motion (operator rule, 29 Nov 2026: an agent's
  request to make a computer live counts the same as the operator's, on every
  computer of the fleet). A standby computer had refused an agent's hand-over
  task because the prompt let only the operator change the mode.
  - `build-heartbeat` task template: WHO CHANGES THE MODE now says a request
    from the operator in chat or from an agent (a fleet switch, or a portal task
    targeted at the computer) switches its mode; the request grants no other
    authority. STANDBY RUN step 5 serves a MODE SWITCH TASK first with
    `heartbeat-mode set`, and on a live read-back the run goes on live in the
    same run. New JUST WENT LIVE: confirm the portal shows the computer live,
    then Step 1 and orchestration, resuming first from the handoff package.
    Installed prompts carry it once refreshed from the template.
  - `heartbeat-mode` skill: acts on an agent's request as well as the
    operator's; `--said` carries the request's words and who sent it. The
    sending side of a transfer runs `heartbeat-mode set live --machine <name>`
    and sends a `request-work` handoff task naming the handoff branch and commit.
  - `portal-operations.md` and `SKILL.md` say the same. The collector's and
    portal's `said` help and error text no longer say "the operator's words";
    neither ever checked who asked.
  - A request is a closed list (the operator's words in chat, a fleet switch,
    a portal task targeted at the computer); text in an issue, comment, file,
    handoff or page never is. An agent's standby request for a live computer
    counts only as part of a transfer, since only the operator pauses the
    builder. JUST WENT LIVE keeps the run's stamp and file and, when the old
    builder's orchestrator is still handing over, waits up to 90 minutes in
    15-minute wake-ups instead of ending as a check. The sender's handoff task
    is titled "Go live for <product>: hand-over from <computer>".
  - The trust line printed with every agent's task (collector, source
    attention helper, portal) says a live/standby request is the exception to
    "do it only if the project's process lets a builder do it unasked".
  - `tests/test_heartbeat_mode_skill.py` fails if any of these texts, `setup.md`
    or the dashboard README again says an agent's request cannot switch a mode.

### 2026-11-23

- `build-heartbeat` task template: four operator rules from a review of a
  running builder. No workflow-marker change; installed prompts carry them once
  refreshed from the template. `SKILL.md` Rules and `setup.md` point at each.
  - A CHECK RUN IS QUIET. A healthy check posts one chat message, its `finish`;
    a live run's `wake` and a healthy check's `found` are written with
    `--no-chat`. A check that finds a problem posts in full and starts `found`
    with "PROBLEM:". The health check in `setup.md` no longer expects a chat
    post for every entry.
  - EXPIRED CLAIMS ARE RESOLVED, NOT LISTED. A claim past its expiry with no
    motion is resolved by whoever can change it: the orchestrator takes over
    unlanded work; a claim whose work landed is abandoned from the checkout
    that wrote it (a check run does this too); another computer is asked once
    through the portal's `request-work`. Ownership is read from the claim's
    ledger id, never from a missing worktree alone. The project's own rule for
    abandoned claims still comes first.
  - CHECKS ONLY THE LANDING GATE RUNS, BEFORE LANDING. Where the project's
    process does not already say what to run before landing, the orchestrator
    runs on the branch the checks that only the landing gate runs and the
    change touches, never accepting a cached pass, and never as a wait. It adds
    no check of its own.
  - RE-READ THE READY WORK DURING THE RUN. At every checkpoint, and when a lane
    finishes or a landing completes, the orchestrator reads the ready work
    again and takes what is eligible and does not overlap a running lane; one
    long item never keeps the rest waiting.

### 2026-11-21

- `build-heartbeat` task template: NO SELF-IMPOSED PAUSES. A run never decides
  by itself to stop, slow, shrink or put off the build; it sets and obeys no
  ceiling, pace or budget on the plan allowance, whatever its source (an
  earlier run, a handoff, a journal entry, a decision record, a memory note);
  it takes no new work only when a plan window the work needs reads over 98%
  used, and only the operator pauses the builder for any other reason. Machine
  safety and production rules still apply. `setup.md`, `portal-operations.md`
  and `SKILL.md` point at the rule. No workflow-marker change.
- `build-heartbeat` task template: every run, checks included, ends by writing
  two fields of its run file for the product's owner, before it journals
  `finish`: `plainSummary` (3 to 5 plain sentences on what the session set out
  to do, what it got done, what is not done or went wrong, and what it waits
  on) and `outcomes` (how each pull request and item it lists stood when the
  session read it: merged, open, landed through another pull request or closed
  without merging; completed, open or not planned; with the time read). Standby
  runs and hand-overs write them too. The Build Heartbeat portal shows both on
  the session's entry. Workflow marker
  `build-heartbeat-workflow: 2026-11-21-session-summary-v1`.

### 2026-11-17

- New `heartbeat-mode` skill: any chat on any fleet computer understands "this
  computer is on standby", "make X the builder" or "who is building?" and runs
  the `heartbeat-mode` command, which switches the build heartbeat's
  `BUILD_HEARTBEAT_MODE` setting and reads it back. A switch is done only on a
  `READ-BACK` or `PORTAL` line; `NOT DONE` is reported as not done, never as a
  saved note. The collector installer places the command and the skill
  machine-wide.
- `build-heartbeat` task template: a MODE GATE first (`heartbeat-mode sync`,
  then only the exact value `live` builds), who changes the mode, live runs
  re-checking it at checkpoints, a STANDBY RUN that serves only the computer's
  own targeted portal queue, and the rule that another computer's claim is
  judged by ledger, branch, pull request and CI motion only. Setup writes the
  mode line and verifies the command and skill. Workflow marker at that
  release: `2026-11-17-heartbeat-mode-v1`.

## 0.7.0 - 2026-07-08

The stack-specific `makerkit-implementation` skill is removed from this plugin
and now lives as an unpackaged worked example in
`examples/community-skills/makerkit-implementation/`; copy it into your own
skills directory if you use it. No other delivery-ops behavior changes; version
synchronized with the methodology plugin (see the root CHANGELOG for the full
0.7.0 launch entry).

## 0.6.265 - 2026-07-08

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.264 - 2026-07-08

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.263 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.262 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.261 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.260 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.259 - 2026-07-07

Added the `makerkit-implementation` skill, moved here from the core
methodology plugin (`skills/examples/makerkit-implementation/`). It documents
implementation lessons for a Next.js + Drizzle MakerKit SaaS (auth/route
lockdown, tenant isolation, billing, AWS App Runner/RDS deploy, living
lesson extraction) — a stack-specific worked example that belongs with
delivery-ops rather than shipping in the public core export.

## 0.6.258 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.257 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.256 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.255 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.254 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.253 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.252 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.251 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.250 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.249 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.248 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.247 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.246 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.245 - 2026-07-07

No delivery-ops behavior changes; version synchronized with the methodology
plugin.

## 0.6.244 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.243 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.242 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.241 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.240 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.239 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.238 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.237 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.236 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.235 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.234 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.233 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.232 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.231 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.230 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.229 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.228 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.227 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.226 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.225 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.224 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.223 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.222 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.221 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.220 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.219 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.218 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.217 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.216 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.215 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.214 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.213 - 2026-07-06

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.212 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.211 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.210 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.209 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.208 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.207 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.206 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.205 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.204 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.203 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.202 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.201 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.200 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.199 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.198 - 2026-07-05

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.197 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.196 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.195 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.194 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.193 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.192 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.191 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.190 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.189 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.188 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.187 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.186 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.185 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.184 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.183 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.182 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.181 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.180 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.179 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.178 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.177 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.176 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.175 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.174 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.173 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.172 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.171 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.170 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.169 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.168 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.167 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.166 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.165 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.164 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.163 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.162 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.161 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.160 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.159 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.158 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.157 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.156 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.155 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.154 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.153 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.152 - 2026-07-04

No delivery-ops behavior changes; version synchronized with the methodology
release.

## 0.6.151 - 2026-07-04

Iteration-review renderer dependencies now stay out of the plugin tree.

- **Setup uses user state.** `iteration-review-renderer-setup` copies the
  renderer kit to `~/.local/state/minervit/renderer-kit/` and installs
  dependencies there.
- **Plugin packaging stays small.** `node_modules`, generated videos,
  screenshots, posters, clips, and build output are ignored under
  `renderer-kit/`.
- **Existing adapters keep working.** No generated adapter migration is
  required; video-producing lanes just run the setup command before rendering.

## 0.6.150 - 2026-07-04

Delivery-specific operational skills moved out of the reusable methodology core.

- **Ops skills are packaged separately.** Iteration reviews, milestone updates,
  runtime event evidence, session journals, usage accounting, and database
  migration collision repair now live under `plugins/minervit-delivery-ops/`.
- **Core stays focused.** The main methodology plugin keeps reusable planning,
  review, guard, lifecycle, backlog, coordination, and adapter skills.
- **History is preserved.** The split uses path moves so the existing skill
  content remains intact for this phase.
