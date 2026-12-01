# Answer follow-through, adoption and work evidence

Use these helpers only for an enrolled portal whose installed collector exposes
them in `--help`. They supplement `portal-operations.md`; the existing pickup
gate, exact answer acknowledgement and product adapter remain authoritative.
Evidence collection and adoption receipts are best effort. On failure, journal
the gap once, retain the local retry and continue otherwise authorized work.
Do not invent a human decision or stop independent work for missing telemetry.

## Show what each machine has actually adopted

The workflow marker is `build-heartbeat-workflow: 2026-12-01-answered-requests-v1`.
Use it only in a prompt that includes this workflow. Installation records the
packaged collector files, source revision and the exact machine-specific prompt
hash. Register the actual scheduled prompt with the collector installer using
`--scheduled-prompt <absolute-path>` and its matching setup copy using
`--setup-prompt <absolute-path>`. Preserve credentials, retry databases, product
enrollment, cadence and progressing agents. Never install from a dirty package
and call it a verified release.

On a real wake, read the actual scheduled prompt and this reference. After a
successful refresh, queue/backlog reconciliation, reading answers and applicable
guidance, and `status --observe`, calculate SHA-256 of that actual prompt file.
Call `python3 <control-helper> adopt --prompt-hash <sha256>`. A later refresh
publishes the receipt. Installation or an upgrade verification session must
not issue that receipt on behalf of a scheduled agent. A failing `adopt` is a
diagnostic, not an additional pickup rule. Never put `adopt` in a retry loop.

Fleet distinguishes installed files, prompt registration and the agent's
self-reported observation. A recent upload proves only contact. Hash agreement
shows consistency with the portal package, not a security attestation, and a
registered prompt does not prove that its schedule is enabled. Stale evidence
needs a fresh observation; never change timestamps to make it appear current.

## Report what happened to an exact answer

First check the installed helper's `--help` for `answer-work` and
`answer-work-status` (collector capability `answer-work/v1`). On an older
collector, skip these commands, journal the missing capability once, and retain
the existing answer and pickup procedure. Missing support or a reporting error
adds no new pickup gate.

After successful answer reconciliation, read `answer-work-status` alongside
`answers`: acknowledged answers disappear from `answers`, while their work may
still need follow-through. Status reads the local cache without network access;
it cannot replace `refresh`. `--all` includes retained history. Keep unknown,
pending, accepted, rejected and backlog-copy counts distinct.

An acknowledged answer stays in the answered list until a terminal report is
filed on that exact question id, so an empty `answers` says nothing about it.
The orchestrator reads `queue --status answered` at every wake and checkpoint
(`--after <next>` for the next page) and works each request that is this
computer's to report to a terminal report: `completed` needs the proving check,
`no-action` the reason, `blocked` names a request that is still open
(`--needs-human`, checked against `queue --status open` at each wake) and is
owed again once that request is no longer open. A `planned` or `working` report
is not terminal, and a `completed` report on another question of the same item
does not count. A request another computer acknowledged is sent to it as a
portal task (`request-work --kind verify`). A check run files no `answer-work`
report: it only says in `found` that requests are unattended. The whole rule is
the task template's ANSWERED REQUESTS ARE WORKED TO A FINISH.

Only the actual owning builder, including a legitimate resumed owner, records
its own commitment or result. Incorporate the exact answer into the plan or
implementation and acknowledge it with `ack-answer` first; acknowledgement
remains separate from the report and does not mean completion. Checks and
installers inspect existing receipts but never submit reports for another
builder or create one merely to demonstrate adoption.

Record meaningful transitions, not every heartbeat:

- `planned`: explain the action this answer calls for.
- `working`: report that the action actually started, with the current scope.
- `blocked`: explain the obstacle and next step. If human input is needed,
  create or reuse a real linked request with `ask`, then supply its identity as
  `--needs-human <machine>/<question-id>`; this flag never creates a question.
- `completed`: describe the implemented result and concrete verification,
  including what was checked and what was observed. A bare "done" is insufficient.
- `no-action`: explain why this answer requires no further implementation.

For example, after completing and checking the agreed change:

```bash
python3 <control-helper> answer-work <question-id> --version <n> --hash <sha256> \
  --state completed --summary "<how this exact answer was addressed>" \
  --verification "<check performed and observed result>" \
  --lane <actual-owning-lane> --key <stable-report-key>
```

Use the current cached answer's exact version and hash. Add `--repo
<enrolled-checkout>` when outside that checkout, `--revision <commit-sha>` when
known, and up to three safe HTTPS evidence links using the `--evidence` JSON
format below. Links are optional; concrete verification for `completed` is not.
Never include credentials, transcripts, local paths or another product's data.
These are agent-reported claims. Completion is not human approval, independently
verified completion, or proof of release, and does not authorize deployment.

The command saves locally; the collector delivers it on a later poll. Exact
retries reuse the same key and payload. A new transition or correction uses a
new key and receives the next immutable report revision. A later report can
correct or reopen an earlier result without rewriting history. A new answer
version starts its own follow-through; never retarget an old report to it.
Rejected stale or conflicting reports remain local for diagnosis; inspect the
current answer instead of creating a new key merely to force delivery.

Only accepted reports are mirrored to the existing linked backlog items by the
collector's durable retry path. Do not manually repost them. Cloud acceptance
and each backlog copy have separate receipts; partial copies remain pending.
An accepted older report can finish mirroring after an answer changes, labeled
with its original answer version, report revision and time. No linked item means
no backlog copy, not a successful mirror. If the local write failed, say the
report was not saved. Retain any saved retry, journal the gap once and continue
otherwise authorized work; do not synthesize success or another human request.

## Make a review request usable

When the product process genuinely needs human review, prepare a short summary,
one to five concrete checks, meaningful tradeoffs, the exact code revision when
known, and accessible HTTPS preview or evidence links. Screenshots are links to
existing artifacts; do not send image data or transcripts. Check access from the
reviewer's product scope. Never include credentials or another product's details.
Prefer immutable commit, test-run and deployment links; preview contents may
change. No preview is needed for backend work if useful evidence links exist.

From the owning lane:

```bash
python3 <control-helper> review --item <item> --lane <lane> \
  --summary "<what changed and why>" --revision <commit-sha> \
  --preview <https-preview-url> --check "<specific behaviour to verify>" \
  --check "<another meaningful check>" --tradeoffs "<limitations and consequences>" \
  --role primary --key <stable-review-key>
```

For evidence, add `--evidence '[{"label":"Test result","url":"<https-evidence-url>","kind":"test"}]'`.
Kinds are `screenshot`, `test`, `change` and `other`. Select the configured role,
and add `--repo <enrolled-checkout>` outside the product's worktree. The helper
saves one durable request, mirrors its full instructions to the backlog, and
attaches the immutable package. Only `ready: true` confirms all three. A pending
result is not a reason to create another ask; retry synchronization. Missing
package display does not cancel the existing human question.
If attachment reports a terminal rejection or an answer arrived before the
package, inspect that existing request and its answer; do not keep retrying the
rejected attachment or create a replacement question automatically.

People can answer in either place. Portal buttons draft acceptance or requested
changes; the person still edits and submits the answer. A review answer grants
no deployment authority. The owning builder reads both copies and acknowledges
the exact incorporated answer normally. For genuinely revised work needing a
new review, identify the previous review in the new context and use a new key;
do not silently change the evidence under an answered request.

## Record real item work intervals

At the actual beginning of work on an item, call:

```bash
python3 <control-helper> work-start --item <item> --lane <lane> \
  --phase build --run <current-run> --key <stable-start-key>
```

Keep the returned interval ID with the lane's local work record. Use phases
`build`, `review`, `verify`, `investigate` or `unknown`. Stop the interval when
that activity stops, including while waiting on a person:

```bash
python3 <control-helper> work-stop <id> --outcome completed
python3 <control-helper> work-status
```

Other outcomes are `paused`, `blocked` and `cancelled`. Restart with a new key
when work actually resumes. Exact retries reuse the original key. Do not
backdate starts, synthesize missing stop times or close another agent's interval.
A crash leaves an unfinished interval; report that gap honestly.

For a provably identified Claude CLI session, add `--provider anthropic --session
<cli-session-uuid>`, and `--agent <exact-child-agent-id>` only for an identified
child. Locate the matching metadata through the current heartbeat run's exact
session ID; never choose the latest session or infer a session from an item
name. Raw session IDs remain local. The collector independently verifies the
session against enrolled product/run metadata before associating counters.
If the mapping cannot be proven, omit it: timing still works and tokens remain
unavailable. `openai` is reserved for known sessions but currently has no verified
per-item mapping; do not claim that support or turn missing usage into zero.

Overlapping intervals sharing a producer exclude ambiguous messages from every
item total. Parent intervals exclude child agents unless explicitly identified
in their own intervals. Corrected absolute observations retry from the local
journal. These counters are a measured subset of existing usage, not additional
tokens to add to daily totals, billing totals or exclusive item costs. Elapsed
interval time includes waiting and is not active compute time.

## Rollout evidence

After shipping the cloud app, install the collector and refresh prompts on each
affected machine separately. Verify helper commands, the exact installed runtime
hash, `answer-work/v1` capability and actual scheduled/setup prompt hashes in
Fleet. Then wait for a real scheduled agent's observation receipt. For the next
genuine answered request, verify the owning builder's exact-version report and
its separate backlog-copy receipts; absent real work remains unknown. Check real
intervals and review packages only when those activities occur. Do not create a
fake request, outcome or adoption receipt merely to make adoption look complete.
Tell the operator which machines/products still need action and provide a
copyable handoff with the verified branch/revision and these adoption checks.
Preserve credentials, retry journals, enrollment, product configuration and
progressing builders on every machine; a cloud deploy or fresh upload is not a
collector installation or an actual scheduled-prompt refresh.
