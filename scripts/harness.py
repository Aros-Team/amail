#!/usr/bin/env python3
"""
Two-stage verification harness for Amail.

Stages (``.harness/state.json``) are exclusive and one-way:

    PLANNING     docs/planning/**, BACKLOG.md. No code, no tests.
    DEVELOPMENT  stories -> activities -> tasks. Code, tests, docs generator.

Commands:

    (default)                  stage-aware: planning gates or iteration gates
    --stage                    print stage, backlog and schedule summary
    --planning                 planning gate set (planning stage only)
    --start-dev                PLANNING -> DEVELOPMENT (needs --user-approved)
    --schedule [US-x]          compute batches, write .harness/schedule.json
    --claim ACT-x              register an executor claim for the current batch
    --activity ACT-x           activity gates + touches diff check
    --story US-x               story gates + approval check
    --approve-story US-x       record the user's approval (needs --by)
    --fast                     changed format/lint + structure
    --changed                  iteration gates from the working tree
    --explain                  print the gate set, run nothing

Exit codes: 0 green, 1 failed, 3 green but awaiting user approval.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harness_lib import (
    Activity,
    Backlog,
    Mode,
    Story,
    active_story,
    claim_errors,
    find_story,
    is_state_path,
    mode_for_step,
    normalize_activities,
    parse_backlog,
    path_matches_touches,
    plan_batches,
    story_activities,
    story_is_complete,
    validate_activities,
)

ROOT = Path(__file__).resolve().parent.parent
HARNESS_DIR = ROOT / ".harness"
STATE_PATH = HARNESS_DIR / "state.json"
SCHEDULE_PATH = HARNESS_DIR / "schedule.json"
APPROVALS_PATH = HARNESS_DIR / "approvals.json"
CLAIMS_DIR = HARNESS_DIR / "claims"
LAST_STORY_PATH = HARNESS_DIR / "last-story.json"

RED = "\x1b[0;31m"
GREEN = "\x1b[0;32m"
YELLOW = "\x1b[0;33m"
GREY = "\x1b[0;90m"
CYAN = "\x1b[0;36m"
NC = "\x1b[0m"

PLANNING_DOCS: list[tuple[str, int]] = [
    ("docs/planning/overview.md", 80),
    ("docs/planning/architecture.md", 120),
    ("docs/planning/stack.md", 80),
    ("docs/planning/structure.md", 80),
    ("docs/planning/contracts.md", 60),
    ("docs/planning/adr/README.md", 30),
    ("docs/planning/c4/context.puml", 8),
    ("docs/planning/c4/container.puml", 8),
    ("docs/planning/c4/component.puml", 8),
    ("docs/planning/sequences/send.puml", 8),
    ("docs/planning/sequences/webhook.puml", 8),
]

PLANNING_DIRS = [
    "docs/planning",
    "docs/planning/adr",
    "docs/planning/c4",
    "docs/planning/sequences",
]

DEV_DOCS: list[tuple[str, int]] = [
    ("AGENTS.md", 60),
    ("docs/harness/verification.md", 80),
    ("docs/harness/structure.md", 60),
]

REQUIRED_DIRS = ["src/amail", "tests"]
IGNORE_DIRS = {
    "node_modules",
    ".git",
    ".harness",
    ".opencode",
    "site",
    "dist",
    "build",
    "out",
    "coverage",
    ".venv",
    "venv",
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
    "target",
}

SELF_TEST = ["uv", "run", "pytest", "-q", "scripts/test_harness_lib.py"]

exit_code = 0


def ok(message: str) -> None:
    """Print a success line."""
    print(f"{GREEN}[OK]{NC}    {message}")


def warn(message: str) -> None:
    """Print a warning line."""
    print(f"{YELLOW}[WARN]{NC}  {message}")


def skip(message: str) -> None:
    """Print a skipped gate line."""
    print(f"{GREY}[SKIP]{NC}  {message}")


def info(message: str) -> None:
    """Print an informational line."""
    print(f"{CYAN}[INFO]{NC}  {message}")


def fail(message: str) -> None:
    """Print a failure line and mark the run as failed."""
    global exit_code
    print(f"{RED}[FAIL]{NC}  {message}")
    exit_code = 1


def now() -> str:
    """Return the current UTC timestamp in ISO format."""
    return datetime.now(UTC).isoformat()


def load_state() -> dict[str, Any]:
    """Load the stage, assuming PLANNING when the file is missing."""
    if not STATE_PATH.exists():
        warn("No .harness/state.json; assuming PLANNING. Run build_harness.py.")
        return {"stage": "planning", "missing": True}
    data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if data.get("stage") not in {"planning", "development"}:
        raise ValueError(f"invalid stage '{data.get('stage')}' in .harness/state.json")
    return data


def save_state(state: dict[str, Any]) -> None:
    """Write the stage record."""
    HARNESS_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(f"{json.dumps(state, indent=2)}\n", encoding="utf-8")


def load_backlog() -> Backlog:
    """Load and parse BACKLOG.md."""
    path = ROOT / "BACKLOG.md"
    if not path.exists():
        raise FileNotFoundError("BACKLOG.md is missing")
    return parse_backlog(path.read_text(encoding="utf-8"))


def load_activities() -> list[Activity]:
    """Load activities.json, warning and returning empty when missing."""
    path = ROOT / "activities.json"
    if not path.exists():
        warn("activities.json missing; create it from the schema.")
        return []
    return normalize_activities(json.loads(path.read_text(encoding="utf-8")))


def load_approvals() -> dict[str, Any]:
    """Load the local approval cache."""
    if not APPROVALS_PATH.exists():
        return {"stories": {}}
    try:
        return json.loads(APPROVALS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"stories": {}}


def append_history(lines: str) -> None:
    """Append a trimmed entry to progress/history.md."""
    path = ROOT / "progress" / "history.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("# Session History\n\n---\n", encoding="utf-8")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"\n{lines.strip()}\n")


def count_words(source: str) -> int:
    """Count whitespace-separated words."""
    return len([word for word in source.split() if word])


@dataclass
class GateResult:
    """Outcome of one command gate."""

    label: str
    ok: bool
    skipped: bool
    output: str


def execute_gate(label: str, commands: list[list[str]]) -> GateResult:
    """Run a gate's commands in order and stop at the first failure."""
    if not commands:
        return GateResult(label=label, ok=True, skipped=True, output="")
    for command in commands:
        result = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, check=False
        )
        if result.returncode != 0:
            return GateResult(
                label=label,
                ok=False,
                skipped=False,
                output=f"{result.stdout}{result.stderr}".strip(),
            )
    return GateResult(label=label, ok=True, skipped=False, output="")


def run_gates(entries: list[tuple[str, list[list[str]]]]) -> None:
    """Run independent gates in parallel and print their results in order."""
    if not entries:
        return
    with ThreadPoolExecutor(max_workers=len(entries)) as pool:
        results = list(pool.map(lambda item: execute_gate(*item), entries))
    for result in results:
        if result.skipped:
            skip(f"{result.label}: not configured")
        elif result.ok:
            ok(result.label)
        else:
            fail(result.label)
            if result.output:
                print(result.output)


def git_files(args: list[str]) -> list[str]:
    """Return the output lines of a git command, or empty on failure."""
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def get_changed_files(include_last_commit: bool = False) -> list[str]:
    """Return changed, staged and untracked files since HEAD."""
    files: set[str] = set()
    for args in (
        ["diff", "--name-only", "HEAD"],
        ["diff", "--cached", "--name-only"],
        ["ls-files", "--others", "--exclude-standard"],
    ):
        files.update(git_files(args))
    if not files and include_last_commit:
        files.update(git_files(["diff", "--name-only", "HEAD~1"]))
    return sorted(files)


def check_planning_structure() -> None:
    """Verify the planning folders exist."""
    missing = [item for item in PLANNING_DIRS if not (ROOT / item).exists()]
    if missing:
        for item in missing:
            fail(f"planning structure: missing {item}")
        return
    ok("planning structure")


def check_backlog() -> Backlog | None:
    """Validate BACKLOG.md and return it."""
    try:
        backlog = load_backlog()
    except (OSError, ValueError) as error:
        fail(f"backlog: {error}")
        return None
    for error in backlog.errors:
        fail(f"backlog: {error}")
    if not backlog.stories:
        fail("backlog: no user stories (add at least one '## US-001' heading)")
    active = [story for story in backlog.stories if story.status == "active"]
    awaiting = [
        story for story in backlog.stories if story.status == "awaiting-approval"
    ]
    if len(active) > 1:
        fail(f"backlog: {len(active)} active stories (max 1)")
    if len(awaiting) > 1:
        fail(f"backlog: {len(awaiting)} stories await approval (max 1)")
    if not backlog.errors and backlog.stories:
        ok(f"backlog ({len(backlog.stories)} stories)")
    return backlog


def check_docs(entries: list[tuple[str, int]], label: str) -> None:
    """Verify documents exist, have content and no placeholders."""
    valid = True
    for path, min_words in entries:
        target = ROOT / path
        if not target.exists():
            fail(f"{label}: missing {path}")
            valid = False
            continue
        source = target.read_text(encoding="utf-8")
        if "{{" in source:
            fail(f"{label}: {path} still has placeholders")
            valid = False
        if count_words(source) < min_words:
            fail(f"{label}: {path} looks like a placeholder")
            valid = False
    if valid:
        ok(f"{label} ({len(entries)} files)")


def check_puml() -> None:
    """Verify every PlantUML diagram is balanced and not empty."""
    files = sorted((ROOT / "docs" / "planning").rglob("*.puml"))
    if not files:
        fail("puml: no diagrams under docs/planning")
        return
    valid = True
    for path in files:
        source = path.read_text(encoding="utf-8")
        starts = source.count("@startuml")
        ends = source.count("@enduml")
        relative = path.relative_to(ROOT)
        if starts == 0 or starts != ends:
            fail(f"puml: {relative} is unbalanced ({starts}/{ends})")
            valid = False
        elif "@startuml\n@enduml" in source.replace(" ", ""):
            fail(f"puml: {relative} is empty")
            valid = False
    if valid:
        ok(f"puml ({len(files)} diagrams)")


def check_docsgen_config() -> None:
    """Verify the documentation generator is configured."""
    if not (ROOT / "mkdocs.yml").exists():
        fail("docsgen: mkdocs.yml is missing")
        return
    ok("docsgen: generator configured")


def check_structure() -> None:
    """Verify required directories and forbidden patterns."""
    missing = [item for item in REQUIRED_DIRS if not (ROOT / item).exists()]
    for item in missing:
        fail(f"structure: missing {item}")
    if not missing:
        ok("structure")


def run_planning_gates() -> None:
    """Run the planning gate set."""
    info("stage=planning — foundation only; code, tests and gates are locked.")
    check_planning_structure()
    check_backlog()
    check_docs(PLANNING_DOCS, "planning docs")
    check_puml()
    check_docsgen_config()
    run_gates([("harness self-test", [SELF_TEST])])


def format_changed(files: list[str]) -> list[list[str]]:
    """Return the changed-format gate for Python files."""
    python = [file for file in files if file.endswith(".py")]
    if not python:
        return []
    return [["uv", "run", "ruff", "format", "--check", *python]]


def lint_changed(files: list[str]) -> list[list[str]]:
    """Return the changed-lint gate for Python files."""
    python = [file for file in files if file.endswith(".py")]
    if not python:
        return []
    return [["uv", "run", "ruff", "check", *python]]


def targeted_specs(files: list[str]) -> list[str]:
    """Map changed modules to their test files."""
    specs: set[str] = set()
    for file in files:
        if not file.startswith("tests/") and not file.startswith("src/"):
            continue
        path = Path(file)
        if file.startswith("tests/") and path.name.startswith("test_"):
            if (ROOT / file).exists():
                specs.add(file)
            continue
        candidate = ROOT / "tests" / f"test_{path.stem}.py"
        if candidate.exists():
            specs.add(str(candidate.relative_to(ROOT)))
    return sorted(specs)


def test_commands(mode: str, files: list[str]) -> list[list[str]]:
    """Return the test gate commands for a mode."""
    if mode == "skip":
        return []
    if mode == "all":
        return [["uv", "run", "pytest", "-q"]]
    specs = targeted_specs(files)
    if specs:
        return [["uv", "run", "pytest", "-q", *specs]]
    return [["uv", "run", "pytest", "-q"]]


def type_commands(mode: str, files: list[str]) -> list[list[str]]:
    """Return the type gate commands for a mode."""
    if mode == "skip":
        return []
    if mode == "all":
        return [["uv", "run", "ty", "check"]]
    if any(file.startswith("src/") for file in files):
        return [["uv", "run", "ty", "check"]]
    return []


def run_dev_gates(mode: Mode) -> None:
    """Run the development gate set for a step."""
    files = get_changed_files(include_last_commit=mode.step == "activity")
    entries: list[tuple[str, list[list[str]]]] = []

    if mode.format == "all":
        entries.append(("format", [["uv", "run", "ruff", "format", "--check", "."]]))
    elif mode.format == "changed":
        entries.append(("format (changed)", format_changed(files)))

    if mode.lint == "all":
        entries.append(("lint", [["uv", "run", "ruff", "check", "."]]))
    elif mode.lint == "changed":
        entries.append(("lint (changed)", lint_changed(files)))

    entries.append(("type", type_commands(mode.type, files)))
    entries.append(("test", test_commands(mode.test, files)))
    if mode.build:
        entries.append(("build", [["uv", "build", "--out-dir", "dist"]]))
    if mode.docsgen:
        entries.append(("docsgen", [["uv", "run", "mkdocs", "build", "--strict"]]))
    entries.append(("harness self-test", [SELF_TEST]))

    check_structure()
    if mode.docs:
        check_docs(DEV_DOCS, "docs")
    run_gates(entries)


def touches_check(allowed: list[str], label: str, files: list[str]) -> None:
    """Fail when a changed file falls outside the allowed touches."""
    offenders = [
        file
        for file in files
        if not is_state_path(file) and not path_matches_touches(file, allowed)
    ]
    if offenders:
        fail(
            f"touches: {label} changed files outside the batch scope:\n  "
            + "\n  ".join(offenders)
        )
    else:
        ok(f"touches ({label} stayed inside {', '.join(allowed)})")


def validate_plan(activities: list[Activity], backlog: Backlog) -> None:
    """Print activity plan errors and a success line."""
    errors = validate_activities(activities, backlog.stories)
    for error in errors:
        fail(f"activities.json: {error}")
    if not errors:
        ok(f"activities.json valid ({len(activities)} activities)")


def require_development(context: str, stage: str) -> None:
    """Abort a development command while in planning."""
    if stage != "development":
        fail(
            f"{context} is blocked: stage={stage}. Only PLANNING gates run until "
            "the user approves --start-dev."
        )
        raise SystemExit(1)


def resolve_story(
    reference: str | None,
) -> tuple[Story, Backlog]:
    """Resolve a story reference or the active story."""
    backlog = load_backlog()
    for error in backlog.errors:
        fail(f"backlog: {error}")
    story = (
        find_story(backlog.stories, reference)
        if reference
        else active_story(backlog.stories)
    )
    if story is None:
        fail(
            f"story {reference} not found in BACKLOG.md"
            if reference
            else "no active story; set one story to '- status: active'"
        )
        raise SystemExit(1)
    return story, backlog


def write_schedule(
    story: Story, batches: list[list[Activity]], blocked: list[dict[str, Any]]
) -> dict[str, Any]:
    """Write and return the computed schedule."""
    HARNESS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "storyId": story.id,
        "generatedAt": now(),
        "batches": [[activity.id for activity in batch] for batch in batches],
        "blocked": blocked,
    }
    SCHEDULE_PATH.write_text(f"{json.dumps(payload, indent=2)}\n", encoding="utf-8")
    return payload


def print_schedule(payload: dict[str, Any]) -> None:
    """Print the computed batches."""
    if not payload["batches"]:
        info("no pending batches: the story is complete")
    for index, batch in enumerate(payload["batches"], start=1):
        label = "parallel" if len(batch) > 1 else "serial  "
        print(f"batch {index}  {label}  {' | '.join(batch)}")
    for item in payload.get("blocked", []):
        missing = ", ".join(item["missing"]) or "unknown"
        warn(f"{item['id']} is blocked; missing: {missing}")
    if payload["batches"] and len(payload["batches"][0]) > 1:
        size = len(payload["batches"][0])
        info(
            f"batch 1 has {size} independent activities: launch {size} "
            "task-executor subagents in ONE message."
        )


def read_claims() -> list[dict[str, Any]]:
    """Read the active claims."""
    if not CLAIMS_DIR.exists():
        return []
    claims: list[dict[str, Any]] = []
    for path in sorted(CLAIMS_DIR.glob("*.json")):
        try:
            claim = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            warn(f"ignoring unreadable claim {path.name}")
            continue
        if claim.get("activityId"):
            claims.append(claim)
    return claims


def write_claim(activity: Activity, batch: list[Activity]) -> None:
    """Write a claim that the OpenCode plugin can read."""
    CLAIMS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "activityId": activity.id,
        "storyId": activity.story_id,
        "batch": [item.id for item in batch],
        "batchSize": len(batch),
        "touches": activity.touches,
        "at": now(),
    }
    (CLAIMS_DIR / f"{activity.id}.json").write_text(
        f"{json.dumps(payload, indent=2)}\n", encoding="utf-8"
    )


def clear_claims() -> None:
    """Remove every claim file."""
    if CLAIMS_DIR.exists():
        for path in CLAIMS_DIR.glob("*.json"):
            path.unlink()


def release_claim(activity_id: str) -> None:
    """Remove one claim file."""
    path = CLAIMS_DIR / f"{activity_id}.json"
    if path.exists():
        path.unlink()


def command_stage(stage: str) -> None:
    """Print the stage, backlog summary, next batch and claims."""
    print(f"stage: {stage}")
    try:
        backlog = load_backlog()
    except (OSError, ValueError) as error:
        warn(f"backlog: {error}")
        return
    counts: dict[str, int] = {}
    for story in backlog.stories:
        counts[story.status] = counts.get(story.status, 0) + 1
    summary = ", ".join(f"{key}={value}" for key, value in counts.items()) or "none"
    print(f"stories: {len(backlog.stories)} ({summary})")
    active = active_story(backlog.stories)
    print(f"active story: {f'{active.id} — {active.title}' if active else 'none'}")
    if stage == "development" and active:
        try:
            activities = load_activities()
            batches, blocked = plan_batches(activities, active.id)
            first = (
                ", ".join(activity.id for activity in batches[0]) if batches else "none"
            )
            print(f"next batch: {first}")
            if blocked:
                print(f"blocked: {', '.join(item['id'] for item in blocked)}")
        except (OSError, ValueError) as error:
            warn(f"activities: {error}")
    claims = [claim["activityId"] for claim in read_claims()]
    print(f"claims: {', '.join(claims) or 'none'}")


def command_schedule(story_ref: str | None, stage: str) -> None:
    """Compute batches for the active story."""
    require_development("--schedule", stage)
    story, backlog = resolve_story(story_ref)
    if story.status != "active":
        fail(f"story {story.id} is {story.status}; only an active story is scheduled")
        raise SystemExit(1)
    activities = load_activities()
    validate_plan(activities, backlog)
    batches, blocked = plan_batches(activities, story.id)
    clear_claims()
    payload = write_schedule(story, batches, blocked)
    print_schedule(payload)
    if exit_code != 0:
        raise SystemExit(1)


def command_claim(activity_id: str, stage: str) -> None:
    """Register a claim for one activity in the current batch."""
    require_development("--claim", stage)
    if not activity_id:
        fail("--claim requires an activity id (example: --claim ACT-01)")
        raise SystemExit(1)
    story, backlog = resolve_story(None)
    activities = load_activities()
    validate_plan(activities, backlog)
    activity = next((item for item in activities if item.id == activity_id), None)
    if activity is None:
        fail(f"activity {activity_id} not found")
        raise SystemExit(1)
    if activity.story_id != story.id:
        fail(f"activity {activity_id} belongs to {activity.story_id}, not {story.id}")
        raise SystemExit(1)
    batches, _blocked = plan_batches(activities, story.id)
    batch = next(
        (items for items in batches if any(item.id == activity_id for item in items)),
        None,
    )
    errors = claim_errors(activity, activities, batches)
    if errors or batch is None:
        for error in errors or [f"{activity_id} is not in the current batch"]:
            fail(error)
        raise SystemExit(1)
    write_claim(activity, batch)
    claimed = [
        claim
        for claim in read_claims()
        if claim.get("batch") == [item.id for item in batch]
    ]
    ok(
        f"claimed {activity_id} — batch {', '.join(item.id for item in batch)} "
        f"({len(claimed)}/{len(batch)} claimed)"
    )
    if len(claimed) < len(batch):
        info(
            f"batch incomplete: launch the remaining {len(batch) - len(claimed)} "
            "task-executor subagent(s) before editing; the plugin blocks edits "
            "until the whole batch is claimed."
        )


def command_approve_story(story_id: str, by: str | None, stage: str) -> None:
    """Record a user approval for a story."""
    require_development("--approve-story", stage)
    if not story_id:
        fail("--approve-story requires a story id")
        raise SystemExit(1)
    if not by:
        fail("--approve-story requires --by <name>")
        raise SystemExit(1)
    story, _backlog = resolve_story(story_id)
    if story.status != "awaiting-approval":
        fail(
            f"story {story.id} is {story.status}; set '- status: awaiting-approval' "
            "after presenting the evidence, then ask the user."
        )
        raise SystemExit(1)
    approvals = load_approvals()
    approvals.setdefault("stories", {})[story.id] = {"by": by, "at": now()}
    HARNESS_DIR.mkdir(parents=True, exist_ok=True)
    APPROVALS_PATH.write_text(f"{json.dumps(approvals, indent=2)}\n", encoding="utf-8")
    append_history(f"## {story.id} — {story.title}\n\n- approved by: {by} at {now()}\n")
    ok(f"recorded user approval for {story.id} (by {by})")
    info(f"run '--story {story.id}' to confirm the full gate before marking it done.")


def command_activity(activity_id: str, stage: str, explain: bool) -> None:
    """Verify one activity and its touches boundary."""
    require_development("--activity", stage)
    if not activity_id:
        fail("--activity requires an activity id (example: --activity ACT-01)")
        raise SystemExit(1)
    story, backlog = resolve_story(None)
    activities = load_activities()
    validate_plan(activities, backlog)
    activity = next((item for item in activities if item.id == activity_id), None)
    if activity is None:
        fail(f"activity {activity_id} not found")
        raise SystemExit(1)
    if activity.story_id != story.id:
        fail(f"{activity_id} belongs to {activity.story_id}, not {story.id}")
        raise SystemExit(1)
    claims = read_claims()
    if not any(claim.get("activityId") == activity_id for claim in claims):
        warn(f"{activity_id} was not claimed with --claim")
    claim = next(
        (item for item in claims if item.get("activityId") == activity_id), None
    )
    raw_batch = claim.get("batch") if claim else None
    batch_ids = (
        [str(item) for item in raw_batch]
        if isinstance(raw_batch, list) and raw_batch
        else [activity_id]
    )
    allowed = [
        touch
        for batch_id in batch_ids
        for item in activities
        if item.id == batch_id
        for touch in item.touches
    ]
    info(f"activity {activity_id} — {activity.name}")
    mode = mode_for_step("activity")
    if explain:
        print(f"checks: {mode.describe()}")
        return
    run_dev_gates(mode)
    touches_check(
        allowed,
        f"{activity_id} (batch {', '.join(batch_ids)})",
        get_changed_files(include_last_commit=True),
    )
    if exit_code == 0:
        release_claim(activity_id)
        ok(f"activity {activity_id} is green; mark its tasks and the activity done")
        info("verify the remaining batch members, then run --schedule again")


def command_story(story_id: str, stage: str, explain: bool) -> None:
    """Verify every gate for a story and enforce the approval boundary."""
    require_development("--story", stage)
    if not story_id:
        fail("--story requires a story id (example: --story US-001)")
        raise SystemExit(1)
    story, backlog = resolve_story(story_id)
    activities = load_activities()
    validate_plan(activities, backlog)
    if story.status not in {"awaiting-approval", "active"}:
        fail(f"story {story.id} is {story.status}; it cannot be closed")
        raise SystemExit(1)
    scoped = story_activities(activities, story.id)
    if not scoped:
        fail(f"story {story.id} has no activities")
        raise SystemExit(1)
    pending = [activity for activity in scoped if activity.status != "done"]
    if pending:
        fail(
            f"story {story.id} still has open activities: "
            + ", ".join(f"{item.id} ({item.status})" for item in pending)
        )
        raise SystemExit(1)
    if not story_is_complete(activities, story.id):
        fail(f"story {story.id} is not complete")
        raise SystemExit(1)
    approval = load_approvals().get("stories", {}).get(story.id)
    info(f"story {story.id} — {story.title}")
    mode = mode_for_step("story")
    if explain:
        print(f"checks: {mode.describe()}")
        return
    run_dev_gates(mode)
    if exit_code != 0:
        raise SystemExit(1)
    if not approval:
        print(
            f"{YELLOW}[WAITING]{NC} gates are green. User approval is required: "
            f"run '--approve-story {story.id} --by <name>'."
        )
        raise SystemExit(3)
    ok(
        f"story {story.id} is green and approved by {approval['by']} "
        f"({approval['at']}); mark it done in BACKLOG.md"
    )
    LAST_STORY_PATH.write_text(
        f"{json.dumps({'storyId': story.id, 'at': now()}, indent=2)}\n",
        encoding="utf-8",
    )


def command_start_dev(stage: str, user_approved: bool, by: str | None) -> None:
    """Move from PLANNING to DEVELOPMENT, one way."""
    if stage == "development":
        fail("already in development; the transition is one-way")
        raise SystemExit(1)
    if not user_approved:
        fail(
            "--start-dev requires --user-approved. Ask the user first: development "
            "locks out PLANNING, and implementation/tests become the focus."
        )
        raise SystemExit(1)
    run_planning_gates()
    if exit_code != 0:
        fail("planning gates must be green before entering development")
        raise SystemExit(1)
    timestamp = now()
    save_state(
        {
            "stage": "development",
            "startedAt": timestamp,
            "approvedBy": by or "user",
            "previousStage": "planning",
        }
    )
    append_history(
        f"## PLANNING -> DEVELOPMENT\n\n- at: {timestamp}\n"
        f"- approved by: {by or 'user'}\n"
        "- planning is closed: it cannot be re-entered.\n"
    )
    ok("stage=development. Planning artifacts stay editable, but the stage does not.")
    info("next: pick a story, set it to 'status: active', then run --schedule")


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser."""
    parser = argparse.ArgumentParser(
        prog="harness.py",
        description="Two-stage verification harness for Amail.",
    )
    parser.add_argument("--stage", action="store_true", help="print the stage")
    parser.add_argument("--planning", action="store_true", help="planning gates")
    parser.add_argument("--start-dev", action="store_true", help="enter development")
    parser.add_argument("--user-approved", action="store_true")
    parser.add_argument("--by", help="who approved")
    parser.add_argument(
        "--schedule",
        nargs="?",
        const="",
        default=None,
        metavar="US-x",
        help="compute batches",
    )
    parser.add_argument("--claim", metavar="ACT-x", help="claim an activity")
    parser.add_argument("--activity", metavar="ACT-x", help="verify an activity")
    parser.add_argument("--story", metavar="US-x", help="verify a story")
    parser.add_argument("--approve-story", metavar="US-x")
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--changed", action="store_true")
    parser.add_argument("--explain", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the harness and return its exit code."""
    global exit_code
    args = build_parser().parse_args(argv)
    try:
        state = load_state()
    except (OSError, ValueError) as error:
        fail(str(error))
        return 1
    stage = str(state.get("stage", "planning"))

    if args.stage:
        command_stage(stage)
        return exit_code

    if args.start_dev:
        command_start_dev(stage, args.user_approved, args.by)
        return exit_code

    if stage == "planning":
        development_commands = any(
            [
                args.schedule is not None,
                args.claim,
                args.activity,
                args.story,
                args.approve_story,
                args.fast,
                args.changed,
            ]
        )
        if development_commands:
            fail(
                "[BLOCKED] development commands are not available in stage=planning. "
                "Finish the foundation, ask the user, then run --start-dev "
                "--user-approved."
            )
            return 1
        if args.explain:
            print("stage=planning")
            print(
                "checks: planning-structure, backlog, planning-docs, puml, "
                "docsgen-config, harness self-test"
            )
            return 0
        run_planning_gates()
        if exit_code == 0:
            info(
                "planning is not the end state: ask the user for approval, then run "
                "'--start-dev --user-approved --by <name>'."
            )
        return exit_code

    if args.planning:
        fail(
            "[BLOCKED] development cannot return to planning. Edit "
            "docs/planning/** in place if a decision changes."
        )
        return 1

    if args.schedule is not None:
        command_schedule(args.schedule or None, stage)
        return exit_code
    if args.claim:
        command_claim(args.claim, stage)
        return exit_code
    if args.approve_story:
        command_approve_story(args.approve_story, args.by, stage)
        return exit_code
    if args.activity:
        command_activity(args.activity, stage, args.explain)
        return exit_code
    if args.story:
        command_story(args.story, stage, args.explain)
        return exit_code

    mode = mode_for_step("fast" if args.fast else "iteration")
    if args.explain:
        print(f"stage=development, step={mode.step}")
        print(f"checks: {mode.describe()}")
        return 0
    info(f"stage=development, step={mode.step}")
    run_dev_gates(mode)
    if exit_code == 0:
        ok("green. Iterate with --fast; close an activity with --activity ACT-x.")
    else:
        fail("red. Fix the code or the gate before advancing.")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
