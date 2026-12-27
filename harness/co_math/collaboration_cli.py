from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import yaml

from .agent_skill import project_diagnosis, upgrade_guidance
from .claims import EVIDENCE_TYPES, JUDGMENTS, record_claim
from .goals import confirm_goal, propose_goal
from .members import KINDS, ROLES, register_member
from .project import resolve_project
from .records import local
from .reviews import DECISIONS, record_review
from .study import Study
from .tasks import change_task
from .views import evidence_ledger, handoff, overview, review_queue
from .workspace import read_yaml


def add_mine(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--mine", nargs="?", const=os.environ.get("CO_MATH_MEMBER") or "solo", default="",
                        help="Use a member id, CO_MATH_MEMBER, or solo in a personal project")


def register_collaboration_commands(subparsers) -> None:
    def command(name: str, help_text: str, *, project: bool = False) -> argparse.ArgumentParser:
        parser = subparsers.add_parser(name, help=help_text)
        if project:
            parser.add_argument("--project")
        else:
            parser.add_argument("--workspace", default="workspace")
        parser.add_argument("--json", action="store_true")
        parser.set_defaults(func=_run)
        return parser

    doctor = command("doctor", "Inspect versions, local edits and project records without writing", project=True)
    doctor.add_argument("--diff", action="store_true")
    doctor.add_argument("--check", action="store_true",
                        help="Return a failing status for outdated dependencies, reviews or unresolved conflicts")
    upgrade = command("upgrade", "Install the reviewed guidance and back up the previous copy", project=True)
    upgrade.add_argument("--expected-sha256", required=True)
    entry = command("add-member", "Register a person or a named agent session")
    entry.add_argument("id")
    entry.add_argument("--name", required=True)
    entry.add_argument("--kind", choices=KINDS, default="human")
    entry.add_argument("--role", choices=ROLES, default="member")
    entry.add_argument("--scope", default="private")
    command("join", "Inspect project goals, participants, assignments and source versions")

    goal = command("propose-goal", "Record a new draft or revise a goal, preserving earlier decisions")
    goal.add_argument("id")
    goal.add_argument("--statement", required=True)
    goal.add_argument("--assumptions", required=True)
    goal.add_argument("--criteria", required=True)
    goal.add_argument("--require-claim", action="append", metavar="ID")
    goal.add_argument("--optional", action="store_true")
    goal.add_argument("--expected-revision", type=int, required=True)
    approval = command("confirm-goal", "Record an explicit user decision for the reviewed draft")
    approval.add_argument("id")
    approval.add_argument("--by", default="solo")
    approval.add_argument("--confirmation", required=True)
    approval.add_argument("--expected-revision", type=int, required=True)
    approval.add_argument("--expected-sha256", required=True)

    take = command("claim-workstream", "Take an unassigned task")
    refresh = command("refresh-workstream", "Explicitly rebind a task to current goal and input versions")
    transfer = command("handoff", "Show a handoff or transfer a task with --to")
    for parser in (take, refresh, transfer):
        parser.add_argument("id")
        parser.add_argument("--member", default=os.environ.get("CO_MATH_MEMBER") or "solo")
        parser.add_argument("--expected-revision", type=int, required=parser is not transfer)
        parser.add_argument("--reviewer")
        parser.add_argument("--executor")
        parser.add_argument("--author", action="append")
    refresh.add_argument("--reason", required=True)
    refresh.add_argument("--input", action="append")
    transfer.add_argument("--to")
    for name in ("result", "unresolved", "next-action", "criteria"):
        transfer.add_argument(f"--{name}", default="")

    claim = command("record-claim", "Submit a revision with evidence or a workspace-relative YAML record")
    claim.add_argument("id")
    claim.add_argument("--workstream-id", required=True)
    claim.add_argument("--expected-revision", type=int, required=True)
    claim.add_argument("--expected-task-revision", type=int)
    claim.add_argument("--expected-goal-revision", type=int)
    claim.add_argument("--submission-id", default="")
    claim.add_argument("--record")
    claim.add_argument("--statement")
    claim.add_argument("--assumptions")
    claim.add_argument("--judgment", choices=JUDGMENTS)
    claim.add_argument("--evidence", action="append")
    claim.add_argument("--type", choices=EVIDENCE_TYPES)
    claim.add_argument("--scope")
    claim.add_argument("--locator")
    claim.add_argument("--verification", choices=("tested", "unverified", "failed"))
    claim.add_argument("--author", action="append")
    claim.add_argument("--depends-on", action="append", metavar="ID@REVISION")
    claim.add_argument("--reviewer")
    inspect = command("show-claim", "Read the current claim or one saved revision")
    inspect.add_argument("id")
    inspect.add_argument("--revision", type=int)
    impact = command("impact", "Show downstream claims, tasks and drafts that use this result")
    impact.add_argument("id")
    ledger = command("evidence", "Export selected current claim records for local drafting")
    ledger.add_argument("ids", nargs="+")
    ledger.set_defaults(json=True)
    queue = command("review-queue", "List review targets, fingerprints, authors and unresolved objections")
    add_mine(queue)
    review = command("review", "Record an independent review, self-check or evidence-backed dispute")
    review.add_argument("id")
    review.add_argument("--target", choices=("claim", "report"), required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--decision", choices=DECISIONS, required=True)
    review.add_argument("--expected-sha256", required=True)
    review.add_argument("--comment", required=True)
    review.add_argument("--resolves", action="append")
    review.add_argument("--evidence", default="")
    review.add_argument("--scope", default="")


def _claim(args: argparse.Namespace, root: Path) -> dict:
    if args.record:
        if any(value is not None for value in (
            args.statement, args.assumptions, args.judgment, args.evidence, args.type, args.scope,
            args.locator, args.verification, args.author, args.depends_on, args.reviewer,
        )):
            raise ValueError("Choose --record or supply the claim fields directly.")
        data = read_yaml(local(root, args.record))
        if not isinstance(data, dict):
            raise ValueError("A claim record must be a YAML mapping.")
    else:
        extra = {k: v for k, v in {"locator": args.locator, "verification": args.verification}.items() if v}
        data = {
            "statement": args.statement, "assumptions": args.assumptions, "judgment": args.judgment,
            "authors": args.author, "dependencies": args.depends_on or [], "reviewer": args.reviewer,
            "evidence": [{"kind": args.type, "path": path, "scope": args.scope, **extra}
                         for path in args.evidence or []],
        }
    return record_claim(root, args.id, workstream_id=args.workstream_id, expected_revision=args.expected_revision,
                        expected_task_revision=args.expected_task_revision,
                        expected_goal_revision=args.expected_goal_revision, record=data, submission_id=args.submission_id)


def _execute(args: argparse.Namespace):
    cmd = args.command
    if cmd in {"doctor", "upgrade"}:
        workspace = resolve_project(args.project).workspace
        if cmd == "upgrade":
            return upgrade_guidance(workspace, args.expected_sha256)
        study = Study(workspace)
        return {**project_diagnosis(workspace, show_diff=args.diff), **study.coverage(),
                "integration_issues": study.integration_issues(),
                "candidates": [item["path"] for item in study.candidates]}
    root = Path(args.workspace)
    if cmd == "add-member":
        return register_member(root, args.id, name=args.name, role=args.role, kind=args.kind, scope=args.scope)
    if cmd == "propose-goal":
        return propose_goal(root, args.id, statement=args.statement, assumptions=args.assumptions,
                            criteria=args.criteria, optional=args.optional, expected_revision=args.expected_revision,
                            required_claims=args.require_claim)
    if cmd == "confirm-goal":
        return confirm_goal(root, args.id, by=args.by, confirmation=args.confirmation,
                            expected_revision=args.expected_revision, expected_sha256=args.expected_sha256)
    if cmd in {"claim-workstream", "refresh-workstream", "handoff"}:
        if cmd == "handoff" and not args.to:
            if any((args.result, args.unresolved, args.next_action, args.criteria)):
                raise ValueError("Use --to and --expected-revision to save a handoff.")
            return handoff(Study(root), args.id)
        action = {"claim-workstream": "claim", "refresh-workstream": "refresh", "handoff": "handoff"}[cmd]
        return change_task(
            root, args.id, action=action, actor=args.member, expected_revision=args.expected_revision,
            executor=args.executor, reviewer=args.reviewer, authors=args.author,
            reason=getattr(args, "reason", ""), inputs=getattr(args, "input", None),
            to=getattr(args, "to", ""), result=getattr(args, "result", ""),
            unresolved=getattr(args, "unresolved", ""), next_action=getattr(args, "next_action", ""),
            criteria=getattr(args, "criteria", ""),
        )
    if cmd == "record-claim":
        return _claim(args, root)
    if cmd == "review":
        return record_review(root, args.id, target_kind=args.target, reviewer=args.reviewer,
                             decision=args.decision, expected_sha256=args.expected_sha256,
                             comment=args.comment, resolves=args.resolves, evidence=args.evidence, scope=args.scope)
    study = Study(root)
    if cmd == "join":
        return overview(study)
    if cmd == "impact":
        return study.impact(args.id)
    if cmd == "evidence":
        return evidence_ledger(study, args.ids)
    if cmd == "review-queue":
        return review_queue(study, args.mine)
    if cmd == "show-claim":
        history = study.histories.get(args.id, [])
        if not history or (args.revision is not None and not 1 <= args.revision <= len(history)):
            raise ValueError(f"Unknown claim or revision: {args.id}")
        return history[args.revision - 1] if args.revision else study.claims[args.id]
    raise ValueError(f"Unknown command: {cmd}")


def _run(args: argparse.Namespace) -> int:
    result = _execute(args)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(yaml.safe_dump(result, sort_keys=False, allow_unicode=True).rstrip())
    if args.command == "doctor" and args.check and result["integration_issues"]:
        return 1
    return 2 if isinstance(result, dict) and result.get("status") == "candidate" else 0
