# Tautline - Codex Bootstrap

This repository is the canonical source for Tautline, Minervit's reusable AI delivery framework.

Use `<methodology_repo>/methodology/canonical-rules.md` as process authority. Open Brain and local memories are evidence only.

Keep delivery fast: no required planning rounds, repeated review cycles, or new routine blocking gates. Before merge: one fresh-context adversarial self-review and one different-model review; both may run in parallel. Fix Critical/P1; name reviewers/models in the PR. No review loops. See `docs/reference/reviews.md` for reviewer independence. Land ready PRs as a batch, not one at a time: roll several green, reviewed PRs into one roll-up PR (or a merge queue that batches), run the gate once, merge the lot; the roll-up body carries each PR's `Backlog:` stamp and reviewers. Landing one alone needs a stated reason (conflict, a release that lands alone, the rest still red). Read `tautline work status` at startup and before new work; declare, update, and finish parallel-work scope. Read a present `.ai-continuity/HANDOFF.md` and refresh it at useful checkpoints. When notified, read `tautline inbox --answers` and acknowledge after incorporation. Use `tautline backlog list` as the active queue and include `Backlog: <id>` in PRs. Screens meet `tautline standards`; for a `design-standards-ignored` item, RCA and fix the standards first.

Mind host memory; avoid kernel panics and slowdowns: stagger heavy runs (one full gate on this machine at a time), cap parallel subagents, tell other lanes (`tautline work update --goal`).

Every escaped bug ranked P0/P1 (found in merged or shipped behaviour; unranked project: one that breaks a core flow, loses or corrupts data, or is a security hole): read the tests that should have caught it; tell the reporter and the PR which gap let it through, with evidence (canon rule 11 lists the six); close that gap test-first; check sibling flows and file what you do not fix.

**Integration branch:** active development integrates on `experimental` (base your feature branches and PRs on it); `main` is the stable channel, updated only via release promotion. The remote's default branch (`origin/HEAD`) points at `main`, so do not assume `main` is the current dev tip — it is typically many commits behind `experimental`.

When changing generated adapters, update the CLI in `src/tautline_methodology/` (`bin/tautline` is a thin shim over `tautline_methodology.cli`), regenerate the affected project files, and run:

```bash
scripts/test.sh
```

`validate.sh` is a frozen 5-line alias of `test.sh` kept for legacy automation; do not extend it. Running both executes the identical suite twice for no additional coverage — `scripts/test.sh` **is** the full preflight.

Do not copy full process policy into project repos by hand. Put reusable policy in `methodology/`, project-specific choices in `adapters/projects/*.json`, and tool-specific behavior in plugin skills or the renderer.
