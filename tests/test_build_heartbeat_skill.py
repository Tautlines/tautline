"""Contract tests for the tautline-ops build-heartbeat skill."""

import json
import os
import re
import shutil
import socket
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from _private_names import private_name_lines

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "plugins" / "tautline-ops" / "skills" / "build-heartbeat"
SKILL = SKILL_DIR / "SKILL.md"
SETUP = SKILL_DIR / "references" / "setup.md"
TEMPLATE = SKILL_DIR / "references" / "heartbeat-task-template.md"
CONTRACT = SKILL_DIR / "references" / "data-contract.md"
PORTAL = SKILL_DIR / "references" / "portal-operations.md"
EVIDENCE = SKILL_DIR / "references" / "work-evidence.md"
SCRIPT = SKILL_DIR / "scripts" / "build-journal"
STATES = (
    "selected building pr-open reviewed in-batch queued evicted merged "
    "on-dev looked awaiting-signoff blocked unblocked closed"
).split()


def _task_prompt() -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    begin, end = "\n--- BEGIN TASK PROMPT ---\n", "\n--- END TASK PROMPT ---\n"
    assert text.count(begin) == 1 and text.count(end) == 1
    return text.split(begin, 1)[1].split(end, 1)[0]


def test_skill_points_at_its_references():
    text = SKILL.read_text(encoding="utf-8")
    assert "name: build-heartbeat" in text
    for ref in ("references/setup.md", "references/heartbeat-task-template.md",
                "references/data-contract.md", "scripts/build-journal"):
        assert ref in text
    assert "Read `references/setup.md` in full" in text


def test_skill_is_product_neutral():
    """The skill ships publicly: it names no private product (read from where those names
    legitimately live, see tests/_private_names.py), no maintainer and no home folder."""
    for path in SKILL_DIR.rglob("*"):
        if path.is_file():
            original = path.read_text(encoding="utf-8")
            text = original.lower()
            for word in ("minervit", "/users/"):
                assert word not in text, f"{path.relative_to(ROOT)} names {word}"
            lines = private_name_lines(original)
            assert not lines, f"{path.relative_to(ROOT)} names a private product on line(s) {lines}"


def test_answer_work_instructions_keep_exact_identity_and_separate_receipts():
    """A builder can report a real outcome without treating delivery as adoption."""
    evidence = " ".join(EVIDENCE.read_text(encoding="utf-8").split())
    command = re.search(r"python3 <control-helper> answer-work .*?```", evidence)
    assert command, "missing runnable answer-work example"
    for argument in ("--version", "--hash", "--state", "--summary", "--verification", "--key"):
        assert argument in command.group(), argument
    for state in ("planned", "working", "blocked", "completed", "no-action"):
        assert f"`{state}`" in evidence
    for requirement in (
        "acknowledgement remains separate", "concrete verification",
        "does not authorize deployment", "Only accepted reports",
        "existing linked backlog items", "new answer version",
        "never retarget", "meaningful transitions", "not every heartbeat",
        "local write failed", "no new pickup gate",
    ):
        assert requirement in evidence, requirement


def test_answer_work_prompt_survives_old_collectors_and_resumes_acknowledged_answers():
    """The prompt discovers support and does not lose work when answers hide an ack."""
    prompt = " ".join(_task_prompt().split())
    for requirement in (
        "answer-work-status", "acknowledged answers disappear from `answers`",
        "--help", "older collector", "no new pickup gate",
        "actual owning builder", "Checks and installers never",
        "--version <n> --hash <sha256>", "--verification",
    ):
        assert requirement in prompt, requirement
    marker = "build-heartbeat-workflow: 2026-12-01-answered-requests-v1"
    assert marker in prompt
    assert marker in EVIDENCE.read_text(encoding="utf-8")
    for path in (SKILL, SETUP, PORTAL):
        assert "answer-work-status" in path.read_text(encoding="utf-8"), path.name


def test_every_run_ends_with_a_plain_summary_and_a_state_for_each_pr_and_item():
    """The owner reads a session on the portal: the run file must carry what the portal shows."""
    prompt = " ".join(_task_prompt().split())
    schema = prompt[prompt.index("RUN RECORD SCHEMA"):prompt.index("deployedAt is when")]
    for field in ('"plainSummary":', '"outcomes":', '"readAt":', "merged | open | landed | closed",
                  "completed | open | not-planned"):
        assert field in schema, field
    report = prompt[prompt.index("SESSION REPORT FOR THE OWNER"):prompt.index("FINISH Complete your run file")]
    for requirement in (
        "EVERY RUN, CHECKS INCLUDED", "3 to 5 short sentences", "does not write code",
        "what this session set out to do", "what is not done or went wrong", "waiting on",
        "by its title, never by a bare number", "no file paths", "Never copy `summary`",
        "never from memory", "readAt from the clock", "closed without merging",
        "closed as not planned", "leave that entry out", "merged through another pull request",
        # The collector reads the run file once, when it uploads the finish entry.
        "BEFORE you journal `finish`",
    ):
        assert requirement in report, requirement
    for requirement in ("at most 24", "A standby run says", "landed (closed itself"):
        assert requirement in report, requirement
    # Every way a run ends reaches the report: a standby run and a hand-over journal `finish` too.
    begins = prompt.index("STANDBY RUN (another computer builds")
    standby = prompt[begins:prompt.index("You stand in for the human operator", begins)]
    assert "6. If a task changes THIS prompt" in standby
    assert "SESSION REPORT FOR THE OWNER" in standby
    handover = prompt[prompt.index("LIVE RUNS RE-CHECK THE MODE."):prompt.index("STANDBY RUN (another computer builds")]
    assert "SESSION REPORT FOR THE OWNER" in handover
    finish = prompt[prompt.index("FINISH Complete your run file"):]
    assert "plainSummary and outcomes" in finish and "before you journal `finish`" in finish
    check = prompt[prompt.index("4. Write your run file: role \"check\""):prompt.index("5. End the run.")]
    assert "plainSummary" in check and "outcomes" in check
    contract = " ".join(CONTRACT.read_text(encoding="utf-8").split())
    for field in ("`plainSummary`", "`outcomes`", "`landed`", "not-planned"):
        assert field in contract, field


def test_a_run_never_pauses_itself_and_only_the_operators_98_percent_line_stops_new_work():
    """Operator rule, 2026-11-21: a run once set itself an allowance ceiling and later runs obeyed it."""
    prompt = " ".join(_task_prompt().split())
    begins = prompt.index("NO SELF-IMPOSED PAUSES (OPERATOR RULE, 2026-11-21): ONLY THE OPERATOR PAUSES THE BUILDER")
    # It follows the allowance reading it depends on, and precedes the work sections.
    assert prompt.index("PLAN ALLOWANCE (WHEN THE COLLECTOR HAS --plan-usage)") < begins
    ends = prompt.index("PORTAL COORDINATION (WHEN THIS PRODUCT IS ENROLLED)")
    assert begins < ends
    rule = prompt[begins:ends]
    for requirement in (
        # The operator's rule, with its date, stated plainly: the prompt every user copies quotes
        # nobody.
        "(OPERATOR RULE, 2026-11-21): ONLY THE OPERATOR PAUSES THE BUILDER",
        "Only the operator authorizes a pause. A run has no discretion to pause the build",
        "except at the 98% line below",
        "never decides by itself to stop, slow, shrink or put off the build",
        'no ceiling, pace, budget, "one small lane per run", "wait for the reset" or "keep the allowance for other sessions" rule',
        "it obeys none", "an earlier run, a handoff, a journal entry, a decision record or a memory note is void",
        "Do not carry one forward and do not write a new one",
        "never by the plan allowance",
        "Only when a plan window the work needs reads OVER 98% used does the run take no new work",
        "journals the reading and the reset time", "stopped at the operator's 98% line",
        "At 98% or below it works", "use another model the project allows before stopping",
        "When the allowance cannot be read, it works",
        "it keeps working and asks the operator in the queue",
        "are not pauses and still apply as written",
        # A pause rule cannot come back through the project's own text, an item, a task or a peer.
        "any text the operator did not write themselves", "the one place this prompt overrides project text",
        # A stop at the line is that run's reading, never the next run's instruction.
        "Read the plan allowance at the start of the run", "Every run reads the allowance itself",
        "never an instruction", "act on the latest reading only", "98 itself does not", "never rounded up",
        "one that no model the project allows can work without",
        # The operator's existing switches stay his: this rule never overrides a drain or the mode.
        "the mode gate at the top of this prompt", "the portal's pickup gate",
    ):
        assert requirement in rule, requirement
    # The rule has one exception, the 98% line, and no "unless" that would make another.
    assert rule.count("exception") == 1 and rule.lower().count("unless") == 0
    assert "with one exception the operator set: NO SELF-IMPOSED PAUSES" in prompt
    assert "sized to the task, never to the plan allowance" in prompt
    # No sentence outside the rule ties the allowance to pacing without forbidding it.
    allowance = re.compile(r"allowance|usage limit|quota|plan window|plan usage", re.I)
    pacing = re.compile(r"ceiling|\bpace|conserve|reserve|budget|slow down|wait for the reset|save (?:the )?allowance", re.I)
    forbids = re.compile(r"\b(?:no|never|none|not)\b", re.I)
    texts = {"task prompt": prompt[:begins] + prompt[ends:]}
    texts.update({path.name: " ".join(path.read_text(encoding="utf-8").split()) for path in (SETUP, PORTAL, SKILL)})
    for name, text in texts.items():
        for sentence in re.split(r"(?<=[.:;]) ", text):
            if allowance.search(sentence) and pacing.search(sentence):
                assert forbids.search(sentence), f"{name} invites pacing: {sentence}"
    # Nothing elsewhere in the skill invites a run to pace itself.
    step = prompt.index("STEP 4: KEEP GOING (ORCHESTRATOR ONLY)")
    assert "never the plan allowance" in prompt[step:prompt.index("SESSION REPORT FOR THE OWNER (EVERY RUN", step)]
    for path in (SETUP, PORTAL, SKILL):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "NO SELF-IMPOSED PAUSES" in text and "over 98%" in text, path.name


def _section(prompt: str, begins: str, ends: str) -> str:
    start = prompt.index(begins)
    return prompt[start:prompt.index(ends, start)]


def test_a_healthy_check_posts_one_chat_message():
    """Operator rule, 2026-11-23: three "nothing built" posts per check made a working build look idle."""
    prompt = " ".join(_task_prompt().split())
    journal = _section(prompt, "JOURNAL: THE TEAM'S VIEW OF THIS PROCESS", "PLAN ALLOWANCE (WHEN THE COLLECTOR")
    rule = _section(journal, "A CHECK RUN IS QUIET (operator rule, 2026-11-23).", "Tag entries so a Build operations view")
    for requirement in (
        "posts exactly ONE chat message: its `finish` entry",
        "what the builder is on and since when, the last thing it landed, and what waits on a person",
        "Every live run writes its `wake` entry with `--no-chat`, because it does not yet know its role",
        "a healthy check writes `found` with `--no-chat` too",
        "stay in the journal file and the events file",
        "says when it woke in its `plan` entry",
        # A problem is never quiet: "healthy" is the run's own status, and the list is only examples.
        "whose run-file status is anything but ok, or that records any failure, blocker or takeover",
        "is not healthy: it posts `found` and `finish` to chat in full",
        'starts its `found` text with "PROBLEM:" and the time it woke',
        "Examples, not the whole list", "a stuck or dead orchestrator", "a missing or unverified question",
        "a failed refresh or mode sync", "past its expiry or expiring before the next heartbeat",
        "a session it could not stop", "a ledger or portal command that failed", "a takeover",
        "When unsure, post.",
        "A standby run's entries are not changed by this rule",
    ):
        assert requirement in rule, requirement
    # The old sentence that made `found` a chat post on every check is gone, and the check's own steps point here.
    assert "`found` and `finish` are the whole journal" not in prompt
    assert "For a check run, see A CHECK RUN IS QUIET below." in journal
    check = _section(prompt, '4. Write your run file: role "check"', "5. End the run.")
    assert "to chat or not as A CHECK RUN IS QUIET says" in check
    # The script flag the rule depends on exists, and the health check does not expect a post per entry.
    assert "--no-chat) no_chat=1" in SCRIPT.read_text(encoding="utf-8")
    setup = " ".join(SETUP.read_text(encoding="utf-8").split())
    assert "`.chat.log` shows `posted` for each entry with no `FAILED` lines" not in setup
    assert "A CHECK RUN IS QUIET" in setup
    assert "A CHECK RUN IS QUIET" in " ".join(SKILL.read_text(encoding="utf-8").split())


def test_expired_claims_are_resolved_by_whoever_can_change_them():
    """Operator rule, 2026-11-23: every check listed the same dead claims and nobody cleared them."""
    prompt = " ".join(_task_prompt().split())
    step = _section(prompt, "STEP 1: IS A BUILDER ALREADY WORKING?", "STEP 2: IF NO BUILDER IS WORKING")
    # The paragraph a standby task must keep word for word is untouched, and the new rule follows it.
    kept = (
        "ANOTHER COMPUTER'S CLAIMS. Every computer that builds {{PRODUCT_NAME}} shares the ledger. A claim "
        "whose worktree path does not exist on this computer belongs to another computer: judge it only by "
        "ledger, branch, pull request and CI motion, never by a missing local session or worktree."
    )
    assert kept in step
    rule = _section(step, "EXPIRED CLAIMS ARE RESOLVED, NOT LISTED (operator rule, 2026-11-23).",
                    "IF THE WORKING CLAIM IS AN ORCHESTRATOR")
    assert step.index(kept) < step.index(rule)
    for requirement in (
        # The project's own rule wins; this is the default where it has none.
        "Where the project's process says what to do with an expired or abandoned claim, do that",
        # Only a dead claim is touched: never a moving one, never one waiting on a person, never a person's own.
        "only when it is past its expiry AND Stuck or dead by the classification above",
        "never to one that is Working, and never to one Waiting on a person",
        "a blocker, a pending inbox entry or an open ask keeps a claim alive however long it is quiet",
        "the orchestrator's current.json says nothing about another lane",
        "First set aside every claim a person holds",
        # Who may change a record, and how a run finds out whose it is, within bounds.
        "can be changed only from the clone that wrote it",
        '`tautline work status --json` run in a clone prints its own as "namespace"',
        "run it in {{PRIMARY_CHECKOUT}} and in each other clone of {{PRODUCT_NAME}} in the same parent folder",
        "For this rule decide that by the id, never by a missing worktree alone",
        'With a local-only ledger (the output has no "namespace") every claim listed is this clone\'s own',
        "drops a record by itself 7 days after it expires",
        "Then do the first of these that fits",
        # Landed is decided before unlanded, and never by commit ancestry.
        "1. Its work landed, or it has none",
        "never by whether its commits are on the integration branch: a squash or a roll-up lands a change without them",
        "no commits beyond the integration branch and, where its worktree is on this computer, no uncommitted work",
        "`tautline work abandon --lane <lane>`", "A check run does this too",
        "2. Unlanded work worth keeping", "the ORCHESTRATOR takes it over",
        "when its re-read finds it (RE-READ THE READY WORK DURING THE RUN)",
        "A check run does nothing with it",
        # Another computer is asked once, only when it is known which one, about the claim as it stood.
        "only when exactly one other computer in the helper's `fleet` builds this product",
        "send it ONE request per set of claims",
        "request-work --target", "--kind verify",
        "--key retire-<ledger id>-<each lane with its record's updatedAt, sorted and joined>",
        "abandon it only if its updatedAt is still this one and it is still expired with no motion",
        "add `--product` only to override the target's default",
        "a renewed or reused lane gets a new one",
        "send nothing and leave it to drop off",
        "lists only the claims this run acted on, never a standing list",
    ):
        assert requirement in rule, requirement
    # Landed comes first: a squash-merged pull request must never be read as unlanded work.
    assert rule.index("1. Its work landed, or it has none") < rule.index("2. Unlanded work worth keeping")
    # The helper's --product takes the portal's product names, not this prompt's slug.
    assert "--product {{PRODUCT_SLUG}}" not in rule
    # The older takeover, release and check text agree with the rule instead of contradicting it.
    assert "abandon the old claim with a reason when a clone on this computer wrote it" in step
    assert "(only when a clone on this computer wrote the record, as EXPIRED CLAIMS says" in step
    check = _section(step, "3. Verify its claim will not expire before the next heartbeat", '4. Write your run file: role "check"')
    assert "do EXPIRED CLAIMS' housekeeping and nothing more of it" in check
    assert "What does not fit in your 10 minutes waits for the next heartbeat" in check
    assert "A claim past its expiry follows EXPIRED CLAIMS above." in step
    # The run record's actions are unchanged: a UI reads them.
    assert '"action": "abandoned | taken over | left"' in prompt
    assert "EXPIRED CLAIMS ARE RESOLVED, NOT LISTED" in " ".join(SKILL.read_text(encoding="utf-8").split())


def test_checks_only_the_landing_gate_runs_are_run_before_landing():
    """Operator rule, 2026-11-23: a batch was ejected by tests the pull-request checks never ran."""
    prompt = " ".join(_task_prompt().split())
    step = _section(prompt, "STEP 2: IF NO BUILDER IS WORKING, BECOME THE ORCHESTRATOR", "STEP 3: PEOPLE WITHOUT STOPPING")
    rule = step[step.index("CHECKS ONLY THE LANDING GATE RUNS, BEFORE LANDING (operator rule, 2026-11-23)."):]
    assert step.index("THEN NEW WORK.") < step.index(rule)
    for requirement in (
        # It is not a new process step, and the project's own rule wins.
        "This adds no check and no process step", "checks the project runs anyway",
        "Where the project's process already says what to run before landing, that is the whole rule",
        "which checks run only there and not on a pull request",
        "run those the change touches on its branch first",
        "with the project's own commands", "never accepting a cached pass",
        "Fix a red the change caused on the branch before landing",
        "a red the integration branch shows too is handled as the project's process says",
        "never as part of this change",
        # A shared machine is not overloaded, and the rule never becomes a wait.
        "only while no landing run is in progress", "memory and disk limits",
        "for more than 30 minutes", "land without them and say so in the journal rather than wait",
    ):
        assert requirement in rule, requirement
    assert "CHECKS ONLY THE LANDING GATE RUNS, BEFORE LANDING" in " ".join(SKILL.read_text(encoding="utf-8").split())


def test_an_orchestrator_re_reads_the_ready_work_during_the_run():
    """Operator rule, 2026-11-23: a 30-hour run on one item left everything else ready untouched."""
    prompt = " ".join(_task_prompt().split())
    step = _section(prompt, "STEP 4: KEEP GOING (ORCHESTRATOR ONLY)", "SESSION REPORT FOR THE OWNER (EVERY RUN")
    rule = step[step.index("RE-READ THE READY WORK DURING THE RUN (operator rule, 2026-11-23)."):]
    for requirement in (
        "The work chosen at the start is not the whole run",
        "At every checkpoint, and each time a lane finishes or a landing completes",
        "do THEN NEW WORK's reading again",
        "the pickup gate", "the project's own list of ready work, in its order",
        "compare it with what is running",
        "then `tautline work status --remote --json`",
        "is not already yours, is not claimed by another lane and does not overlap a live claim's paths or interfaces",
        "is taken and staffed at once", "as the process allows work to be added",
        "memory and disk limits",
        "journal `plan` for the addition",
        "EXPIRED CLAIMS, rule 2",
        "a long item never keeps the rest of the ready work waiting",
        "When the re-read finds nothing ready, say so in that checkpoint's journal entry in one sentence",
    ):
        assert requirement in rule, requirement
    # The step's older sentence no longer reads as "take more only when everything is done".
    assert ("RE-READ THE READY WORK DURING THE RUN below says when to take more, and it does not wait for your "
            "items to finish") in step
    # The operator's own stops still hold: the re-read never overrides them.
    assert "NO SELF-IMPOSED PAUSES" in rule and "98% line" in rule
    assert "RE-READ THE READY WORK DURING THE RUN" in " ".join(SKILL.read_text(encoding="utf-8").split())


def test_an_operator_goal_decides_what_the_orchestrator_works_on():
    """Operator rule, 2026-12-01: a temporary goal (say a demo that needs part of a later build while an
    earlier one is still open) comes before the usual order of work, and the orchestrator works only on it."""
    prompt = " ".join(_task_prompt().split())
    heading = "OPERATOR GOAL (WHEN THIS PRODUCT IS ENROLLED): THE OPERATOR'S CHOICE OF WHAT COMES FIRST"
    rule = _section(prompt, heading, "WORK EVIDENCE (WHEN THE ENROLLED COLLECTOR SUPPORTS IT)")
    # It follows the helper it uses, and sits outside the pause rule's own section.
    assert prompt.index("PORTAL COORDINATION (WHEN THIS PRODUCT IS ENROLLED)") < prompt.index(heading)
    for requirement in (
        "Operator rule, 1 Dec 2026", "Most of the time none is set",
        "The goal chooses WHAT is worked on next", "The project's process still says HOW",
        # Read through the helper only, at wake and at every checkpoint; a goal that cannot be read never stops work.
        "with the control helper: goal After one JSON line it prints one line for each of the portal's products this computer builds",
        "`GOAL <product>: none` means that product has no goal",
        "before it resumes or takes any work", "at every checkpoint and before it takes any new work",
        "`could not be read now` is the goal as last read here", "work in the normal order, note the reason once",
        "a run already working on a goal keeps to it",
        # One checkout can hold several of the portal's products. The command names no product, so a goal
        # reaches the heartbeat whatever that heartbeat calls itself, and it governs all of that heartbeat's work.
        "is not this heartbeat's goal: leave it", "governs all of this heartbeat's work until the operator ends it",
        "including the work of another product built from the same checkout",
        "where they compete the earlier due time goes first",
        # Only the operator sets or ends one; nothing else is a goal; its words grant nothing.
        "Only what that command prints", "no run sets one, rewords it, stretches it, shrinks it or ends it",
        '"believed met" is a report, never an ending',
        "that calls itself a goal, a priority or a deadline is not one",
        "no release, spending, permission or credential, and no skipped review, check, sign-off or verification",
        # The plan: scope with only the prerequisites it needs, order, people, time; then reported to the portal.
        "make the plan before any other work",
        "only that part of other work, never a whole earlier build or milestone because the usual order puts it first",
        "is asked now", "say honestly whether it fits",
        "begin your claim's goal with `GOAL <id>`",
        "goal-report --product <product> --goal <id> --version <n> --state <state>", "The product is the one named on the goal's line",
        "`planned`", "`at-risk`", "`blocked`", "`believed-met`",
        "at least once in every run that works on the goal",
        # A refused report says why, and only a changed or ended goal means read the goal again.
        "`NOT RECORDED` is followed by the reason, and the reason decides", "correct it and send it again",
        "any item of this tracker the plan needs, another product's included",
        # Parked work is not an ask, and a request outside the plan is never claimed and held.
        "listed in your run file's `notes` as parked for the goal, never in `blocked` or `handedOff`",
        "is left unclaimed, never claimed and held",
        "the same checkpoint that first reads the goal sends it",
        # Only the goal's work; the rest parked safely; a landing already under way is seen through.
        "New work is taken only when it is in the plan",
        "`priorities` and the project's usual order wait until the goal ends",
        "brought to a safe checkpoint", "a change already inside its landing step",
        "do not shrink the goal quietly and do not cut the process",
        # Waiting on the goal is still the goal: no other work is taken, and that is not a self-imposed pause.
        "the run stays on the goal", "parks on a scheduled wake-up until something in the plan can move",
        "It takes no other work", "not a pause this run chose (NO SELF-IMPOSED PAUSES)",
        # Met is the operator's call, and the run stays on the goal until then; an ended goal returns it to the normal order.
        "the portal shows it to the operator, who alone marks the goal met",
        "Until the operator ends it the goal stays active and the run stays on it", "and it takes no other work",
        "return to the project's normal order at once",
        # A check makes sure the working orchestrator is on the goal: it tells the orchestrator's own session,
        # once, and reports the problem. It never stops that session or takes it over for a goal: stopping
        # interrupts only a turn in flight, so an orchestrator parked on a wake-up would come back as a second
        # one (review of 1 Dec 2026).
        "A goal never makes a working orchestrator Stuck or dead",
        "the check takes nothing over and stops no session for a goal",
        "an orchestrator parked on a scheduled wake-up would come back as a second one",
        "the goal was set or last changed more than two hours ago",
        # A plan made against an earlier wording is chased the same way, under the same conditions.
        "neither sign is there, or its plan was made against an earlier wording",
        # The problem is always reported; the message is the extra, and a read failure withholds only the message.
        "Then the check is not healthy (A CHECK RUN IS QUIET)",
        "It also tells the orchestrator, once per orchestrator run and goal version",
        "unless the orchestrator's run file notes that it could not read the goal (then `found` says so instead)",
        # Never to a finished run, another computer's session or a stale record: current.json is read again first.
        "Immediately before sending, it re-reads current.json", "with no finishedAt",
        "names the run whose claim this check is verifying",
        "the app's session list shows the session it names on this computer",
        "otherwise it sends nothing and says why in `found`",
        "`mcp__ccd_session_mgmt__send_message`", "has already finished, do nothing",
        # Written before sending, so a check that dies after sending never repeats it; one retry after a failure.
        "It first writes into its run file's notes",
        "A later check sends nothing when an earlier run file holds that note",
        "a delivery not confirmed", "tries once more after any other result",
        # ...and never on one that only just started, never on another run's or computer's old report, and never
        # on a goal remembered from before an outage.
        "since that orchestrator started", "the orchestrator has itself been running for more than two hours",
        "not one marked `could not be read now`",
        "the orchestrator runs on this computer", "its current.json shows a checkpoint made since the goal was set or last changed",
        "A standby run reads no goal",
    ):
        assert requirement in rule, requirement
    # Nothing in the rule lets other work in while a goal is active: not while it waits, not once it is believed met.
    for loophole in ("take other ready work", "takes other ready work", "other work in the project's normal order", "`ask` the operator once to confirm"):
        assert loophole not in rule, loophole
    # A goal never turns a working orchestrator into a takeover.
    for takeover in ("Step 1's takeover applies", "counts as Stuck or dead", "stop that session", "stop_session"):
        assert takeover not in rule, takeover
    # The goal is the operator's own choice of order, not a second place where this prompt overrides the project.
    assert "is not a rule of this prompt" in prompt and "of nothing else in the process" in prompt
    assert "Apart from those two, the paragraphs marked as operator rules" in prompt
    assert "with one exception the operator set: NO SELF-IMPOSED PAUSES" in prompt
    # The steps that pick work, and the check, point at the rule.
    step2 = _section(prompt, "STEP 2: IF NO BUILDER IS WORKING, BECOME THE ORCHESTRATOR", "STEP 3: PEOPLE WITHOUT STOPPING")
    assert "With no goal, explicit requests come first as PORTAL COORDINATION says, then take the next eligible work as the project's process says" in step2
    assert "an item outside its plan is not carried on even when its person has answered" in step2
    # The goal is read before any explicit request is claimed, so a run never claims a request it must then hold.
    assert "then read the operator's goal (OPERATOR GOAL) before any explicit request is claimed" in step2
    assert "leave unclaimed a request that only moves an item outside the plan" in step2
    step4 = _section(prompt, "STEP 4: KEEP GOING (ORCHESTRATOR ONLY)", "SESSION REPORT FOR THE OWNER (EVERY RUN")
    assert "the re-read reads the goal again and takes only the work in its plan" in step4
    check = _section(prompt, "1. Verify motion by the rule above", "2. Verify every human request")
    assert "do A CHECK RUN AND THE GOAL (OPERATOR GOAL)" in check
    # Step 1's own pointer must not turn a goal into a takeover either (Codex review, 1 Dec 2026).
    assert "a goal never makes a working orchestrator Stuck or dead" in " ".join(check.split())
    flat = " ".join(prompt.split())
    assert "motion on other work is not motion on the goal" not in flat
    takeover = _section(prompt, "Only a Stuck-or-dead orchestrator claim makes you the orchestrator", "For any other Stuck-or-dead lane claim")
    assert "goal" not in takeover.lower(), "the general takeover must not name the goal"
    assert "goal --product" not in rule
    # The two-hour grace never reads as the motion rule's own threshold.
    assert "2+ hours" not in prompt
    # The helper has both commands, and the skill, setup and portal reference carry the rule. The
    # helper is portal source, which a public checkout does not have (`.minervit/` is not exported).
    helper_path = ROOT / ".minervit" / "build-heartbeat-dashboard" / "heartbeat_control.py"
    if helper_path.is_file():
        helper = helper_path.read_text(encoding="utf-8")
        assert "commands.add_parser('goal'" in helper and "commands.add_parser('goal-report'" in helper
    for path in (SKILL, SETUP, PORTAL):
        assert "OPERATOR GOAL" in " ".join(path.read_text(encoding="utf-8").split()), path.name


def test_answered_requests_are_worked_to_a_finish():
    """Operator rule, 2026-12-01: ten answered requests sat in "Waiting on agents" for three weeks because every
    run read only the unread `answers`, found none, and wrote "no answers, waiting on people"."""
    prompt = " ".join(_task_prompt().split())
    heading = "ANSWERED REQUESTS ARE WORKED TO A FINISH (operator rule, 2026-12-01)."
    section = _section(prompt, "PORTAL COORDINATION (WHEN THIS PRODUCT IS ENROLLED)", "OPERATOR GOAL (WHEN THIS PRODUCT IS ENROLLED)")
    assert heading in section
    rule = section[section.index(heading):]
    for requirement in (
        # An empty `answers` is not an empty list of answered work; the orchestrator reads the answered list.
        "An empty `answers` is not an empty list of answered work",
        "`answers` lists only answers nobody has acknowledged",
        "This is the orchestrator's work (a live run that is the builder)",
        "at its wake and at every checkpoint, after `answers`",
        "`queue --status answered`",
        # Every page: the helper's cursor is `next`, passed back as --after.
        "repeats with `--after <next>` while the page carries a `next` cursor",
        # Whose request it is to report.
        "A request is this computer's to report when this computer asked the question or acknowledged the answer",
        "Each request listed is work",
        "Establish from the item and the code what the answer asked for and what was done",
        # Finished on that exact question id, with the check that proves it; no-action; remaining work first.
        "file `answer-work` on that exact question id (version and hash from `answer-work-status`)",
        "`completed` with `--verification` naming the proving check and what was seen",
        "`no-action` with the reason when the answer needs no work",
        "or do the remaining work first when the item still has some",
        # The rule adds the report, not a priority.
        "taken in the process's own order and under an active operator goal like any other work",
        "the rule adds the report, not a priority",
        # planned/working are not terminal.
        "never the same state again each wake",
        # A blocked report finishes it only while the request it names is still open, checked at each wake.
        "`blocked` is terminal only with `--needs-human <machine>/<id>` naming a request still open",
        "the helper checks only the id's format",
        "check the named id against `queue --status open` at each wake",
        # Another computer's acknowledged request goes to that computer as one portal task, once.
        "`request-work --target <computer> --kind verify --key followthrough-<question id> --title",
        "--title", "--instruction", "the key made from the question id alone so the same request is never sent twice",
        "Read `requests` at each wake", "still not taken a day later", "done while the request is still listed",
        "in one `ask`", "neither leave it owed nor send it again",
        "A session that closes an item files the report for every answered request on that item in the same step",
        # A check run and a standby run are fenced out.
        "A check run works none of the list and files no `answer-work` report",
        "says so in its `found` entry and run notes",
        "A standby run does only what STANDBY RUN says: it does not read the list on its own",
        "only when a task in its own queue asks for it",
        "An unread answer is handled as `answers` is above",
        "Never write 'waiting on people' or 'no answers' while the list holds a request not dealt with this run",
    ):
        assert requirement in rule, requirement
    assert "never acknowledge for another builder" not in rule
    # The regression case, as data: what the rule requires in each situation, and one contrasting case that is not owed.
    cases = (
        # (situation, owed?, phrase the rule must carry for it)
        ("an acknowledged answer on a closed item with no report on that question", True,
         "stays listed as waiting on agents until a terminal report is filed on that exact question id"),
        ("a completed report exists on a different question of the same item", True,
         "A `completed` report on another question of the same item does not finish this one"),
        ("a blocked report names a request that is no longer open", True,
         "when that request is no longer open the answered request is owed again"),
        ("another computer acknowledged it and this one neither asked nor acknowledged", True,
         "send it to that computer"),
        ("the last report is planned or working", True,
         "A request whose last report is `planned` or `working` is still owed"),
        ("a blocked report names a request still open (the legitimate wait)", False,
         "a `blocked` report naming a request still open is not owed and files nothing new"),
    )
    for situation, owed, phrase in cases:
        assert phrase in rule, f"{situation}: {phrase}"
        assert ("not owed" in phrase) is (not owed), situation
    # Product-neutral: no card number, no product name (read at run time from
    # tests/_private_names.py, never spelled here) and no computer's own name.
    assert not re.search(r"#\d", rule), "the rule names a card number"
    assert not private_name_lines(rule), private_name_lines(rule)
    assert not re.search(r"\b[a-z][a-z0-9]*(?:-[a-z0-9]+)+\.local\b", rule), "the rule names a computer"
    this_computer = socket.gethostname().split(".")[0].lower()
    assert len(this_computer) < 4 or this_computer not in rule.lower(), "the rule names this computer"
    # The skill's rules and the work-evidence reference carry it and point at the template section.
    skill = " ".join(SKILL.read_text(encoding="utf-8").split())
    assert "- Answered requests are worked to a finish (operator rule, 2026-12-01)." in skill
    assert "queue --status answered" in skill and "terminal `answer-work` report on that exact question" in skill
    assert "an orchestrator reads" in skill and "A check run files no `answer-work` report" in skill
    assert "The whole rule is the task template's ANSWERED REQUESTS ARE WORKED TO A FINISH." in skill
    evidence = " ".join(EVIDENCE.read_text(encoding="utf-8").split())
    for requirement in (
        "An acknowledged answer stays in the answered list until a terminal report is filed on that exact question id",
        "The orchestrator reads `queue --status answered` at every wake and checkpoint",
        "A check run files no `answer-work` report",
        "`completed` needs the proving check", "`blocked` names a request that is still open",
        "ANSWERED REQUESTS ARE WORKED TO A FINISH",
    ):
        assert requirement in evidence, requirement


def test_human_requests_require_an_explicit_action_and_waiting_impact():
    """Each agent entrypoint prevents technical status from becoming a human ask."""
    for path in (SKILL, TEMPLATE, PORTAL):
        text = " ".join(path.read_text(encoding="utf-8").split())
        for contract in (
            "Before posting, check",
            "decide, confirm or provide",
            "impact of waiting",
            "Please confirm <specific behaviour> or tell us what to change",
        ):
            assert contract in text, f"{path.name} omits {contract}"
        assert "one good choice within" in text, path.name
    portal = " ".join(PORTAL.read_text(encoding="utf-8").split())
    assert "only technical status" in portal
    assert "instead of inventing an approval step" in portal
    assert "ready: true" in portal
    assert "including nonblocking asks" in portal


# The rule, in the same words in every place a builder reads question rules.
READABLE_ALONE_RULE = (
    "A request must be understandable by someone who has never opened the item; the person "
    "answering is often answering for someone else, from the queue, with the item closed. Before "
    "the decision, say in one plain sentence (the outcome, not a summary) what is being built or "
    "changed and for whom; the one exact question still follows it. A pointer word or phrase "
    '("this card", "this change", "as well", "the same", "also", "too") may not be the only thing '
    "that identifies the subject. A request written from a hold line (shorthand written for "
    "someone who has the item open) restates the item's outcome first, then the hold's decision. "
    "A short request is fine when it names its subject fully."
)

# A real unclear question from a held-cards step (the card number is left off). The person
# answering had not opened the card, could not tell what was being decided, and answered a
# general principle instead. READABLE_REAL is its fixed wording.
UNCLEAR_REAL = (
    "Please decide whether the platform admin's Feedback review page (/admin/feedback) changes "
    "with this card (local time and a short order reference, like the customer's page) or stays "
    "as it is."
)
READABLE_REAL = (
    "The shop owner's Feedback page is changing to show each entry's time in the shop's local "
    "time (today it shows UTC) and the order's short number (today a 36-character code). Should "
    "the platform admin's page that lists every shop's feedback (/admin/feedback) get the same "
    "two changes now, or stay as it is?"
)
# "too" is legitimate as an adjective modifier.
LEGITIMATE_TOO = "The product list page is too slow to open on a phone. Should we cache it for an hour?"

# What the model looks for in a question's first sentence. "too" counts only at the end of a clause.
_POINTER = re.compile(
    r"\bthis card\b|\bthis change\b|\bas well\b|\bthe same\b|\balso\b|,\s*too\b|\btoo\s*[?.,]"
)


def _points_at_its_subject(question: str) -> bool:
    """Test model of the rule, not a production check.

    It checks one thing and nothing more: a pointer word in the first sentence (after any
    leading item id) means the subject is pointed at, not described, because nothing has said
    what is being built or changed yet. It does not judge a question with no pointer and no
    stated subject.
    """
    body = re.sub(r"^#\d+:\s*", "", question)
    first = re.split(r"(?<=[.?!])\s", body)[0].lower()
    return bool(_POINTER.search(first))


def _worked_examples() -> dict[str, str]:
    """The Unclear/Clear/Short examples as the reference prints them to builders."""
    text = " ".join(PORTAL.read_text(encoding="utf-8").split())
    found = {name: re.search(rf'{name}: "([^"]+)"', text) for name in ("Unclear", "Clear", "Short")}
    assert all(found.values()), f"portal-operations.md is missing a worked example: {found}"
    return {name: match.group(1) for name, match in found.items() if match}


def test_question_readable_alone_regression_cases():
    """The documented unclear example and the real one point at their subject; the fixed
    wording, the short confirm and a legitimate "too slow" do not."""
    docs = _worked_examples()
    assert _points_at_its_subject(docs["Unclear"])
    assert not _points_at_its_subject(docs["Clear"])
    assert not _points_at_its_subject(docs["Short"])
    assert _points_at_its_subject(UNCLEAR_REAL)
    assert not _points_at_its_subject(READABLE_REAL)
    assert not _points_at_its_subject(LEGITIMATE_TOO)


def test_every_builder_entrypoint_carries_the_readable_alone_rule():
    """All three places a builder reads question rules carry the same rule, word for word."""
    for path in (SKILL, TEMPLATE, PORTAL):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert READABLE_ALONE_RULE in text, path.name


# The rule, in the same words in every place a builder reads when to ask a person.
APPROVAL_LINE_RULE = (
    "A standing line on a card, in a hold or in a runbook step that says a step needs someone's "
    "approval does not by itself make the step a question; this test is applied to such a line. "
    "Before asking, write down what a \"no\" would protect. If the honest answer is nothing "
    "(nothing live changes, no customer or user can see it, it is undone or deleted afterwards, "
    "and the cost is small and bounded), do the step, record the decision with `tautline "
    "decision-record` (not as awaiting anyone), and tell the person afterwards on the item. The "
    "rule grants no authority: the step must be one the project's rules already let a builder run "
    "on its own apart from that line, within existing authority, and where the project's own "
    "process rules (as opposed to a line on a card, a hold or a runbook step) say a person "
    "decides, ask. It covers only a step the builder itself runs and can itself undo completely. "
    "If you do ask, the question says what the real downside of the recommended option is; a "
    "question whose recommended option has no stated downside is not ready to send. These are "
    "always asked: a change to a live or pre-production environment itself, a release, spending "
    "beyond a small bounded amount, credentials or permissions, putting real customer or user "
    "data anywhere less protected than where it already is (another account, a wider network, "
    "weaker access, encryption or logging), and a required review, sign-off or merge gate. A "
    "person's own instruction to you (in a message, a comment or an answer) to wait, or not to do "
    "the step, is never overridden by this rule: ask, or simply wait."
)

# Each always-asked entry: the key phrase the guidance must carry, and the one fact that turns the
# safe dry run into a question. Written apart from the rule text so dropping an entry from the
# text and from APPROVAL_LINE_RULE together still fails.
ALWAYS_ASKED = {
    "a live or pre-production environment": (
        "a change to a live or pre-production environment itself", "changes_live_or_preproduction"),
    "a release": ("a release,", "is_a_release"),
    "spending": ("spending beyond a small bounded amount", "spend_is_small_and_bounded"),
    "credentials": ("credentials or permissions", "needs_credentials_or_permissions"),
    "customer data": (
        "putting real customer or user data anywhere less protected than where it already is",
        "puts_real_data_somewhere_less_protected"),
    "gate": ("a required review, sign-off or merge gate", "is_a_required_gate"),
    "told to wait": (
        "A person's own instruction to you (in a message, a comment or an answer) to wait, or not "
        "to do the step, is never overridden", "person_told_the_builder_to_wait"),
}


@dataclass(frozen=True)
class Step:
    """What a step does, in the facts the rule turns on."""

    changes_live_or_preproduction: bool = False
    is_a_release: bool = False
    spend_is_small_and_bounded: bool = True
    needs_credentials_or_permissions: bool = False
    puts_real_data_somewhere_less_protected: bool = False
    is_a_required_gate: bool = False
    person_told_the_builder_to_wait: bool = False
    # Authority: the project's rules let a builder run it alone, and its process rules do not say a person decides.
    project_rules_let_a_builder_run_it: bool = True
    project_process_says_a_person_decides: bool = False
    builder_runs_it_and_can_undo_it_completely: bool = True
    anything_live_changes: bool = False
    customer_or_user_can_see_it: bool = False
    undone_or_deleted_afterwards: bool = True


def _a_no_would_protect_something(step: Step) -> bool:
    return (
        step.anything_live_changes
        or step.customer_or_user_can_see_it
        or not step.undone_or_deleted_afterwards
        or not step.spend_is_small_and_bounded
    )


def _is_an_ask(step: Step) -> bool:
    """Test model of the rule, not a production check: the always-asked list and the limits of
    authority first, then whether a "no" would protect anything. A step whose "no" protects
    nothing is done and recorded; every other step stays a question."""
    if (
        step.changes_live_or_preproduction
        or step.is_a_release
        or not step.spend_is_small_and_bounded
        or step.needs_credentials_or_permissions
        or step.puts_real_data_somewhere_less_protected
        or step.is_a_required_gate
        or step.person_told_the_builder_to_wait
        or not step.project_rules_let_a_builder_run_it
        or step.project_process_says_a_person_decides
        or not step.builder_runs_it_and_can_undo_it_completely
    ):
        return True
    return _a_no_would_protect_something(step)


def _question_is_ready_to_send(recommendation: str, downside: str) -> bool:
    return bool(recommendation.strip()) and bool(downside.strip())


def _approval_examples() -> dict[str, str]:
    """The Not an ask / An ask examples as portal-operations.md prints them to builders."""
    text = " ".join(PORTAL.read_text(encoding="utf-8").split())
    found = {
        name: re.search(rf'{name}: "([^"]+)"', text) for name in ("Not an ask", "An ask")
    }
    assert all(found.values()), f"portal-operations.md is missing an approval example: {found}"
    return {name: match.group(1) for name, match in found.items() if match}


def _guidance_texts() -> dict[str, str]:
    texts = {path.name: " ".join(path.read_text(encoding="utf-8").split()) for path in (SKILL, TEMPLATE, PORTAL)}
    texts["task prompt"] = " ".join(_task_prompt().split())
    return texts


def test_a_line_that_says_approval_is_asked_only_when_a_no_would_protect_something():
    """Regression: a dry run on an isolated, temporary copy of production's database was held
    behind "approval" on a card and in a runbook. The builder asked; the answer was "the
    obvious answer is yes and there are no downsides", ten hours later. Switching a database
    boundary on in a pre-production or production environment is a real ask."""
    docs = _approval_examples()
    not_an_ask, an_ask = docs["Not an ask"].lower(), docs["An ask"].lower()
    # The documented regression case is the temporary copy, with every fact that makes a "no" protect nothing.
    for fact in ("temporary copy", "production's database", "nothing live can reach",
                 "deleted afterwards", "small", "nothing live changes", "no customer can see it",
                 "record the decision", "tell the person",
                 # The facts that kept the real data as protected as it was.
                 "same account", "at least as strict as the original's",
                 "deletes it in the same run and reads back that it is gone",
                 "timed deletion is set first in case the run dies"):
        assert fact in not_an_ask, fact
    # The contrasting case names its change in one plain sentence and is an environment people use.
    for fact in ("keeps each shop's sign-in records private from other shops",
                 "pre-production or production environment", "downside"):
        assert fact in an_ask, fact
    assert "same boundary" not in an_ask
    dry_run_on_a_copy = Step()
    switch_on_in_cert = Step(
        changes_live_or_preproduction=True, anything_live_changes=True, customer_or_user_can_see_it=True,
        undone_or_deleted_afterwards=False,
    )
    assert not _is_an_ask(dry_run_on_a_copy)
    assert _is_an_ask(switch_on_in_cert)
    # Each limit of "nothing" holds alone: change one fact and the same step is a question again.
    for changed in (
        {"anything_live_changes": True}, {"customer_or_user_can_see_it": True},
        {"undone_or_deleted_afterwards": False}, {"spend_is_small_and_bounded": False},
        {"changes_live_or_preproduction": True}, {"is_a_release": True},
        {"needs_credentials_or_permissions": True},
        {"puts_real_data_somewhere_less_protected": True}, {"is_a_required_gate": True},
        {"person_told_the_builder_to_wait": True},
        {"project_rules_let_a_builder_run_it": False}, {"project_process_says_a_person_decides": True},
        {"builder_runs_it_and_can_undo_it_completely": False},
    ):
        assert _is_an_ask(replace(dry_run_on_a_copy, **changed)), changed
    # Every always-asked entry has a fact in the model that turns the dry run into a question.
    for name, (_phrase, fact) in ALWAYS_ASKED.items():
        assert fact in Step.__dataclass_fields__, name
        flipped = not Step.__dataclass_fields__[fact].default
        assert _is_an_ask(replace(dry_run_on_a_copy, **{fact: flipped})), name
    # A question names the real downside of what it recommends, or it is not ready to send.
    assert not _question_is_ready_to_send("Switch it on in the pre-production environment.", "")
    assert _question_is_ready_to_send(
        "Switch it on in the pre-production environment.",
        "Testers there see the change at once and it stays until someone switches it off.",
    )


def test_every_builder_entrypoint_carries_the_approval_line_rule():
    """The same rule, word for word, where a builder reads when to ask: the skill, the task
    prompt and portal-operations.md, next to the existing one-good-choice sentence."""
    for name, text in _guidance_texts().items():
        assert APPROVAL_LINE_RULE in text, name
    for path in (SKILL, TEMPLATE, PORTAL):
        assert "one good choice within" in " ".join(path.read_text(encoding="utf-8").split()), path.name


def test_each_always_asked_entry_and_limit_is_in_the_guidance_on_its_own():
    """Each entry is asserted by its own key phrase, apart from the rule constant, in every place."""
    limits = (
        # A standing line is what the test applies to; a person's own word is never overridden.
        "A standing line on a card, in a hold or in a runbook step that says a step needs someone's approval",
        "never overridden by this rule: ask, or simply wait",
        # No new authority.
        "The rule grants no authority",
        "already let a builder run on its own apart from that line, within existing authority",
        "where the project's own process rules (as opposed to a line on a card, a hold or a runbook step) say a person decides, ask",
        # Only what the builder runs and can undo.
        "It covers only a step the builder itself runs and can itself undo completely",
    )
    for name, text in _guidance_texts().items():
        for key, (phrase, _fact) in ALWAYS_ASKED.items():
            assert phrase in text, f"{name} drops the always-asked entry: {key}"
        for phrase in limits:
            assert phrase in text, f"{name} drops: {phrase}"
        assert "(another account, a wider network, weaker access, encryption or logging)" in text, name


def test_every_template_placeholder_is_documented():
    prompt = _task_prompt()
    used = set(re.findall(r"\{\{([A-Z_]+)\}\}", prompt))
    table = TEMPLATE.read_text(encoding="utf-8").split("## Placeholders", 1)[1]
    documented = set(re.findall(r"`([A-Z_]+)`", table))
    assert used, "template has no placeholders"
    assert used <= documented, f"undocumented: {sorted(used - documented)}"
    # TZ_* and DELIVERY_RULES_DOC_CLAUSE rows document grouped or optional values.
    stale = {p for p in documented - used if re.fullmatch(r"[A-Z]+(_[A-Z]+)+", p)}
    assert stale == set(), f"documented but unused: {sorted(stale)}"


def test_template_prevents_a_second_orchestrator():
    prompt = " ".join(_task_prompt().split())
    for phrase in (
        "RACE CHECK, at once after declaring",
        "earliest declare time wins",
        "Expiry alone never makes a claim dead",
        "An expired claim with motion is a slow orchestrator, not a dead one",
        "stop that session first",
        "at least every 60 minutes",
        "no motion for 3+ hours",
        "a check run needs no worktree",
    ):
        assert phrase in prompt, phrase
    assert "2+ hours" not in prompt


def test_template_keeps_the_check_run_and_journal_contract():
    prompt = " ".join(_task_prompt().split())
    for phrase in (
        "ONE ORCHESTRATOR AT A TIME",
        "exits within 10 minutes",
        "MUST NOT write it",
        "NEVER RAISE A PERMISSION PROMPT",
        "never UTC, GMT or a \"Z\" stamp",
        "build-heartbeat-run/v2",
        "$CLAUDE_CODE_HOST_SESSION_ID",
        "--product {{PRODUCT_SLUG}}",
    ):
        assert phrase in prompt, phrase
    for state in STATES:
        assert state in prompt, state


def test_template_takes_source_files_from_attachments_first():
    prompt = " ".join(_task_prompt().split())
    for phrase in (
        "SOURCE FILES: ATTACHMENTS FIRST",
        "never a process step",
        "an attached source always wins over a link to the same material, even one that looks newer",
        "Screenshots, logs and evidence from earlier runs are not sources",
        "Only for a source the item links but does not attach, follow the link",
        "within what this run may already read and by a route that raises no prompt",
        "unclear which attachment is the source, it is an attended step",
        "asking through the project's own channel for the file to be attached, journal `blocked`",
    ):
        assert phrase in prompt, phrase
    assert prompt.index("NEVER RAISE A PERMISSION PROMPT") < prompt.index(
        "SOURCE FILES: ATTACHMENTS FIRST") < prompt.index("JOURNAL: THE TEAM'S VIEW")


def test_contract_and_script_agree_on_lifecycle_states():
    script = SCRIPT.read_text(encoding="utf-8")
    contract = CONTRACT.read_text(encoding="utf-8")
    for state in STATES:
        assert state in script, state
        assert f"`{state}`" in contract, state


def test_setup_covers_the_known_failure_modes():
    text = " ".join(SETUP.read_text(encoding="utf-8").split())
    for phrase in (
        "DEFAULT permission mode",
        "a project-level setting is ignored",
        "mode 600",
        "never put it in the repo, the task prompt, memory",
        "contains no `{{`",
        "update it with `update_scheduled_task`",
        "fresh login shell",
        "## Step 3: Permission audit",
        "change them only on their explicit yes",
        "goes into `ATTENDED_STEPS`",
        "never reads that process into the task prompt",
    ):
        assert phrase in text, phrase


def test_template_defers_the_whole_build_process_to_the_adapter():
    prompt = " ".join(_task_prompt().split())
    assert "This prompt adds no process step and overrides none" in prompt
    assert "{{ATTENDED_STEPS}}" in prompt
    # The heartbeat never names a tracker, code host or close command of its own.
    for forbidden in (r"tautline board", r"tautline issue", r"\bgh\b", r"\bJira\b",
                      r"\bGitHub\b", r"one review round", r"Done by hand"):
        assert not re.search(forbidden, prompt), forbidden
    # Only machine and scheduling settings may be filled in; a new placeholder that
    # smuggles process into the prompt (a review count, a close step) fails here.
    used = set(re.findall(r"\{\{([A-Z_]+)\}\}", _task_prompt()))
    assert used == {
        "PRODUCT_NAME", "PRODUCT_SLUG", "PRIMARY_CHECKOUT", "CADENCE_HOURS",
        "CLAIM_EXPIRY_HOURS", "TZ", "TZ_LABEL", "TZ_HUMAN", "STATE_DIR", "JOURNAL_DIR",
        "TASK_TITLE", "ATTENDED_STEPS",
    }, sorted(used)


def test_template_releases_claims_and_resumes_waiting_items():
    prompt = " ".join(_task_prompt().split())
    for phrase in (
        "releases its claim with `tautline work finish --lane <your lane>`",
        "Finished but not released",
        "This is not a takeover",
        "RESUME FIRST",
        "carry it forward into your own run file unchanged, without asking again",
        "go back to THEN NEW WORK if the process has more ready work",
        "An item waiting on a person is in exactly one of two lists",
        "read each file with `git show origin/<integration branch>:<path>`",
    ):
        assert phrase in prompt, phrase


def test_permission_audit_covers_the_heartbeats_own_actions():
    text = " ".join(SETUP.read_text(encoding="utf-8").split())
    for phrase in (
        "List the heartbeat's own actions",
        "writing files in `<STATE_DIR>`",
        "`tautline work status|declare|update|finish|abandon`",
        "arming a Monitor and scheduling a wake-up",
        "a prompt raised inside a script is still a prompt",
        "`.claude/settings.local.json`",
        "The first run should be supervised",
        "a disk-only install has no `.chat.log` and that is healthy",
        "`queue`, `request-work`, `requests`, `answer-work`, `answer-work-status`",
    ):
        assert phrase in text, phrase
    portal = " ".join(PORTAL.read_text(encoding="utf-8").split())
    assert "`queue` and `request-work` before a prompt carries ANSWERED REQUESTS ARE WORKED TO A FINISH" in portal


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")
def test_item_ids_must_start_with_a_letter_or_digit(tmp_path):
    env, journal = _setup(tmp_path)
    result = subprocess.run(
        ["bash", str(SCRIPT), "--product", "acme", "--run", "r", "--no-chat",
         "--item", "-,..,.x,PROJ-9,0042", "ids"],
        env=env, capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == 0, result.stderr
    event = json.loads(next((journal / "events").glob("*.jsonl")).read_text().splitlines()[-1])
    assert event["items"] == ["PROJ-9", "0042"]


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")
def test_script_writes_journal_and_tagged_event(tmp_path):
    conf = tmp_path / "conf"
    conf.mkdir()
    journal = tmp_path / "journal"
    (conf / "acme.env").write_text(
        f"BUILD_JOURNAL_DIR={journal}\nBUILD_JOURNAL_TZ=America/New_York\n", encoding="utf-8"
    )
    env = {**os.environ, "BUILD_HEARTBEAT_CONFIG_DIR": str(conf),
           "CLAUDE_CODE_HOST_SESSION_ID": "local_test"}
    env.pop("BUILD_JOURNAL_GOOGLE_CHAT_WEBHOOK", None)
    env.pop("BUILD_JOURNAL_DIR", None)
    result = subprocess.run(
        ["bash", str(SCRIPT), "--product", "acme", "--run", "20261109-0808ET",
         "--kind", "progress", "--item", "PROJ-12,#15", "--pr", "40", "--item", "bad$(x)",
         "--state", "queued", "Batch PR queued\nsecond line"],
        env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "chat not configured" in result.stdout
    days = list(journal.glob("*.md"))
    assert len(days) == 1
    md = days[0].read_text(encoding="utf-8")
    assert "run of Nov 9, 8:08 AM EST · progress: Batch PR queued" in md
    assert "\n  second line\n" in md
    events = list((journal / "events").glob("*.jsonl"))
    event = json.loads(events[0].read_text(encoding="utf-8").splitlines()[-1])
    assert event["schema"] == "build-journal-event/v2"
    assert event["product"] == "acme"
    assert event["items"] == ["PROJ-12", "15"]
    assert event["prs"] == [40]
    assert event["state"] == "queued"
    assert event["sessionId"] == "local_test"
    assert event["chat"] == "not-configured"
    assert event["ts"].endswith("Z")


BASHES = [b for b in ("/bin/bash", shutil.which("bash")) if b and Path(b).exists()]


def _setup(tmp_path, extra=""):
    conf = tmp_path / "conf"
    conf.mkdir(exist_ok=True)
    journal = tmp_path / "journal"
    (conf / "acme.env").write_text(f"BUILD_JOURNAL_DIR={journal}\n{extra}", encoding="utf-8")
    env = {**os.environ, "BUILD_HEARTBEAT_CONFIG_DIR": str(conf)}
    for key in ("BUILD_JOURNAL_GOOGLE_CHAT_WEBHOOK", "BUILD_JOURNAL_DIR", "BUILD_JOURNAL_TZ"):
        env.pop(key, None)
    return env, journal


@pytest.mark.parametrize("bash", sorted(set(BASHES)))
@pytest.mark.parametrize("flag", ["--run", "--kind", "--item", "--pr", "--state",
                                  "--product", "--session", "--thread"])
def test_option_without_value_is_a_usage_error_not_a_hang(tmp_path, bash, flag):
    env, _ = _setup(tmp_path)
    result = subprocess.run(
        [bash, str(SCRIPT), "--product", "acme", "hello", flag],
        env=env, capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == 2
    assert "needs a value" in result.stderr


@pytest.mark.parametrize("bash", sorted(set(BASHES)))
def test_item_values_never_glob(tmp_path, bash):
    env, journal = _setup(tmp_path)
    (tmp_path / "77").write_text("", encoding="utf-8")
    result = subprocess.run(
        [bash, str(SCRIPT), "--product", "acme", "--item", "*", "--item", "5", "--no-chat", "x"],
        env=env, capture_output=True, text=True, cwd=tmp_path, timeout=10, check=False,
    )
    assert result.returncode == 0, result.stderr
    if shutil.which("jq"):
        event = json.loads(next((journal / "events").glob("*.jsonl")).read_text().splitlines()[-1])
        assert event["items"] == ["5"]


def test_missing_jq_still_writes_the_journal(tmp_path):
    env, journal = _setup(tmp_path)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("date", "sed", "tr", "grep", "tail", "head", "mkdir", "cat", "hostname"):
        found = shutil.which(tool)
        if found:
            (bindir / tool).symlink_to(found)
    env["PATH"] = str(bindir)
    result = subprocess.run(
        ["/bin/bash" if Path("/bin/bash").exists() else shutil.which("bash"),
         str(SCRIPT), "--product", "acme", "--run", "r", "no jq here"],
        env=env, capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "no jq here" in next(journal.glob("*.md")).read_text(encoding="utf-8")
    assert "event skipped: jq is required" in result.stderr


def test_unwritable_journal_is_reported_not_claimed(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root can write anywhere")
    env, journal = _setup(tmp_path)
    journal.mkdir()
    journal.chmod(0o500)
    try:
        result = subprocess.run(
            ["bash", str(SCRIPT), "--product", "acme", "--run", "r", "--no-chat", "x"],
            env=env, capture_output=True, text=True, timeout=10, check=False,
        )
    finally:
        journal.chmod(0o700)
    assert result.returncode == 0
    assert "journal NOT written" in result.stdout
    assert "journal write FAILED" in result.stderr
    assert "event recorded" not in result.stdout


def test_crlf_config_is_read_cleanly(tmp_path):
    conf = tmp_path / "conf"
    conf.mkdir()
    journal = tmp_path / "journal"
    (conf / "acme.env").write_bytes(f'BUILD_JOURNAL_DIR="{journal}"\r\n'.encode())
    env = {**os.environ, "BUILD_HEARTBEAT_CONFIG_DIR": str(conf)}
    env.pop("BUILD_JOURNAL_DIR", None)
    result = subprocess.run(
        ["bash", str(SCRIPT), "--product", "acme", "--run", "r", "--no-chat", "x"],
        env=env, capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert list(journal.glob("*.md")), "journal not written to the configured folder"


def test_config_file_is_never_executed(tmp_path):
    env, journal = _setup(tmp_path, extra=f"touch {tmp_path}/pwned\n$(touch {tmp_path}/pwned2)\n")
    subprocess.run(
        ["bash", str(SCRIPT), "--product", "acme", "--run", "r", "--no-chat", "x"],
        env=env, capture_output=True, text=True, timeout=10, check=False,
    )
    assert not (tmp_path / "pwned").exists()
    assert not (tmp_path / "pwned2").exists()


def test_webhook_never_reaches_the_log_or_output(tmp_path):
    env, journal = _setup(tmp_path)
    secret = "http://127.0.0.1:9/v1/spaces/X/messages?key=SECRETKEY&token=SECRETTOKEN"
    env["BUILD_JOURNAL_GOOGLE_CHAT_WEBHOOK"] = secret
    result = subprocess.run(
        ["bash", str(SCRIPT), "--product", "acme", "--run", "r", "x"],
        env=env, capture_output=True, text=True, timeout=40, check=False,
    )
    assert result.returncode == 0
    blobs = [result.stdout, result.stderr]
    blobs += [p.read_text(encoding="utf-8") for p in journal.rglob("*") if p.is_file()]
    blobs += [p.read_text(encoding="utf-8") for p in journal.glob(".chat.log")]
    for blob in blobs:
        assert "SECRETKEY" not in blob and "SECRETTOKEN" not in blob


def test_script_refuses_an_unconfigured_product(tmp_path):
    env = {**os.environ, "BUILD_HEARTBEAT_CONFIG_DIR": str(tmp_path)}
    env.pop("BUILD_JOURNAL_DIR", None)
    result = subprocess.run(
        ["bash", str(SCRIPT), "--product", "nope", "--run", "x", "hello"],
        env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2
    assert "no journal folder" in result.stderr


def test_skill_is_in_the_public_contract_manifest():
    manifest = json.loads(
        (ROOT / "methodology" / "public-contract-manifest.json").read_text(encoding="utf-8")
    )
    entries = {s["name"]: s for s in manifest["skills"]}
    assert entries["build-heartbeat"]["path"] == "plugins/tautline-ops/skills/build-heartbeat/SKILL.md"


def test_journal_machine_name_uses_product_config_and_environment_override(tmp_path):
    if not shutil.which("jq"):
        pytest.skip("jq required")
    env, journal = _setup(tmp_path, "BUILD_JOURNAL_MACHINE=Build-Mac-One\n")
    env.pop("BUILD_JOURNAL_MACHINE", None)
    for override, expected in [(None, "build-mac-one"), ("Build-Mac-Two", "build-mac-two")]:
        if override:
            env["BUILD_JOURNAL_MACHINE"] = override
        result = subprocess.run(["bash", str(SCRIPT), "--product", "acme", "--run", "r", "--no-chat", "Configuration test"], env=env, capture_output=True, text=True, check=False)
        assert result.returncode == 0, result.stderr
        event = json.loads(next((journal / "events").glob("*.jsonl")).read_text().splitlines()[-1])
        assert event["host"] == expected
