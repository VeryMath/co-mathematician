from __future__ import annotations

import os
import re
from copy import deepcopy
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import yaml

from .goals import approval_issue, goal_pin
from .members import member, members, validate_assignment
from .records import edit_workspace, identifier, local, required, snapshot, write_text
from .schemas import VALID_WORKSTREAM_KINDS, utc_timestamp


LANGUAGE_OPTIONS = """Status: pending user choice.

Ask the user which language policy to use for generated workspace artifacts
before writing project content:

1. English for all workspace documents.
2. User language for research notes, English for schemas, gates, and reviews.
3. User language for all human-readable research documents.
4. Match each project or conversation."""

DEFAULT_PROJECT_MD = f"""# Co-Mathematician Project

This workspace is initialized but no mathematical research project has started.

## Current Phase
onboarding

## Research Question
Pending user discussion and formal approval.

## Language Policy
{LANGUAGE_OPTIONS}

## Operating Rule
Default workspace mode does not start workstreams until the user approves
explicit goals in GOALS.yaml. If a project-local domain Skill is active, record
the handoff and follow that Skill's workflow until the task is promoted into
goals or workstreams.
"""

DEFAULT_GOALS = {
    "approval_policy": "explicit_revision",
    "language_policy": {
        "status": "pending_user_choice",
        "schema_language": "English",
        "project_docs_language": "",
        "notes_language": "",
        "review_language": "English",
        "final_output_language": "",
    },
    "research_question": {"status": "onboarding", "text": ""},
    "goals": [],
}

DEFAULT_PROJECT_STATUS = """# Project Status

- phase: onboarding
- language_policy: pending_user_choice
- approved_goals: 0
- active_workstreams: 0
- active_skill_handoffs: 0
- final_output: not_started

No mathematical research project has started.
"""


def init_workspace(workspace: str | Path, *, question: str = "", language: str = "",
                   material: str = "", outcome: str = "", reconsider: str = "") -> Path:
    root = Path(workspace)
    project = local(root, "project")
    workstreams = local(root, "workstreams")
    final = local(root, "final")

    project.mkdir(parents=True, exist_ok=True)
    workstreams.mkdir(parents=True, exist_ok=True)
    final.mkdir(parents=True, exist_ok=True)

    data = deepcopy(DEFAULT_GOALS)
    description = DEFAULT_PROJECT_MD
    status = DEFAULT_PROJECT_STATUS
    if question or material or outcome or reconsider:
        data["research_question"].update(text=question.strip(),
                                         material=material, outcome=outcome, reconsider=reconsider)
        if question.strip():
            description = description.replace("Pending user discussion and formal approval.", question)
    if language:
        data["language_policy"].update(status="selected", project_docs_language=language,
                                       notes_language=language, final_output_language=language)
        description = description.replace(LANGUAGE_OPTIONS, f"Selected: {language}")
        status = status.replace("pending_user_choice", language)
    _write_text_if_missing(local(project, "PROJECT.md"), description)
    _write_yaml_if_missing(local(project, "GOALS.yaml"), data)
    _write_text_if_missing(local(project, "PROJECT_STATUS.md"), status)
    _write_text_if_missing(local(project, "messages.jsonl"), "")
    _write_text_if_missing(local(project, "skill_handoffs.jsonl"), "")
    return root


def new_workstream(
    workspace: str | Path,
    *,
    goal_id: str,
    title: str,
    kind: str,
    inputs: list[str] | None = None,
    owner: str | None = None,
    executor: str = "",
    reviewer: str = "",
    optional: bool = False,
    human_review: bool = False,
) -> Path:
    if kind not in VALID_WORKSTREAM_KINDS:
        raise ValueError(f"Unsupported workstream kind: {kind}")
    identifier(goal_id)
    required(title, "Task title")
    with edit_workspace(workspace) as root:
        goal = approved_goal(root, goal_id)
        if owner is None:
            owner = "" if any(item["kind"] == "human" for item in members(root).values()) else "solo"
        validate_assignment(root, owner, executor, reviewer)
        if reviewer and human_review and member(root, reviewer)["kind"] != "human":
            raise ValueError("This task requires a human reviewer.")
        versions = input_versions(root, inputs or [])
        key = identifier(f"WS-{goal_id[:48]}-{uuid4().hex}-{_slugify(title)}")
        path = local(root, f"workstreams/{key}")
        status = {
            "id": key, "goal_id": goal_id, "goal": goal_pin(goal),
            "title": title, "kind": kind, "status": "active", "required": not optional,
            "owner": owner, "executor": executor, "reviewer": reviewer,
            "human_review": human_review, "revision": 1, "inputs": versions,
            "authors": [owner] if owner else [], "created_at": utc_timestamp(),
        }
        pending = path.with_name(f".co-math-write-{uuid4().hex}")
        pending.mkdir(parents=True)
        for dirname in ("artifacts", "failures", "reviews"):
            (pending / dirname).mkdir()
        write_yaml(pending / "status.yaml", status)
        (pending / "messages.jsonl").touch()
        write_text(pending / "WORKSTREAM.md", _workstream_md(status))
        write_text(pending / "plan.md", "# Plan\n\nPending coordinator plan.\n")
        write_text(pending / "notes.md", "# Notes\n\nNo notes yet.\n")
        if versions:
            write_text(pending / "inputs.md", _inputs_md(root, path, versions))
        pending.rename(path)
        return path


def input_versions(root: Path, inputs: list[str]) -> list[dict]:
    paths = dict.fromkeys(required(value, "Input path").replace("\\", "/") for value in inputs)
    return [snapshot(root, path) for path in paths]


def approved_goal(root: Path, goal_id: str) -> dict:
    goals = load_goals(root)
    goal = find_goal(goals, identifier(goal_id))
    issue = approval_issue(goal, goal_id, goals)
    if issue:
        raise ValueError(issue)
    return goal


def task_record(root: Path, key: str) -> dict:
    path = local(root, f"workstreams/{identifier(key)}/status.yaml")
    if not path.is_file():
        raise ValueError(f"Missing task status for {key}.")
    data = read_yaml(path)
    if not isinstance(data, dict) or data.get("id") != key or not data.get("goal_id"):
        raise ValueError(f"Inconsistent workstream id or goal: {key}")
    return data


def task_records(root: Path) -> dict[str, dict]:
    directory = local(root, "workstreams")
    if not directory.exists():
        return {}
    return {path.name: task_record(root, path.name) for path in sorted(directory.iterdir())
            if path.is_dir() and not path.name.startswith(".") and (
                path.name.startswith("WS-") or (path / "status.yaml").exists() or (path / "report.md").exists()
            )}


def _inputs_md(workspace: Path, workstream: Path, inputs: list[dict]) -> str:
    root = workspace.resolve(strict=True)
    lines = [
        "# Workstream Inputs",
        "",
        "Read these existing files in place and treat them as read-only. Save new",
        "outputs under this workstream's artifacts/ directory. Changes to a source",
        "file are visible here; these references are not independent copies.",
        "",
    ]
    for item in inputs:
        source = root / item["path"]
        label = escape(source.relative_to(root).as_posix(), quote=False)
        label = re.sub(r"([\\`*_\[\]])", r"\\\1", label)
        target = Path(os.path.relpath(source, workstream.resolve())).as_posix()
        lines.append(f"- [{label}]({quote(target, safe='/')}) SHA-256 {item['sha256']}")
    return "\n".join(lines) + "\n"


def load_goals(workspace: str | Path) -> dict[str, Any]:
    path = local(Path(workspace), "project/GOALS.yaml")
    data = read_yaml(path)
    if not isinstance(data, dict) or not isinstance(data.get("goals", []), list):
        raise ValueError("GOALS.yaml must contain a list of goals.")
    data.setdefault("goals", [])
    keys = [identifier(goal["id"]) for goal in data["goals"]]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate goal identifier in GOALS.yaml.")
    return data


def save_goals(workspace: str | Path, data: dict[str, Any]) -> None:
    write_yaml(local(Path(workspace), "project/GOALS.yaml"), data)


def find_goal(goals_data: dict[str, Any], goal_id: str) -> dict[str, Any] | None:
    for goal in goals_data.get("goals", []):
        if str(goal.get("id")) == goal_id:
            return goal
    return None


def read_yaml(path: str | Path) -> Any:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def write_yaml(path: str | Path, data: dict[str, Any]) -> None:
    write_text(Path(path), yaml.safe_dump(data, sort_keys=False, allow_unicode=True), replace=True)


def _write_text_if_missing(path: Path, text: str) -> None:
    if not path.exists():
        path.write_text(text, encoding="utf-8")


def _write_yaml_if_missing(path: Path, data: dict[str, Any]) -> None:
    if not path.exists():
        write_yaml(path, data)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:48] or "workstream"


def _workstream_md(status: dict[str, Any]) -> str:
    return f"""# {status["title"]}

- id: {status["id"]}
- goal_id: {status["goal_id"]}
- kind: {status["kind"]}

Read status.yaml for current assignments and versioned inputs. Check completion
with co-math check-gate --gate workstream_completion --workstream-id {status["id"]}.

## Inputs

See inputs.md for upstream files when present. Read shared inputs in place;
keep new outputs under this workstream's artifacts/ directory.

This workstream is a durable artifact directory. It is not complete until report.md
passes independent review and the completion gate.
"""
