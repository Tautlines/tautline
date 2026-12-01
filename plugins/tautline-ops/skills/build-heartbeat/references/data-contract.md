# Build heartbeat: data contract

What the heartbeat writes, for anyone building a Build operations view on top of
it. The heartbeat writes only what it alone knows. Everything else (pull requests,
merge queues, CI, claim history, tracker state) should be read from its own system
by a collector, not copied into these files.

## Files

| File | Writer | Shape |
|---|---|---|
| `<JOURNAL_DIR>/<YYYY-MM-DD>.md` | `build-journal` | Human journal, one bullet per entry, local day and time |
| `<JOURNAL_DIR>/events/<YYYY-MM-DD>.jsonl` | `build-journal` | One `build-journal-event/v2` object per line |
| `<JOURNAL_DIR>/.chat.log` | `build-journal` | Chat delivery receipts, one line per post |
| `<STATE_DIR>/runs/<RUN>.json` | Each heartbeat run, its own file only | `build-heartbeat-run/v2` |
| `<STATE_DIR>/current.json` | The orchestrator run only | `build-heartbeat-current/v1` |

Days are local days in the product's configured timezone. Machine timestamps are
UTC ISO 8601; convert for display.

## build-journal-event/v2

| Field | Type | Meaning |
|---|---|---|
| `schema` | string | `build-journal-event/v2` |
| `product` | string | Product slug |
| `ts` | string | UTC time of the entry |
| `tsLocal` | string | Same moment with the local offset |
| `tz` | string | IANA zone of `tsLocal` |
| `day` | string | Local day, `YYYY-MM-DD` |
| `run` | string | Run stamp; groups entries into a run |
| `thread` | string | Chat thread key; the run stamp unless overridden |
| `sessionId` | string or null | Claude session that wrote it |
| `kind` | string | `wake`, `found`, `plan`, `progress`, `blocked`, `closed`, `finish`, `note` |
| `items` | string[] | Tracker item ids, as the tracker writes them (`"3605"`, `"PROJ-142"`) |
| `prs` | number[] | Pull request numbers |
| `state` | string or null | Step the items reached (below) |
| `text` | string | The human text, as journaled |
| `chat` | string | `posted`, `failed`, `skipped` (`--no-chat`), `not-configured`, `no-jq` |
| `chatMessage` | string or null | Chat message resource name when posted |
| `host` | string | Machine short name |

`build-journal-event/v1` lines (written before v2) are identical except that
`items` holds numbers.

## Item steps

`selected`, `building`, `pr-open`, `reviewed`, `in-batch`, `queued`, `evicted`,
`merged`, `on-dev`, `looked`, `awaiting-signoff`, `blocked`, `unblocked`, `closed`.

The steps are a common vocabulary, not a process: each product's own process
decides which of them happen. A product with no merge queue never records
`queued`; one that hands finished work to a person for acceptance records
`awaiting-signoff` before `closed`. `closed` means done by that product's own
definition of done.

An item's history is its events with a non-null `state`, in time order. Cycle
time is `closed` minus `selected`. Deploy lag is `on-dev` minus `merged`. Time
waiting on people is the sum of the spans from `blocked` or `awaiting-signoff`
to the next step. `evicted` events carry the reason in `text`.

## build-heartbeat-run/v2

Defined in full in `heartbeat-task-template.md` (RUN RECORD SCHEMA). Key fields:
`run`, `sessionId`, `role` (`undecided`, `orchestrator`, `check`, `takeover`;
`undecided` with status `running` and no recent `updatedAt` means the run died
before Step 1 finished), `status` (`running`, `ok`, `degraded`, `failed`),
`startedAt` / `finishedAt`, `orchestratorRun` and `motionSignal` for checks,
`batch[]`, `landings[]` with `queuedAt`, `mergedAt`, `mergeSha`, `deployedAt` and
`evictions[]`, `closed[]` with evidence links, `handedOff[]` (steps given to a
person) and `blocked[]` with who, what, the ask's link and `since`,
`staleClaims[]`, `debtFiled[]`, `summary`. Item ids are strings.

Two fields are written at the end of every run for the product's owner, and an
enrolled collector sends them with the run's `finish` entry (see the collector's
own documentation for what leaves the machine):

- `plainSummary`: 3 to 5 plain sentences on what the session set out to do, what
  it got done, what is not done or went wrong, and what it is waiting on.
- `outcomes`: `readAt` (UTC, when the states were read) with `prs[]` of
  `{pr, state}` where state is `merged`, `open`, `landed` (closed itself, its
  change merged through another pull request) or `closed` (closed without
  merging), and `items[]` of `{item, state}` where state is `completed`, `open`
  or `not-planned`. The session reads these from the code host and tracker when
  it ends, so they say how the work stood then, not how it stands now.

Run files written before these fields have neither; a view shows that as not
recorded and never derives them from `summary`.

`build-heartbeat-run/v1` files differ from v2 as follows: item ids are numbers;
`batchPRs` instead of `landings`; `devLiveAt` instead of `deployedAt`; no
`handedOff` (items waiting on sign-off sit in `blocked`); and four fields v2
dropped because they described one product's process: `tier`, `batch[].tier`,
`evidenceOnly` and `evidenceLocation`. Files without `"schema"` predate both; read
only `role`, `status`, `startedAt`, `finishedAt` and `summary`.

An item waiting on a person appears in exactly one of `handedOff` (the process
gives it to a person as a normal step; state `awaiting-signoff`) or `blocked`
(the builder cannot continue without something missing; state `blocked`).

## build-heartbeat-current/v1

The orchestrator's live record. Only one run writes it at a time; a check or a
race loser never does.

| Field | Type | Meaning |
|---|---|---|
| `schema` | string | `build-heartbeat-current/v1` |
| `run` | string | Run stamp of the orchestrator |
| `sessionId` | string | Its Claude session |
| `status` | string | `running`, `ok`, `degraded`, `failed` |
| `startedAt` | string | UTC |
| `updatedAt` | string | UTC; refreshed at least every 60 minutes while running |
| `finishedAt` | string or null | UTC |
| `summary` | string or null | One line, written at the end |

## Derived sources (collector, not heartbeat)

- **Pull requests, merge queue, CI:** the code host's API, polled every 5 minutes
  or slower; the API limit is usually shared with every agent on the account.
- **Claim lifecycle:** the Tautline work ledger and its history ref.
- **Work items:** the product's tracker, through `tautline backlog list` or the
  tracker's own API (GitHub Projects, Jira, a local backlog).
- **Run sessions:** the scheduled task's run list in the desktop app, joined on
  `sessionId`.

## Collector usage and lifecycle metrics

A collector can derive usage metrics by joining a run's session identifier to
provider-reported counters through a verified session and repository association.
The journal and run writer schemas above remain unchanged. Provider support,
enrollment, delivery, retention and conflict handling belong in the collector's
own documentation.

Useful derived facts include provider/model, observation times, run role and
status, source item references, session relationships, and token counters.
Preserve explicit run start/finish times, item closures with evidence, and
reported pull request milestones separately. Closure alone does not establish
that a deployment was verified.

Keep unknown counters distinct from zero and record incomplete or ambiguous
coverage. Cache and reasoning counters may be subsets of provider totals; retain
the provider's accounting semantics to avoid counting them twice. Reasoning
counts require an explicit provider value. Association with a shared run does
not measure each item's share; any later allocation is an estimate.

Review attempts and outcomes, test/CI results, retry reasons, and explicit task
or stage boundaries are useful future structured sources. Obtain them from the
originating tools rather than inferring totals or exact attribution from prose.

## Exact-answer follow-through

An enrolled collector supporting `answer-work/v1` accepts the actual owning
builder's explicit report for one question and exact answer version/hash. Its
durable report journal is separate from the event/run schemas above. States are
`planned`, `working`, `blocked`, `completed` and `no-action`; reports carry a
summary, reported time, immutable revision and optional evidence. Completion
requires a concrete verification description; no-action explains why no further
implementation is needed. See `work-evidence.md` for commands and receipt handling.

Order report revisions within their answer version, not by machine timestamps.
A revised human answer does not inherit the old answer's result. Keep historical
reports distinguishable from the current version. Missing reports mean unknown;
legacy acknowledgements alone do not create a new pending work obligation.
Acknowledgement, cloud acceptance and backlog-copy receipts remain separate.
These claims establish what the builder reported, not independent verification,
human approval, deployment, or causality inferred from later item activity.
