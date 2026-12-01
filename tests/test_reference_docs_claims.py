"""Reference documents must not describe behaviour the code does not have."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
KIT = ROOT / "plugins" / "tautline-ops" / "skills" / "iteration-review"


def _flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_builder_lanes_names_the_config_file_the_launcher_reads() -> None:
    text = _flat(DOCS / "builder-lanes.md")
    assert text.count("~/.config/tautline/tautline.env") >= 3
    # The legacy file may be mentioned once, to say it is read only when the new one is missing.
    assert text.count("methodology.env") == 1


def test_builder_lanes_issue_close_matches_the_code() -> None:
    text = _flat(DOCS / "builder-lanes.md")
    assert "no root-cause comment naming a `DS-N` or no link" not in text
    assert "is never blocked by the design-standards process" in text
    assert "closes on criteria the builder infers" in text
    assert "recorded as inferred" in text or "records them as inferred" in text


def test_backlog_reference_states_label_header_and_pr_check_scope() -> None:
    text = _flat(DOCS / "reference" / "backlog.md")
    assert "above the first `## ` heading" in text
    assert "Tautline's own repository enforces the stamp" in text
    assert "Nothing installs that step in your project" in text
    assert "relative to the repository root" not in text
    assert "not checked for containment" in text


def test_capability_catalog_lists_the_ops_skills_and_the_chat_mirror() -> None:
    text = _flat(DOCS / "reference" / "plugin-capability-catalog.md")
    for name in ("build-heartbeat", "heartbeat-mode", "database-migration-collision", "iteration-review"):
        assert f"`{name}`" in text
        assert (ROOT / "plugins" / "tautline-ops" / "skills" / name).is_dir()
    assert "(build-heartbeat.md)" in text
    assert (DOCS / "reference" / "build-heartbeat.md").is_file()
    assert "optional Google Chat mirror" in text


def test_iteration_review_kit_docs_name_nothing_the_cli_lacks() -> None:
    for name in (
        "renderer-kit/README.md",
        "examples/README.md",
        "release-notes-page/README.md",
        "DATA-CONTRACT.md",
    ):
        text = (KIT / name).read_text(encoding="utf-8")
        for missing in (
            "iteration-review-renderer-setup",
            "publish-iteration-review",
            "generate-iteration-review-page",
            "validate-iteration-review",
            "iteration-review-delivery-check",
            "<methodology-repo>",
            ".local/state/minervit",
            "CloudFront",
        ):
            assert missing not in text, (name, missing)
