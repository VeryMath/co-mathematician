from __future__ import annotations

import hashlib
from difflib import unified_diff
from importlib import resources
from pathlib import Path

from .records import edit_workspace, local, read_record, write_record, write_text


SKILL_RELATIVE_PATH = Path(".agents/skills/co-mathematician/SKILL.md")
TOOL_VERSION = "0.5.0"
GUIDANCE_VERSION = "0.5.0"
PROJECT_FORMAT = 2

AGENTS_TEXT = """# Co-Math Project

This directory is a persistent mathematical research project.

1. Read `.agents/skills/co-mathematician/SKILL.md` before managing the project.
2. Run `co-math resume --project .` at the start of a session.
3. Keep durable research state under `workspace/`.
4. Do not start workstreams before the user approves their goals.
5. Keep failed attempts, uncertainty, and independent reviews visible.
6. Run `co-math next --mine` to resume personal work. For a team, supply the member id.
7. Review exact revisions. Run `co-math check-gate --gate project_completion` before closing.
"""

CLAUDE_TEXT = """# Claude Code Entry

Read and follow `AGENTS.md`, then read
`.agents/skills/co-mathematician/SKILL.md` before managing this project.
"""


def skill_text() -> str:
    resource = resources.files("harness.co_math.resources").joinpath(
        "co_mathematician_skill.md"
    )
    return resource.read_text(encoding="utf-8")


def write_project_format(workspace: Path) -> dict:
    data = {"project_format": PROJECT_FORMAT, "tool_version": TOOL_VERSION,
            "guidance_version": GUIDANCE_VERSION,
            "guidance_sha256": hashlib.sha256(skill_text().encode()).hexdigest()}
    write_record(local(workspace, "project/format.json"), data, replace=True)
    return data


def project_diagnosis(workspace: Path, *, show_diff: bool = False) -> dict:
    path = local(workspace, "project/format.json")
    recorded = read_record(path) if path.exists() else {"project_format": 1}
    guidance = local(workspace.parent, SKILL_RELATIVE_PATH)
    old = guidance.read_bytes() if guidance.exists() else b""
    current = hashlib.sha256(old).hexdigest()
    proposed = skill_text()
    result = {"recorded": recorded, "tool_version": TOOL_VERSION, "project_format": PROJECT_FORMAT,
              "guidance_version": GUIDANCE_VERSION, "installed_sha256": current,
              "matches_distribution": old == proposed.encode(),
              "locally_modified": current != recorded.get("guidance_sha256") if "guidance_sha256" in recorded else None}
    if show_diff:
        result["diff"] = "".join(unified_diff(old.decode().splitlines(True), proposed.splitlines(True),
                                              fromfile="installed", tofile="packaged"))
    return result


def upgrade_guidance(workspace: Path, expected_sha256: str) -> dict:
    with edit_workspace(workspace) as root:
        diagnosis = project_diagnosis(root)
        if diagnosis["recorded"]["project_format"] > PROJECT_FORMAT:
            raise ValueError("This project uses a newer project format.")
        if diagnosis["installed_sha256"] != expected_sha256:
            raise ValueError("Read doctor --diff and use the current installed_sha256 before upgrading.")
        target = local(root.parent, SKILL_RELATIVE_PATH)
        if target.exists() and not diagnosis["matches_distribution"]:
            backup = local(root.parent, f".co-math/backups/{expected_sha256}.md")
            ignore = local(root.parent, ".co-math/.gitignore")
            if not ignore.exists():
                write_text(ignore, "*\n")
            if not backup.exists():
                write_text(backup, target.read_bytes().decode())
            if hashlib.sha256(backup.read_bytes()).hexdigest() != expected_sha256:
                raise ValueError("The existing local backup differs from the project guidance.")
        if not diagnosis["matches_distribution"]:
            write_text(target, skill_text(), replace=True)
        return write_project_format(root)


def write_project_agent_files(project_root: Path) -> Path:
    root = Path(project_root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Project root must be a directory, not a symlink: {root}")

    skill_path = local(root, SKILL_RELATIVE_PATH)
    for path, content in ((skill_path, skill_text()), (local(root, "AGENTS.md"), AGENTS_TEXT),
                          (local(root, "CLAUDE.md"), CLAUDE_TEXT)):
        if path.exists() and not path.is_file():
            raise ValueError(f"Co-Math project file is not a regular file: {path}")
        if not path.exists():
            write_text(path, content)
    return skill_path
