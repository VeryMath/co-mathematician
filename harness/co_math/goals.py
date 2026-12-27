from __future__ import annotations

from pathlib import Path

from .members import member
from .records import digest, edit_workspace, identifier, required
from .schemas import utc_timestamp


def goal_pin(goal: dict) -> dict:
    fields = {key: value for key, value in goal.items()
              if key not in {"approval", "history", "status", "workstreams"}}
    return {"id": identifier(goal["id"]), "revision": goal.get("revision", 1), "sha256": digest(fields)}


def approval_issue(goal: dict | None, key: str, data: dict) -> str:
    if not goal:
        return f"Goal {key} was not found."
    if str(goal.get("status", "")).lower() != "approved":
        return f"Goal {key} is not approved."
    if data.get("approval_policy") == "explicit_revision" or "revision" in goal or "approval" in goal:
        approval = goal.get("approval", {})
        if (approval.get("goal") != goal_pin(goal) or not approval.get("by") or not approval.get("confirmed_at")
                or not approval.get("confirmation")):
            return f"Goal {key} has no confirmation for its current content."
    return ""


def propose_goal(workspace: str | Path, goal_id: str, *, statement: str, assumptions: str,
                 criteria: str, expected_revision: int, optional: bool = False,
                 required_claims: list[str] | None = None) -> dict:
    from .workspace import find_goal, load_goals, save_goals, task_records

    identifier(goal_id)
    with edit_workspace(workspace) as root:
        data = load_goals(root)
        old = find_goal(data, goal_id)
        current = old.get("revision", 1) if old else 0
        if expected_revision != current:
            raise ValueError(f"Goal {goal_id} is at revision {current}. Read it before revising.")
        history = []
        if old:
            history = [*old.get("history", []), {k: v for k, v in old.items() if k != "history"}]
        goal = {
            "id": goal_id, "revision": current + 1, "status": "draft",
            "statement": required(statement, "Statement"),
            "assumptions": required(assumptions, "Assumptions"),
            "success_criteria": required(criteria, "Success criteria"),
            "required": not optional, "history": history,
            "required_claims": list(dict.fromkeys(identifier(key) for key in required_claims or [])),
        }
        if old:
            data["goals"][data["goals"].index(old)] = goal
        else:
            data["goals"].append(goal)
        affected = [task["id"] for task in task_records(root).values() if task["goal_id"] == goal_id]
        save_goals(root, data)
        return {**goal_pin(goal), "status": "draft", "affected_workstreams": affected}


def confirm_goal(workspace: str | Path, goal_id: str, *, by: str, confirmation: str,
                 expected_revision: int, expected_sha256: str) -> dict:
    from .workspace import find_goal, load_goals, save_goals

    with edit_workspace(workspace) as root:
        actor = member(root, by, responsible=True)
        if actor["role"] != "lead":
            raise ValueError("Goal confirmation requires the project lead.")
        data = load_goals(root)
        goal = find_goal(data, goal_id)
        if not goal or goal.get("status") != "draft":
            raise ValueError(f"Expected a draft goal: {goal_id}")
        pin = goal_pin(goal)
        if (pin["revision"], pin["sha256"]) != (expected_revision, expected_sha256):
            raise ValueError(f"Goal {goal_id} changed. Read the current draft before confirming.")
        approval = {"by": by, "confirmation": required(confirmation, "Explicit user decision"),
                    "goal": pin, "confirmed_at": utc_timestamp()}
        goal.update(status="approved", approval=approval)
        save_goals(root, data)
        return approval
