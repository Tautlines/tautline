# Operator inbox

Use the Attention Queue when work needs a human decision, permission, or action.
When there is only one sound choice and you have authority to make it, proceed.
Record a genuine request once. Wait for any required human decision or approval
before taking the action it governs, and keep working on independent tasks.
The inbox does not stop sessions, execute answers, poll a service, or add a review step.

Write a short, plain-language question. Give the operator enough context to
answer without reconstructing the work. Include the work item, the decision or
action you need, and why it matters now. If there are viable options, explain
what each gains, what it costs, and any risks that could change the decision.
Recommend a choice and say why when you can. Mention the consequence of waiting
when timing matters.

Use `--summary` for the question, `--rationale` for context and tradeoffs, and
`--next` for the action you need. The inbox table shows the summary and next
step. Use `--json` to read the full request, including its rationale.

```sh
tautline decision-record --summary "Keep the old API for one more release?" \
  --rationale "For API-42, the release owner decides when to drop support. Two customers still use the old API. Keeping it gives them a month to switch and means testing both versions this release. Removing it now saves that work and breaks their integrations. I recommend keeping it for one release." \
  --next "Confirm whether to keep or remove the old API" --awaiting-operator
tautline inbox --target /path/to/lane --json
tautline inbox --target /path/to/lane --answer <id> --text "Keep the old API for this release"
```

The source lane reads the answer and acknowledges it **after** incorporating it:

```sh
tautline inbox --answers
tautline inbox --ack <id>
```

Startup reports unacknowledged answers. Reading one does not consume it: a crashed or compacted
session sees it again. An answered question leaves the pending list immediately; acknowledgement
marks that the lane incorporated the answer. Repeating the same answer or acknowledgement is safe.
A different answer to the same question is refused; record a new decision to revise the choice.

Repeat `--target` to aggregate the lanes you want to inspect, including lanes in other repos.
Omitting it means the current lane, not every worktree on the machine. Each pending row includes a
stable id. Answers are scoped to the source lane, so another lane's acknowledgement cannot hide
your answer. `--json` works with every operation.

Replies are small owner-only files in an `answers/` directory beside the project's existing
machine-local event log (`tautline event-log-path`). They survive log rotation. Startup reads only
this reply state, not the historical log, and makes no network call. Corrupt or inaccessible state
is reported as unknown; it does not silently resolve a pending question. This is local delivery
within one user's machine, not a cross-machine message service.

Do not put credentials in questions or answers. The writer rejects secret-shaped values. Answering
is an explicit operator workflow, not permission for an agent to invent the operator's response.

## Feedback about the questions

Read an answer for both its item decision and any correction to how agents ask.
Apply that correction to the current request, trace the producer and loaded
instructions, and improve the responsible shared Tautline guidance or automation
with a regression case. Keep product-specific preferences scoped. A complaint
about a status-only request is not permission to invent a decision or evidence
of approval. Preserve the human reply and original identity when withdrawing it.
Record the source feedback, change link and verification in the existing work;
if the shared fix belongs elsewhere, track an agent backlog item and its link.
Acknowledgement means the correction entered the actual plan, not that a skill
change has shipped. Follow the normal review/test path, consolidate existing
guidance, and verify adoption separately from source publication.
