from __future__ import annotations

import json
from pathlib import Path

from .schemas import VALID_SKILL_HANDOFF_MODES
from .skill_handoff import record_skill_handoff
from .project import PROJECT_FILENAME, read_project
from .records import edit_workspace
from .skill_sources import register_source, remove_source, sources
from .skills import locate, refresh_skill_registry, suggest_skills


def register_skill_commands(subparsers):
    commands = subparsers.add_parser("skill-source", help="Manage local source paths").add_subparsers(
        dest="action", required=True)
    for action in ("add", "remove", "list", "locate"):
        command = commands.add_parser(action)
        command.add_argument("--repo-root", "--project", dest="repo_root", default=".", type=Path)
        command.add_argument("--workspace", type=Path)
        command.set_defaults(func=_source)
        if action == "add":
            command.add_argument("--repo", action="append", type=Path, required=True)
        if action == "remove":
            command.add_argument("--repository", required=True)
        if action == "locate":
            command.add_argument("--skill", required=True)
            command.add_argument("--skill-path", default="")
            command.add_argument("--task", default="")
    for name, help_text, fn in [
        ("refresh-skills", "Refresh the project method directory", _refresh),
        ("suggest-skills", "Find up to three relevant methods", _suggest),
        ("skill-handoff", "Record a method and its research outputs", _handoff),
    ]:
        parser = subparsers.add_parser(name, help=help_text)
        parser.add_argument("--workspace", type=Path)
        parser.add_argument("--repo-root", "--project", dest="repo_root", default=".", type=Path)
        parser.add_argument("--task", default="", help="Use this task's recorded VeryMath lock")
        parser.add_argument("--json", action="store_true")
        parser.set_defaults(func=fn)
        if name == "suggest-skills":
            parser.add_argument("--query", required=True)
            parser.add_argument("--limit", type=int, default=3)
            parser.add_argument("--no-refresh", action="store_true")
        elif name == "skill-handoff":
            parser.add_argument("--skill", required=True)
            parser.add_argument("--mode", choices=VALID_SKILL_HANDOFF_MODES, required=True)
            parser.add_argument("--reason", required=True)
            parser.add_argument("--query", default="")
            parser.add_argument("--skill-path", default="")
            parser.add_argument("--status", default="active")
            parser.add_argument("--workstream", default="")
            parser.add_argument("--output", action="append", default=[], help="Workspace-relative file")
            parser.add_argument("--program", action="append", default=[], help="Package-relative file")


def _workspace(args):
    if not args.workspace and (args.repo_root / PROJECT_FILENAME).exists():
        return read_project(args.repo_root).workspace
    return args.workspace or args.repo_root / "workspace"


def _source(args):
    root = args.repo_root
    if args.action == "locate":
        path, _ = locate(root, args.skill, task=args.task, skill_path=args.skill_path)
        print(path)
        return 0
    if args.action != "list":
        with edit_workspace(_workspace(args)):
            if args.action == "remove":
                remove_source(root, args.repository)
            else:
                for directory in args.repo:
                    register_source(root, directory)
    print(json.dumps(sources(root), ensure_ascii=False, indent=2))
    return 0


def _refresh(args):
    data = refresh_skill_registry(_workspace(args), repo_root=args.repo_root, task=args.task)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("Refreshed project skill registry:", _workspace(args) / "project/skill_registry.json")
        for skill in data["skills"]:
            print(f"- {skill['name']}: {skill['path']}")
    return 0


def _suggest(args):
    matches = suggest_skills(_workspace(args), args.query, repo_root=args.repo_root,
                             refresh=not args.no_refresh, limit=args.limit, task=args.task)
    if args.json:
        print(json.dumps(matches, ensure_ascii=False, indent=2))
    elif not matches:
        print("没有找到合适的方法。请补充数学对象、要检查的结论或所需产物。"
              if not args.query.isascii() else
              "No suitable skill found. Specify the mathematical object, claim or expected output.")
        return 1
    else:
        for match in matches:
            print(f"{match['name']}  [{match.get('source_status', 'unverified')}]  {match['path']}")
            zh = not args.query.isascii()
            print("  匹配内容" if zh else "  Matched", ", ".join(match["matched"]))
            labels = {"use":"用途", "input":"所需材料", "check":"核对方式", "exclude":"应避免", "runtime":"运行条件"}
            for field in ("use", "input", "check", "exclude", "runtime"):
                if match[field]:
                    print(" ", labels[field] if zh else field, "·", match[field])
    return 0


def _handoff(args):
    record = record_skill_handoff(_workspace(args), skill=args.skill, mode=args.mode,
                                  reason=args.reason, query=args.query,
                                  repo_root=args.repo_root, task=args.task, workstream=args.workstream,
                                  outputs=args.output, programs=args.program,
                                  skill_path=args.skill_path, status=args.status)
    if args.json:
        print(json.dumps(record, ensure_ascii=False, indent=2))
    else:
        print(f"Recorded skill handoff: {record['skill']} ({record['mode']})")
    return 0
