# Build Heartbeat

A Build heartbeat is a scheduled task in the Claude desktop app that stands in for the person who
would otherwise start each build session. Every few hours it wakes and asks one question: is a
builder already working on this product? If not, it becomes the builder and does exactly what the
project's own instructions say. If one is, it checks that the builder is moving and that nothing
waits on a person unasked, and exits.

It adds no build process of its own. Where work comes from, how it is reviewed and landed, and
how people are asked all stay in the project's `CLAUDE.md` / `AGENTS.md` and `.tautline.json`.

## What you need

| Need | Why |
| --- | --- |
| The Claude desktop app | Scheduled tasks are a desktop-app feature and run only while the app is open. A run missed while the computer slept fires when it wakes. |
| Tautline, and a project set up with `tautline init` | The heartbeat reads `tautline work status` and `tautline inbox` to see whether a builder is working. |
| The project's own tools, signed in | Whatever the project's process uses (a code host CLI, a tracker, test runners), the same as for an attended session. |
| `jq`, `curl` and `git` on `PATH` | The journal script uses them. |
| A permission mode that lets routine work run unattended | A scheduled run that meets a permission prompt waits for a person. Setup audits this before it creates the task. |

**You do not need Cloudflare, a server, or any hosted service.** A heartbeat runs entirely on the
computer that builds.

## Set it up

Install the `tautline-ops` plugin, open the product's checkout in the Claude desktop app, and ask
for a Build heartbeat for the product. The `build-heartbeat` skill walks the
[setup procedure](../../plugins/tautline-ops/skills/build-heartbeat/references/setup.md): it
gathers the schedule and timezone, audits which steps of your process would stall an unattended
run, installs the journal script, writes one small config file, and creates the scheduled task.
It asks before changing any permission setting. The first run should be watched.

What it puts on the computer:

| Piece | Where |
| --- | --- |
| Journal script | `~/bin/build-journal` |
| Product config | `~/.config/build-heartbeat/<product>.env` |
| Journal and per-run records | A state folder you choose, outside the checkout |
| Scheduled task | The Claude desktop app, named `build-heartbeat-<product>` |
| Chat webhook (optional) | `~/.config/build-heartbeat/<product>.webhook`, readable only by you |

To pause a heartbeat, disable its scheduled task. To retire one, disable the task and delete it
once its last run has finished; keep the state folder, which is the history.

## Which computer builds

One computer builds a product at a time. The product config has one line that says so:

```
BUILD_HEARTBEAT_MODE=live
```

Anything other than exactly `live` is standby: the task still wakes, but takes no work from the
product's backlog. With one computer, setup writes `live` and the line never changes. With
several, write `live` on the one that builds and `standby` on the others, and to move the build,
change the two lines by hand: set the old computer to `standby` first, let its running session
finish its hand-over, then set the new one to `live`.

The `heartbeat-mode` skill and command switch that line from any chat, read the switch back, and
carry it between computers. They are installed by a portal's collector (below), so they exist
only on a computer enrolled in a portal. Without one, the heartbeat still reads the line at every
wake; the command being absent changes nothing.

## The portal is optional, and is not part of this release

A Build Heartbeat **portal** is a small web application that collects the journals of several
computers into one place: what each builder is doing, what is waiting on a person, work history,
and a way to switch which computer builds. The maintainers run one for their own products.

| | Heartbeat alone | With a portal |
| --- | --- | --- |
| Scheduled building, journal, hand-offs | Yes | Yes |
| Google Chat mirror | Optional | Optional |
| Hosted service required | None | A Cloudflare account: two Workers and one D1 database |
| One page for several computers and products | No | Yes |
| Questions for people collected in one queue | In the project's own tracker | Also in the portal |
| Switch the building computer from a chat | By hand, in the config file | `heartbeat-mode` |
| One overriding goal for a product, set by the operator | No: the builder follows the project's normal order | Yes, on the portal's Goal page |
| Per-computer collector | None | A background uploader, macOS only |

Cloudflare is needed only for that portal, never for a heartbeat. The portal's source is not in
the public repository: today it is written around the maintainers' own products and accounts,
and another organisation could not deploy it without changing its code. So, with the public
release:

- Skip everything in the skill's files that is written for an enrolled product:
  `portal-operations.md`, `work-evidence.md`, and the lines of `setup.md`, `SKILL.md` and the task
  prompt that begin "when enrolled", "when a portal is enrolled" or name the collector, the
  control helper or `heartbeat-mode`, and the task prompt's OPERATOR GOAL section, which reads a
  goal only from a portal. The task prompt already treats each of those as absent.
- Ask people the way your project already does. Without a portal, a question that needs the
  operator is recorded with `tautline decision-record --awaiting-operator` and read with
  `tautline inbox`.

## What leaves the computer

By default, nothing. The journal, the run records and the config are local files.

- **Google Chat mirror (opt-in).** If you give setup a webhook, the text of each journal entry
  meant for the team is posted to that space, one thread per run. The webhook address is a
  credential: it lives only in its own file and is never written to the repository, the task
  prompt or the journal.
- **Whatever your process does.** A builder pushes branches, opens pull requests and updates
  your tracker exactly as an attended session would.
- **A portal (not in this release).** An enrolled computer's collector uploads journal and run
  details (item and pull-request references, short titles, states, a short summary of each
  session) and, where its operator switches them on, usage and plan-allowance figures, to the
  portal that operator runs.

See [Privacy](../../PRIVACY.md) for the rest of Tautline's data flows.

## Checking that it works

Ask the same skill whether the heartbeat is healthy. It checks, without changing anything, that
the task is enabled and ran within one interval, that each run wrote its record and journal
entries, that at most one builder holds the claim, and that nothing is sitting on a permission
prompt. Most runs find a builder already working and exit in about two minutes; that is the
healthy pattern.
