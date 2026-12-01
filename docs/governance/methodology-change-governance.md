# Methodology Repository Governance

The methodology repository is the product surface for reusable AI delivery process. Project lanes may propose changes, but changes to the stable channel are centrally governed; see [GOVERNANCE.md](../../GOVERNANCE.md) for who decides.

## Required Path

- Create a branch for each methodology proposal.
- Open a pull request as described in [CONTRIBUTING.md](../../CONTRIBUTING.md): against `experimental` in the development repository, and against `main` in the public repository.
- Include the problem/evidence, proposed change, adapter/project impact, migration impact, validation, and review status.
- Resolve Critical/P1 review findings before merge.

## Main Branch

`main` is the stable channel. It contains canonical policy, adapters, skills, CLI code, validation, and concise backlog, and it is advanced from `experimental` when a release is promoted. Do not add raw methodology regression RCA artifacts or normal session journals to the repository.

## Session Journal Evidence

Session journals and RCA write-ups are evidence for methodology improvement, not product docs or process authority. Keep them outside the repository; the Build Heartbeat journal, for example, is written to a state folder outside the checkout (see [Build Heartbeat](../reference/build-heartbeat.md)).
