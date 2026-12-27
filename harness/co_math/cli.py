from __future__ import annotations

import argparse
import json
from pathlib import Path

from .agent_skill import TOOL_VERSION
from .collaboration_cli import add_mine, register_collaboration_commands
from .context import project_summary, render_next, render_resume
from .gating import check_gate
from .messages import append_message
from .project import (
    DEFAULT_PROJECTS_HOME,
    Project,
    archive_project,
    configure_projects_home,
    create_project,
    list_projects,
    projects_home as get_projects_home,
    reopen_project,
    resolve_project,
)
from .reports import render_final
from .schemas import (
    VALID_MESSAGE_TYPES,
    VALID_WORKSTREAM_KINDS,
)
from .skill_cli import register_skill_commands
from .workspace import init_workspace, new_workstream


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"ERROR: {exc}")
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="co-math")
    parser.add_argument("--version", action="version", version=TOOL_VERSION)
    subparsers = parser.add_subparsers(dest="command", required=True)

    setup_parser = subparsers.add_parser(
        "setup", help="Choose the parent directory for Co-Math projects"
    )
    setup_parser.add_argument(
        "--projects-home", default=str(DEFAULT_PROJECTS_HOME)
    )
    setup_parser.add_argument("--json", action="store_true")
    setup_parser.set_defaults(func=_cmd_setup)

    new_parser = subparsers.add_parser(
        "new", help="Create an independent Co-Math project"
    )
    new_parser.add_argument("name")
    new_parser.add_argument("--projects-home")
    new_parser.add_argument("--no-git", action="store_true")
    new_parser.add_argument("--question", default="")
    new_parser.add_argument("--language", default="")
    new_parser.add_argument("--material", default="")
    new_parser.add_argument("--outcome", default="")
    new_parser.add_argument("--reconsider", default="")
    new_parser.add_argument("--json", action="store_true")
    new_parser.set_defaults(func=_cmd_new_project)

    list_parser = subparsers.add_parser("list", help="List Co-Math projects")
    list_parser.add_argument("--projects-home")
    list_parser.add_argument("--json", action="store_true")
    list_parser.set_defaults(func=_cmd_list_projects)

    status_parser = subparsers.add_parser(
        "status", help="Show the current project state"
    )
    _add_project_target(status_parser)
    status_parser.add_argument("--json", action="store_true")
    status_parser.set_defaults(func=_cmd_project_status)

    resume_parser = subparsers.add_parser(
        "resume", help="Summarize a project before continuing"
    )
    _add_project_target(resume_parser)
    resume_parser.add_argument("--json", action="store_true")
    resume_parser.set_defaults(func=_cmd_project_resume)

    next_parser = subparsers.add_parser(
        "next", help="Show one useful next project action"
    )
    _add_project_target(next_parser)
    add_mine(next_parser)
    next_parser.add_argument("--json", action="store_true")
    next_parser.set_defaults(func=_cmd_project_next)

    archive_parser = subparsers.add_parser(
        "archive", help="Archive a project without deleting its files"
    )
    _add_project_target(archive_parser)
    archive_parser.add_argument("--json", action="store_true")
    archive_parser.set_defaults(func=_cmd_project_archive)

    reopen_parser = subparsers.add_parser(
        "reopen", help="Reopen an archived project"
    )
    _add_project_target(reopen_parser)
    reopen_parser.add_argument("--json", action="store_true")
    reopen_parser.set_defaults(func=_cmd_project_reopen)

    init_parser = subparsers.add_parser("init", help="Initialize workspace scaffold")
    init_parser.add_argument("--workspace", default="workspace")
    init_parser.set_defaults(func=_cmd_init)

    message_parser = subparsers.add_parser("append-message", help="Append JSONL message")
    message_parser.add_argument("--workspace", default="workspace")
    message_parser.add_argument("--sender", required=True)
    message_parser.add_argument("--recipient", required=True)
    message_parser.add_argument("--type", dest="message_type", choices=VALID_MESSAGE_TYPES, required=True)
    message_parser.add_argument("--content", required=True)
    message_parser.add_argument("--provenance", action="append", default=[])
    message_parser.add_argument("--uncertainty", action="append", default=[])
    message_parser.set_defaults(func=_cmd_append_message)

    ws_parser = subparsers.add_parser("new-workstream", help="Create approved-goal workstream")
    ws_parser.add_argument("--workspace", default="workspace")
    ws_parser.add_argument("--goal-id", required=True)
    ws_parser.add_argument("--title", required=True)
    ws_parser.add_argument("--kind", choices=VALID_WORKSTREAM_KINDS, required=True)
    assignment = ws_parser.add_mutually_exclusive_group()
    assignment.add_argument("--owner")
    assignment.add_argument("--unassigned", dest="owner", action="store_const", const="")
    ws_parser.add_argument("--executor", default="")
    ws_parser.add_argument("--reviewer", default="")
    ws_parser.add_argument("--human-review", action="store_true")
    ws_parser.add_argument("--optional", action="store_true")
    ws_parser.add_argument("--json", action="store_true")
    ws_parser.add_argument(
        "--input", dest="inputs", action="append", default=[],
        help="Reuse an existing workspace-relative file without copying; repeat for multiple inputs",
    )
    ws_parser.set_defaults(func=_cmd_new_workstream)

    gate_parser = subparsers.add_parser("check-gate", help="Check a harness gate")
    gate_parser.add_argument("--workspace", default="workspace")
    gate_parser.add_argument(
        "--gate",
        choices=("goal_approval", "workstream_completion", "final_render", "project_completion"),
        required=True,
    )
    gate_parser.add_argument("--goal-id")
    gate_parser.add_argument("--workstream-id")
    gate_parser.add_argument("--json", action="store_true")
    gate_parser.set_defaults(func=_cmd_check_gate)

    render_parser = subparsers.add_parser("render-final", help="Render final working paper")
    render_parser.add_argument("--workspace", default="workspace")
    render_parser.add_argument("--complete", action="store_true", help="Require all mandatory goals and evidence")
    render_parser.add_argument("--outline", action="store_true", help="Create a paper outline with links to reviewed reports")
    render_parser.add_argument(
        "--overwrite", action="store_true",
        help="Replace the selected output file; existing edits will be lost",
    )
    render_parser.set_defaults(func=_cmd_render_final)

    register_skill_commands(subparsers)
    register_collaboration_commands(subparsers)

    return parser


def _cmd_setup(args: argparse.Namespace) -> int:
    home = configure_projects_home(args.projects_home)
    output = {"projects_home": str(home)}
    if args.json:
        _print_json(output)
    else:
        print(f"Co-Math projects directory: {home}")
    return 0


def _cmd_new_project(args: argparse.Namespace) -> int:
    project, git_initialized = create_project(
        args.name,
        projects_home_path=args.projects_home,
        initialize_git=not args.no_git,
        question=args.question, language=args.language, material=args.material,
        outcome=args.outcome, reconsider=args.reconsider,
    )
    output = {
        "name": project.name,
        "path": str(project.root),
        "workspace": str(project.workspace),
        "git_initialized": git_initialized,
        "next_action": "Open this directory in your coding agent.",
    }
    if args.json:
        _print_json(output)
    else:
        print(f"Created Co-Math project: {project.name}")
        print(f"Path: {project.root}")
        if not args.no_git and not git_initialized:
            print("Git was not initialized; run git init in the project if needed.")
        print("Next: Open this directory in your coding agent.")
    return 0


def _cmd_list_projects(args: argparse.Namespace) -> int:
    home = get_projects_home(args.projects_home)
    found = list_projects(args.projects_home)
    output = [
        {
            "name": project.name,
            "path": str(project.root),
            "workspace": str(project.workspace),
            **project_summary(project),
        }
        for project in found
    ]
    if args.json:
        _print_json(output)
    elif not output:
        print(f"No Co-Math projects found under {home}.")
    else:
        for item in output:
            print(f"{item['name']}: {item['path']}")
            print(f"  {item['current']}")
            print(f"  Next: {item['next_action']}")
    return 0


def _cmd_project_status(args: argparse.Namespace) -> int:
    summary = project_summary(_project_from_args(args))
    if args.json:
        _print_json(summary)
    else:
        print(render_resume(summary))
    return 1 if summary["status"] == "invalid" else 0


def _cmd_project_resume(args: argparse.Namespace) -> int:
    summary = project_summary(_project_from_args(args))
    if args.json:
        _print_json(summary)
    else:
        print(render_resume(summary))
    return 1 if summary["status"] == "invalid" else 0


def _cmd_project_next(args: argparse.Namespace) -> int:
    summary = project_summary(_project_from_args(args), args.mine)
    if args.json:
        _print_json(summary)
    else:
        print(render_next(summary))
    return 1 if summary["status"] == "invalid" else 0


def _cmd_project_archive(args: argparse.Namespace) -> int:
    project = _project_from_args(args)
    archive_project(project)
    summary = project_summary(project)
    if args.json:
        _print_json(summary)
    else:
        print(f"Archived Co-Math project: {project.name}")
        print(f"Path: {project.root}")
    return 0


def _cmd_project_reopen(args: argparse.Namespace) -> int:
    project = _project_from_args(args)
    reopen_project(project)
    summary = project_summary(project)
    if args.json:
        _print_json(summary)
    else:
        print(f"Reopened Co-Math project: {project.name}")
        print(render_next(summary))
    return 0


def _cmd_init(args: argparse.Namespace) -> int:
    root = init_workspace(args.workspace)
    print(f"Initialized workspace: {Path(root)}")
    return 0


def _cmd_append_message(args: argparse.Namespace) -> int:
    record = append_message(
        args.workspace,
        sender=args.sender,
        recipient=args.recipient,
        message_type=args.message_type,
        content=args.content,
        provenance=args.provenance,
        uncertainty=args.uncertainty,
    )
    print(json.dumps(record, ensure_ascii=False))
    return 0


def _cmd_new_workstream(args: argparse.Namespace) -> int:
    path = new_workstream(
        args.workspace,
        goal_id=args.goal_id,
        title=args.title,
        kind=args.kind,
        inputs=args.inputs,
        owner=args.owner, executor=args.executor, reviewer=args.reviewer,
        optional=args.optional, human_review=args.human_review,
    )
    if args.json:
        _print_json({"id": path.name, "path": str(path), "revision": 1})
    else:
        print(f"Created workstream: {path}")
    return 0


def _cmd_check_gate(args: argparse.Namespace) -> int:
    result = check_gate(
        args.workspace,
        args.gate,
        goal_id=args.goal_id,
        workstream_id=args.workstream_id,
    )
    if args.json:
        print(
            json.dumps(
                {
                    "gate": result.gate,
                    "passed": result.passed,
                    "issues": result.issues,
                    "details": result.details,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"{'PASS' if result.passed else 'FAIL'} {result.gate}")
        for issue in result.issues:
            print(f"- {issue}")
    return 0 if result.passed else 1


def _cmd_render_final(args: argparse.Namespace) -> int:
    path = render_final(args.workspace, overwrite=args.overwrite, outline=args.outline, complete=args.complete)
    label = "outline" if args.outline else "complete working paper" if args.complete else "partial working paper"
    print(f"Rendered {label}: {path}")
    return 0


def _add_project_target(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--project",
        help="Project directory; defaults to discovery from the current directory",
    )


def _project_from_args(args: argparse.Namespace) -> Project:
    return resolve_project(getattr(args, "project", None))


def _print_json(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
