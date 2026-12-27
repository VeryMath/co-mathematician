from __future__ import annotations

import hashlib
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from .claims import claim_pin
from .records import edit_workspace, local, read_record, snapshot, write_record, write_text
from .schemas import utc_timestamp
from .study import Study


def _link(label: str, path: str) -> str:
    return f"[{label}](../{quote(path)})"


def paper_state(study: Study, output: Path) -> str:
    if not output.is_file():
        return "missing"
    sha = hashlib.sha256(output.read_bytes()).hexdigest()
    for path in sorted(local(study.root, "final/revisions").glob("*.json")):
        record = read_record(path)
        if record["sha256"] == sha:
            if study.outdated(record):
                return "needs_review"
            return "complete" if record["complete"] else "partial"
    return "draft"


def _claim_section(study: Study, key: str) -> str:
    claim = study.claims[key]
    label = f"{key}@{claim['revision']}"
    dependencies = ", ".join(f"{ref['id']}@{ref['revision']}" for ref in claim["dependencies"])
    lines = [
        f"### {_link(label, claim['path'])} · {claim['judgment']}",
        "", claim["statement"], "", f"- Assumptions: {claim['assumptions']}",
        f"- Dependencies: {dependencies or 'none'}",
        f"- Reviews: {', '.join(_link('review', path) for path in claim['approvals'])}",
    ]
    for item in claim["evidence"]:
        detail = ", ".join(f"{field}: {item[field]}" for field in (
            "locator", "verification", "compilation", "placeholders", "axioms", "correspondence",
        ) if field in item)
        lines.append(f"- {_link(item['kind'], item['path'])} · {item['scope']}" + (f" ({detail})" if detail else ""))
    return "\n".join(lines)


def render_final(workspace: str | Path, *, overwrite: bool = False, outline: bool = False,
                 complete: bool = False) -> Path:
    if outline and complete:
        raise ValueError("An outline cannot be marked complete.")
    with edit_workspace(workspace) as root:
        name = "working_paper_outline.md" if outline else "working_paper.md"
        output = local(root, f"final/{name}")
        if output.exists() and not overwrite:
            raise FileExistsError(f"{name} already exists. Keep your edits or use render-final --overwrite.")
        study = Study(root)
        if complete and study.completion_issues:
            raise ValueError(" ".join(study.completion_issues))
        if not study.ready:
            raise ValueError("No reviewed workstream reports are ready to render.")
        key = uuid4().hex
        stamp = utc_timestamp()
        status = "outline" if outline else "complete" if complete else "partial"
        lines = [
            "# Working Paper", "", f"- status: {status}", f"- rendered_at: {stamp}",
            f"- {_link('Source versions', f'final/revisions/{key}.json')}", "",
            "## Research Question and Assumptions", "", study.goals.get("research_question", {}).get("text", ""),
            "", "## Results and Proofs", "",
        ]
        claims = [claim for claim in study.claims.values() if claim["workstream_id"] in study.ready]
        for claim in claims:
            lines.extend((_claim_section(study, claim["id"]), ""))
        lines.extend(("## Limitations and Open Questions", ""))
        lines.extend(f"- {issue}" for issue in study.completion_issues)
        for task, issues in study.coverage()["rejected_workstreams"].items():
            lines.append(f"- Excluded {task}: {issues[0]}")
        lines.extend(("", "## Reviewed Source Reports", ""))
        for task in study.ready:
            row = study.reports[task]
            link = _link(task, row["sources"]["report"]["path"])
            reviews = " ".join(_link("review", path) for path in row["approvals"])
            lines.append(f"- {link} · {reviews}")
            if not outline:
                lines.extend(("", study.texts[task].strip(), ""))
        content = "\n".join(lines).strip() + "\n"
        reviewed = [*claims, *(study.reports[task] for task in study.ready)]
        archive = {
            "rendered_at": stamp, "complete": complete, "status": status, "filename": name,
            "question": study.goals.get("research_question", {}).get("text", ""),
            "reviews": [snapshot(root, path) for target in reviewed for path in target["approvals"]],
            "required_goals": study.coverage()["required_goals"],
            "reports": {task: study.reports[task]["fingerprint"] for task in study.ready},
            "report_sources": {task: study.reports[task]["sources"] for task in study.ready},
            "claims": [claim_pin(claim) for claim in claims],
            "sha256": hashlib.sha256(content.encode()).hexdigest(), "content": content,
        }
        write_record(local(root, f"final/revisions/{key}.json"), archive)
        write_text(output, content, replace=overwrite)
        return output
