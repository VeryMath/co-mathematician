from __future__ import annotations

from graphlib import TopologicalSorter
from pathlib import Path
from uuid import uuid4

from .members import member
from .records import (
    digest, edit_workspace, identifier, local, read_record, required, snapshot, write_record,
)
from .schemas import utc_timestamp
from .tasks import task_issues
from .workspace import load_goals, task_record


JUDGMENTS = ("supported", "refuted", "open")
EVIDENCE_TYPES = ("proof", "citation", "computation", "counterexample", "formal", "question")
CLAIM_FIELDS = {"statement", "assumptions", "judgment", "evidence", "authors", "contributors",
                "dependencies", "quantifiers", "notation", "uses", "sharing", "reviewer"}


def _evidence(root: Path, item: dict) -> dict:
    if not isinstance(item, dict) or item.get("kind") not in EVIDENCE_TYPES:
        raise ValueError(f"Evidence must name one of {', '.join(EVIDENCE_TYPES)}.")
    kind = item["kind"]
    evidence = {"kind": kind, "scope": required(item.get("scope"), "Evidence scope"),
                **snapshot(root, required(item.get("path"), "Evidence path"))}
    if kind == "citation" or "locator" in item:
        evidence["locator"] = required(item.get("locator"), "Source version and location")
    if kind == "computation":
        if item.get("verification") not in ("tested", "unverified", "failed"):
            raise ValueError("Computational evidence needs verification: tested, unverified or failed.")
        evidence["verification"] = item["verification"]
    if kind == "formal":
        for field in ("compilation", "placeholders", "axioms", "correspondence"):
            evidence[field] = required(item.get(field), f"Formal evidence: {field}")
    return evidence


def claim_history(root: Path) -> dict[str, list[dict]]:
    result = {}
    for directory in sorted(local(root, "project/claims").glob("*")):
        if directory.name.startswith("."):
            continue
        key = identifier(directory.name)
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f"Invalid claim directory: {key}")
        history = []
        previous = ""
        for i, path in enumerate(sorted(directory.glob("*.json")), 1):
            item = read_record(path)
            if (path.name != f"{i:06d}.json" or item.get("id") != key or item.get("revision") != i
                    or item.get("previous_sha256") != previous
                    or item.get("sha256") != digest({k: v for k, v in item.items() if k != "sha256"})):
                raise ValueError(f"Broken claim history or merge conflict: {key}@{i}")
            previous = item["sha256"]
            history.append(item)
        if history:
            result[key] = history
    return result


def claim_pin(claim: dict) -> dict:
    return {key: claim[key] for key in ("id", "revision", "sha256")}


def dependency_order(claims: dict[str, dict]) -> list[str]:
    graph = {key: [ref["id"] for ref in value["dependencies"]] for key, value in claims.items()}
    return list(TopologicalSorter(graph).static_order())


def downstream(claims: dict[str, dict], seeds: set[str]) -> list[str]:
    result = set(seeds)
    for key in dependency_order(claims):
        if key in claims and any(dep["id"] in result for dep in claims[key]["dependencies"]):
            result.add(key)
    return sorted(result - seeds)


def _pin_dependencies(refs: list, claims: dict[str, dict]) -> list[dict]:
    if not isinstance(refs, list):
        raise ValueError("Dependencies must be a list of claim@revision references.")
    result = []
    for ref in refs:
        key, _, version = required(ref, "Dependency").partition("@")
        if key not in claims or version != str(claims[key]["revision"]):
            raise ValueError(f"Missing or outdated claim dependency: {ref}. Use the current id@revision.")
        pin = claim_pin(claims[key])
        if pin not in result:
            result.append(pin)
    return result


def _checked_claim(root: Path, task: dict, request: dict) -> dict:
    unexpected = set(request) - CLAIM_FIELDS
    if unexpected:
        raise ValueError(f"Unknown claim fields: {', '.join(sorted(unexpected))}")
    authors = request.get("authors") or [task["owner"]]
    contributors = request.get("contributors", {})
    if not isinstance(authors, list) or not isinstance(contributors, dict):
        raise ValueError("Use a list of authors and a mapping of contributor ids to contributions.")
    for actor in [*authors, *contributors]:
        member(root, actor)
    for contribution in contributors.values():
        required(contribution, "Contribution")
    if not any(member(root, actor)["kind"] == "human" for actor in authors):
        raise ValueError("A human author must take responsibility for the claim.")
    reviewer = request.get("reviewer") or task.get("reviewer", "")
    if reviewer:
        designated = member(root, reviewer)
        if (reviewer in {*authors, *contributors, task.get("executor"), task.get("owner")}
                or designated["role"] == "guest" or (task.get("human_review") and designated["kind"] != "human")):
            raise ValueError("Assign an independent reviewer for this revision.")
    judgment = request.get("judgment")
    if judgment not in JUDGMENTS:
        raise ValueError(f"Claim judgment must be one of {', '.join(JUDGMENTS)}.")
    items = request.get("evidence")
    if not isinstance(items, list) or not items:
        raise ValueError("At least one evidence source is required, including for open questions.")
    evidence = [_evidence(root, item) for item in items]
    if judgment != "open" and all(item["kind"] == "question" for item in evidence):
        raise ValueError("A question alone cannot support or refute a claim.")
    uses = request.get("uses", [])
    if not isinstance(uses, list):
        raise ValueError("Use a list for manuscript references.")
    return {
        "statement": required(request.get("statement"), "Claim statement"),
        "assumptions": required(request.get("assumptions"), "Assumptions"),
        "judgment": judgment, "evidence": evidence, "authors": sorted(set(authors)),
        "contributors": contributors, "reviewer": reviewer,
        "quantifiers": request.get("quantifiers", ""), "notation": request.get("notation", ""),
        "sharing": required(request.get("sharing", "private"), "Sharing scope"),
        "uses": [required(use, "Manuscript reference") for use in uses],
        "goal": task["goal"], "workstream_id": task["id"], "inputs": task["inputs"],
        "owner": task["owner"], "executor": task.get("executor", ""),
    }


def _contradicts(current: dict, proposal: dict) -> bool:
    return (all(current.get(k) == proposal.get(k) for k in ("statement", "assumptions", "quantifiers", "notation"))
            and {current.get("judgment"), proposal.get("judgment")} == {"supported", "refuted"})


def record_claim(workspace: str | Path, key: str, *, workstream_id: str, expected_revision: int,
                 record: dict, submission_id: str = "", expected_task_revision: int | None = None,
                 expected_goal_revision: int | None = None) -> dict:
    identifier(key)
    submission = identifier(submission_id or uuid4().hex)
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Expected revision must be a nonnegative integer.")
    request_sha = digest([workstream_id, expected_revision, expected_task_revision, expected_goal_revision, record])
    with edit_workspace(workspace) as root:
        histories = claim_history(root)
        claims = {k: entries[-1] for k, entries in histories.items()}
        current = claims.get(key, {})
        candidate = local(root, f"project/candidates/{key}/{submission}.json")
        existing = [row for row in histories.get(key, []) if row["submission_id"] == submission]
        if candidate.exists():
            existing.append(read_record(candidate))
        if existing:
            if existing[0]["request_sha256"] != request_sha:
                raise ValueError("Submission id was already used for different content.")
            return existing[0]
        task = task_record(root, workstream_id)
        issues = task_issues(root, task, load_goals(root))
        if issues:
            raise ValueError(" ".join(issues))
        if current and current["workstream_id"] != workstream_id:
            raise ValueError(f"Claim {key} already belongs to {current['workstream_id']}.")
        fields = _checked_claim(root, task, record)
        receipt = {"id": key, "submission_id": submission, "request_sha256": request_sha,
                   "submitted_at": utc_timestamp(), "conflicting_judgment": _contradicts(current, fields)}
        stale = (expected_revision != current.get("revision", 0)
                 or expected_task_revision not in (None, task["revision"])
                 or expected_goal_revision not in (None, task["goal"]["revision"]))
        if stale:
            fields["dependencies"] = record.get("dependencies", [])
            baseline = {**current, "dependencies": [f"{d['id']}@{d['revision']}" for d in current.get("dependencies", [])]}
            proposal = {**receipt, "status": "candidate", "proposal": fields,
                        "expected_revision": expected_revision, "current_revision": current.get("revision", 0),
                        "expected_task_revision": expected_task_revision, "current_task_revision": task["revision"],
                        "expected_goal_revision": expected_goal_revision, "current_goal_revision": task["goal"]["revision"],
                        "path": candidate.relative_to(root).as_posix(),
                        "differences": {k: {"current": baseline.get(k), "submitted": value}
                                        for k, value in fields.items() if baseline.get(k) != value}}
            write_record(candidate, proposal)
            return proposal
        fields["dependencies"] = _pin_dependencies(record.get("dependencies", []), claims)
        revision = expected_revision + 1
        path = local(root, f"project/claims/{key}/{revision:06d}.json")
        item = {**receipt, **fields, "revision": revision, "task_revision": task["revision"],
                "previous_sha256": current.get("sha256", ""),
                "status": "recorded", "path": path.relative_to(root).as_posix(),
                "affected": downstream(claims, {key})}
        dependency_order({**claims, key: item})
        item["sha256"] = digest(item)
        write_record(path, item)
        return item
