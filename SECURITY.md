# Security Policy

This project ships software that **executes code on your machine** and can **modify your
local environment** (it installs a command shim, writes a git hook into its own framework
checkout, and can self-update from an upstream git remote). Because of that, the security
model below is not boilerplate — it defines the trust boundary you accept when you adopt
Tautline. Read the [Hook-Execution Trust Model](#hook-execution-trust-model) before installing.

The running example throughout is the fictional `example-saas` adapter. The CLI is invoked
as `tautline`; the legacy `minervit-methodology` name keeps working as a compatibility shim.

---

## Reporting a Vulnerability

We practice **coordinated disclosure**. Please do **not** open a public GitHub issue, pull
request, or discussion for a suspected vulnerability — that exposes other adopters before a
fix exists.

**How to report**

- Preferred: use **GitHub Private Vulnerability Reporting** on this repository
  (`Security` tab → `Report a vulnerability`).
- Alternative: email the maintainers at **security@minervit.ai** with a clear subject line
  and, if possible, a minimal reproduction.

**What to include**

- The affected version (`tautline version`) and platform.
- A description of the impact and the trust boundary it crosses (e.g. auto-update,
  hook execution, secret handling, tenancy/isolation).
- A reproduction or proof-of-concept where feasible.

**Response targets (SLAs).** These are good-faith targets for a community-run open-source
project, measured in business days:

| Stage | Target |
|---|---|
| Acknowledge receipt | within **3 business days** |
| Initial severity triage | within **7 business days** |
| Fix or documented mitigation for Critical/High | within **30 days** of triage |
| Coordinated public disclosure | by mutual agreement, typically **≤ 90 days** |

We credit reporters in the release notes unless you ask us not to. We support a coordinated
embargo window and will keep you updated through the fix.

**Supported versions.** Security fixes target the latest released version. A checkout install
runs the live git tree rather than an immutable release artifact, so the most reliable
mitigation is to review the incoming upstream commits and advance your pin by adding the
reviewed commit to the pins allowlist (see [Auto-Update Safety](#auto-update-safety)) under a
`pinned` or `signed` update policy (see
[Supply-Chain Posture](#supply-chain-posture-signing--provenance)). A PyPI install is updated
with `pipx upgrade tautline`.

---

## Hook-Execution Trust Model

> **You must trust the origin of your framework checkout.** Adopting this tool means
> granting the upstream you point it at the ability to run code as your user.

This is the most important section of this document. The framework's enforcement works by
executing a resolved CLI from an installed shim and from plugin hooks. Those execution paths
are intentional and load-bearing — but they mean **the code that runs is whatever your
configured checkout resolves to**, so the integrity of that checkout is your responsibility.

### Where code gets executed

1. **The installed shim** (`install-cli`). The shim is a `/bin/sh` script that every
   `tautline` invocation passes through. It sources the config file (see 3), resolves the
   framework checkout, and then `exec`s the CLI from a snapshot of that checkout (or from the
   checkout itself when no snapshot exists). Checkout resolution order is:
   an operator-set `TAUTLINE_METHODOLOGY_REPO` preset, then the value in the config file, then a
   **cwd-ancestor walk for any directory named `tautline` (or the legacy checkout name)**, then
   the checkout recorded at install time. The cwd-walk step is reached only when the first two
   are unset, and it prints a warning when it is used, but it means that **a directory of that
   name planted under your working tree can be adopted as the privileged checkout**. Prefer an
   operator-controlled `TAUTLINE_METHODOLOGY_REPO` / config file and do not work from
   directories you do not control. Older releases also generated a Claude launcher script;
   this release no longer generates one, and an old launcher that is still on disk is superseded
   by the shim and should be removed.

2. **Plugin hooks.** The Claude Code plugins register a `SessionStart` hook that runs
   `tautline lane-status --hook` (a report that never blocks) and a `PreToolUse` hook that runs
   `tautline builder-guard --hook` before Bash tool calls. Both run whichever `tautline` is
   first on your `PATH`, which is the shim above, so a compromised checkout compromises
   every agent session that loads the plugin. `install-cli` also writes a small `pre-commit`
   hook into the framework checkout itself, which blocks local commits on its release `main`
   branch; it does not run the CLI, and `install-cli` writes no hook into your own repositories.

3. **`methodology.env`.** The shim **`source`s** `~/.config/tautline/tautline.env` (or, when
   that is missing, the legacy `~/.config/minervit/methodology.env`) as a shell script rather
   than parsing it as strict `KEY=VALUE` pairs. Any code in that file runs on every `tautline`
   invocation. Treat `methodology.env` as trusted, write it `0600`, and never accept one from
   an untrusted source. The target hardening is a strict non-executing parser plus a CLI
   fingerprint check.

### What this means for adopters

- **Pin your upstream to an origin you trust.** Today, consumption is the live git working
  tree of a checkout you control. If you point that checkout at a third-party fork or a
  shared upstream, you are trusting that party with code execution as your user on every
  update and every agent session.
- **Control the resolution path.** Set `TAUTLINE_METHODOLOGY_REPO` explicitly. Do not rely
  on the cwd-ancestor walk in shared or multi-user directories.
- **Protect `methodology.env`.** Keep it `0600` and owned by you.

These behaviors are documented, not hidden, and the planned hardening is described below.

---

## Auto-Update Safety

A checkout install can update itself. When `sync-methodology` runs, `update_methodology_repo`
fetches the upstream commit **without moving the checkout**, asks `verify_upstream_trust`
whether that commit may run, and only then fast-forwards (`git merge --ff-only`). When the HEAD
advances it **re-executes the new code in place via `os.execve`** so the just-fetched version
handles the rest of the command. The trust decision comes **before** the checkout moves and
before `os.execve`. A PyPI install does not use this path: it runs the packaged release, the
checkout sync stands down, and you update it with `pipx upgrade tautline`.

**The trust gate.** `verify_upstream_trust` reads
`MINERVIT_METHODOLOGY_UPDATE_POLICY`, which selects one of four levers:

- **`signed`** — the new HEAD must carry a valid signature (`git verify-commit`), optionally
  from a key on the `MINERVIT_METHODOLOGY_UPDATE_SIGNERS` allowlist. An allowlist entry is a
  full key fingerprint (a GnuPG signing or primary key fingerprint, or an SSH `SHA256:...`
  fingerprint) and must equal the fingerprint git verified; a name, an email address or a short
  key ID never matches, because whoever makes a key chooses those. An unsigned or
  wrongly-signed HEAD **fails closed** (the re-exec is refused). This lever is for an upstream
  **you** control and sign: the canonical `tautlines/tautline` upstream does **not** sign its
  commits today, so a `signed` policy pointed at it refuses every update, and there is no
  upstream fix you can apply. Against it, use `pinned`.
- **`pinned`** — the new HEAD must match a commit in the pin allowlist
  (`MINERVIT_METHODOLOGY_UPDATE_PINS`, or `~/.config/minervit/methodology.update-pins`). Any
  other HEAD **fails closed**. A `pinned` policy with no configured pins also fails closed.
- **`unverified`** — an explicit opt-out for a single trusted operator on a trusted machine:
  the re-exec proceeds silently with no verification.
- **`warn`** — allows the update but prints a loud stderr warning recommending a strict
  policy. This is the backward-compatible default for installs that never set a policy.

The variable has two spellings, `TAUTLINE_METHODOLOGY_UPDATE_POLICY` and the older
`MINERVIT_METHODOLOGY_UPDATE_POLICY`; `install-cli` writes both. A value that is not one of the
four names is read as `pinned`, never as `warn`, so a typo holds updates instead of running
unverified code. When the two spellings disagree, the stricter one applies. In both cases the
command says so.

**New installs default to `pinned`.** `install-cli` writes
`MINERVIT_METHODOLOGY_UPDATE_POLICY=pinned` plus a pin equal to the commit it installed from
into `methodology.env`, so a fresh install fails closed on any unexpected upstream. After you
review incoming upstream commits, advance the pin by adding the reviewed commit to the
allowlist: put one commit or tag per line in `~/.config/minervit/methodology.update-pins`
(lines starting with `#` are ignored). The file is read in addition to the
`MINERVIT_METHODOLOGY_UPDATE_PINS` value `install-cli` wrote, so a commit listed in either is
trusted; the launcher reads that env file on every run and overwrites a value exported in your
shell, so the file is the way to advance a pin. When a sync is held by the pinned policy, the
message it prints names the same remedy. Use
`install-cli --update-policy {signed,pinned,warn,unverified}` to choose a different lever at
install time.

**Legacy residual risk.** A pre-existing install that has **no** policy env — created before
pinned-by-default — falls back to `warn` at runtime. `warn` **allows** the update and
re-executes the new code after only a stderr warning; it does not fail closed. Such installs
keep working, but they carry the original unverified-upstream exposure until the operator sets
a strict policy (re-run `install-cli`, or export `MINERVIT_METHODOLOGY_UPDATE_POLICY=pinned`
or `=signed`). If the upstream you track is compromised, a `warn`/`unverified` install will
pull and execute the attacker's code as your user; because many adopters can point at a shared
upstream, that remains a fleet-wide remote code execution surface for those installs.

You can also skip the update path operationally (e.g. `sync-methodology --skip-update`).

### `--dangerously-skip-permissions` is your own expert opt-in

Tautline no longer generates a launcher, and no Tautline command passes
`--dangerously-skip-permissions` to your agent for you. If you start your agent with that flag
yourself, it **disables the agent's interactive permission prompts** and, combined with the
auto-update chain above, widens the blast radius of any upstream compromise. Tautline does not
check the update policy before you do this.

- It is **not** the recommended mode.
- Do not combine it with a `warn` or `unverified` update policy.

Only use it on a machine and against a checkout you fully trust, with the update policy set to
`pinned` or `signed`.

---

## Supply-Chain Posture (Signing & Provenance)

This repository is public and has published releases. The controls below are the ones that
**exist today** — read this section before enabling auto-update against an upstream you do not
control.

**What ships today.**

- **A trust-gated auto-update.** Every re-exec of freshly-fetched code is gated by
  `verify_upstream_trust`, and the checkout itself refuses to advance to a commit the policy
  would reject (`gate_methodology_upstream_advance`). Under `pinned` — the `install-cli`
  default — the new HEAD must match a configured pin; under `signed` it must carry a valid
  commit signature (`git verify-commit`), optionally from an allowlisted signer. Both **fail
  closed**. Note that `signed` presumes an upstream you sign yourself; see
  [Auto-Update Safety](#auto-update-safety) for the full lever set and that caveat.
- **Verify-before-exec, at the *commit* level.** What gets verified is a **git commit** — its
  identity against your pin allowlist, or its signature — checked **before** the working tree
  advances and **before** `os.execve`. It is *not* a checksum or signature over a downloaded
  release artifact. That distinction is the whole of the limits below.

**What does not ship yet.**

- **The current releases carry no published checksum manifest, and the release tags are not
  signed.** The `cut-release` command *can* compute **SHA-256 checksums** of the distributed
  artifacts and write them under `docs/releases/`, and *can* create a **signed git tag** (with
  `--create-tag --sign`; `--sign` on its own only changes the tag command it *prints*). The
  release procedure, `release-tail`, does neither: it creates an annotated tag that is not
  signed. Do not go looking for a manifest or a tag signature to verify against — there is
  not one to find.
- **Nothing would verify such a manifest anyway.** No install or update path reads a
  checksum manifest back; what `cut-release` writes is a maintainer-side record. A checksum
  nobody checks is not a trust control, and you should not count it as one.
- **GitHub Releases carry no attached build.** A checkout install runs the **live git tree**
  of a checkout you control, and your integrity guarantee comes from the pin or signature on
  the commit, not from a downloaded tarball.
- **The PyPI package is not covered by that guarantee.** The `tautline` package on PyPI is
  published by a GitHub Actions workflow using PyPI Trusted Publishing (OIDC), so the
  publish step holds no stored registry token. That ties the upload to this repository's
  workflow; it is not a signature over the package contents, and nothing on the install or
  update path checks one. `pipx upgrade tautline` trusts PyPI and the project's publishing
  account.
- **No provenance attestation or signature** is documented or verified by Tautline: there is
  no Sigstore/cosign or `gh attestation` step in this repository's workflows.
- **No SBOM** is generated, for the core CLI or for the optional renderer toolchain.

**What this means for adopters.** The upstream you point at can run code as your user, so
**only enable auto-update against an upstream you control**. A `pinned` policy guarantees
exactly one thing, and it is a useful one: the code that re-executes is the specific commit you
pinned, and any other HEAD fails closed until you review the incoming commits and advance the
pin. A `signed` policy guarantees the new HEAD carries a valid signature from a
key you trust. Neither authenticates a *release artifact*, and neither protects a `warn` or
`unverified` install.

**Not provided today** (this document makes no commitment or date for any of them).

- **Verified release artifacts.** Immutable builds attached to GitHub Releases, with their
  published **SHA-256 checksums verified by the install and update path before `exec`**, failing
  closed on mismatch.
- **A signed canonical upstream.** Signed release commits and tags on `tautlines/tautline`, so
  `--update-policy signed` becomes a usable lever against the canonical upstream and not only
  against one you sign yourself.
- **Signing/provenance in CI.** Sigstore/cosign or `gh attestation` over those artifacts.
- **SBOMs.** Covering the optional renderer toolchain (which uses npm); the core CLI needs none
  (see below).

---

## Zero Third-Party Runtime Dependencies

The core CLI has **zero third-party runtime dependencies** — it runs on the **Python
standard library only**. Its entire import surface is stdlib:
`argparse`, `json`, `os`, `re`, `pathlib`, `subprocess`, `hashlib`, `urllib`,
`http.server`, `tempfile`, `shutil`, `shlex`, and similar modules.

This is a deliberate, verifiable security property, not an aspiration:

- **No transitive dependency tree** to audit, pin, or watch for advisories for the engine
  itself — there is no npm/PyPI runtime install path that could pull a compromised package
  into the core.
- **Minimal attack surface.** The bytes that run are the bytes in this repository plus the
  Python interpreter you already trust.
- **Auditable.** The runtime is a small, stdlib-only Python package, so you can read it
  and confirm there is no third-party code in the execution path.

The **optional renderer/delivery toolchain** is the only component that uses third-party
packages (via npm). It is not required to run the core enforcement engine, and its
supply-chain controls (`npm ci`, CI, SBOM) are tracked separately from the core runtime.
If you do not use the renderer, you carry zero third-party runtime
dependencies.

---

## Secrets, Privacy, and Data Flow

- **Adapters reference secrets by env-var name, not value.** An adapter such as
  `example-saas.json` stores `"webhookEnv": "EXAMPLE_SAAS_WEBHOOK"`, and the live secret is
  resolved from your environment at runtime — keep that pattern; never commit secret URLs
  or tokens into an adapter.
- **`methodology.env` holds live secrets in plaintext.** Keep it `0600`, parent directory
  `0700`. Avoid passing secrets as CLI flags (e.g. `--webhook-url`) where they land in the
  process table, shell history, or logs; prefer env-var indirection.
- **Outbound data flow.** Depending on your adapter, the framework may contact: your
  configured **git remotes** (push, archive branches), **GitHub** (board/PR APIs), a
  **chat/notify webhook** (e.g. Google Chat), and the **auto-update fetch** from your
  framework upstream. It emits **no anonymous telemetry**. See `PRIVACY.md` for the full
  data-flow statement.
- **Tenancy.** Published session journals and RCAs use redaction as defense-in-depth, not as
  the isolation boundary. Multi-tenant isolation and a retention/erasure path are tracked
  work; do not co-mingle multiple tenants' data in a shared archive until isolation lands.

---

## Scope

In scope: the `tautline` CLI (including the `minervit-methodology` compatibility shim), the
installed shim, the plugin hooks, the framework checkout's git hook, the
auto-update / re-exec path, adapter and `methodology.env` handling, and the publishing /
redaction surfaces.

Out of scope: vulnerabilities in third-party software you choose to run alongside this tool
(your agent runtime, git, Python, the optional npm renderer toolchain), and risks that
require an already-compromised upstream you explicitly chose to trust (documented above as
inherent to the trust model rather than as a defect).

---

## Verifying Changes

The behavior-test gate is `scripts/test.sh` (ruff + mypy + pytest). Security-
relevant changes must pass it. `scripts/validate.sh` is a legacy grep-pin gate being frozen
and is **not** the security gate.
