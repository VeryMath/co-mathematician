from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path

from markdown_it import MarkdownIt

from .claims import claim_history, claim_pin, dependency_order, downstream
from .goals import approval_issue, goal_pin
from .members import members
from .records import digest, local, read_record, source_issues
from .reviews import assess, read_reviews
from .tasks import task_authors, task_issues
from .workspace import load_goals, task_records


def report_issues(text: str) -> list[str]:
    required = ("Provenance", "Uncertainty", "Failed Explorations")
    tokens = MarkdownIt().parse(text)
    found = set()
    current = ""
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag in {"h1", "h2"}:
            current = tokens[index + 1].content.strip().casefold() if token.tag == "h2" else ""
        elif (current and token.type in {"inline", "fence", "code_block"} and token.content.strip()
              and tokens[index - 1].type != "heading_open"):
            found.add(current)
    return [f"report.md is missing a non-empty {name} section." for name in required
            if name.casefold() not in found]


def _target(kind: str, key: str, task: dict, authors: list, reviewer: str, sources: dict,
            revision: int, issues: list[str]) -> dict:
    return {
        "kind": kind, "id": key, "workstream_id": task["id"], "revision": revision,
        "authors": authors, "reviewer": reviewer, "human_review": task.get("human_review", False),
        "fingerprint": digest(sources), "sources": sources,
        "issues": list(issues), "source_issues": list(issues),
    }


class Study:
    def __init__(self, workspace: str | Path):
        self.root = Path(workspace)
        self.goals = load_goals(self.root)
        self.members = members(self.root)
        self.tasks = task_records(self.root)
        self.histories = claim_history(self.root)
        self.current = {key: rows[-1] for key, rows in self.histories.items()}
        self.candidates = [read_record(local(self.root, path.relative_to(self.root)))
                           for path in sorted(local(self.root, "project/candidates").glob("*/*.json"))]
        self.checked_sources = {}
        self.task_issues = {key: task_issues(self.root, task, self.goals, self.checked_sources)
                            for key, task in self.tasks.items()}
        self.reviews = {key: read_reviews(self.root, key) for key in self.tasks}
        self.claims = {}
        self.by_task = defaultdict(list)
        for key in dependency_order(self.current):
            if key not in self.current:
                continue
            claim = self.current[key]
            if claim["workstream_id"] not in self.tasks:
                raise ValueError(f"Claim {key} references a missing task: {claim['workstream_id']}.")
            self.claims[key] = self._claim(claim)
            self.by_task[claim["workstream_id"]].append(key)
        self.texts = {}
        self.reports = {key: self._report(task) for key, task in self.tasks.items()}
        self.ready = self._ready_reports()
        self.completion_issues = self._completion_issues()

    def _conflicts(self, key: str) -> list[dict]:
        rows = [*self.histories[key], *(row for row in self.candidates if row["id"] == key)]
        return [{"id": f"judgment-{row['submission_id']}", "decision": "dispute", "path": row["path"],
                 "comment": "Opposite judgments for the same statement. Check the assumptions and evidence."}
                for row in rows if row["conflicting_judgment"]]

    def _claim(self, claim: dict) -> dict:
        key = claim["id"]
        task_id = claim["workstream_id"]
        task = self.tasks[task_id]
        issues = list(self.task_issues[task_id])
        if task.get("goal") != claim["goal"] or task.get("inputs") != claim["inputs"]:
            issues.append("The task's goal or inputs changed. Submit a new claim revision.")
        issues += source_issues(self.root, claim["evidence"], self.checked_sources)
        if claim["judgment"] != "open" and all(
            item["kind"] == "question" or (item["kind"] == "computation" and item["verification"] != "tested")
            for item in claim["evidence"]
        ):
            issues.append("The only computational evidence is unverified or failed. Recompute or keep the claim open.")
        for ref in claim["dependencies"]:
            dep = ref["id"]
            if dep not in self.claims or ref != claim_pin(self.current[dep]):
                issues.append(f"Dependency {dep}@{ref['revision']} is missing or superseded.")
            elif self.claims[dep]["issues"] or self.current[dep]["judgment"] == "open":
                issues.append(f"Dependency {dep}@{ref['revision']} is unresolved or needs review.")
        authors = sorted({*claim["authors"], *claim["contributors"], claim["owner"], claim["executor"]} - {""})
        sources = {"claim": claim_pin(claim), "goal": claim["goal"], "inputs": claim["inputs"],
                   "evidence": claim["evidence"], "dependencies": claim["dependencies"], "authors": authors}
        target = _target("claim", key, task, authors, claim["reviewer"], sources, claim["revision"],
                         list(dict.fromkeys(issues)))
        assess(self.root, target, self.members, self.reviews[task_id], self._conflicts(key))
        return {**claim, **target, "history": [row["path"] for row in self.histories[key]]}

    def _report(self, task: dict) -> dict:
        key = task["id"]
        path = local(self.root, f"workstreams/{key}/report.md")
        issues = list(self.task_issues[key])
        report = {"path": path.relative_to(self.root).as_posix()}
        if path.is_file():
            data = path.read_bytes()
            self.texts[key] = data.decode()
            issues.extend(report_issues(self.texts[key]))
            report["sha256"] = hashlib.sha256(data).hexdigest()
        else:
            issues.append("report.md is missing.")
        claims = [self.claims[k] for k in self.by_task[key]]
        authors = set(task_authors(task))
        for claim in claims:
            authors.update(claim["authors"])
            if claim["issues"]:
                issues.append(f"Claim {claim['id']}@{claim['revision']}: {claim['issues'][0]}")
        sources = {"report": report, "goal": task.get("goal"), "inputs": task.get("inputs", []),
                   "claims": [claim_pin(c) for c in claims], "authors": sorted(authors),
                   "task_revision": task.get("revision", 0), "task_id": key}
        target = _target("report", key, task, sorted(authors), task.get("reviewer", ""),
                         sources, task.get("revision", 0), issues)
        if key not in self.texts:
            target["fingerprint"] = ""
        assess(self.root, target, self.members, self.reviews[key], [])
        return target

    def _ready_reports(self) -> list[str]:
        ready = {key for key, report in self.reports.items() if not report["issues"]}
        changed = True
        while changed:
            changed = False
            for key in list(ready):
                dependencies = {ref["id"] for claim in self.by_task[key] for ref in self.claims[claim]["dependencies"]}
                missing = [dep for dep in sorted(dependencies) if self.current[dep]["workstream_id"] not in ready]
                if missing:
                    self.reports[key]["issues"].append(f"Upstream report needs review for {', '.join(missing)}.")
                    self.reports[key]["review_status"] = "needs_review"
                    ready.remove(key)
                    changed = True
        order = [row["workstream_id"] for row in self.claims.values()]
        return list(dict.fromkeys(key for key in [*order, *self.tasks] if key in ready))

    def _completion_issues(self) -> list[str]:
        goals = [goal for goal in self.goals["goals"] if goal.get("required", True)]
        if not goals:
            return ["No required goals are recorded."]
        issues = []
        for goal in goals:
            key = goal["id"]
            issue = approval_issue(goal, key, self.goals)
            if issue:
                issues.append(issue)
            tasks = [t["id"] for t in self.tasks.values() if t["goal_id"] == key and t.get("required", True)]
            if not tasks:
                issues.append(f"Required goal {key} has no required workstream.")
            for required in goal.get("required_claims", []):
                if required not in self.claims or self.current[required]["workstream_id"] not in tasks:
                    issues.append(f"Goal {key} needs claim {required} in a required workstream.")
            for task in tasks:
                if task not in self.ready:
                    issues.append(f"{key}/{task}: {self.reports[task]['issues'][0]}")
                elif not self.by_task[task]:
                    issues.append(f"{key}/{task}: no versioned claims cover the goal.")
                for claim in self.by_task[task]:
                    if self.current[claim]["judgment"] == "open":
                        issues.append(f"Required claim {claim} remains open.")
        return issues

    def coverage(self) -> dict:
        return {
            "approved_workstreams": self.ready,
            "rejected_workstreams": {k: row["issues"] for k, row in self.reports.items() if row["issues"]},
            "required_goals": [goal_pin(g) for g in self.goals["goals"] if g.get("required", True)],
            "complete": not self.completion_issues, "remaining": self.completion_issues,
        }

    def integration_issues(self) -> list[str]:
        issues = []
        for goal in self.goals["goals"]:
            issue = approval_issue(goal, goal["id"], self.goals)
            if issue and goal.get("status") == "approved":
                issues.append(issue)
        for key, reasons in self.task_issues.items():
            issues.extend(f"{key}: {reason}" for reason in reasons if reason != "This task needs an owner.")
        for target in [*self.claims.values(), *self.reports.values()]:
            if target["blocking"] or any(row["decision"] in {"approve", "legacy"} for row in target["reviews"]):
                issues.extend(f"{target['id']}: {reason}" for reason in target["issues"])
            elif target["kind"] == "claim":
                issues.extend(f"{target['id']}: {reason}" for reason in target["source_issues"])
        return list(dict.fromkeys(issues))

    def impact(self, key: str) -> dict:
        if key not in self.claims:
            raise ValueError(f"Unknown claim: {key}")
        affected = downstream(self.current, {key})
        impacted = {key, *affected}
        papers = []
        for path in sorted(local(self.root, "final/revisions").glob("*.json")):
            item = read_record(path)
            used = [ref for ref in item["claims"] if ref["id"] in impacted]
            if used:
                papers.append({"path": path.relative_to(self.root).as_posix(), "claims": used,
                               "outdated": self.outdated(item)})
        return {"claim": claim_pin(self.current[key]), "downstream": affected,
                "workstreams": sorted({self.current[k]["workstream_id"] for k in impacted}),
                "uses": sorted({use for k in impacted for use in self.current[k]["uses"]}),
                "papers": papers, "issues": {k: self.claims[k]["issues"] for k in sorted(impacted)}}

    def outdated(self, paper: dict) -> bool:
        if paper["question"] != self.goals.get("research_question", {}).get("text", ""):
            return True
        if source_issues(self.root, paper["reviews"], self.checked_sources):
            return True
        if any(key not in self.ready or self.reports[key]["fingerprint"] != fingerprint
               for key, fingerprint in paper["reports"].items()):
            return True
        if not paper.get("complete"):
            return False
        required = self.coverage()["required_goals"]
        if self.completion_issues or required != paper["required_goals"]:
            return True
        goal_ids = {goal["id"] for goal in required}
        return any(key not in paper["reports"] and task.get("required", True) and task["goal_id"] in goal_ids
                   for key, task in self.tasks.items())
