from __future__ import annotations

from .goals import approval_issue, goal_pin
from .members import SOLO, member
from .messages import read_messages
from .records import digest, local, source_issues
from .reviews import independence_issue
from .skill_handoff import read_skill_handoffs
from .study import Study
from .workspace import find_goal


def evidence_ledger(study: Study, keys: list[str]) -> dict:
    if not keys or len(keys) != len(set(keys)) or not set(keys) <= set(study.claims):
        raise ValueError("Select distinct current claims by ID")
    claims = []
    for key in keys:
        item = study.claims[key]
        approved = item["review_status"] == "approved" and not item["issues"]
        sources = []
        for entry in item["evidence"]:
            source = dict(entry)
            source.setdefault("locator", entry["path"])
            # 只有当前修订已通过独立复核时才携带复核标记。形式化检查仍保留各项原始结论。
            if entry["kind"] != "computation":
                value = {"proof": "reviewed", "counterexample": "checked", "citation": "checked"}
                source["verification"] = value.get(entry["kind"], "unverified") if approved else "unverified"
            sources.append(source)
        claims.append({name: item[name] for name in (
            "id", "revision", "statement", "assumptions", "notation", "quantifiers", "judgment",
            "sharing", "dependencies", "review_status", "fingerprint", "approvals", "issues")})
        claims[-1].update(evidence=sources, limits=" ".join(s["scope"] for s in sources))
    return {"schema": "verymath-evidence-v1", "revision": digest(claims), "claims": claims}


def review_queue(study: Study, mine: str = "") -> list[dict]:
    actor = member(study.root, mine) if mine else None
    entries = []
    for item in [*study.claims.values(), *study.reports.values()]:
        if item["review_status"] == "approved" or not item["fingerprint"]:
            continue
        if actor and independence_issue(item, actor):
            continue
        entries.append({key: item[key] for key in (
            "kind", "id", "revision", "workstream_id", "authors", "reviewer", "human_review",
            "fingerprint", "sources", "blocking", "issues", "source_issues", "review_status",
        )})
    return entries


def handoff(study: Study, key: str) -> dict:
    if key not in study.tasks:
        raise ValueError(f"Unknown workstream: {key}")
    task = study.tasks[key]
    ws = local(study.root, f"workstreams/{key}")
    paths = [path.relative_to(study.root).as_posix() for path in sorted(ws.rglob("*"))
             if path.is_file() and not path.is_symlink() and not path.name.startswith(".")]
    goal = find_goal(study.goals, task["goal_id"])
    latest = next((event for event in reversed(task.get("history", [])) if event["action"] == "handoff"), {})
    return {
        "question": study.goals.get("research_question", {}),
        "goal": {k: v for k, v in (goal or {}).items() if k != "history"}, "task": task,
        "claims": [study.claims[k] for k in study.by_task[key]], "files": paths,
        "report": study.reports[key], "handoff": latest,
        "next_action": latest.get("next_action") or f"Read workstreams/{key}/notes.md.",
    }


def personal(study: Study, mine: str) -> dict:
    actor = member(study.root, mine)
    assigned = [k for k, task in study.tasks.items() if mine in {task.get("owner"), task.get("executor")}]
    active = [key for key in assigned if key not in study.ready]
    queue = review_queue(study, mine)
    assigned_reviews = [row for row in queue if row["reviewer"] == mine and not row["source_issues"]]
    issues = {key: study.reports[key]["issues"] for key in active}
    waiting = sorted({entry["workstream_id"] for entry in assigned_reviews})
    unassigned = [key for key, task in study.tasks.items() if not task.get("owner")]
    action = ""
    if assigned_reviews:
        review = assigned_reviews[0]
        action = f"核查 {review['id']} 第 {review['revision']} 版的原文和证据，记录独立意见。"
    elif active:
        key = active[0]
        previous = next((event for event in reversed(study.tasks[key].get("history", []))
                         if event["action"] == "handoff"), {})
        if study.task_issues[key]:
            action = f"检查 {key} 的来源。{study.task_issues[key][0]}"
        elif study.reports[key]["blocking"]:
            action = f"处理 {key} 的审阅意见。{study.reports[key]['blocking'][0]['comment']}"
        elif previous and previous["revision"] == study.tasks[key].get("revision"):
            action = previous["next_action"]
        elif key not in study.texts:
            action = f"阅读 workstreams/{key}/notes.md，继续处理「{study.tasks[key]['title']}」。"
        elif study.reports[key]["source_issues"]:
            action = f"核查 {key}。{study.reports[key]['source_issues'][0]}"
        else:
            action = f"请 {study.tasks[key].get('reviewer') or '独立复核者'} 检查 {key} 的报告。"
    elif unassigned and actor["kind"] == "human" and actor["role"] != "guest":
        action = f"阅读 {unassigned[0]} 的要求，确认范围后认领任务。"
    elif queue:
        action = f"查看待复核记录 {queue[0]['id']} 及其前提。"
    return {"member": actor, "assigned": assigned, "active": active, "waiting": waiting, "issues": issues,
            "unassigned": unassigned, "review_queue": queue, "next_action": action}


def overview(study: Study) -> dict:
    methods = []
    for row in read_skill_handoffs(study.root):
        source = row.get("source", {})
        outputs = row.get("outputs", [])
        methods.append({"name":row["skill"], "at":row["timestamp"], "task":row.get("task", ""),
                        "workstream":row.get("workstream", ""), "version":source.get("version"),
                        "commit":source.get("commit", ""), "source_status":source.get("source_status", "unverified"),
                        "outputs":outputs, "issues":source_issues(study.root, outputs, study.checked_sources)})
    roster = list(study.members.values())
    if not any(row["kind"] == "human" for row in roster) or any(t.get("owner") == "solo" for t in study.tasks.values()):
        roster.insert(0, SOLO)
    tasks = []
    for key, task in study.tasks.items():
        report = study.reports[key]
        tasks.append({
            **task, "issues": report["issues"], "review_status": report["review_status"],
            "claim_ids": study.by_task[key], "has_report": key in study.texts, "ready": key in study.ready,
        })
    goals = []
    decisions = [{"timestamp": m["timestamp"], "by": m["sender"], "content": m["content"]}
                 for m in read_messages(study.root) if m.get("type") == "decision"]
    for goal in study.goals["goals"]:
        key = goal["id"]
        decision = goal.get("approval")
        if decision and decision.get("confirmed_at"):
            decisions.append({"timestamp": decision["confirmed_at"], "by": decision["by"],
                              "content": decision["confirmation"], "goal": decision["goal"]})
        goals.append({**goal_pin(goal), "status": goal.get("status", ""), "issue": approval_issue(goal, key, study.goals),
                      "required": goal.get("required", True), "statement": goal.get("statement") or goal.get("title", ""),
                      "required_claims": goal.get("required_claims", []), "approval": decision,
                      "workstreams": [task["id"] for task in tasks if task["goal_id"] == key]})
    return {"question": study.goals.get("research_question", {}), "goals": goals, "members": roster,
            "latest_decision": max(decisions, key=lambda item: item["timestamp"], default=None),
            "tasks": tasks, "claims": list(study.claims.values()), "review_queue": review_queue(study),
            "methods": methods, "candidates": study.candidates, **study.coverage()}
