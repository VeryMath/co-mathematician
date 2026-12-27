from __future__ import annotations

from pathlib import Path

from .goals import approval_issue
from .schemas import GateResult
from .study import Study
from .workspace import find_goal, load_goals


def check_goal_approval(workspace: str | Path, goal_id: str | None = None) -> GateResult:
    data = load_goals(workspace)
    issues = []
    if goal_id is not None:
        issue = approval_issue(find_goal(data, goal_id), goal_id, data)
        if issue:
            issues.append(issue)
    elif not any(not approval_issue(goal, goal["id"], data) for goal in data["goals"]):
        issues.append("No approved goals are recorded.")
    return GateResult("goal_approval", not issues, issues, {"goal_id": goal_id})


def check_workstream_completion(
    workspace: str | Path, workstream_id: str | None = None
) -> GateResult:
    study = Study(workspace)
    selected = [workstream_id] if workstream_id is not None else list(study.tasks)
    issues = [] if selected else ["No workstream directories were found."]
    for key in selected:
        if key not in study.reports:
            issues.append(f"Unknown workstream: {key}")
        else:
            issues.extend(f"{key}: {text}" for text in study.reports[key]["issues"])
    return GateResult("workstream_completion", not issues, issues, {"workstreams": selected})


def check_final_render(workspace: str | Path, *, complete: bool = False) -> GateResult:
    study = Study(workspace)
    issues = [] if study.ready else ["No reviewed workstream reports are ready to render."]
    if complete:
        issues.extend(study.completion_issues)
    return GateResult("project_completion" if complete else "final_render", not issues, issues, study.coverage())


def check_gate(workspace: str | Path, gate: str, *, goal_id: str | None = None,
               workstream_id: str | None = None) -> GateResult:
    if gate == "goal_approval":
        return check_goal_approval(workspace, goal_id)
    if gate == "workstream_completion":
        return check_workstream_completion(workspace, workstream_id)
    if gate in {"final_render", "project_completion"}:
        return check_final_render(workspace, complete=gate == "project_completion")
    raise ValueError(f"Unsupported gate: {gate}")
