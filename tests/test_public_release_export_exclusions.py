"""The public export's internal-doc exclusion, kept from the retired release-change contract.

`tests/test_release_change_contract.py` enforced the per-PR VERSION-bump rule -- KILL item 5 of the
2026-08-28 process-bankruptcy demolition. By the time it was removed, every rule it described lived
ONLY in that file: `merge_gate.py` was gone, no workflow referenced it, and its helpers were
test-local, so it had become a simulation of a gate rather than a check on one.

Exactly one assertion in it was about live behaviour: that `docs/superpowers/` is excluded from the
public release export. That is a security-adjacent property on a KEEP surface, so it moves here
rather than dying with its host. Version CONSISTENCY (VERSION == the plugin manifests) is a
different guard and lives in tests/test_version_lockstep.py, untouched.
"""

_UNSHIPPED_INTERNAL_DOC_ROOT = "docs/superpowers/"


def test_superpowers_docs_are_export_excluded(cli):
    """Plans, specs and review ledgers must never reach an adopter.

    Keyed to the real export constant rather than a copy of it: if the public export ever starts
    shipping them, this fails and the exclusion has to be re-argued -- instead of silently growing
    into a hole over consumer-visible surface.
    """
    assert _UNSHIPPED_INTERNAL_DOC_ROOT in cli.PUBLIC_RELEASE_EXPORT_EXCLUDED_PREFIXES


def test_the_export_exclusion_list_is_not_empty(cli):
    """Discovery, asserted separately: an empty prefix list would make the check above pass by
    matching nothing, and would look identical to a working one."""
    assert len(cli.PUBLIC_RELEASE_EXPORT_EXCLUDED_PREFIXES) >= 1


def test_this_repositorys_own_backlog_is_not_exported(cli):
    """QUEUE.md and the item files under ready/, building/ and done/ are this repository's working
    backlog. Lanes write them quickly, in the words of whoever raised the work, so they name the
    products, customers and computers it came from. The first export attempted after two months of
    them (2026-12-01) was blocked by the leak scan, which only knows the names on its denylist.

    Asked of the path filter rather than of the prefix tuple, so the check is about what ships:
    an item file is excluded wherever the list keeps the rule, and a file that merely shares a
    name deeper in the tree still ships.
    """
    from pathlib import Path

    for path in (
        "QUEUE.md",
        "ready/2026-01-01-an-item.md",
        "building/2026-01-01-an-item.md",
        "done/2026-01-01-an-item.md",
    ):
        assert not cli.public_release_export_path_included(Path(path)), path
    for path in ("ROADMAP.md", "CHANGELOG.md", "docs/reference/backlog.md", "tests/data/ready/x.md"):
        assert cli.public_release_export_path_included(Path(path)), path
    shipped = {rel.as_posix() for _source, rel in cli.public_release_export_files()}
    leaked = sorted(
        path
        for path in shipped
        if path == "QUEUE.md" or path.startswith(("ready/", "building/", "done/"))
    )
    assert not leaked, f"backlog files would ship in the public export: {leaked[:5]}"


def test_the_build_heartbeat_deploy_workflow_is_not_exported(cli):
    """The workflow deploys the Build Heartbeat portal from .minervit/, which the export excludes.
    In a public copy it would name paths that do not exist and deploy nothing, so it must not
    ship; the other workflows still do."""
    from pathlib import Path

    workflow = ".github/workflows/deploy-build-heartbeat.yml"
    assert not cli.public_release_export_path_included(Path(workflow))
    shipped = {rel.as_posix() for _source, rel in cli.public_release_export_files()}
    assert workflow not in shipped
    others = sorted(path for path in shipped if path.startswith(".github/workflows/"))
    assert others, "the other workflows must still ship"
