from __future__ import annotations

from pathlib import Path

from .records import edit_workspace, identifier, local, read_record, required, write_record
from .schemas import utc_timestamp


ROLES = ("lead", "coordinator", "member", "reviewer", "guest")
KINDS = ("human", "agent")
SOLO = {"id": "solo", "name": "个人研究者", "kind": "human", "role": "lead", "scope": "private"}


def members(root: Path) -> dict[str, dict]:
    roster = {}
    for path in sorted(local(root, "project/members").glob("*.json")):
        item = read_record(path)
        key = identifier(item["id"])
        if (key != path.stem or key == "solo" or item["role"] not in ROLES
                or item["kind"] not in KINDS or key.casefold() in {i.casefold() for i in roster}):
            raise ValueError(f"Inconsistent member record: {path.name}")
        roster[key] = item
    return roster


def member(root: Path, key: str, *, responsible: bool = False) -> dict:
    roster = members(root)
    if key == "solo":
        if any(item["kind"] == "human" for item in roster.values()):
            raise ValueError("Choose a registered member in a team project.")
        return SOLO
    if identifier(key) not in roster:
        raise ValueError(f"Unknown project member: {key}")
    result = roster[key]
    if responsible and (result["kind"] != "human" or result["role"] == "guest"):
        raise ValueError(f"A human member must take responsibility for this task: {key}")
    return result


def register_member(workspace: str | Path, key: str, *, name: str, role: str = "member",
                    kind: str = "human", scope: str = "private") -> dict:
    if identifier(key).casefold() == "solo" or role not in ROLES or kind not in KINDS:
        raise ValueError("Invalid member id, role or kind. The solo id is reserved.")
    if kind == "agent" and role in {"lead", "coordinator"}:
        raise ValueError("A project lead or coordinator must be a person.")
    with edit_workspace(workspace) as root:
        if key.casefold() in {i.casefold() for i in members(root)}:
            raise ValueError(f"Member already exists: {key}")
        item = {"id": key, "name": required(name, "Member name"), "role": role, "kind": kind,
                "scope": required(scope, "Sharing scope"), "joined_at": utc_timestamp()}
        write_record(local(root, f"project/members/{key}.json"), item)
        return item


def validate_assignment(root: Path, owner: str, executor: str, reviewer: str) -> None:
    if owner:
        member(root, owner, responsible=True)
    if executor:
        member(root, executor)
    if reviewer:
        reviewer_record = member(root, reviewer)
        if reviewer_record["role"] == "guest" or reviewer in {owner, executor}:
            raise ValueError("Assign an independent reviewer outside the author and executor list.")
