# Tautline

Reusable AI delivery framework. Integration branch: `experimental` (base branches and PRs on it); `main` is the stable channel, promoted from `experimental`.

## Build & test
- Gate: `scripts/test.sh` (Python 3.12 — CI is 3.12-only; 3.13 falsely reddens byte-compared goldens).
- CLI lives in `src/tautline_methodology/`; `bin/tautline` is a thin shim.

## Process — this is the whole process
- Take the top backlog item; specs are one page.
- Failing test first; small diffs.
- Before merge: one fresh-context adversarial self-review and one different-model review; both may run in parallel. Fix Critical/P1; name reviewers/models in the PR. No review loops.
- Land ready PRs as a batch, not one at a time: roll several green, reviewed PRs into one roll-up PR (or a merge queue that batches), run the gate once, merge the lot; the roll-up body carries each PR's `Backlog:` stamp and reviewers. Landing one alone needs a stated reason (conflict, a release that lands alone, the rest still red).
- Never commit secrets or customer data.
- Releases are batched scripts, run when there is something to ship; a release must not break deployed users (`tests/test_upgrade_path_e2e.py` proves the transition).
- Every control pays rent: measure catches and false blocks; judge coordination by time saved. Preserve delivery speed. Incidents are answered with a test, not a rule.
- Screens meet `tautline standards`; for a `design-standards-ignored` item, RCA and fix the standards first.
- Every escaped bug ranked P0/P1 (found in merged or shipped behaviour; unranked project: one that breaks a core flow, loses or corrupts data, or is a security hole): read the tests that should have caught it; tell the reporter and the PR which gap let it through, with evidence (canon rule 11 lists the six); close that gap test-first; check sibling flows and file what you do not fix.
- Mind host memory; avoid kernel panics and slowdowns: stagger heavy runs (one full gate on this machine at a time), cap parallel subagents, tell other lanes (`tautline work update --goal`).
- Backlog: `tautline backlog list`; file follow-ups there and include `Backlog: <id>` in PRs.
- At startup or before new work, read `tautline work status`. Declare scope before parallel work; update or finish the declaration as scope changes or work ends. Conflicts are advisory.
- Read `.ai-continuity/HANDOFF.md` if present. Refresh it at useful checkpoints. When notified of an operator answer, read `tautline inbox --answers` and acknowledge it after incorporation.

Process history (plans, review ledgers, RCAs) is archived read-only under `docs/archive/` and `docs/archive-prebankruptcy/` — reference, not authority.
