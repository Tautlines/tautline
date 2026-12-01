# Documentation

Start with the [quickstart](../README.md#quickstart). Then use the reference for the workflow
you need; `tautline --help` is the current command inventory.

| Need | Reference |
| --- | --- |
| Understand the product | [Direction](product/positioning.md), [roadmap](../ROADMAP.md) |
| Coordinate agents in sibling worktrees | [Shared work](reference/work.md) |
| Select and finish backlog work | [Backlog](reference/backlog.md) |
| Keep proof of what ran, and check integration health | [Evidence](reference/evidence.md), [health](reference/health.md) |
| Ask a person, and read the answer | [Inbox](reference/inbox.md), [clear instructions for people](reference/giving-human-instructions.md) |
| Resume a session | [Handoffs](reference/handoffs.md), [goals](reference/goals.md) |
| Review before merging | [Two bounded reviews](reference/reviews.md), [verify before trusting](reference/verify-before-trusting.md), [lessons](reference/lessons.md) |
| Run a scheduled builder | [Build Heartbeat](reference/build-heartbeat.md) |
| Inspect available plugins and commands | [Capability catalog](reference/plugin-capability-catalog.md) |
| Migrate older project instructions | [Lean migration](reference/lean-migration.md) |
| Configure restricted builder credentials | [Builder lanes](builder-lanes.md) |
| Install, update, get support, or uninstall | [Support and removal](product/support-sla-model.md), [update channels](reference/update-channels.md) |
| Contribute or release | [Contributing](../CONTRIBUTING.md), [release procedure](reference/releases.md), [change governance](governance/methodology-change-governance.md) |
| Understand data and security | [Privacy](../PRIVACY.md), [security](../SECURITY.md) |

The repository's development process is in [CLAUDE.md](../CLAUDE.md). The lean reusable rules
live in [methodology/canonical-rules.md](../methodology/canonical-rules.md).

Plans and process history from older versions are kept out of the released tree. Where you meet
them, they include removed commands and proposed behavior; they are not current process
requirements. Release migration JSON under `docs/releases/migrations/` is consumed by update
tooling.
