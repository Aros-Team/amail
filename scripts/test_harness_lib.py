"""Tests for the pure harness logic in ``harness_lib.py``."""

from __future__ import annotations

from harness_lib import (
    Activity,
    claim_errors,
    classify_changed_files,
    is_state_path,
    mode_for_step,
    normalize_activities,
    parse_backlog,
    path_matches_touches,
    plan_batches,
    touches_overlap,
    validate_activities,
)

BACKLOG = """# Backlog

## US-001 — First story

- status: active
- value: the user gets a thing
- acceptance:
  - one outcome
  - another outcome
- open questions:
  - a question

## US-002 — Second story

- status: pending
- value: later value
- acceptance:
  - later outcome
"""


def activity(
    activity_id: str,
    *,
    deps: list[str] | None = None,
    touches: list[str] | None = None,
    status: str = "pending",
    story: str = "US-001",
) -> Activity:
    """Build a minimal activity for tests."""
    return Activity(
        id=activity_id,
        story_id=story,
        name=activity_id.lower(),
        status=status,
        depends_on=deps or [],
        touches=touches or [f"src/{activity_id}/"],
        tasks=[{"id": "T-01", "description": "doc", "status": "pending"}],
        raw={},
    )


def test_parse_backlog_reads_fields_and_lists() -> None:
    """The parser reads status, value, acceptance and open questions."""
    backlog = parse_backlog(BACKLOG)
    assert backlog.errors == []
    assert [story.id for story in backlog.stories] == ["US-001", "US-002"]
    first = backlog.stories[0]
    assert first.status == "active"
    assert first.value == "the user gets a thing"
    assert first.acceptance == ["one outcome", "another outcome"]
    assert first.open_questions == ["a question"]


def test_parse_backlog_reports_invalid_status() -> None:
    """An unknown status is a structural error."""
    backlog = parse_backlog("## US-001 — Bad\n\n- status: doing\n")
    assert any("invalid status" in error for error in backlog.errors)


def test_parse_backlog_reports_duplicate_ids() -> None:
    """Two stories cannot share an id."""
    backlog = parse_backlog(
        "## US-001 — One\n\n- status: pending\n\n## US-001 — Two\n\n- status: pending\n"
    )
    assert any("duplicated" in error for error in backlog.errors)


def test_validate_activities_detects_cross_story_dependency() -> None:
    """Dependencies must stay inside the same story."""
    backlog = parse_backlog(BACKLOG)
    activities = [
        activity("ACT-01", story="US-002"),
        activity("ACT-02", deps=["ACT-01"]),
    ]
    errors = validate_activities(activities, backlog.stories)
    assert any("another story" in error for error in errors)


def test_validate_activities_detects_cycle() -> None:
    """A dependency cycle cannot be scheduled."""
    backlog = parse_backlog(BACKLOG)
    activities = [
        activity("ACT-01", deps=["ACT-02"]),
        activity("ACT-02", deps=["ACT-01"]),
    ]
    errors = validate_activities(activities, backlog.stories)
    assert any("cycle" in error for error in errors)


def test_plan_batches_groups_independent_activities() -> None:
    """Independent activities with disjoint touches share a batch."""
    activities = [
        activity("ACT-01", touches=["src/a/"]),
        activity("ACT-02", touches=["src/b/"]),
    ]
    batches, blocked = plan_batches(activities, "US-001")
    assert len(batches) == 1
    assert [item.id for item in batches[0]] == ["ACT-01", "ACT-02"]
    assert blocked == []


def test_plan_batches_serializes_overlapping_touches() -> None:
    """Overlapping touches force separate batches."""
    activities = [
        activity("ACT-01", touches=["src/shared/"]),
        activity("ACT-02", touches=["src/shared/"]),
    ]
    batches, _blocked = plan_batches(activities, "US-001")
    assert len(batches) == 2


def test_plan_batches_respects_dependencies() -> None:
    """A dependent activity waits for its dependency."""
    activities = [
        activity("ACT-01", touches=["src/a/"]),
        activity("ACT-02", deps=["ACT-01"], touches=["src/b/"]),
    ]
    batches, _blocked = plan_batches(activities, "US-001")
    assert [[item.id for item in batch] for batch in batches] == [
        ["ACT-01"],
        ["ACT-02"],
    ]


def test_claim_errors_rejects_unknown_batch_member() -> None:
    """An activity outside the current batch cannot be claimed."""
    activities = [
        activity("ACT-01", touches=["src/a/"]),
        activity("ACT-02", deps=["ACT-01"], touches=["src/b/"]),
    ]
    batches, _blocked = plan_batches(activities, "US-001")
    errors = claim_errors(activities[1], activities, batches)
    assert any("not in the current batch" in error for error in errors)


def test_touches_match_and_overlap() -> None:
    """Prefix matching is path-aware, not string-prefix."""
    assert path_matches_touches("src/a/file.py", ["src/a"])
    assert not path_matches_touches("src/ab/file.py", ["src/a"])
    assert touches_overlap(["src/a"], ["src/a/b"])
    assert not touches_overlap(["src/a"], ["src/b"])


def test_mode_for_step_maps_gates() -> None:
    """Fast skips tests and types; story runs everything."""
    fast = mode_for_step("fast")
    assert (fast.format, fast.type, fast.test) == ("changed", "skip", "skip")
    story = mode_for_step("story")
    assert (story.format, story.type, story.test) == ("all", "all", "all")
    assert story.build is True


def test_classify_changed_files_splits_code_and_docs() -> None:
    """Code and documentation are recognized by path."""
    result = classify_changed_files(["src/a.py", "docs/x.md", "README.md"])
    assert result["code"] == ["src/a.py"]
    assert result["docs"] == ["docs/x.md", "README.md"]


def test_state_paths_are_detected() -> None:
    """Orchestrator state paths are excluded from touches checks."""
    assert is_state_path("activities.json")
    assert is_state_path("progress/current.md")
    assert not is_state_path("src/amail/main.py")


def test_normalize_activities_accepts_dict_shape() -> None:
    """The JSON wrapper is accepted as well as a plain list."""
    activities = normalize_activities(
        {"activities": [{"id": "ACT-01", "storyId": "US-001"}]}
    )
    assert activities[0].id == "ACT-01"
    assert activities[0].status == "pending"
