#!/usr/bin/env python3
"""
Create the local tracking structure for the two-stage harness.

Run with: ``uv run python scripts/build_harness.py [project_name] [description]``

Creates, only if missing:

- ``.harness/state.json`` with ``stage: planning``
- ``activities.json`` with the schema pointer
- ``BACKLOG.md`` with the story template
- ``progress/current.md``, ``progress/history.md`` and ``progress/explore/``
- ``docs/planning/{adr,c4,sequences}/``

It never creates planning docs, source code or tests. Those are the work.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BACKLOG_TEMPLATE = """# Backlog

> User stories live here. Write them coarse: a want, the value behind it, and
> the acceptance bullets you already know. Open questions are expected.
>
> Status: `pending` | `active` | `awaiting-approval` | `done` | `dropped`
> Exactly one story may be `active` at a time.

---

## US-001 — Replace with your first story

- status: pending
- value: what the user gets from this
- acceptance:
  - a concrete observable outcome
- open questions:
  - anything the agent must ask before starting

---

## How to add a story

1. Append a `## US-00N — Title` section.
2. Fill `status`, `value`, `acceptance` and `open questions`.
3. Do not write activities or tasks here; that is the orchestrator's job.
"""

CURRENT_TEMPLATE = """# Current Session

## Stage

- planning

## Story

- ID: —
- Title: —
- Status: —

## Plan

- (write the plan while working)

## Notes

- (decisions, findings, links)

## Blockers

- (none)
"""

HISTORY_TEMPLATE = """# Session History

> Append-only log of completed sessions, stories and migrations.

---
"""


def write_if_missing(path: Path, content: str) -> None:
    """Write ``content`` only when ``path`` does not exist."""
    if path.exists():
        print(f"exists  {path.relative_to(ROOT)}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"created {path.relative_to(ROOT)}")


def main() -> int:
    """Create the harness structure and print what changed."""
    project = sys.argv[1] if len(sys.argv) > 1 else "amail"
    description = sys.argv[2] if len(sys.argv) > 2 else "Aros mail system"

    print(f"Initializing {project} harness structure")
    write_if_missing(
        ROOT / ".harness" / "state.json",
        json.dumps(
            {
                "project": project,
                "description": description,
                "stage": "planning",
                "startedAt": None,
                "approvedBy": None,
            },
            indent=2,
        )
        + "\n",
    )
    write_if_missing(
        ROOT / "activities.json",
        json.dumps(
            {
                "$schema": "./docs/harness/activities.schema.json",
                "project": project,
                "description": description,
                "activities": [],
            },
            indent=2,
        )
        + "\n",
    )
    write_if_missing(ROOT / "BACKLOG.md", BACKLOG_TEMPLATE)
    write_if_missing(ROOT / "progress" / "current.md", CURRENT_TEMPLATE)
    write_if_missing(ROOT / "progress" / "history.md", HISTORY_TEMPLATE)
    write_if_missing(ROOT / "progress" / "explore" / ".gitkeep", "")
    for folder in ("adr", "c4", "sequences"):
        (ROOT / "docs" / "planning" / folder).mkdir(parents=True, exist_ok=True)

    print(
        "\nNext:\n"
        "  1. Write docs/planning/* and BACKLOG.md (PLANNING stage).\n"
        "  2. uv run python scripts/harness.py --planning\n"
        "  3. Ask the user, then: --start-dev --user-approved --by <name>\n"
        "  4. Pick a story, set it to 'active', then: --schedule\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
