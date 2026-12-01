"""The builder lane's ENTIRE GitHub surface, served at the socket boundary.

Same discipline as `tests/test_backlog_providers.py`, and for the same reason: every remote test
here fakes `urllib.request.OpenerDirector.open`, not the module's own transport, so the assertions
read the URL, method, headers and body the verbs actually build. A test that stubs
`builder_github._Client._http` proves only that the module agrees with itself -- and this module's
whole risk surface is *what it sends*: which endpoint, with which credential, carrying which body.

The suite is organised around the laws these verbs exist to hold:

* the BOARD IS READ, never written -- the only writes that exist are an issue comment and a debt
  issue, and a debt issue that lands ON the board is an automation defect this command must SHOUT
  about rather than absorb;
* NO UNVERIFIED SUCCESS -- a posted comment is read back before its URL is printed, and a created
  debt issue's labels are read back before it is reported as filed;
* MISSING CONFIG REFUSES -- with the message that names the block to add, exit 1, no traceback;
* the CACHE IS AN OPTIMISATION -- a corrupt cache file is ignored, never fatal, and `--fresh`
  always goes to the network.
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from tautline_methodology import backlog, builder, builder_github, lean
from tautline_methodology.jira_client import Secret

GH_TOKEN = "ghp_NOT_A_REAL_TOKEN_0123456789"
REPO = "example-org/example-saas"
OWNER = "example-org"
PROJECT_NUMBER = 5


# ================================================================================================
# a fake transport, at the socket boundary
# ================================================================================================


class _Response(io.BytesIO):
    def __init__(self, payload: object, headers: dict | None = None) -> None:
        super().__init__(b"" if payload is None else json.dumps(payload).encode("utf-8"))
        self.status = 200
        self.headers = headers or {}

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *exc) -> bool:
        return False


class FakeHttp:
    """Recorded responses keyed by `METHOD /path`, plus every request that was made.

    A key holds a QUEUE of responses so a pager -- or a GraphQL endpoint answering an org query and
    then the user-owner retry -- can be served in order from one path; the last response repeats
    once the queue drains, which is what a read-back after a write needs.
    """

    def __init__(self) -> None:
        self.routes: dict[str, list] = {}
        self.errors: dict[str, urllib.error.HTTPError] = {}
        self.calls: list[dict] = []

    def route(self, key: str, payload: object, headers: dict | None = None) -> "FakeHttp":
        """`payload` may be a callable taking this recorder, for a response that must ECHO.

        GitHub returns the comment it actually stored, so a read-back served from a canned body
        would prove nothing about the write: the verification under test is precisely "does what
        came back match what went out?", and a fake that always answers "hello" makes that
        assertion vacuous.
        """
        self.routes.setdefault(key, []).append((payload, headers or {}))
        return self

    def fail(self, key: str, code: int, body: object = None) -> "FakeHttp":
        raw = b"{}" if body is None else json.dumps(body).encode("utf-8")
        self.errors[key] = urllib.error.HTTPError(key, code, "boom", {}, io.BytesIO(raw))
        return self

    def handle(self, request, timeout=None) -> _Response:
        url = request.full_url
        method = request.get_method()
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        bare = path.split("?", 1)[0]
        body = json.loads(request.data.decode("utf-8")) if request.data else None
        self.calls.append(
            {
                "method": method,
                "url": url,
                "path": bare,
                "query": path[len(bare) + 1 :] if "?" in path else "",
                "body": body,
                "headers": dict(request.headers),
                "timeout": timeout,
            }
        )
        key = f"{method} {bare}"
        if key in self.errors:
            raise self.errors[key]
        queued = self.routes.get(key)
        if not queued:
            raise AssertionError(
                f"no recorded response for {key!r}; recorded: {sorted(self.routes)}"
            )
        payload, headers = queued.pop(0) if len(queued) > 1 else queued[0]
        return _Response(payload(self) if callable(payload) else payload, headers)

    def of(self, key: str) -> list[dict]:
        method, path = key.split(" ", 1)
        return [c for c in self.calls if c["method"] == method and c["path"] == path]

    def graphql_bodies(self) -> list[dict]:
        return [c["body"] for c in self.of("POST /graphql")]


@pytest.fixture
def http(monkeypatch) -> FakeHttp:
    fake = FakeHttp()

    def _open(self, request, *args, **kwargs):  # OpenerDirector.open
        return fake.handle(request, kwargs.get("timeout", args[0] if args else None))

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _open)
    return fake


@pytest.fixture
def github_env(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", GH_TOKEN)
    monkeypatch.delenv("GH_TOKEN", raising=False)


# ================================================================================================
# fixtures: a lean target carrying a `builderGithub` block
# ================================================================================================


def lean_cfg(**builder_block) -> dict:
    block = {"owner": OWNER, "projectNumber": PROJECT_NUMBER}
    block.update(builder_block)
    return {
        "schemaVersion": "lean-1",
        "project": {"name": "Example SaaS", "repo": REPO},
        "integrationBranch": "main",
        "commands": {"test": "scripts/test.sh"},
        "builderGithub": block,
    }


@pytest.fixture
def target(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / ".tautline.json").write_text(json.dumps(lean_cfg()), encoding="utf-8")
    return root


def write_cfg(root, **builder_block) -> None:
    (root / ".tautline.json").write_text(json.dumps(lean_cfg(**builder_block)), encoding="utf-8")


# ================================================================================================
# board payload builders
# ================================================================================================


def field_value(name: str, value: str) -> dict:
    return {
        "__typename": "ProjectV2ItemFieldSingleSelectValue",
        "name": value,
        "field": {"name": name},
    }


def issue_field_value(name: str, value: str, options=None) -> dict:
    """An ORGANIZATION issue field (GitHub's org-level Priority) as a project card carries it.

    The project API returns it as its own type with the value nested one level down. A query that
    does not ask for this fragment gets back `{"__typename": "ProjectV2ItemIssueFieldValue"}` and
    nothing else, which is how priority went unread on a live board (2026-11-06).
    """
    return {
        "__typename": "ProjectV2ItemIssueFieldValue",
        "field": {"name": name},
        "issueFieldValue": {
            "__typename": "IssueFieldSingleSelectValue",
            "name": value,
            **({"field": {"options": [{"name": o} for o in options]}} if options else {}),
        },
    }


def card(
    number: int,
    title: str,
    *,
    status: str = "In Progress",
    item_type: str = "Feature",
    labels=("area:api",),
    prs=(),
    sub=None,
    comments: int = 0,
    size: str = "",
    priority: str = "",
    priority_field: str = "Priority",
) -> dict:
    values = [field_value("Status", status), field_value("Item Type", item_type)]
    if size:
        values.append(field_value("Size", size))
    if priority:
        values.append(issue_field_value(priority_field, priority))
    return {
        "type": "ISSUE",
        "fieldValues": {"nodes": values},
        "content": {
            "__typename": "Issue",
            "number": number,
            "title": title,
            "url": f"https://github.com/{REPO}/issues/{number}",
            "state": "OPEN",
            "labels": {"nodes": [{"name": name} for name in labels]},
            "comments": {"totalCount": comments},
            "subIssuesSummary": (
                {"total": sub[0], "completed": sub[1]} if sub else {"total": 0, "completed": 0}
            ),
            "closedByPullRequestsReferences": {
                "totalCount": len(prs),
                "nodes": [
                    {"number": n, "url": f"https://github.com/{REPO}/pull/{n}", "state": "OPEN"}
                    for n in prs
                ],
            },
        },
    }


def project(cards, *, has_next=False, cursor=None, fields=None) -> dict:
    return {
        "number": PROJECT_NUMBER,
        "title": "Example Board",
        "url": f"https://github.com/orgs/{OWNER}/projects/{PROJECT_NUMBER}",
        "fields": {
            "nodes": fields
            or [
                {
                    "__typename": "ProjectV2SingleSelectField",
                    "name": "Status",
                    "options": [{"name": "Todo"}, {"name": "In Progress"}, {"name": "Done"}],
                },
                {
                    "__typename": "ProjectV2SingleSelectField",
                    "name": "Item Type",
                    "options": [{"name": "Feature"}, {"name": "Bug"}],
                },
                {"__typename": "ProjectV2Field", "name": "Title"},
            ]
        },
        "items": {
            "pageInfo": {"hasNextPage": has_next, "endCursor": cursor},
            "nodes": cards,
        },
    }


def org_board(cards, **kw) -> dict:
    return {"data": {"organization": {"projectV2": project(cards, **kw)}}}


def user_board(cards, **kw) -> dict:
    return {"data": {"user": {"projectV2": project(cards, **kw)}}}


ORG_MISS = {
    "data": {"organization": None},
    "errors": [{"type": "NOT_FOUND", "message": "Could not resolve to an Organization."}],
}


def rest_issue(number: int, *, title="Do the thing", labels=("area:api",), state="open", body="B"):
    return {
        "number": number,
        "title": title,
        "body": body,
        "state": state,
        "html_url": f"https://github.com/{REPO}/issues/{number}",
        "labels": [{"name": name} for name in labels],
        "assignees": [{"login": "alice"}],
        "comments": 2,
    }


# ================================================================================================
# a runner: the REAL parser and dispatcher, so the CLI wiring is under test too
# ================================================================================================


@pytest.fixture
def run(cli, target, capsys):
    def _run(*argv, root=None):
        code = cli.main([*argv, "--target", str(root or target)])
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return _run


def parse_json(out: str) -> dict:
    return json.loads(out)


# ================================================================================================
# board list
# ================================================================================================


def test_board_list_reads_the_project_over_graphql_with_a_bearer_token(http, github_env, run):
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, _err = run("board", "list")
    assert code == 0, out
    call = http.of("POST /graphql")[0]
    assert call["url"] == "https://api.github.com/graphql"
    assert call["headers"]["Authorization"] == f"Bearer {GH_TOKEN}"
    assert call["headers"]["Accept"] == "application/vnd.github+json"
    assert call["headers"]["X-github-api-version"] == "2022-11-28"
    assert call["body"]["variables"] == {
        "login": OWNER,
        "number": PROJECT_NUMBER,
        "cursor": None,
    }
    assert "organization(login:$login)" in call["body"]["query"]
    assert "orderBy:{field:POSITION,direction:ASC}" in call["body"]["query"]
    assert "12" in out and "Do the thing" in out and "In Progress" in out


def test_board_list_keeps_the_boards_own_position_order(http, github_env, run):
    http.route(
        "POST /graphql",
        org_board([card(30, "third"), card(10, "first"), card(20, "second")]),
    )
    _code, out, _err = run("board", "list")
    assert out.index("third") < out.index("first") < out.index("second")


ISSUE_BACKED_PRIORITY = {
    # How GitHub describes a project column that shows an org issue field: a single-select with
    # NO options on the project side. The options live on the org's issue field.
    "__typename": "ProjectV2SingleSelectField",
    "name": "Priority",
    "options": [],
}


def _fields_with(*extra) -> list[dict]:
    return [
        {
            "__typename": "ProjectV2SingleSelectField",
            "name": "Status",
            "options": [{"name": "Todo"}, {"name": "In Progress"}, {"name": "Done"}],
        },
        {
            "__typename": "ProjectV2SingleSelectField",
            "name": "Item Type",
            "options": [{"name": "Feature"}, {"name": "Bug"}],
        },
        *extra,
    ]


def test_the_board_query_asks_for_org_issue_field_values(http, github_env, run):
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    run("board", "list")
    query = http.of("POST /graphql")[0]["body"]["query"]
    assert "... on ProjectV2ItemIssueFieldValue{" in query
    assert "issueFieldValue{" in query
    assert "... on IssueFieldSingleSelectValue{name field{" in query


def test_board_list_reads_an_org_issue_field_priority(http, github_env, run):
    http.route(
        "POST /graphql",
        org_board([card(12, "urgent", priority="P0")], fields=_fields_with(ISSUE_BACKED_PRIORITY)),
    )
    _code, out, _err = run("board", "list", "--json")
    assert parse_json(out)["items"][0]["priority"] == "P0"


def test_board_list_text_shows_a_priority_column(http, github_env, run):
    http.route("POST /graphql", org_board([card(12, "urgent", priority="P0"), card(13, "later")]))
    _code, out, _err = run("board", "list")
    header = out.splitlines()[1]
    assert "priority" in header.split()
    row = next(line for line in out.splitlines() if "urgent" in line)
    assert "P0" in row.split()


def test_board_list_pulls_by_priority_then_board_position(http, github_env, run):
    http.route(
        "POST /graphql",
        org_board(
            [
                card(1, "p2-first-on-board", priority="P2"),
                card(2, "p0-early", priority="P0"),
                card(3, "unprioritised"),
                card(4, "p1", priority="P1"),
                card(5, "p0-late", priority="P0"),
            ],
            fields=_fields_with(ISSUE_BACKED_PRIORITY),
        ),
    )
    _code, out, _err = run("board", "list", "--json")
    assert [item["number"] for item in parse_json(out)["items"]] == [2, 5, 4, 1, 3]
    _code, text, _err = run("board", "list")
    order = ["p0-early", "p0-late", "p1", "p2-first-on-board", "unprioritised"]
    assert [text.index(title) for title in order] == sorted(text.index(t) for t in order)


def test_board_list_position_flag_keeps_the_raw_board_order(http, github_env, run):
    http.route(
        "POST /graphql",
        org_board([card(1, "b", priority="P2"), card(2, "a", priority="P0")]),
    )
    _code, out, _err = run("board", "list", "--position", "--json")
    payload = parse_json(out)
    assert [item["number"] for item in payload["items"]] == [1, 2]
    assert payload["order"] == "position"


def test_board_list_json_names_the_order_it_used(http, github_env, run):
    http.route("POST /graphql", org_board([card(1, "a", priority="P1")]))
    _code, out, _err = run("board", "list", "--json")
    assert parse_json(out)["order"] == "priority"


def test_a_project_single_select_priority_ranks_by_its_option_order(http, github_env, run):
    # A plain project field (not an org issue field) keeps its options, and THEIR order is the
    # ranking -- "High" outranks "Low" even though it does not sort first alphabetically.
    priority = {
        "__typename": "ProjectV2SingleSelectField",
        "name": "Priority",
        "options": [{"name": "Urgent"}, {"name": "High"}, {"name": "Low"}],
    }
    cards = [card(1, "low"), card(2, "high"), card(3, "urgent")]
    cards[0]["fieldValues"]["nodes"].append(field_value("Priority", "Low"))
    cards[1]["fieldValues"]["nodes"].append(field_value("Priority", "High"))
    cards[2]["fieldValues"]["nodes"].append(field_value("Priority", "Urgent"))
    http.route("POST /graphql", org_board(cards, fields=_fields_with(priority)))
    _code, out, _err = run("board", "list", "--json")
    assert [item["number"] for item in parse_json(out)["items"]] == [3, 2, 1]


def test_an_org_issue_field_ranks_by_the_orgs_option_order(http, github_env, run):
    # The project declares no options for an org-backed column; the org's order rides on each
    # value. "Medium" must outrank "Low" although it sorts after it alphabetically.
    org = ["High", "Medium", "Low"]
    cards = [card(1, "low"), card(2, "medium"), card(3, "high")]
    for item, value in zip(cards, ["Low", "Medium", "High"], strict=True):
        item["fieldValues"]["nodes"].append(issue_field_value("Priority", value, options=org))
    http.route("POST /graphql", org_board(cards, fields=_fields_with(ISSUE_BACKED_PRIORITY)))
    _code, out, _err = run("board", "list", "--json")
    assert [item["number"] for item in parse_json(out)["items"]] == [3, 2, 1]
    _code, out, _err = run("board", "fields", "--json")
    names = {f["name"]: f["options"] for f in parse_json(out)["fields"]}
    assert names["Priority"] == org


def test_declared_priority_options_match_case_insensitively(http, github_env, run):
    priority = {
        "__typename": "ProjectV2SingleSelectField",
        "name": "Priority",
        "options": [{"name": "P0"}, {"name": "P1"}],
    }
    cards = [card(1, "undeclared", priority="Later"), card(2, "lower-case", priority="p1")]
    http.route("POST /graphql", org_board(cards, fields=_fields_with(priority)))
    _code, out, _err = run("board", "list", "--json")
    assert [item["number"] for item in parse_json(out)["items"]] == [2, 1]


def test_priority_values_rank_numerically_not_as_text(http, github_env, run):
    http.route(
        "POST /graphql",
        org_board([card(1, "p10", priority="P10"), card(2, "p2", priority="P2")]),
    )
    _code, out, _err = run("board", "list", "--json")
    assert [item["number"] for item in parse_json(out)["items"]] == [2, 1]


def test_the_priority_field_name_is_configurable(http, github_env, run, target):
    write_cfg(target, priorityField="Urgency")
    http.route(
        "POST /graphql",
        org_board(
            [
                card(1, "ignored-name", priority="P0", priority_field="Priority"),
                card(2, "configured", priority="P1", priority_field="Urgency"),
            ]
        ),
    )
    _code, out, _err = run("board", "list", "--json")
    items = parse_json(out)["items"]
    assert [item["number"] for item in items] == [2, 1]
    assert items[0]["priority"] == "P1" and items[1]["priority"] == ""


def test_an_empty_priority_field_name_is_a_config_error(http, github_env, run, target):
    write_cfg(target, priorityField=" ")
    code, out, err = run("board", "list")
    assert code != 0
    assert "priorityField" in out + err


def test_board_show_prints_the_priority(http, github_env, run):
    http.route("POST /graphql", org_board([card(12, "urgent", priority="P0")]))
    http.route("GET /repos/example-org/example-saas/issues/12", rest_issue(12))
    _code, out, _err = run("board", "show", "12")
    assert "priority: P0" in out.splitlines()


def test_board_fields_lists_the_values_an_issue_backed_field_carries(http, github_env, run):
    # The project reports no options for an org issue field; the cards say which values exist.
    http.route(
        "POST /graphql",
        org_board(
            [card(1, "a", priority="P1"), card(2, "b", priority="P0"), card(3, "c", priority="P1")],
            fields=_fields_with(ISSUE_BACKED_PRIORITY),
        ),
    )
    _code, out, _err = run("board", "fields", "--json")
    names = {f["name"]: f["options"] for f in parse_json(out)["fields"]}
    assert names["Priority"] == ["P0", "P1"]


def test_board_list_pages_the_items_connection_with_the_returned_cursor(http, github_env, run):
    http.route("POST /graphql", org_board([card(1, "one")], has_next=True, cursor="CUR"))
    http.route("POST /graphql", org_board([card(2, "two")]))
    _code, out, _err = run("board", "list")
    assert "one" in out and "two" in out
    assert [b["variables"]["cursor"] for b in http.graphql_bodies()] == [None, "CUR"]


def test_board_list_refuses_an_unbounded_pager(http, github_env, run):
    http.route("POST /graphql", org_board([card(1, "one")], has_next=True, cursor="CUR"))
    code, _out, err = run("board", "list")
    assert code == 1
    assert "page" in err.lower()
    assert len(http.of("POST /graphql")) == builder_github.MAX_PAGES


def test_board_list_falls_back_to_the_user_owner_when_the_org_query_is_null(http, github_env, run):
    http.route("POST /graphql", ORG_MISS)
    http.route("POST /graphql", user_board([card(12, "Do the thing")]))
    code, out, _err = run("board", "list")
    assert code == 0, out
    queries = [b["query"] for b in http.graphql_bodies()]
    assert "organization(login:$login)" in queries[0]
    assert "user(login:$login)" in queries[1]
    assert "Do the thing" in out


def test_board_list_reports_graphql_errors_rather_than_an_empty_board(http, github_env, run):
    boom = {"data": None, "errors": [{"message": "Field 'projectV2' doesn't exist"}]}
    http.route("POST /graphql", boom)
    code, out, err = run("board", "list")
    assert code == 1
    assert "doesn't exist" in err
    # Both owner shapes were tried before giving up, and the failure is LOUD rather than "0 items".
    assert len(http.of("POST /graphql")) == 2
    assert "0 items" not in out + err


def test_board_list_hides_hidden_statuses_unless_asked(http, github_env, run):
    cards = [card(1, "open one"), card(2, "finished one", status="Done")]
    http.route("POST /graphql", org_board(cards))
    _code, out, _err = run("board", "list")
    assert "open one" in out and "finished one" not in out

    _code, out_all, _err = run("board", "list", "--all", "--fresh")
    assert "finished one" in out_all

    _code, out_named, _err = run("board", "list", "--status", "Done", "--fresh")
    assert "finished one" in out_named and "open one" not in out_named


def test_board_list_filters_by_type_label_and_text(http, github_env, run):
    cards = [
        card(1, "alpha widget", item_type="Feature", labels=("area:api",)),
        card(2, "beta gadget", item_type="Bug", labels=("area:ui",)),
    ]
    http.route("POST /graphql", org_board(cards))
    _code, out, _err = run("board", "list", "--type", "bug")
    assert "beta gadget" in out and "alpha widget" not in out
    _code, out, _err = run("board", "list", "--label", "AREA:API", "--fresh")
    assert "alpha widget" in out and "beta gadget" not in out
    _code, out, _err = run("board", "list", "--text", "GADGET", "--fresh")
    assert "beta gadget" in out and "alpha widget" not in out


def test_board_list_json_is_a_stable_envelope(http, github_env, run):
    http.route("POST /graphql", org_board([card(12, "Do the thing", prs=(20,), sub=(3, 2))]))
    _code, out, _err = run("board", "list", "--json")
    payload = parse_json(out)
    assert payload["verb"] == "board list"
    assert payload["repo"] == REPO
    assert payload["owner"] == OWNER
    assert payload["projectNumber"] == PROJECT_NUMBER
    item = payload["items"][0]
    assert item["number"] == 12
    assert item["status"] == "In Progress"
    assert item["type"] == "Feature"
    assert item["labels"] == ["area:api"]
    assert item["prCount"] == 1
    assert item["subIssues"] == {"total": 3, "completed": 2}


# ================================================================================================
# the board cache
# ================================================================================================


def test_the_board_read_is_cached_and_fresh_bypasses_it(http, github_env, run, target):
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    run("board", "list")
    assert len(http.of("POST /graphql")) == 1
    cache = target / builder_github.CACHE_PATH
    assert cache.is_file(), "the raw board payload is cached under .ai-work/"

    run("board", "list")
    assert len(http.of("POST /graphql")) == 1, "the second read came from the cache"

    run("board", "list", "--fresh")
    assert len(http.of("POST /graphql")) == 2, "--fresh always goes to the network"


def test_a_cache_for_a_different_board_is_not_reused(http, github_env, run, target):
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    run("board", "list")
    write_cfg(target, owner=OWNER, projectNumber=PROJECT_NUMBER + 1)
    run("board", "list")
    assert len(http.of("POST /graphql")) == 2


def test_a_stale_cache_is_refetched(http, github_env, run, target, monkeypatch):
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    run("board", "list")
    cache = target / builder_github.CACHE_PATH
    stored = json.loads(cache.read_text(encoding="utf-8"))
    stored["fetched_at"] -= builder_github.CACHE_TTL_SECONDS + 1
    cache.write_text(json.dumps(stored), encoding="utf-8")
    run("board", "list")
    assert len(http.of("POST /graphql")) == 2


def test_a_builder_acting_with_a_personal_token_says_so_once_on_stderr(
    http, github_env, run, target, monkeypatch
):
    """The security argument on this page is "a board write is refused by GITHUB, not by a hook",
    and it holds only when the lane is authenticated as the App. A builder lane with an exported
    GH_TOKEN -- the common shape on a machine with no App configured -- is authenticated as a
    PERSON, and every claim about Projects-read is then a claim about whatever that person's token
    happens to be scoped to.

    One line, on stderr so a `--json` envelope stays machine-readable, and once per process so it
    is a note rather than a per-request drumbeat. Nothing for a human: this says a BUILDER is not
    the bot, which is not a fact about a human's own session.
    """
    monkeypatch.setattr(builder_github, "_personal_token_noted", False)
    monkeypatch.setenv(builder.ROLE_ENV, builder.ROLE_BUILDER)
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, err = run("board", "list")
    assert code == 0, out
    assert "builder_note: acting with a personal token, not the builder App" in err
    assert err.count("builder_note:") == 1, err
    assert "builder_note:" not in out, "stdout stays the data channel"


def test_a_human_is_told_nothing_about_which_token_they_are_using(
    http, github_env, run, monkeypatch
):
    monkeypatch.setattr(builder_github, "_personal_token_noted", False)
    monkeypatch.delenv(builder.ROLE_ENV, raising=False)
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    _code, _out, err = run("board", "list")
    assert "builder_note:" not in err, err


def test_a_future_dated_cache_is_a_miss_rather_than_a_cache_that_never_expires(
    http, github_env, run, target
):
    """A TTL written as `now - fetched_at > TTL` expires NOTHING when `fetched_at` is ahead of the
    clock: the difference is negative, so the row stays fresh until the clock catches up with it.
    One file written by a machine whose clock is a day fast, and the lane reads a board that never
    refreshes -- the worst failure this cache has, because the output looks entirely correct and is
    simply old. Every way the cache can be wrong has the same right answer: read the board again.
    """
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    run("board", "list")
    cache = target / builder_github.CACHE_PATH
    stored = json.loads(cache.read_text(encoding="utf-8"))
    stored["fetched_at"] += 60 * 60 * 24 * 365
    cache.write_text(json.dumps(stored), encoding="utf-8")
    run("board", "list")
    assert len(http.of("POST /graphql")) == 2, "a cache dated in the future must not be reused"


def test_the_cache_freshness_window_is_a_window_and_not_a_half_line(target):
    """The predicate directly: a hit is a `fetched_at` inside [now - TTL, now], both ends."""
    cfg = builder.board_config(lean_cfg())
    builder_github.write_cached_board(target, cfg, {"title": "Board"})
    stored = json.loads((target / builder_github.CACHE_PATH).read_text(encoding="utf-8"))
    now = float(stored["fetched_at"])
    ttl = builder_github.CACHE_TTL_SECONDS

    assert builder_github.read_cached_board(target, cfg, now=now) is not None
    assert builder_github.read_cached_board(target, cfg, now=now + ttl) is not None
    assert builder_github.read_cached_board(target, cfg, now=now + ttl + 1) is None
    assert builder_github.read_cached_board(target, cfg, now=now - 1) is None


def test_a_corrupt_cache_is_ignored_never_fatal(http, github_env, run, target):
    cache = target / builder_github.CACHE_PATH
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text("{not json at all", encoding="utf-8")
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, _err = run("board", "list")
    assert code == 0, out
    assert "Do the thing" in out


def test_a_write_verb_never_writes_the_board_cache(http, github_env, run, target):
    http.route("POST /repos/example-org/example-saas/issues/7/comments", _comment(1))
    http.route("GET /repos/example-org/example-saas/issues/comments/1", echo_comment())
    run("issue", "comment", "7", "--body", "hello")
    assert not (target / builder_github.CACHE_PATH).exists()


# ================================================================================================
# board show / board fields
# ================================================================================================


def test_board_show_prints_the_card_and_the_issue_body(http, github_env, run):
    http.route("POST /graphql", org_board([card(12, "Do the thing", prs=(20,), sub=(3, 2))]))
    http.route(
        "GET /repos/example-org/example-saas/issues/12",
        rest_issue(12, body="the one page spec"),
    )
    code, out, _err = run("board", "show", "12")
    assert code == 0, out
    assert "In Progress" in out and "Feature" in out
    assert "the one page spec" in out
    assert "3" in out and "2" in out  # sub-issue progress
    assert "https://github.com/example-org/example-saas/pull/20" in out


def test_board_show_renders_a_multi_line_body_on_multiple_lines(http, github_env, run):
    """The body is the reason the verb exists, and a spec is not a paragraph.

    Every other remote string is flattened before it is printed, newlines included. A body is the
    exception -- it is printed in a block of its own with every line prefixed -- and flattening it
    turned headings, bullets and code into one unreadable run-on line.
    """
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    http.route(
        "GET /repos/example-org/example-saas/issues/12",
        rest_issue(12, body="## Goal\nship the parser"),
    )
    code, out, _err = run("board", "show", "12")
    assert code == 0, out
    lines = out.splitlines()
    assert "> ## Goal" in lines
    assert "> ship the parser" in lines


def test_board_show_says_so_when_the_issue_is_not_carded_and_still_shows_it(http, github_env, run):
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    http.route("GET /repos/example-org/example-saas/issues/99", rest_issue(99, body="orphan"))
    code, out, _err = run("board", "show", "99")
    assert code == 0, out
    assert "not on the board" in out.lower()
    assert "orphan" in out


def test_board_fields_lists_every_single_select_fields_live_options(http, github_env, run):
    http.route("POST /graphql", org_board([]))
    code, out, _err = run("board", "fields")
    assert code == 0, out
    assert "Status" in out and "In Progress" in out and "Todo" in out
    assert "Item Type" in out and "Bug" in out


def test_board_fields_json(http, github_env, run):
    http.route("POST /graphql", org_board([]))
    _code, out, _err = run("board", "fields", "--json")
    payload = parse_json(out)
    names = {f["name"]: f["options"] for f in payload["fields"]}
    assert names["Status"] == ["Todo", "In Progress", "Done"]
    assert names["Item Type"] == ["Feature", "Bug"]


# ================================================================================================
# issue read verbs
# ================================================================================================


def _comment(
    cid: int, *, author="alice", body="hello", created="2026-01-01T00:00:00Z", issue=7
) -> dict:
    return {
        "id": cid,
        "user": {"login": author},
        "created_at": created,
        "body": body,
        "url": f"https://api.github.com/repos/{REPO}/issues/comments/{cid}",
        "html_url": f"https://github.com/{REPO}/issues/{issue}#issuecomment-{cid}",
    }


def echo_comment(cid: int = 1, *, issue: int = 7):
    """The read-back response: the comment GitHub stored, i.e. the body that was POSTed."""

    def payload(fake: FakeHttp) -> dict:
        posted = [
            call
            for call in fake.calls
            if call["method"] == "POST" and isinstance(call["body"], dict) and "body" in call["body"]
        ]
        assert posted, "a read-back was served before anything was posted"
        return _comment(cid, body=posted[-1]["body"]["body"], issue=issue)

    return payload


def test_issue_show_reads_rest_and_reuses_the_board_read_for_status(http, github_env, run):
    http.route("GET /repos/example-org/example-saas/issues/12", rest_issue(12, body="spec"))
    http.route("POST /graphql", org_board([card(12, "Do the thing", prs=(20,))]))
    code, out, _err = run("issue", "show", "12")
    assert code == 0, out
    assert "spec" in out and "alice" in out and "In Progress" in out
    assert http.of("GET /repos/example-org/example-saas/issues/12")[0]["method"] == "GET"


def test_issue_show_renders_a_multi_line_body_on_multiple_lines(http, github_env, run):
    """Same renderer, same law: two body lines come out as two lines, each one quoted."""
    http.route(
        "GET /repos/example-org/example-saas/issues/12",
        rest_issue(12, body="first line\nsecond line"),
    )
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, _err = run("issue", "show", "12")
    assert code == 0, out
    lines = out.splitlines()
    assert "> first line" in lines
    assert "> second line" in lines
    assert "first line second line" not in out, "the body must not be collapsed onto one line"


def test_a_body_that_carries_a_control_character_is_still_scrubbed(http, github_env, run):
    """Keeping the newlines must not keep an ESC: a body could otherwise erase the lines above it
    and forge a different status. The line breaks survive; the escape sequence does not."""
    http.route(
        "GET /repos/example-org/example-saas/issues/12",
        rest_issue(12, body="clean line\n\x1b[2Kstate: closed"),
    )
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, _err = run("issue", "show", "12")
    assert code == 0, out
    assert "\x1b" not in out, "an escape sequence survived the newline-preserving render"
    assert "> clean line" in out.splitlines()
    assert "> [2Kstate: closed" in out.splitlines(), "the line survives; only the ESC is dropped"


def test_issue_show_json(http, github_env, run):
    http.route("GET /repos/example-org/example-saas/issues/12", rest_issue(12))
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    _code, out, _err = run("issue", "show", "12", "--json")
    payload = parse_json(out)
    assert payload["verb"] == "issue show"
    assert payload["issue"]["number"] == 12
    assert payload["issue"]["assignees"] == ["alice"]
    assert payload["onBoard"] is True
    assert payload["boardStatus"] == "In Progress"


IGNORED = "design-standards-ignored"


def test_issue_show_prints_the_design_standards_notice_for_a_labelled_issue(http, github_env, run):
    http.route(
        "GET /repos/example-org/example-saas/issues/12",
        rest_issue(12, body="spec", labels=("area:api", IGNORED)),
    )
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, _err = run("issue", "show", "12")
    assert code == 0, out
    lines = out.splitlines()
    notice = [line for line in lines if line.startswith("design_standards_ignored: ")]
    assert notice == list(builder_github.backlog.design_standards_ignored_notice())
    assert lines.index(notice[0]) < lines.index("> spec"), "the notice comes before the body"


def test_issue_show_prints_no_notice_for_an_unlabelled_issue(http, github_env, run):
    http.route("GET /repos/example-org/example-saas/issues/12", rest_issue(12, body="spec"))
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, _err = run("issue", "show", "12")
    assert code == 0, out
    assert "design_standards_ignored" not in out


def test_board_show_prints_the_design_standards_notice_for_a_labelled_issue(http, github_env, run):
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    http.route(
        "GET /repos/example-org/example-saas/issues/12",
        rest_issue(12, body="spec", labels=(IGNORED,)),
    )
    code, out, _err = run("board", "show", "12")
    assert code == 0, out
    notice = [line for line in out.splitlines() if line.startswith("design_standards_ignored: ")]
    assert notice == list(builder_github.backlog.design_standards_ignored_notice())


def test_board_show_prints_no_notice_for_an_unlabelled_issue(http, github_env, run):
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    http.route("GET /repos/example-org/example-saas/issues/12", rest_issue(12, body="spec"))
    code, out, _err = run("board", "show", "12")
    assert code == 0, out
    assert "design_standards_ignored" not in out


@pytest.mark.parametrize("verb", ["issue", "board"])
@pytest.mark.parametrize("labelled", [True, False])
def test_show_json_carries_a_boolean_and_no_prose_notice(http, github_env, run, verb, labelled):
    """The envelope stays parseable: the notice is for people, the boolean is for scripts. It is an
    added top-level key, so every consumer of the existing keys is unaffected."""
    labels = ("area:api", IGNORED) if labelled else ("area:api",)
    http.route("GET /repos/example-org/example-saas/issues/12", rest_issue(12, labels=labels))
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    _code, out, _err = run(verb, "show", "12", "--json")
    assert parse_json(out)["designStandardsIgnored"] is labelled


def test_issue_comments_are_oldest_first_and_last_k_trims_the_tail(http, github_env, run):
    thread = [
        _comment(1, author="alice", body="first", created="2026-01-01T00:00:00Z"),
        _comment(2, author="bob", body="second", created="2026-01-02T00:00:00Z"),
        _comment(3, author="carol", body="third", created="2026-01-03T00:00:00Z"),
    ]
    http.route("GET /repos/example-org/example-saas/issues/7/comments", thread)
    _code, out, _err = run("issue", "comments", "7")
    assert out.index("first") < out.index("second") < out.index("third")
    assert "per_page=100" in http.of("GET /repos/example-org/example-saas/issues/7/comments")[0][
        "query"
    ]
    _code, out, _err = run("issue", "comments", "7", "--last", "1")
    assert "third" in out and "first" not in out


def test_issue_find_filters_labels_server_side_and_text_client_side(http, github_env, run):
    listing = [
        rest_issue(1, title="alpha widget", body="nothing here"),
        rest_issue(2, title="beta", body="mentions WIDGET in the body"),
        rest_issue(3, title="gamma", body="unrelated"),
        {**rest_issue(4, title="a pull request"), "pull_request": {"url": "x"}},
    ]
    http.route("GET /repos/example-org/example-saas/issues", listing)
    code, out, _err = run("issue", "find", "--label", "area:api", "--text", "widget")
    assert code == 0, out
    query = urllib.parse.unquote_plus(http.of("GET /repos/example-org/example-saas/issues")[0]["query"])
    assert "labels=area:api" in query
    assert "state=open" in query
    assert "per_page=100" in query
    assert "alpha widget" in out and "beta" in out
    assert "gamma" not in out
    assert "a pull request" not in out, "the issues endpoint returns PRs; they are not issues"


def test_issue_find_state_flag_reaches_the_query(http, github_env, run):
    http.route("GET /repos/example-org/example-saas/issues", [])
    run("issue", "find", "--state", "all")
    query = http.of("GET /repos/example-org/example-saas/issues")[0]["query"]
    assert "state=all" in query


# ================================================================================================
# issue comment: the stamp, and the read-back
# ================================================================================================


def test_issue_comment_posts_one_comment_stamped_and_reads_it_back(http, github_env, run):
    http.route("POST /repos/example-org/example-saas/issues/7/comments", _comment(1))
    http.route("GET /repos/example-org/example-saas/issues/comments/1", echo_comment())
    code, out, _err = run("issue", "comment", "7", "--body", "  the note  ")
    assert code == 0, out
    post = http.of("POST /repos/example-org/example-saas/issues/7/comments")[0]
    assert set(post["body"]) == {"body"}, "one comment, and nothing else is written"
    body = post["body"]["body"]
    assert body.startswith("the note"), "the body is trimmed"
    assert "the note\n\n<sub>builder" in body, "the lane stamp follows a blank line"
    assert body.rstrip().endswith("</sub>"), "the stamp is the trailer, not a prefix"
    # NO UNVERIFIED SUCCESS: the created comment is read back before its URL is printed.
    assert http.of("GET /repos/example-org/example-saas/issues/comments/1"), "no read-back"
    assert "https://github.com/example-org/example-saas/issues/7#issuecomment-1" in out


def test_issue_comment_refuses_an_empty_body(http, github_env, run):
    code, _out, err = run("issue", "comment", "7", "--body", "   ")
    assert code == 1
    assert "empty" in err.lower()
    assert not http.calls, "nothing is sent for a body that is only whitespace"


def test_issue_comment_reads_a_body_file(http, github_env, run, tmp_path):
    note = tmp_path / "note.md"
    note.write_text("from a file\n", encoding="utf-8")
    http.route("POST /repos/example-org/example-saas/issues/7/comments", _comment(1))
    http.route("GET /repos/example-org/example-saas/issues/comments/1", echo_comment())
    code, _out, _err = run("issue", "comment", "7", "--body-file", str(note))
    assert code == 0
    assert "from a file" in http.of("POST /repos/example-org/example-saas/issues/7/comments")[0][
        "body"
    ]["body"]


def test_a_comment_that_reads_back_different_is_a_failure(http, github_env, run):
    """The planted defect. A read-back that only had to return 200 would verify nothing, so the
    verification compares what came back with what went out -- and this proves it does."""
    http.route("POST /repos/example-org/example-saas/issues/7/comments", _comment(1))
    http.route(
        "GET /repos/example-org/example-saas/issues/comments/1",
        _comment(1, body="something else entirely"),
    )
    code, _out, err = run("issue", "comment", "7", "--body", "the note")
    assert code == 1
    assert "read back" in err.lower()


def test_a_comment_that_cannot_be_read_back_is_a_failure(http, github_env, run):
    """A 201 is not evidence. The read-back is what says the comment is really there."""
    http.route("POST /repos/example-org/example-saas/issues/7/comments", _comment(1))
    http.fail("GET /repos/example-org/example-saas/issues/comments/1", 404)
    code, _out, err = run("issue", "comment", "7", "--body", "the note")
    assert code == 1
    assert "read" in err.lower()


# ================================================================================================
# debt file
# ================================================================================================


def _created(number: int, *, labels=("tech-debt",)) -> dict:
    return {
        "number": number,
        "title": "The flaky retry loop",
        "body": "b",
        "state": "open",
        "html_url": f"https://github.com/{REPO}/issues/{number}",
        "labels": [{"name": name} for name in labels],
    }


NO_PROJECT_ITEMS = {"data": {"repository": {"issue": {"projectItems": {"nodes": []}}}}}


def test_debt_file_creates_a_labelled_issue_and_nothing_else(http, github_env, run, target):
    http.route("GET /repos/example-org/example-saas/issues", [])
    http.route("POST /repos/example-org/example-saas/issues", _created(99))
    http.route("GET /repos/example-org/example-saas/issues/99", _created(99))
    http.route("POST /graphql", NO_PROJECT_ITEMS)
    code, out, _err = run(
        "debt", "file", "--title", "The flaky retry loop", "--body", "it retries forever",
        "--refs", "12", "--refs", "13",
    )
    assert code == 0, out
    post = http.of("POST /repos/example-org/example-saas/issues")[0]["body"]
    assert post["title"] == "The flaky retry loop"
    assert post["labels"] == ["tech-debt"]
    assert set(post) == {"title", "body", "labels"}, "no assignee, milestone or project"
    assert "it retries forever" in post["body"]
    assert "Origin:" in post["body"]
    assert "<sub>builder" in post["body"]
    assert "Refs #12" in post["body"] and "Refs #13" in post["body"]
    assert "https://github.com/example-org/example-saas/issues/99" in out


def test_debt_file_refuses_an_exact_duplicate_title(http, github_env, run):
    existing = [rest_issue(5, title="The  FLAKY, retry loop!", labels=("tech-debt",))]
    http.route("GET /repos/example-org/example-saas/issues", existing)
    code, _out, err = run("debt", "file", "--title", "The flaky retry loop", "--body", "x")
    assert code == 1
    assert "https://github.com/example-org/example-saas/issues/5" in err
    assert not http.of("POST /repos/example-org/example-saas/issues"), "nothing was created"


def test_debt_file_warns_about_a_near_match_but_proceeds(http, github_env, run):
    existing = [rest_issue(5, title="The flaky retry loop in checkout", labels=("tech-debt",))]
    http.route("GET /repos/example-org/example-saas/issues", existing)
    http.route("POST /repos/example-org/example-saas/issues", _created(99))
    http.route("GET /repos/example-org/example-saas/issues/99", _created(99))
    http.route("POST /graphql", NO_PROJECT_ITEMS)
    code, out, err = run("debt", "file", "--title", "The flaky retry loop", "--body", "x")
    assert code == 0, out
    assert "near" in err.lower()
    assert "issues/5" in err
    assert http.of("POST /repos/example-org/example-saas/issues"), "a near match still proceeds"


def test_debt_file_dedupe_reads_only_the_debt_label(http, github_env, run):
    http.route("GET /repos/example-org/example-saas/issues", [])
    http.route("POST /repos/example-org/example-saas/issues", _created(99))
    http.route("GET /repos/example-org/example-saas/issues/99", _created(99))
    http.route("POST /graphql", NO_PROJECT_ITEMS)
    run("debt", "file", "--title", "New debt", "--body", "x")
    query = urllib.parse.unquote_plus(
        http.of("GET /repos/example-org/example-saas/issues")[0]["query"]
    )
    assert "labels=tech-debt" in query and "state=open" in query


def test_debt_file_fails_loudly_when_the_label_was_silently_dropped(http, github_env, run):
    """A token without issue-write silently drops `labels`, and the label is what the queue reads."""
    http.route("GET /repos/example-org/example-saas/issues", [])
    http.route("POST /repos/example-org/example-saas/issues", _created(99, labels=()))
    http.route("GET /repos/example-org/example-saas/issues/99", _created(99, labels=()))
    code, _out, err = run("debt", "file", "--title", "New debt", "--body", "x")
    assert code == 1
    assert "tech-debt" in err
    assert "issues/99" in err


def test_debt_file_refuses_extra_labels_on_the_read_back(http, github_env, run):
    http.route("GET /repos/example-org/example-saas/issues", [])
    http.route("POST /repos/example-org/example-saas/issues", _created(99))
    http.route(
        "GET /repos/example-org/example-saas/issues/99",
        _created(99, labels=("tech-debt", "priority:high")),
    )
    code, _out, err = run("debt", "file", "--title", "New debt", "--body", "x")
    assert code == 1
    assert "priority:high" in err


def test_debt_file_exits_2_when_automation_put_the_issue_on_the_board(http, github_env, run):
    http.route("GET /repos/example-org/example-saas/issues", [])
    http.route("POST /repos/example-org/example-saas/issues", _created(99))
    http.route("GET /repos/example-org/example-saas/issues/99", _created(99))
    http.route(
        "POST /graphql",
        {
            "data": {
                "repository": {
                    "issue": {
                        "projectItems": {
                            "nodes": [
                                {"project": {"number": PROJECT_NUMBER, "owner": {"login": OWNER}}}
                            ]
                        }
                    }
                }
            }
        },
    )
    code, _out, err = run("debt", "file", "--title", "New debt", "--body", "x")
    assert code == 2
    assert "https://github.com/example-org/example-saas/issues/99" in err
    assert "automation" in err.lower()
    body = http.graphql_bodies()[0]
    assert "projectItems" in body["query"]
    assert body["variables"] == {"owner": OWNER, "name": "example-saas", "number": 99}


def test_debt_file_ignores_a_different_project(http, github_env, run):
    http.route("GET /repos/example-org/example-saas/issues", [])
    http.route("POST /repos/example-org/example-saas/issues", _created(99))
    http.route("GET /repos/example-org/example-saas/issues/99", _created(99))
    http.route(
        "POST /graphql",
        {
            "data": {
                "repository": {
                    "issue": {
                        "projectItems": {
                            "nodes": [{"project": {"number": 77, "owner": {"login": OWNER}}}]
                        }
                    }
                }
            }
        },
    )
    code, _out, _err = run("debt", "file", "--title", "New debt", "--body", "x")
    assert code == 0


def test_debt_file_json(http, github_env, run):
    http.route("GET /repos/example-org/example-saas/issues", [])
    http.route("POST /repos/example-org/example-saas/issues", _created(99))
    http.route("GET /repos/example-org/example-saas/issues/99", _created(99))
    http.route("POST /graphql", NO_PROJECT_ITEMS)
    _code, out, _err = run("debt", "file", "--title", "New debt", "--body", "x", "--json")
    payload = parse_json(out)
    assert payload["verb"] == "debt file"
    assert payload["number"] == 99
    assert payload["labels"] == ["tech-debt"]


# ================================================================================================
# issue close: the ONE issue-state write, and only for verified-complete work
# ================================================================================================

ISSUE_PATH = "/repos/example-org/example-saas/issues/7"
CLOSE_AC_BODY = """Some context that is not a criterion.

## Acceptance criteria

- [ ] The digest goes out every morning
- [x] Failures retry twice before alerting

## Notes

- not a criterion either
"""


def _merged_pr(number: int = 41, *, merged: bool = True) -> dict:
    return {
        "number": number,
        "state": "closed" if merged else "open",
        "merged": merged,
        "title": "Ship the digest",
        "body": "Closes #7",
        "html_url": f"https://github.com/{REPO}/pull/{number}",
    }


def _route_close(http, *, body=CLOSE_AC_BODY, after_state="closed", reason="completed", pr=None):
    """The happy path's routes: the issue (open, then as read back), the PR, the comment, the close."""
    before = rest_issue(7, body=body)
    after = {**rest_issue(7, body=body, state=after_state), "state_reason": reason}
    http.route(f"GET {ISSUE_PATH}", before)  # the verification read
    http.route(f"GET {ISSUE_PATH}", before)  # the re-read just before the close
    http.route(f"GET {ISSUE_PATH}", after)
    http.route("GET /repos/example-org/example-saas/pulls/41", pr or _merged_pr())
    http.route(f"POST {ISSUE_PATH}/comments", _comment(1))
    http.route("GET /repos/example-org/example-saas/issues/comments/1", echo_comment())
    http.route(f"PATCH {ISSUE_PATH}", after)


CLOSE_ARGS = (
    "issue", "close", "7", "--pr", "41",
    "--evidence", "1=test_digest_schedule passes; staging sent one at 06:00",
    "--evidence", "2=test_retry_then_alert passes",
)


def _writes(http) -> list[dict]:
    return [call for call in http.calls if call["method"] != "GET"]


def test_issue_close_comments_the_evidence_then_closes_completed_and_reads_back(
    http, github_env, run
):
    _route_close(http)
    code, out, err = run(*CLOSE_ARGS)
    assert code == 0, (out, err)
    comment = http.of(f"POST {ISSUE_PATH}/comments")[0]["body"]["body"]
    assert "#41" in comment
    assert "The digest goes out every morning" in comment
    assert "test_digest_schedule passes; staging sent one at 06:00" in comment
    assert "Failures retry twice before alerting" in comment
    assert "test_retry_then_alert passes" in comment
    assert "<sub>builder" in comment, "the verification comment carries the lane stamp"
    patch = http.of(f"PATCH {ISSUE_PATH}")
    assert len(patch) == 1
    assert patch[0]["body"] == {"state": "closed", "state_reason": "completed"}, (
        "closing writes the state and nothing else -- no label, assignee or milestone"
    )
    # The comment lands BEFORE the close, so a closed issue always carries its evidence.
    methods = [call["method"] + " " + call["path"] for call in _writes(http)]
    assert methods == [f"POST {ISSUE_PATH}/comments", f"PATCH {ISSUE_PATH}"]
    # NO UNVERIFIED SUCCESS: the issue is read back after the PATCH.
    last_get = max(i for i, c in enumerate(http.calls) if c["method"] == "GET" and c["path"] == ISSUE_PATH)
    assert last_get > http.calls.index(http.of(f"PATCH {ISSUE_PATH}")[0])
    assert "https://github.com/example-org/example-saas/issues/7" in out


def test_issue_close_never_touches_the_board(http, github_env, run):
    """The board is moved by a separate process, never by this verb: not one GraphQL call."""
    _route_close(http)
    code, _out, _err = run(*CLOSE_ARGS)
    assert code == 0
    assert not http.of("POST /graphql"), "issue close must not read or write the project board"
    assert all("/projects" not in call["path"] for call in http.calls)


def test_issue_close_json(http, github_env, run):
    _route_close(http)
    code, out, _err = run(*CLOSE_ARGS, "--json")
    assert code == 0
    payload = parse_json(out)
    assert payload["verb"] == "issue close"
    assert payload["number"] == 7
    assert payload["state"] == "closed"
    assert payload["stateReason"] == "completed"
    assert payload["prs"] == [41]
    assert payload["criteria"] == 2
    assert payload["commentUrl"].endswith("#issuecomment-1")
    assert payload["verified"] is True


@pytest.mark.parametrize(
    "body",
    [
        "No criteria in here at all.",
        "## Acceptance criteria\n\nPlease make it good.\n",
        "## Acceptance criteria\n\n```\n- inside a fence\n```\n",
    ],
)
def test_issue_close_refuses_an_issue_with_no_acceptance_criteria(http, github_env, run, body):
    http.route(f"GET {ISSUE_PATH}", rest_issue(7, body=body))
    code, _out, err = run("issue", "close", "7", "--pr", "41")
    assert code == 1
    assert "acceptance criteria" in err.lower()
    assert "--evidence '1=...'" in err, "the refusal says how to state inferred criteria"
    assert not _writes(http)


INFERRED_ARGS = (
    "issue", "close", "7", "--pr", "41",
    "--evidence", "1=the rule reads generated dates; 20 checks pass on main",
    "--evidence", "2=a gate phase runs it; test:pr lists it",
)


def test_issue_close_with_no_heading_closes_on_inferred_criteria_stated_with_evidence(http, github_env, run):
    _route_close(http, body="Some context.\n\n- not a criterion\n")
    code, out, err = run(*INFERRED_ARGS)
    assert code == 0, (out, err)
    comment = http.of(f"POST {ISSUE_PATH}/comments")[0]["body"]["body"]
    assert "Inferred acceptance criteria (no heading on the card; delivery rule 4)" in comment
    assert "- [x] 1. the rule reads generated dates; 20 checks pass on main" in comment
    assert "- [x] 2. a gate phase runs it; test:pr lists it" in comment
    assert http.of(f"PATCH {ISSUE_PATH}")[0]["body"] == {"state": "closed", "state_reason": "completed"}


@pytest.mark.parametrize("evidence", [("2=only the second",), ("1=a", "3=c")])
def test_issue_close_refuses_inferred_criteria_numbered_with_a_gap(http, github_env, run, evidence):
    http.route(f"GET {ISSUE_PATH}", rest_issue(7, body="No heading here."))
    args = ["issue", "close", "7", "--pr", "41"]
    for value in evidence:
        args += ["--evidence", value]
    code, _out, err = run(*args)
    assert code == 1
    assert "no gap" in err
    assert not _writes(http)


def test_issue_close_with_a_heading_still_needs_evidence_for_each_listed_criterion(http, github_env, run):
    _route_close(http)
    code, _out, err = run("issue", "close", "7", "--pr", "41", "--evidence", "1=done and tested")
    assert code == 1
    assert "Failures retry twice before alerting" in err
    assert not _writes(http)


@pytest.mark.parametrize(
    "body",
    [
        "## Proposed acceptance criteria\n- A\n- B\n",
        "### 3. Acceptance criteria\n- A\n",
        "> **Done when**\n> - A\n",
        "### Done when\n\nNothing is listed here.\n",
    ],
)
def test_issue_close_never_infers_for_a_card_that_names_a_criteria_section(http, github_env, run, body):
    http.route(f"GET {ISSUE_PATH}", rest_issue(7, body=body))
    code, _out, err = run(*INFERRED_ARGS)
    assert code == 1
    assert "acceptance criteria" in err.lower()
    assert not _writes(http)


@pytest.mark.parametrize("value", ["1=done", "1=deferred to #12; not met", "1=CSV export; not implemented"])
def test_issue_close_inferred_criteria_still_face_the_evidence_checks(http, github_env, run, value):
    http.route(f"GET {ISSUE_PATH}", rest_issue(7, body="No heading here."))
    code, _out, _err = run("issue", "close", "7", "--pr", "41", "--evidence", value)
    assert code == 1
    assert not _writes(http)


def test_issue_close_inferred_refuses_a_body_edited_while_verifying(http, github_env, run):
    before = rest_issue(7, body="Export CSV")
    edited = rest_issue(7, body="Export CSV and PDF")
    http.route(f"GET {ISSUE_PATH}", before)
    http.route(f"GET {ISSUE_PATH}", edited)
    http.route("GET /repos/example-org/example-saas/pulls/41", _merged_pr())
    http.route(f"POST {ISSUE_PATH}/comments", _comment(1))
    http.route("GET /repos/example-org/example-saas/issues/comments/1", echo_comment())
    code, _out, err = run(*INFERRED_ARGS)
    assert code == 1
    assert "changed while it was being verified" in err
    assert not http.of(f"PATCH {ISSUE_PATH}")


def test_issue_close_json_reports_inferred(http, github_env, run):
    _route_close(http, body="No heading here.")
    code, out, _err = run(*INFERRED_ARGS, "--json")
    assert code == 0
    assert parse_json(out)["inferred"] is True


def test_issue_close_with_an_empty_heading_does_not_take_inferred_criteria(http, github_env, run):
    http.route(f"GET {ISSUE_PATH}", rest_issue(7, body="## Acceptance criteria\n\nPlease make it good.\n"))
    code, _out, err = run(*INFERRED_ARGS)
    assert code == 1
    assert "acceptance criteria" in err.lower()
    assert not _writes(http)


def test_issue_close_refuses_when_a_criterion_has_no_evidence(http, github_env, run):
    _route_close(http)
    code, _out, err = run("issue", "close", "7", "--pr", "41", "--evidence", "1=done and tested")
    assert code == 1
    assert "2" in err and "Failures retry twice before alerting" in err, "names what is missing"
    assert not _writes(http)


@pytest.mark.parametrize(
    "evidence, needle",
    [
        (("1=a", "2=b", "3=c"), "3"),  # no third criterion
        (("1=a", "1=again", "2=b"), "more than once"),
        (("1=a", "2=   "), "2"),  # blank evidence is no evidence
    ],
)
def test_issue_close_refuses_evidence_that_does_not_map_one_to_one(
    http, github_env, run, evidence, needle
):
    _route_close(http)
    argv = ["issue", "close", "7", "--pr", "41"]
    for value in evidence:
        argv += ["--evidence", value]
    code, _out, err = run(*argv)
    assert code == 1
    assert needle in err
    assert not _writes(http)


@pytest.mark.parametrize(
    "value",
    ["DEFERRED: next sprint", "partial - retries done", "N/A", "out of scope for this PR", "TODO"],
)
def test_issue_close_refuses_evidence_that_admits_the_criterion_is_not_met(
    http, github_env, run, value
):
    """The tripwire for the closure RCA: an unmet criterion reframed as a deferral is not evidence."""
    _route_close(http)
    code, _out, err = run(
        "issue", "close", "7", "--pr", "41", "--evidence", "1=test_digest passes", "--evidence", f"2={value}"
    )
    assert code == 1
    assert "not met" in err.lower()
    assert not _writes(http)


@pytest.mark.parametrize("value", ["1", "x=foo", "=foo", "0=foo"])
def test_issue_close_refuses_malformed_evidence_before_any_request(http, github_env, run, value):
    code, _out, err = run("issue", "close", "7", "--pr", "41", "--evidence", value)
    assert code == 1
    assert "--evidence" in err
    assert not http.calls


def test_issue_close_requires_a_pr(http, github_env, run):
    code, _out, err = run("issue", "close", "7", "--evidence", "1=a")
    assert code == 1
    assert "--pr" in err
    assert not http.calls


def test_issue_close_refuses_a_pr_that_is_not_merged(http, github_env, run):
    _route_close(http, pr=_merged_pr(merged=False))
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "#41" in err and "merged" in err.lower()
    assert not _writes(http)


def test_issue_close_refuses_an_issue_that_is_already_closed(http, github_env, run):
    http.route(f"GET {ISSUE_PATH}", rest_issue(7, body=CLOSE_AC_BODY, state="closed"))
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "already closed" in err.lower()
    assert not _writes(http)


def test_issue_close_refuses_a_pull_request_number(http, github_env, run):
    http.route(
        f"GET {ISSUE_PATH}",
        {**rest_issue(7, body=CLOSE_AC_BODY), "pull_request": {"url": "x"}},
    )
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "pull request" in err.lower()
    assert not _writes(http)


def test_issue_close_that_reads_back_open_is_a_failure(http, github_env, run):
    """The planted defect: GitHub said 200 to the PATCH but the issue is still open."""
    _route_close(http, after_state="open", reason=None)
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "read" in err.lower() and "open" in err.lower()


def test_issue_close_that_reads_back_not_planned_is_a_failure(http, github_env, run):
    _route_close(http, reason="not_planned")
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "not_planned" in err


# --- the criteria reader ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "body, expected",
    [
        (CLOSE_AC_BODY, ["The digest goes out every morning", "Failures retry twice before alerting"]),
        ("**Acceptance Criteria:**\n1. one\n2) two\n\nTrailing prose.\n", ["one", "two"]),
        ("Acceptance criteria:\n* [X] ticked\n+ plain\n", ["ticked", "plain"]),
        ("### ACCEPTANCE CRITERIA ###\n- top\n  - nested detail\n- next\n", ["top", "next"]),
        ("## Acceptance criteria\n- a\n```\n- fenced\n```\n- b\n### Out of scope\n- c\n", ["a", "b"]),
        ("## Acceptance criterion\n- only one\n", ["only one"]),
        ("## Acceptance criteria\n- a\n\n## Acceptance criteria (perf)\n- b\n", ["a", "b"]),
        ("## Criteria for acceptance\n- not matched\n", []),
        # "Done when" is the same statement of done, in every heading shape the criteria reader knows.
        ("### Done when\n\n* a\n* b\n", ["a", "b"]),
        ("## DONE WHEN\n- a\n", ["a"]),
        ("**Done when:**\n- a\n- b\n\nOrigin:\n<sub>builder</sub>\n", ["a", "b"]),
        ("Done when:\n- [ ] one\n- [x] two\n", ["one", "two"]),
        ("Done when\n---------\n- a\n\nOut of scope\n---\n- nope\n", ["a"]),
        ("Done when\n===\n1. a\n2. b\n", ["a", "b"]),
        ("## Done when (perf)\n- a\n", ["a"]),
        # Near misses and ended sections do not match.
        ("**Done once:**\n- not matched\n", []),
        ("## Criteria for acceptance\n- not matched\n## Done\n- nor this\n", []),
        ("### Done when\n- a\n\n## Notes\n- not a criterion\n", ["a"]),
        ("## Notes\n- x\n\n### Done when\n\nNothing is listed here yet.\n\n## Notes\n- y\n", []),
    ],
)
def test_acceptance_criteria_reads_top_level_items_under_the_heading(body, expected):
    assert builder_github.acceptance_criteria(body) == expected


# The shape the owners' issue tooling files (synthetic text: `### Done when` over a `*` list).
OWNER_FILED_BODY = (
    "### What to change\n\nPerform a security review.\n\n"
    "### Done when\n\n"
    "* Review of security posture of the example-saas application has been performed with documentation "
    "of the review attached to this case.\n"
)


def test_acceptance_criteria_reads_the_done_when_list_of_an_owner_filed_card():
    assert builder_github.acceptance_criteria(OWNER_FILED_BODY) == [
        "Review of security posture of the example-saas application has been performed with documentation "
        "of the review attached to this case."
    ]


def test_issue_close_closes_an_owner_filed_card_shape_against_its_one_done_when_item(http, github_env, run):
    _route_close(http, body=OWNER_FILED_BODY)
    code, out, err = run("issue", "close", "7", "--pr", "41", "--evidence",
                         "1=docs/security-review.md attached to the card")
    assert code == 0, (out, err)
    assert [c["method"] for c in _writes(http)] == ["POST", "PATCH"]


def test_acceptance_criteria_reads_both_sections_in_order_when_a_body_has_both():
    body = (
        "## Acceptance criteria\n- a\n- b\n\n"
        "## Context\nprose\n\n"
        "### Done when\n- c\n\n"
        "## Acceptance criteria (perf)\n- d\n"
    )
    assert builder_github.acceptance_criteria(body) == ["a", "b", "c", "d"]


def test_issue_close_demands_evidence_for_both_sections_when_a_body_has_both(http, github_env, run):
    body = "## Acceptance criteria\n- a\n\n### Done when\n- b\n"
    _route_close(http, body=body)
    code, _out, err = run("issue", "close", "7", "--pr", "41", "--evidence", "1=test_a passes")
    assert code == 1
    assert "2" in err and "b" in err, "the Done when item is demanded, not skipped"
    assert not _writes(http)


@pytest.mark.parametrize(
    "body, expected",
    [
        # The reported case: a deeper matching heading inside an open section is a sub-heading of it,
        # so the sibling sub-heading after it can no longer close the section and drop `c`.
        ("## Acceptance criteria\n- a\n### Done when\n- b\n### Rollout\n- c\n## Notes\n- d\n",
         ["a", "b", "c"]),
        ("## Done when\n- a\n### Acceptance criteria\n- b\n### Rollout\n- c\n## Notes\n- d\n",
         ["a", "b", "c"]),
        # The same shrinkage exists today for the original heading, with no Done when involved.
        ("## Acceptance criteria\n- a\n### Acceptance criteria (perf)\n- b\n### Rollout\n- c\n",
         ["a", "b", "c"]),
        ("## Acceptance criteria\n- a\n**Done when:**\n- b\n**Rollout**\n- c\n", ["a", "b", "c"]),
        # A matching heading at the same or a shallower level still opens a section, as before.
        ("### Acceptance criteria\n- a\n### Done when\n- b\n### Rollout\n- not c\n", ["a", "b"]),
        ("### Acceptance criteria\n- a\n## Done when\n- b\n### Rollout\n- c\n## Notes\n- not d\n",
         ["a", "b", "c"]),
        ("Done when:\n- a\nAcceptance criteria:\n- b\nOther:\n- not c\n", ["a", "b"]),
        # A deeper matching heading under an `Out of scope` sub-heading is read: more, never less.
        ("## Acceptance criteria\n- a\n### Out of scope\n- x\n#### Done when\n- b\n", ["a", "b"]),
    ],
)
def test_a_deeper_matching_heading_never_shrinks_the_criteria(body, expected):
    assert builder_github.acceptance_criteria(body) == expected


def test_the_heading_set_is_fixed_in_code_and_not_a_knob():
    import inspect

    assert builder_github.AC_HEADINGS == ("acceptance criteri", "done when")
    assert list(inspect.signature(builder_github.acceptance_criteria).parameters) == ["body"]


@pytest.mark.parametrize(
    "body",
    [
        "**Done when:**\n\nNothing is listed here.\n",
        "### Done when\n\n```\n- inside a fence\n```\n",
        "**Done once:**\n- a\n",
        "## Criteria for acceptance\n- a\n",
        "## Notes\n- a\n",
    ],
)
def test_issue_close_refusal_names_both_headings(http, github_env, run, body):
    http.route(f"GET {ISSUE_PATH}", rest_issue(7, body=body))
    code, _out, err = run("issue", "close", "7", "--pr", "41")
    assert code == 1
    assert "`Acceptance criteria`" in err and "`Done when`" in err
    assert not _writes(http)



# --- review regressions: every input here once closed an issue with a criterion unread --------


@pytest.mark.parametrize(
    "body, expected",
    [
        ("## Acceptance criteria\n- general\n### Performance\n- p95 < 100ms\n", ["general", "p95 < 100ms"]),
        ("## Acceptance criteria\n- general\n**Performance**\n- p95 < 100ms\n", ["general", "p95 < 100ms"]),
        ("## Acceptance criteria\n- a\n**Note:** run with **--strict**\n- b\n", ["a", "b"]),
        ("## Acceptance criteria\n- a\n<!--\n### Template hint\n- hint\n-->\n- b\n", ["a", "b"]),
        ("## Acceptance criteria\n- a\n# of retries capped at 3\n- b\n", ["a"]),  # ATX h1 is a peer: ends it
        ("## Acceptance criteria\n- a\n### Out of scope\n- x\n### Security\n- s\n", ["a", "s"]),
        ("## Acceptance criteria\n- a, e.g.\n  ````md\n  ```\n  ````\n- b\n", ["a, e.g.", "b"]),
        ("## Acceptance criteria\n- a\n~~~\n```\n~~~\n- b\n", ["a", "b"]),
        ("## Acceptance criteria\n- A\n\n~~~~text\n~~~\n~~~~\n\n- B\n", ["A", "B"]),
        ("## Acceptance criteria\n- A\n - B\n", ["A", "B"]),
        ("## Acceptance criteria\n- Security\n  - [ ] Reject anonymous writes\n  - detail\n",
         ["Security", "Reject anonymous writes"]),
        ("Acceptance criteria\n-------------------\n- B\n\n## Acceptance criteria (perf)\n- A\n", ["B", "A"]),
        ("Acceptance criteria\n===\n- one\n\nOut of scope\n---\n- nope\n", ["one"]),
        ("## Acceptance criteria\n- a\n- - -\n- b\n", ["a", "b"]),
        ("## Acceptance criteria\r\n- a\r\n- b\r\n", ["a", "b"]),
    ],
)
def test_acceptance_criteria_errs_toward_reading_too_much(body, expected):
    assert builder_github.acceptance_criteria(body) == expected


@pytest.mark.parametrize(
    "value",
    [
        "Implemented deferred execution; test_deferred_jobs passes",
        "Verified no records are partially committed; test_atomic_write passes",
        "Partial refunds computed per line item: test_partial_refund passes",
        "Pending jobs are drained before exit (test_drain)",
        "N/A cells render as '-' in test_table_render",
        "Unsupported verbs return 501 Not Implemented (test_verbs)",
    ],
)
def test_issue_close_accepts_honest_evidence_that_uses_verdict_words_as_prose(
    http, github_env, run, value
):
    _route_close(http)
    code, out, err = run("issue", "close", "7", "--pr", "41", "--evidence", "1=test_digest passes",
                         "--evidence", f"2={value}")
    assert code == 0, (out, err)


@pytest.mark.parametrize("value", ["Unmet; tracked in #123", "moved to #456", "fixed, then deferred to #12",
                                   "not applicable here", "descoped"])
def test_issue_close_refuses_more_spellings_of_unmet(http, github_env, run, value):
    _route_close(http)
    code, _out, err = run("issue", "close", "7", "--pr", "41", "--evidence", "1=test_digest passes",
                          "--evidence", f"2={value}")
    assert code == 1
    assert "not met" in err.lower()
    assert not _writes(http)


@pytest.mark.parametrize("value", ["done", ".", "verified", "Passes!"])
def test_issue_close_refuses_a_verdict_in_place_of_evidence(http, github_env, run, value):
    _route_close(http)
    code, _out, err = run("issue", "close", "7", "--pr", "41", "--evidence", "1=test_digest passes",
                          "--evidence", f"2={value}")
    assert code == 1
    assert "verdict, not evidence" in err
    assert not _writes(http)


def test_issue_close_refuses_a_merged_pr_that_does_not_name_the_issue(http, github_env, run):
    _route_close(http, pr={**_merged_pr(), "body": "Closes #70 and #17"})
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "never mentions issue #7" in err
    assert not _writes(http)


def test_issue_close_accepts_a_pr_that_names_the_issue_by_url(http, github_env, run):
    _route_close(http, pr={**_merged_pr(), "body": f"Refs https://github.com/{REPO}/issues/7"})
    code, out, err = run(*CLOSE_ARGS)
    assert code == 0, (out, err)


def test_issue_close_refuses_when_criteria_change_before_the_close(http, github_env, run):
    """A criterion added while the lane verified: the close does not happen."""
    _route_close(http)
    http.routes[f"GET {ISSUE_PATH}"][1] = (
        rest_issue(7, body=CLOSE_AC_BODY.replace("\n\n## Notes", "\n- [ ] A third thing\n\n## Notes")),
        {},
    )
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "changed while it was being verified" in err
    assert not http.of(f"PATCH {ISSUE_PATH}"), "the issue must not be closed"


def test_issue_close_reports_criteria_that_changed_during_the_close(http, github_env, run):
    after = {**rest_issue(7, body=CLOSE_AC_BODY + "## Acceptance criteria (more)\n- extra\n", state="closed"),
             "state_reason": "completed"}
    _route_close(http)
    http.routes[f"GET {ISSUE_PATH}"][2] = (after, {})
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "changed during the close" in err


def test_issue_close_reads_the_state_back_when_the_close_request_fails(http, github_env, run):
    _route_close(http)
    http.routes[f"GET {ISSUE_PATH}"][2] = (rest_issue(7, body=CLOSE_AC_BODY), {})
    http.fail(f"PATCH {ISSUE_PATH}", 502)
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "close request failed" in err and "now reads as open" in err


@pytest.mark.parametrize(
    "argv",
    [
        ("issue", "comment", "7", "--body", "x", "--pr", "41"),
        ("issue", "show", "7", "--evidence", "1=x"),
        ("issue", "close", "7", "--pr", "41", "--evidence", "1=x", "--body", "note"),
    ],
)
def test_issue_flags_that_the_action_would_ignore_are_refused(http, github_env, run, argv):
    code, _out, err = run(*argv)
    assert code == 1
    assert "belong to" in err
    assert not http.calls


def test_issue_show_numbers_the_criteria_the_way_close_counts_them(http, github_env, run):
    http.route(f"GET {ISSUE_PATH}", rest_issue(7, body=CLOSE_AC_BODY))
    http.route("POST /graphql", org_board([card(7, "Do the thing")]))
    code, out, _err = run("issue", "show", "7")
    assert code == 0
    assert "  1. The digest goes out every morning" in out.splitlines()
    assert "  2. Failures retry twice before alerting" in out.splitlines()
    _code, out, _err = run("issue", "show", "7", "--json")
    assert parse_json(out)["acceptanceCriteria"] == [
        "The digest goes out every morning",
        "Failures retry twice before alerting",
    ]


# ================================================================================================
# config, credentials, and transport posture
# ================================================================================================


def test_every_verb_refuses_without_a_builder_github_block(run_cli, tmp_path):
    """No traceback, exit 1, and a message naming the block to add -- through the REAL CLI."""
    root = tmp_path / "plain"
    root.mkdir()
    cfg = lean_cfg()
    cfg.pop("builderGithub")
    (root / ".tautline.json").write_text(json.dumps(cfg), encoding="utf-8")
    for argv in (
        ["board", "list"],
        ["board", "fields"],
        ["issue", "find"],
        ["debt", "file", "--title", "t", "--body", "b"],
    ):
        result = run_cli(*argv, "--target", str(root))
        assert result.returncode == 1, (argv, result.stdout, result.stderr)
        assert "Traceback" not in result.stderr, argv
        assert "builderGithub" in result.stderr, argv


def test_a_missing_config_refuses_without_a_traceback(run_cli, tmp_path):
    root = tmp_path / "bare"
    root.mkdir()
    result = run_cli("board", "list", "--target", str(root))
    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "tautline init" in result.stderr


def test_no_token_refuses_and_names_the_environment_variables(http, run, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    code, _out, err = run("board", "list")
    assert code == 1
    assert "GITHUB_TOKEN" in err and "GH_TOKEN" in err
    assert not http.calls


def test_the_gh_cli_is_the_last_credential_seam(http, run, monkeypatch):
    """`_token()` is the ONE seam a sibling lane's App-minting hop replaces."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setattr(backlog, "_gh_auth_token", lambda: "gho_FROM_THE_GH_CLI")
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, _out, _err = run("board", "list")
    assert code == 0
    assert http.calls[0]["headers"]["Authorization"] == "Bearer gho_FROM_THE_GH_CLI"


# ================================================================================================
# the App identity, at the same socket boundary
# ================================================================================================
#
# `_token()` is a THREE-step seam: environment, then the builder GitHub App, then `gh auth token`.
# These tests assert the middle step from the only place that can prove it -- the `Authorization`
# header the verbs actually put on the wire -- because the whole point of the App is that the write
# lands as the BOT. A test that asserted `builder.github_token()` returned a string would pass
# equally well if the verbs then ignored it.
#
# Only the MINT is faked. The precedence, the config threading and the header construction are all
# the real code paths.

APP_TOKEN = "ghs_NOT_A_REAL_APP_TOKEN_0123456789"
APP_ID = "123456"
INSTALLATION_ID = 42


@pytest.fixture
def app_env(monkeypatch, tmp_path):
    """A machine with the builder App configured and NO operator token exported.

    Returns the list the fake mint records its arguments in, so a test can assert not merely that
    an App token was sent but that the App was asked for the right installation.
    """
    from tautline_methodology import builder_token

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    key = tmp_path / "app-key.pem"
    key.write_text("-----BEGIN RSA PRIVATE KEY-----\nnot-a-key\n-----END RSA PRIVATE KEY-----\n")
    monkeypatch.setenv(builder_token.APP_ID_ENV, APP_ID)
    monkeypatch.setenv(builder_token.APP_KEY_ENV, str(key))
    monkeypatch.setenv(builder_token.INSTALLATION_ID_ENV, str(INSTALLATION_ID))

    mints: list[tuple] = []

    def _mint(app_id, key_path, installation_id):
        mints.append((app_id, Path(key_path).name, installation_id))
        return builder_token.MintedToken(
            token=Secret(APP_TOKEN),
            expires_at="2026-09-05T12:00:00Z",
            installation_id=installation_id,
            app_id=app_id,
            permissions={"issues": "write", "contents": "write"},
        )

    monkeypatch.setattr(builder_token, "mint_and_cache", _mint)
    return mints


def test_the_verbs_send_the_app_minted_token_when_no_operator_token_is_exported(
    http, app_env, run
):
    """THE POINT OF THE IDENTITY LAYER. A lane with the App configured acts as the bot without
    anyone exporting GH_TOKEN into a process that also runs a test suite and a shell."""
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, _err = run("board", "list")
    assert code == 0, out
    assert http.calls[0]["headers"]["Authorization"] == f"Bearer {APP_TOKEN}"
    assert app_env == [(APP_ID, "app-key.pem", INSTALLATION_ID)]


def test_the_app_token_is_used_for_a_write_not_only_a_read(http, app_env, run):
    """The read is the cheap case. The comment is where authorship is visible on a human's issue,
    so the write path is asserted separately rather than assumed to share the header."""
    http.route("POST /repos/example-org/example-saas/issues/7/comments", _comment(1))
    http.route("GET /repos/example-org/example-saas/issues/comments/1", echo_comment())
    code, out, _err = run("issue", "comment", "7", "--body", "progress")
    assert code == 0, out
    for call in http.calls:
        assert call["headers"]["Authorization"] == f"Bearer {APP_TOKEN}"


def test_an_exported_token_beats_the_app_and_the_app_is_never_consulted(http, app_env, run,
                                                                       monkeypatch):
    """A person who exported GH_TOKEN answered this question deliberately, and an App that
    second-guessed them would be a surprise on the machine least expecting one -- the operator's.

    `app_env` is still in force, so this also proves the environment check SHORT-CIRCUITS: an empty
    `mints` list is the assertion that the App was never even asked.
    """
    monkeypatch.setenv("GITHUB_TOKEN", GH_TOKEN)
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, _err = run("board", "list")
    assert code == 0, out
    assert http.calls[0]["headers"]["Authorization"] == f"Bearer {GH_TOKEN}"
    assert app_env == []


def test_the_app_discovers_its_installation_from_the_lean_configs_repo_owner(
    http, app_env, run, monkeypatch
):
    """The wiring test. `_Client` carries the RAW lean config, not the parsed `BoardConfig`,
    precisely because the App needs `project.repo` to find its installation -- so a client built
    without it would refuse on every machine that had not pinned the installation id by hand."""
    from tautline_methodology import builder_token

    monkeypatch.delenv(builder_token.INSTALLATION_ID_ENV, raising=False)
    seen: list[str] = []

    def _discover(app_id, key_path, owner):
        seen.append(owner)
        return 77

    monkeypatch.setattr(builder_token, "discover_installation_id", _discover)
    http.route("POST /graphql", org_board([card(12, "Do the thing")]))
    code, out, _err = run("board", "list")
    assert code == 0, out
    assert seen == [OWNER]
    assert app_env == [(APP_ID, "app-key.pem", 77)]
    assert http.calls[0]["headers"]["Authorization"] == f"Bearer {APP_TOKEN}"


def test_a_configured_app_that_cannot_mint_refuses_instead_of_falling_back_to_the_humans_gh(
    http, app_env, run, monkeypatch
):
    """The most important negative in this section.

    Falling through to `gh auth token` here would make the lane quietly write to the board under
    the OPERATOR's name -- the single outcome the App exists to prevent -- and it would do so on
    exactly the days something is already wrong (a revoked installation, a moved key). So a
    configured-but-broken App is a refusal, exit 1, no request made, and the message says why the
    fallback was not taken.
    """
    from tautline_methodology import builder_token

    monkeypatch.setattr(backlog, "_gh_auth_token", lambda: "gho_THE_OPERATORS_OWN_TOKEN")

    def _explode(app_id, key_path, installation_id):
        raise builder_token.BuilderTokenError("the installation was suspended")

    monkeypatch.setattr(builder_token, "mint_and_cache", _explode)
    code, out, err = run("board", "list")
    assert code == 1, out
    assert "builder_error:" in err
    assert "the installation was suspended" in err
    assert "under YOUR name" in err
    assert "Traceback" not in out + err
    assert not http.calls


@pytest.mark.parametrize("value", ["0", "-1", "-100"])
def test_issue_comments_last_refuses_a_count_below_one(run_cli, target, value):
    """`--last 0` asked for "the last nothing" and got the WHOLE thread: `comments[-0:]` is
    `comments[0:]`, which is every comment. `--last -1` quietly drops the last one. Both are the
    same class of bug -- a slice reading a number the caller did not mean -- and neither is
    something a caller can see went wrong, because the output looks like a comment thread either
    way. argparse rejects the value before any of that, which is where the check belongs."""
    result = run_cli("issue", "comments", "7", "--last", value, "--target", str(target))
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
    assert "--last" in result.stderr


def test_a_refusal_keeps_stdout_a_data_channel(http, github_env, run):
    """`builder_error:` went to STDOUT, which is the channel a caller parses.

    Without `--json`, a caller doing `tautline board list > board.txt` got the prose refusal in
    the file and an empty terminal -- the one place a person is looking. With `--json`, the
    envelope promise was broken outright: the consumer got a line of prose where JSON was
    promised, and `json.loads` raised something with nothing to do with the actual failure.

    Exit codes are unchanged; only the channel is. `--json` gets a parseable `{"error": ...}` on
    stdout AND the prose on stderr, because the two readers are different people.
    """
    http.fail("POST /graphql", 401, {"message": "Bad credentials"})
    code, out, err = run("board", "list")
    assert code == 1
    assert out == "", out
    assert err.startswith("builder_error:"), err

    code, out, err = run("board", "list", "--json")
    assert code == 1
    assert json.loads(out)["error"], out
    assert "builder_error:" in err


def test_a_token_never_reaches_the_output(http, github_env, run):
    http.fail("POST /graphql", 401, {"message": "Bad credentials"})
    code, out, err = run("board", "list")
    assert code == 1
    assert GH_TOKEN not in out + err


def test_the_client_refuses_a_non_github_origin():
    with pytest.raises(builder_github.BuilderGitHubError, match="api.github.com"):
        builder_github._Client(repo=REPO)._assert_github_origin("https://evil.example/graphql")


def test_the_client_refuses_redirects():
    opener = builder_github._Client._build_opener()
    handler = next(
        h for h in opener.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)
    )
    with pytest.raises(builder_github.BuilderGitHubError, match="Authorization header"):
        handler.redirect_request(
            urllib.request.Request("https://api.github.com/x"),
            None,
            302,
            "Found",
            {},
            "https://evil.example/",
        )


def test_remote_text_is_bounded_before_it_is_rendered(http, github_env, run):
    forged = "\x1b[2Kdone" + "x" * 500
    http.route("POST /graphql", org_board([card(12, forged)]))
    _code, out, _err = run("board", "list")
    assert "\x1b" not in out
    assert "x" * 300 not in out


# ================================================================================================
# the lean validator accepts the block
# ================================================================================================


def test_validate_adapter_accepts_a_builder_github_block(run_cli, tmp_path):
    root = tmp_path / "ok"
    root.mkdir()
    path = root / ".tautline.json"
    path.write_text(json.dumps(lean_cfg()), encoding="utf-8")
    result = run_cli("validate-adapter", "--project", str(path))
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_lean_validator_delegates_to_the_builder_contract():
    cfg = lean_cfg()
    cfg["builderGithub"] = {"owner": "example-org"}  # projectNumber missing
    errors = lean.lean_config_errors(cfg)
    assert any("projectNumber" in error for error in errors), errors
    assert not any("unknown property" in error for error in errors), errors
    # DELEGATED, not restated: every error the builder contract reports is reported here verbatim,
    # so the two cannot drift into disagreeing about what a usable block is.
    assert set(builder.board_config_errors(cfg)) <= set(errors), errors


def test_a_lean_config_without_the_block_is_still_valid():
    cfg = lean_cfg()
    cfg.pop("builderGithub")
    assert lean.lean_config_errors(cfg) == []


def test_a_verb_that_needs_an_issue_number_says_which_verb(http, github_env, run):
    """`'None' is not an issue number` names nothing an operator can act on."""
    for argv, wanted in (
        (["board", "show"], "tautline board show"),
        (["issue", "show"], "tautline issue show"),
        (["issue", "comments"], "tautline issue comments"),
        (["issue", "comment", "--body", "x"], "tautline issue comment"),
    ):
        code, _out, err = run(*argv)
        assert code == 1, argv
        assert wanted in err, (argv, err)
        assert "None" not in err, argv
    assert not http.calls


# ================================================================================================
# issue close: the design-standards-ignored gate
# ================================================================================================

COMMENTS_PATH = f"{ISSUE_PATH}/comments"
STANDARDS_PR = "https://github.com/Tautlines/tautline-dev/pull/670"
RCA_BODY = (
    "**Root-cause analysis (design-standards-ignored, steps 1-4).** Standard: none existed; "
    "DS-12 is added. Root cause: the standard was missing. Fix in Tautline: " + STANDARDS_PR
)


def _route_labelled_close(http, thread):
    """The close happy path for an issue carrying the label, with `thread` as its comments."""
    labelled = rest_issue(7, body=CLOSE_AC_BODY, labels=("area:api", IGNORED))
    after = {**rest_issue(7, body=CLOSE_AC_BODY, labels=("area:api", IGNORED), state="closed"),
             "state_reason": "completed"}
    http.route(f"GET {ISSUE_PATH}", labelled)
    http.route(f"GET {ISSUE_PATH}", labelled)
    http.route(f"GET {ISSUE_PATH}", after)
    http.route("GET /repos/example-org/example-saas/pulls/41", _merged_pr())
    http.route(f"GET {COMMENTS_PATH}", thread)
    http.route(f"POST {COMMENTS_PATH}", _comment(9))
    http.route("GET /repos/example-org/example-saas/issues/comments/9", echo_comment())
    http.route(f"PATCH {ISSUE_PATH}", after)


def test_issue_close_of_a_labelled_issue_with_no_root_cause_analysis_closes_and_says_so(
    http, github_env, run
):
    """Operator ruling 2026-10-27: delivery never stops for the design-standards process, which
    runs apart from it. A labelled item whose thread holds no analysis still closes; the missing
    record is said on stderr and written into the verification comment, where the standards
    process can find it."""
    _route_labelled_close(http, [_comment(1, body="Bot intake assessment: improvement")])
    code, out, err = run(*CLOSE_ARGS, "--json")
    assert code == 0, (out, err)
    assert "design standards:" in err
    assert "no comment on it is a root-cause analysis" in err
    assert "closed anyway" in err
    assert "tautline standards" in err
    comment = http.of(f"POST {COMMENTS_PATH}")[0]["body"]["body"]
    assert "no root-cause analysis on this item yet" in comment
    assert parse_json(out)["designStandards"] == {"standards": [], "pullRequest": None}
    methods = [call["method"] + " " + call["path"] for call in _writes(http)]
    assert methods == [f"POST {COMMENTS_PATH}", f"PATCH {ISSUE_PATH}"]


def test_issue_close_of_an_analysis_with_no_tautline_pull_request_closes_and_says_so(
    http, github_env, run
):
    """The analysis is on record, the Tautline pull request is not (a patch file or a pushed branch
    is where step 3 stalls when an agent cannot open one). The close goes ahead and records the
    standards named; the missing link is said, not enforced."""
    thread = [
        _comment(1, body="Root-cause analysis: DS-10 was ignored. Patch file: /tmp/tautline.patch "
                         "on branch feat/ds-10, pushed."),
    ]
    _route_labelled_close(http, thread)
    code, out, err = run(*CLOSE_ARGS, "--json")
    assert code == 0, (out, err)
    assert "DS-10" in err
    assert "no Tautline pull request is linked yet" in err
    assert "closed anyway" in err
    comment = http.of(f"POST {COMMENTS_PATH}")[0]["body"]["body"]
    assert "names DS-10" in comment and "no Tautline pull request linked yet" in comment
    assert parse_json(out)["designStandards"] == {"standards": ["DS-10"], "pullRequest": None}
    methods = [call["method"] + " " + call["path"] for call in _writes(http)]
    assert methods == [f"POST {COMMENTS_PATH}", f"PATCH {ISSUE_PATH}"]


def test_issue_close_of_a_root_cause_comment_that_names_no_standard_closes_and_says_so(
    http, github_env, run
):
    _route_labelled_close(http, [_comment(1, body="Root cause: nobody checked. PR " + STANDARDS_PR)])
    code, out, err = run(*CLOSE_ARGS, "--json")
    assert code == 0, (out, err)
    assert "no comment on it is a root-cause analysis" in err
    assert parse_json(out)["designStandards"] == {"standards": [], "pullRequest": None}
    methods = [call["method"] + " " + call["path"] for call in _writes(http)]
    assert methods == [f"POST {COMMENTS_PATH}", f"PATCH {ISSUE_PATH}"]


def test_issue_close_of_a_labelled_issue_records_the_standards_and_the_pull_request(
    http, github_env, run
):
    """The analysis and the PR link may be in different comments (a lane writes the analysis; the
    orchestrator opens the PR later). Both land in the verification comment and the envelope."""
    thread = [
        _comment(1, body="Root-cause analysis: DS-13 and DS-14 were missing; DS-13 is the one "
                         "this screen broke. Patch quoted below."),
        _comment(2, body="Tautline PR opened: " + STANDARDS_PR),
    ]
    _route_labelled_close(http, thread)
    code, out, err = run(*CLOSE_ARGS, "--json")
    assert code == 0, (out, err)
    comment = http.of(f"POST {COMMENTS_PATH}")[0]["body"]["body"]
    assert "DS-13, DS-14" in comment
    assert STANDARDS_PR in comment
    payload = parse_json(out)
    assert payload["designStandards"] == {"standards": ["DS-13", "DS-14"], "pullRequest": STANDARDS_PR}
    methods = [call["method"] + " " + call["path"] for call in _writes(http)]
    assert methods == [f"POST {COMMENTS_PATH}", f"PATCH {ISSUE_PATH}"]


def test_issue_close_of_an_unlabelled_issue_never_reads_the_thread(http, github_env, run):
    """The gate costs an unlabelled close nothing: no comments request, same envelope key set plus
    a null `designStandards`."""
    _route_close(http)
    code, out, _err = run(*CLOSE_ARGS, "--json")
    assert code == 0
    assert not http.of(f"GET {COMMENTS_PATH}")
    assert parse_json(out)["designStandards"] is None
    assert "Design standards" not in http.of(f"POST {ISSUE_PATH}/comments")[0]["body"]["body"]


def test_design_standards_rca_reads_a_thread():
    from tautline_methodology.backlog import design_standards_rca

    empty = design_standards_rca([])
    assert empty == {"analysis": None, "standards": [], "pull_request": None}
    record = design_standards_rca([
        "triage note",
        "Root-cause analysis. DS-12 missing, DS-10 stretched, DS-12 again.",
        "Tautline PR: https://github.com/tautlines/tautline-dev/pull/670 (and a product PR "
        "https://github.com/example-org/example-saas/pull/41)",
    ])
    assert record["standards"] == ["DS-10", "DS-12"], "ids once each, numeric order"
    assert record["pull_request"] == "https://github.com/tautlines/tautline-dev/pull/670"
    # A PR linked BEFORE the analysis (a triage note citing another item's fix) is not this fix.
    early = design_standards_rca([
        "same as https://github.com/tautlines/tautline-dev/pull/660 for #3165",
        "Root cause: DS-14 missing. Patch file attached.",
    ])
    assert early["standards"] == ["DS-14"] and early["pull_request"] is None
    # Spellings people use: "RCA", lower-case ids, http and www.
    loose = design_standards_rca([
        "RCA: ds-12 was never written. Fix: http://www.github.com/Tautlines/tautline-dev/pull/670."
    ])
    assert loose["standards"] == ["DS-12"]
    assert loose["pull_request"] == "http://www.github.com/Tautlines/tautline-dev/pull/670"
    # A pull request in another repository, an issue link, or a branch is not step 3.
    none = design_standards_rca([
        "Root cause: DS-1. See https://github.com/example-org/example-saas/pull/41 and "
        "https://github.com/tautlines/tautline-dev/issues/5 and branch feat/ds-1 pushed."
    ])
    assert none["standards"] == ["DS-1"] and none["pull_request"] is None


def test_issue_close_notes_a_label_that_arrives_during_verification_and_still_closes(
    http, github_env, run
):
    """A label added between the first read and the pre-close re-read is said on stderr; the close
    goes ahead (the design-standards process picks the item up from its label, not from a refusal)."""
    plain = rest_issue(7, body=CLOSE_AC_BODY)
    labelled = rest_issue(7, body=CLOSE_AC_BODY, labels=("area:api", IGNORED))
    after = {**rest_issue(7, body=CLOSE_AC_BODY, labels=("area:api", IGNORED), state="closed"),
             "state_reason": "completed"}
    http.route(f"GET {ISSUE_PATH}", plain)
    http.route(f"GET {ISSUE_PATH}", labelled)
    http.route(f"GET {ISSUE_PATH}", after)
    http.route("GET /repos/example-org/example-saas/pulls/41", _merged_pr())
    http.route(f"POST {ISSUE_PATH}/comments", _comment(9))
    http.route("GET /repos/example-org/example-saas/issues/comments/9", echo_comment())
    http.route(f"PATCH {ISSUE_PATH}", after)
    code, out, err = run(*CLOSE_ARGS)
    assert code == 0, (out, err)
    assert "labelled" in err and "while it was being verified" in err
    assert "closed anyway" in err and "tautline standards" in err
    assert http.of(f"PATCH {ISSUE_PATH}"), "the close happens"


def test_issue_close_of_a_labelled_issue_with_an_empty_thread_closes_and_says_so(
    http, github_env, run
):
    _route_labelled_close(http, [])
    code, out, err = run(*CLOSE_ARGS)
    assert code == 0, (out, err)
    assert "no comment on it is a root-cause analysis" in err and "closed anyway" in err
    methods = [call["method"] + " " + call["path"] for call in _writes(http)]
    assert methods == [f"POST {COMMENTS_PATH}", f"PATCH {ISSUE_PATH}"]


def test_issue_close_treats_a_pr_linked_only_before_the_analysis_as_not_yet_linked(
    http, github_env, run
):
    """A Tautline PR mentioned before the analysis is another item's fix, not this one's step 3:
    the record carries the standard and no pull request, said on stderr; the close goes ahead."""
    thread = [
        _comment(1, body="Triage: same shape as #3165, whose fix was " + STANDARDS_PR),
        _comment(2, body="Root-cause analysis: DS-14 was missing. Patch file in the scratchpad."),
    ]
    _route_labelled_close(http, thread)
    code, out, err = run(*CLOSE_ARGS, "--json")
    assert code == 0, (out, err)
    assert "DS-14" in err and "no Tautline pull request is linked yet" in err
    assert parse_json(out)["designStandards"] == {"standards": ["DS-14"], "pullRequest": None}
    methods = [call["method"] + " " + call["path"] for call in _writes(http)]
    assert methods == [f"POST {COMMENTS_PATH}", f"PATCH {ISSUE_PATH}"]


def test_issue_close_writes_nothing_when_the_thread_cannot_be_read(http, github_env, run):
    """Every check before any write holds for the new read too: a failing comments request leaves
    the issue with no evidence comment and no close."""
    labelled = rest_issue(7, body=CLOSE_AC_BODY, labels=("area:api", IGNORED))
    http.route(f"GET {ISSUE_PATH}", labelled)
    http.route("GET /repos/example-org/example-saas/pulls/41", _merged_pr())
    http.fail(f"GET {COMMENTS_PATH}", 500)
    code, _out, err = run(*CLOSE_ARGS)
    assert code == 1
    assert "500" in err or "comments" in err
    assert not _writes(http)
