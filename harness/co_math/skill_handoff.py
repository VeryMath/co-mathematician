from __future__ import annotations

import json
from pathlib import Path

from .records import edit_workspace, local, required, snapshot, write_text
from .skills import locate
from .workspace import task_record
from .schemas import (
    VALID_SKILL_HANDOFF_MODES,
    SkillHandoffRecord,
    utc_timestamp,
)


def record_skill_handoff(
    workspace: str | Path,
    *,
    skill: str,
    mode: str,
    reason: str,
    query: str = "",
    skill_path: str = "",
    status: str = "active",
    repo_root: str | Path = ".",
    task: str = "",
    workstream: str = "",
    outputs: list[str] | None = None,
    programs: list[str] | None = None,
) -> SkillHandoffRecord:
    if mode not in VALID_SKILL_HANDOFF_MODES:
        raise ValueError(f"Unsupported skill handoff mode: {mode}")

    with edit_workspace(workspace) as root:
        path, source = locate(Path(repo_root), skill, task=task, skill_path=skill_path)
        source.pop("catalog", None)
        source.pop("description", None)
        record: SkillHandoffRecord = {
            "timestamp": utc_timestamp(), "skill": skill, "mode": mode,
            "status": required(status, "Status"), "reason": required(reason, "Reason"),
            "query": query, "skill_path": source["path"], "source": source, "task": task,
            "programs": [snapshot(path.parent, p) for p in programs or []],
            "outputs": [snapshot(root, p) for p in outputs or []],
            "workstream": workstream,
            "workstream_revision": task_record(root, workstream).get("revision", 0) if workstream else None,
        }
        records = [*read_skill_handoffs(root), record]
        project = local(root, "project")
        content = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
        write_text(project / "skill_handoffs.jsonl", content, replace=True)
        _write_markdown(project / "SKILL_HANDOFFS.md", records)
    return record


def read_skill_handoffs(workspace: str | Path) -> list[SkillHandoffRecord]:
    path = local(Path(workspace), "project/skill_handoffs.jsonl")
    if not path.exists():
        return []
    records: list[SkillHandoffRecord] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def _write_markdown(path: Path, records: list[SkillHandoffRecord]) -> None:
    lines = [
        "# Skill Handoffs",
        "",
        "This file records when the workspace delegates inner workflow control to a project-local domain Skill.",
        "",
    ]
    if not records:
        lines.append("No skill handoffs have been recorded.")
    for record in records:
        lines.extend(
            [
                f"## {record['skill']}",
                "",
                f"- timestamp: `{record['timestamp']}`",
                f"- mode: `{record['mode']}`",
                f"- status: `{record['status']}`",
                f"- skill_path: `{record['skill_path']}`",
                *([f"- query: {record['query']}"] if record["query"] else []),
                f"- reason: {record['reason']}",
                "",
            ]
        )
        if "source" in record:
            source = record["source"]
            lines.extend([f"- source: {source['source_status']} {source.get('commit', '')}".rstrip(),
                          f"- version: {source.get('version') or 'unversioned'}"])
            if record.get("task"):
                lines.append(f"- task: {record['task']}")
            if source.get("lock_revision"):
                lines.append(f"- lock: {source['lock_revision']}")
            if record.get("workstream"):
                lines.append(f"- workstream: {record['workstream']} {record['workstream_revision']}")
            for group in ("programs", "outputs"):
                lines.extend(f"- {group}: `{r['path']}` `{r['sha256']}`" for r in record[group])
            lines.append("")
    write_text(path, "\n".join(lines).rstrip() + "\n", replace=True)
