"""
Pure logic for the two-stage harness: backlog, plan, scheduling and claims.

This module has no I/O and no subprocess calls. The engine in ``harness.py``
reads the files, calls these functions and prints the result.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

VALID_BACKLOG_STATUSES = {"pending", "active", "awaiting-approval", "done", "dropped"}
VALID_ACTIVITY_STATUSES = {"pending", "in_progress", "done", "blocked"}

STATE_PATHS = ("activities.json", "BACKLOG.md", "progress/", ".harness/")

_STORY_RE = re.compile(r"^##\s+(US-\d+)\s+[—-]\s+(.+?)\s*$")


@dataclass
class Story:
    """A coarse user story parsed from BACKLOG.md."""

    id: str
    title: str
    status: str
    value: str = ""
    acceptance: list[str] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)


@dataclass
class Backlog:
    """The parsed backlog plus any structural errors."""

    stories: list[Story]
    errors: list[str]


@dataclass
class Activity:
    """A technical activity derived from one story."""

    id: str
    story_id: str
    name: str
    status: str
    depends_on: list[str]
    touches: list[str]
    tasks: list[dict[str, Any]]
    raw: dict[str, Any]


@dataclass
class Mode:
    """Which gates a step runs."""

    step: str
    format: str
    lint: str
    type: str
    test: str
    docs: bool
    docsgen: bool
    build: bool

    def describe(self) -> str:
        """Return a human-readable description of the enabled gates."""
        parts = [
            f"format={self.format}",
            f"lint={self.lint}",
            f"type={self.type}",
            f"test={self.test}",
        ]
        if self.docs:
            parts.append("docs")
        if self.docsgen:
            parts.append("docsgen")
        if self.build:
            parts.append("build")
        return ", ".join(parts)


def parse_backlog(text: str) -> Backlog:
    """Parse ``BACKLOG.md`` into stories and structural errors."""
    stories: list[Story] = []
    errors: list[str] = []
    current: Story | None = None
    section: str | None = None

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        match = _STORY_RE.match(line)
        if match:
            if current is not None:
                stories.append(current)
            current = Story(id=match.group(1), title=match.group(2), status="")
            section = None
            continue
        if current is None:
            continue

        stripped = line.strip()
        if stripped.startswith("- status:"):
            current.status = stripped.split(":", 1)[1].strip()
            section = None
        elif stripped.startswith("- value:"):
            current.value = stripped.split(":", 1)[1].strip()
            section = "value"
        elif stripped.startswith("- acceptance:"):
            section = "acceptance"
        elif stripped.startswith("- open questions:"):
            section = "open_questions"
        elif stripped.startswith("- ") and section in {"acceptance", "open_questions"}:
            item = stripped[2:].strip()
            if item and item != "—":
                target = (
                    current.acceptance
                    if section == "acceptance"
                    else current.open_questions
                )
                target.append(item)
        elif section == "value" and stripped and not stripped.startswith("#"):
            current.value = f"{current.value} {stripped}".strip()

    if current is not None:
        stories.append(current)

    seen: set[str] = set()
    for story in stories:
        if story.id in seen:
            errors.append(f"{story.id} is duplicated")
        seen.add(story.id)
        if not story.status:
            errors.append(f"{story.id} has no '- status:' line")
        elif story.status not in VALID_BACKLOG_STATUSES:
            errors.append(f"{story.id} has invalid status '{story.status}'")
    return Backlog(stories=stories, errors=errors)


def find_story(stories: list[Story], story_id: str) -> Story | None:
    """Return the story with ``story_id`` or ``None``."""
    return next((story for story in stories if story.id == story_id), None)


def active_story(stories: list[Story]) -> Story | None:
    """Return the single active story, if any."""
    return next((story for story in stories if story.status == "active"), None)


def normalize_activities(data: object) -> list[Activity]:
    """Normalize the activities JSON into ``Activity`` objects."""
    raw_items = data.get("activities", []) if isinstance(data, dict) else data
    if not isinstance(raw_items, list):
        return []
    normalized: list[Activity] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        raw_deps = item.get("dependsOn", [])
        raw_touches = item.get("touches", [])
        raw_tasks = item.get("tasks", [])
        normalized.append(
            Activity(
                id=str(item.get("id", "")),
                story_id=str(item.get("storyId", "")),
                name=str(item.get("name", "")),
                status=str(item.get("status", "pending")),
                depends_on=(
                    [str(dep) for dep in raw_deps] if isinstance(raw_deps, list) else []
                ),
                touches=(
                    [str(touch) for touch in raw_touches]
                    if isinstance(raw_touches, list)
                    else []
                ),
                tasks=(
                    [task for task in raw_tasks if isinstance(task, dict)]
                    if isinstance(raw_tasks, list)
                    else []
                ),
                raw=item,
            )
        )
    return normalized


def validate_activities(activities: list[Activity], stories: list[Story]) -> list[str]:
    """Return every structural problem in the activity plan."""
    errors: list[str] = []
    story_ids = {story.id for story in stories}
    ids = {activity.id for activity in activities}

    if len(ids) != len(activities):
        errors.append("activity ids must be unique")

    for activity in activities:
        if not activity.id:
            errors.append("an activity has no id")
            continue
        if activity.story_id not in story_ids:
            errors.append(f"{activity.id} points to unknown story {activity.story_id}")
        if activity.status not in VALID_ACTIVITY_STATUSES:
            errors.append(f"{activity.id} has invalid status '{activity.status}'")
        if not activity.name:
            errors.append(f"{activity.id} has no name")
        if not activity.touches:
            errors.append(f"{activity.id} has no touches")
        if not activity.tasks:
            errors.append(f"{activity.id} has no tasks")
        for task in activity.tasks:
            if not task.get("id") or not task.get("description"):
                errors.append(f"{activity.id} has a task without id or description")
                break
            if task.get("status") not in VALID_ACTIVITY_STATUSES:
                errors.append(f"{activity.id} task {task.get('id')} has invalid status")
                break
        for dep in activity.depends_on:
            if dep not in ids:
                errors.append(f"{activity.id} depends on unknown {dep}")
            else:
                target = next(item for item in activities if item.id == dep)
                if target.story_id != activity.story_id:
                    errors.append(f"{activity.id} depends on {dep} from another story")

    errors.extend(_cycle_errors(activities))
    return errors


def _cycle_errors(activities: list[Activity]) -> list[str]:
    """Detect dependency cycles with a depth-first walk."""
    graph = {activity.id: activity.depends_on for activity in activities}
    visiting: set[str] = set()
    visited: set[str] = set()
    errors: list[str] = []

    def visit(node: str, path: list[str]) -> None:
        if node in visited:
            return
        if node in visiting:
            errors.append(f"dependency cycle: {' -> '.join([*path, node])}")
            return
        visiting.add(node)
        for dep in graph.get(node, []):
            visit(dep, [*path, node])
        visiting.discard(node)
        visited.add(node)

    for node in graph:
        visit(node, [])
    return errors


def touches_overlap(left: list[str], right: list[str]) -> bool:
    """Return True when two touch prefixes overlap."""
    for a in left:
        for b in right:
            na = _normalize_prefix(a)
            nb = _normalize_prefix(b)
            if na == nb or na.startswith(f"{nb}/") or nb.startswith(f"{na}/"):
                return True
    return False


def path_matches_touches(path: str, touches: list[str]) -> bool:
    """Return True when ``path`` is inside one of the touch prefixes."""
    target = path.replace("\\", "/").removeprefix("./")
    return any(
        target == _normalize_prefix(prefix)
        or target.startswith(f"{_normalize_prefix(prefix)}/")
        for prefix in touches
    )


def _normalize_prefix(value: str) -> str:
    """Normalize a path prefix for comparison."""
    cleaned = value.replace("\\", "/").removeprefix("./").rstrip("/")
    return cleaned.removesuffix("/**").rstrip("*")


def plan_batches(
    activities: list[Activity], story_id: str
) -> tuple[list[list[Activity]], list[dict[str, Any]]]:
    """Compute conflict-free batches for one story."""
    scoped = [activity for activity in activities if activity.story_id == story_id]
    done = {activity.id for activity in scoped if activity.status == "done"}
    remaining = [activity for activity in scoped if activity.status != "done"]
    batches: list[list[Activity]] = []

    while remaining:
        ready = [
            activity
            for activity in remaining
            if all(dep in done for dep in activity.depends_on)
        ]
        if not ready:
            break
        batch: list[Activity] = []
        for activity in sorted(ready, key=lambda item: item.id):
            if all(
                not touches_overlap(activity.touches, other.touches) for other in batch
            ):
                batch.append(activity)
        batches.append(batch)
        done.update(activity.id for activity in batch)
        batch_ids = {activity.id for activity in batch}
        remaining = [activity for activity in remaining if activity.id not in batch_ids]

    blocked = [
        {
            "id": activity.id,
            "missing": [dep for dep in activity.depends_on if dep not in done],
        }
        for activity in remaining
    ]
    return batches, blocked


def claim_errors(
    activity: Activity, activities: list[Activity], batches: list[list[Activity]]
) -> list[str]:
    """Return the reasons an activity cannot be claimed now."""
    errors: list[str] = []
    if activity.status == "done":
        errors.append(f"{activity.id} is already done")
    by_id = {item.id: item for item in activities}
    for dep in activity.depends_on:
        target = by_id.get(dep)
        if target is None or target.status != "done":
            errors.append(f"{activity.id} is waiting for {dep}")
    if not any(activity.id == item.id for item in (batches[0] if batches else [])):
        errors.append(f"{activity.id} is not in the current batch")
    return errors


def story_activities(activities: list[Activity], story_id: str) -> list[Activity]:
    """Return the activities that belong to one story."""
    return [activity for activity in activities if activity.story_id == story_id]


def story_is_complete(activities: list[Activity], story_id: str) -> bool:
    """Return True when every activity of the story is done."""
    scoped = story_activities(activities, story_id)
    return bool(scoped) and all(activity.status == "done" for activity in scoped)


def mode_for_step(step: str) -> Mode:
    """Return the gate mode for a harness step."""
    if step == "fast":
        return Mode(
            step=step,
            format="changed",
            lint="changed",
            type="skip",
            test="skip",
            docs=False,
            docsgen=False,
            build=False,
        )
    if step == "iteration":
        return Mode(
            step=step,
            format="changed",
            lint="changed",
            type="affected",
            test="targeted",
            docs=True,
            docsgen=False,
            build=False,
        )
    if step == "activity":
        return Mode(
            step=step,
            format="changed",
            lint="changed",
            type="affected",
            test="targeted",
            docs=True,
            docsgen=True,
            build=False,
        )
    return Mode(
        step=step,
        format="all",
        lint="all",
        type="all",
        test="all",
        docs=True,
        docsgen=True,
        build=True,
    )


def classify_changed_files(files: list[str]) -> dict[str, list[str]]:
    """Split changed files into code and documentation buckets."""
    code: list[str] = []
    docs: list[str] = []
    for file in files:
        if file.startswith(("src/", "scripts/")) or file.endswith(".py"):
            code.append(file)
        elif file.startswith("docs/") or file.endswith((".md", ".puml")):
            docs.append(file)
    return {"code": code, "docs": docs}


def is_state_path(path: str) -> bool:
    """Return True for orchestrator-owned state paths."""
    return any(path == prefix or path.startswith(prefix) for prefix in STATE_PATHS)
