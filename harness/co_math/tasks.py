from __future__ import annotations

from pathlib import Path

from .goals import approval_issue, goal_pin
from .members import member, validate_assignment
from .records import edit_workspace, local, required, source_issues, write_text
from .schemas import utc_timestamp
from .workspace import (
    _inputs_md, approved_goal, find_goal, input_versions, load_goals, task_record, write_yaml,
)


def task_issues(root: Path, task: dict, goals: dict, cache: dict[str, str] | None = None) -> list[str]:
    goal = find_goal(goals, task["goal_id"])
    issue = approval_issue(goal, task["goal_id"], goals)
    issues = [issue] if issue else []
    if goal and task.get("goal") != goal_pin(goal):
        issues.append(f"Review goal {goal['id']} and refresh the task's goal and input versions.")
    if not task.get("owner"):
        issues.append("This task needs an owner.")
    return issues + source_issues(root, task.get("inputs", []), cache)


def task_authors(task: dict) -> list[str]:
    return sorted({*task.get("authors", []), task.get("owner", ""), task.get("executor", ""),
                   task.get("coordinator", "")} - {""})


def change_task(workspace: str | Path, workstream_id: str, *, action: str, actor: str,
                expected_revision: int, to: str = "", executor: str | None = None,
                reviewer: str | None = None, result: str = "", unresolved: str = "",
                next_action: str = "", criteria: str = "", reason: str = "",
                inputs: list[str] | None = None, authors: list[str] | None = None) -> dict:
    with edit_workspace(workspace) as root:
        task = task_record(root, workstream_id)
        revision = task.get("revision", 0)
        owner = task.get("owner", "")
        if revision != expected_revision or (action == "claim" and owner):
            raise ValueError(f"{workstream_id} revision {revision}, owner: {owner or 'unassigned'}. "
                             "Read the current assignment before proceeding.")
        if not (action == "handoff" and owner == actor == "solo"):
            member(root, actor, responsible=True)
        event = {"action": action, "actor": actor, "revision": revision + 1, "time": utc_timestamp()}
        if action == "claim":
            approved_goal(root, task["goal_id"])
            owner = actor
        elif action == "handoff":
            if owner != actor:
                raise ValueError(f"Only the recorded owner can hand over the task: {owner}.")
            owner = required(to, "Next owner")
            if owner == actor:
                raise ValueError("A handoff needs a different owner.")
            event.update(to=to, result=required(result, "Result"),
                         unresolved=required(unresolved, "Open work"),
                         next_action=required(next_action, "Next action"),
                         criteria=required(criteria, "Acceptance criteria"), goal=task.get("goal"),
                         inputs=task.get("inputs", []))
            if executor is None:
                executor = ""
        elif action == "refresh":
            if owner and actor != owner:
                raise ValueError(f"The current owner must refresh the task: {owner}.")
            owner = actor
            event.update(reason=required(reason, "Reason for refreshing sources"),
                         previous_goal=task.get("goal"), previous_inputs=task.get("inputs", []))
            task["goal"] = goal_pin(approved_goal(root, task["goal_id"]))
            if inputs is None:
                if "inputs" not in task and local(root, f"workstreams/{workstream_id}/inputs.md").exists():
                    raise ValueError("Specify each legacy input explicitly with --input.")
                inputs = [s["path"] for s in task.get("inputs", [])]
            task["inputs"] = input_versions(root, inputs)
        else:
            raise ValueError(f"Unsupported task change: {action}")
        previous_authors = task_authors(task)
        task.update(owner=owner, revision=revision + 1, status="active")
        if executor is not None:
            task["executor"] = executor
        if reviewer is not None:
            task["reviewer"] = reviewer
        assigned = task.get("reviewer", "")
        validate_assignment(root, owner, task.get("executor", ""), assigned)
        if assigned and task.get("human_review") and member(root, assigned)["kind"] != "human":
            raise ValueError("This task requires a human reviewer.")
        for author in authors or []:
            member(root, author)
        task["authors"] = sorted({owner, *previous_authors, *(authors or [])})
        if assigned in task["authors"]:
            raise ValueError("Assign a reviewer who did not author the report.")
        task.setdefault("history", []).append(event)
        path = local(root, f"workstreams/{workstream_id}")
        if action == "refresh" and task["inputs"]:
            write_text(path / "inputs.md", _inputs_md(root, path, task["inputs"]), replace=True)
        write_yaml(path / "status.yaml", task)
        return task
