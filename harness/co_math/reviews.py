from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from .members import member
from .records import digest, edit_workspace, local, read_record, required, snapshot, source_issues, write_record
from .schemas import utc_timestamp


DECISIONS = ("approve", "request-changes", "self-check", "dispute")


def read_reviews(root: Path, key: str) -> list[dict]:
    reviews = []
    for path in sorted(local(root, f"workstreams/{key}/reviews").glob("*.json")):
        item = read_record(path)
        if "decision" in item:
            if (item["decision"] not in DECISIONS or item["workstream_id"] != key
                    or item["id"] != path.stem or item["target_kind"] not in {"claim", "report"}
                    or digest({k: v for k, v in item.items() if k != "sha256"}) != item.get("sha256")):
                raise ValueError(f"Invalid review record: {path.name}")
        else:
            if (type(item.get("approved")) is not bool or not item.get("reviewer")
                    or item.get("severity") not in {"info", "warning", "blocking"}):
                raise ValueError(f"Invalid legacy review: {path.name}")
            item.update(id=path.stem, target_kind="report", target_id=key,
                        decision="request-changes" if item["severity"] == "blocking" else "legacy")
            item.setdefault("comment", "Read the legacy review before resolving it.")
        reviews.append({**item, "path": path.relative_to(root).as_posix()})
    return reviews


def independence_issue(target: dict, reviewer: dict) -> str:
    key = reviewer["id"]
    if key in target["authors"]:
        return f"{key} contributed to this version. Record a self-check or use a different reviewer."
    if reviewer["role"] == "guest":
        return "Guests can submit evidence or a dispute."
    if target["reviewer"] and key != target["reviewer"]:
        return f"Assigned reviewer: {target['reviewer']}."
    if target["human_review"] and reviewer["kind"] != "human":
        return "This workstream requires an independent human reviewer."
    return ""


def assess(root: Path, target: dict, roster: dict, records: list[dict], conflicts: list[dict]) -> None:
    relevant = [r for r in records if (r["target_kind"], r["target_id"]) == (target["kind"], target["id"])]
    blockers = {r["id"]: r for r in [*relevant, *conflicts] if r["decision"] in {"dispute", "request-changes"}}
    accepted = []
    resolved = set()
    changed = []
    checked = False
    for item in relevant:
        if item.get("fingerprint") != target["fingerprint"]:
            continue
        if item["decision"] == "self-check":
            checked = True
        if item["decision"] != "approve":
            continue
        person = roster.get(item["reviewer"])
        if not person or person["kind"] != item["reviewer_kind"] or independence_issue(target, person):
            continue
        if "evidence" in item:
            issues = source_issues(root, [item["evidence"]])
            if issues:
                changed.extend(issues)
                continue
        accepted.append(item)
        for key, sha in item["resolves"].items():
            if key in blockers and sha == digest(blockers[key]):
                resolved.add(key)
    pending = {key: row for key, row in blockers.items() if key not in resolved}
    target["reviews"] = [*relevant, *conflicts]
    target["blocking"] = list(pending.values())
    target["approvals"] = [item["path"] for item in accepted]
    if pending:
        status = "blocked"
    elif target["issues"]:
        status = "needs_review"
    elif accepted:
        status = "approved"
    elif checked:
        status = "self_checked"
    elif any(row["decision"] == "approve" for row in relevant):
        status = "needs_review"
    else:
        status = "pending"
    target["review_status"] = status
    target["issues"].extend(f"blocking review {key}: {item['comment']}" for key, item in pending.items())
    if not accepted:
        target["issues"].extend(changed)
        target["issues"].append("Missing independent reviewer approval for this version.")


def record_review(workspace: str | Path, target_id: str, *, target_kind: str, reviewer: str,
                  decision: str, expected_sha256: str, comment: str,
                  resolves: list[str] | None = None, evidence: str = "", scope: str = "") -> dict:
    from .study import Study

    if decision not in DECISIONS or target_kind not in {"claim", "report"}:
        raise ValueError("Invalid review target or decision.")
    with edit_workspace(workspace) as root:
        study = Study(root)
        targets = study.claims if target_kind == "claim" else study.reports
        if target_id not in targets:
            raise ValueError(f"Unknown {target_kind}: {target_id}")
        target = targets[target_id]
        if not target["fingerprint"] or expected_sha256 != target["fingerprint"]:
            raise ValueError("The review target changed. Re-read the current sources and review-queue.")
        person = member(root, reviewer)
        if decision in {"approve", "request-changes"}:
            issue = independence_issue(target, person)
            if issue:
                raise ValueError(issue)
        if decision == "approve" and target["source_issues"]:
            raise ValueError(" ".join(target["source_issues"]))
        if resolves and decision != "approve":
            raise ValueError("Only an independent approval can resolve a blocking review.")
        if decision == "dispute" and not evidence:
            raise ValueError("A dispute needs a source and a concrete review question.")
        pending = {item["id"]: item for item in target["blocking"]}
        if set(resolves or []) - pending.keys():
            raise ValueError("The specified blocker does not belong to this version's open review queue.")
        key = uuid4().hex
        result = {
            "id": key, "target_kind": target_kind, "target_id": target_id,
            "workstream_id": target["workstream_id"], "revision": target["revision"],
            "fingerprint": target["fingerprint"], "sources": target["sources"],
            "reviewer": reviewer, "reviewer_kind": person["kind"], "authors": target["authors"],
            "decision": decision, "comment": required(comment, "Review reasoning"),
            "approved": decision == "approve", "timestamp": utc_timestamp(),
            "severity": "blocking" if decision in {"dispute", "request-changes"} else "info",
            "resolves": {name: digest(pending[name]) for name in resolves or []},
        }
        if evidence:
            result["evidence"] = {**snapshot(root, evidence), "scope": required(scope, "Evidence scope")}
        result["sha256"] = digest(result)
        write_record(local(root, f"workstreams/{target['workstream_id']}/reviews/{key}.json"), result)
        return result
