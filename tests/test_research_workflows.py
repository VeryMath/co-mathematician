from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from graphlib import CycleError
from pathlib import Path
from tempfile import TemporaryDirectory

from harness.co_math.agent_skill import SKILL_RELATIVE_PATH, project_diagnosis, upgrade_guidance, write_project_agent_files
from harness.co_math.claims import record_claim
from harness.co_math.context import project_summary
from harness.co_math.gating import check_gate
from harness.co_math.goals import approval_issue, confirm_goal, propose_goal
from harness.co_math.members import register_member
from harness.co_math.messages import append_message
from harness.co_math.project import archive_project, create_project, read_project, reopen_project
from harness.co_math.records import read_record, write_record, write_text
from harness.co_math.reports import render_final
from harness.co_math.reviews import record_review
from harness.co_math.study import Study, report_issues
from harness.co_math.tasks import change_task
from harness.co_math.views import handoff, personal, review_queue
from harness.co_math.web_service import WebService
from harness.co_math.workspace import init_workspace, load_goals, new_workstream, read_yaml, save_goals, task_records


PAW = [(0, 1), (1, 2), (0, 2), (2, 3)]
K23 = list(itertools.product(range(2), range(2, 5)))


def enumerate_cycles(edges: list) -> int:
    vertices = {v for e in edges for v in e}
    pairs = {frozenset(e) for e in edges}
    orders = itertools.permutations(vertices - {0})
    count = 0
    for order in orders:
        circuit = (0, *order, 0)
        count += all(frozenset(edge) in pairs for edge in itertools.pairwise(circuit))
    return count // 2


def connected(edges: list, vertices: set[int]) -> bool:
    seen = {min(vertices)}
    while True:
        previous = seen.copy()
        for a, b in edges:
            if {a, b} <= vertices and (a in seen or b in seen):
                seen.update((a, b))
        if seen == previous:
            return seen == vertices


class ProjectCase(unittest.TestCase):
    def setUp(self):
        scratch = Path(".verification").resolve()
        scratch.mkdir(exist_ok=True)
        temporary = TemporaryDirectory(dir=scratch)
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "harness.co_math.cli", *args],
            check=False, text=True, capture_output=True,
            env={**os.environ, "CO_MATH_CONFIG_HOME": str(self.base / "config"), "TMPDIR": str(self.base)},
        )


class ProjectLifecycle(ProjectCase):
    def test_draft_creation_preserves_question_and_rejects_unapproved_work(self):
        question = "Do connected graphs with m ≥ n have Hamilton cycles?"
        cli = self.run_cli("new", "Cycles", "--no-git", "--projects-home", str(self.base),
                           "--question", question, "--language", "English", "--json")
        self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
        project = read_project(json.loads(cli.stdout)["path"])
        workspace = project.workspace
        receipt = propose_goal(workspace, "G", expected_revision=0, statement=question,
                               assumptions="Finite, simple, n ≥ 3.", criteria="A proof or a verified counterexample.")
        before = (workspace / "project/GOALS.yaml").read_bytes()
        goals = load_goals(workspace)
        self.assertIn("no confirmation", approval_issue({"id": "G", "status": "approved"}, "G", goals))
        for gate in ("goal_approval", "workstream_completion", "final_render", "project_completion"):
            self.assertFalse(check_gate(workspace, gate).passed)
        with self.assertRaisesRegex(ValueError, "not approved"):
            new_workstream(workspace, goal_id="G", title="Enumeration", kind="computation")
        with self.assertRaisesRegex(ValueError, "changed"):
            confirm_goal(workspace, "G", by="solo", confirmation="", expected_revision=0,
                         expected_sha256=receipt["sha256"])
        with self.assertRaisesRegex(ValueError, "Explicit user decision"):
            confirm_goal(workspace, "G", by="solo", confirmation="", expected_revision=1,
                         expected_sha256=receipt["sha256"])
        self.assertEqual(before, (workspace / "project/GOALS.yaml").read_bytes())
        result = self.run_cli("next", "--mine", "--project", str(project.root), "--json")
        data = json.loads(result.stdout)
        self.assertEqual(data["question"], question)
        self.assertEqual(data["personal"]["member"]["id"], "solo")
        self.assertEqual(data["research"]["goals"][0]["revision"], 1)
        self.assertEqual(data["research"]["goals"][0]["workstreams"], [])
        self.assertTrue(data["next_action"])

    def test_diagnosis_and_explicit_upgrade_preserve_local_edits(self):
        project, _ = create_project("Study", projects_home_path=self.base, initialize_git=False)
        current = project_diagnosis(project.workspace)
        self.assertEqual(current["recorded"]["project_format"], 2)
        self.assertTrue(current["matches_distribution"])
        skill = project.root / SKILL_RELATIVE_PATH
        local_text = skill.read_bytes() + b"\nKeep the negative results in the appendix.\n"
        skill.write_bytes(local_text)
        write_project_agent_files(project.root)
        self.assertEqual(skill.read_bytes(), local_text)
        before = {p: p.read_bytes() for p in project.root.rglob("*") if p.is_file()}
        changed = project_diagnosis(project.workspace, show_diff=True)
        self.assertIn("appendix", changed["diff"])
        self.assertTrue(changed["locally_modified"])
        self.assertEqual(before, {p: p.read_bytes() for p in project.root.rglob("*") if p.is_file()})
        with self.assertRaisesRegex(ValueError, "doctor"):
            upgrade_guidance(project.workspace, current["installed_sha256"])
        self.assertEqual(skill.read_bytes(), local_text)
        upgrade_guidance(project.workspace, changed["installed_sha256"])
        self.assertEqual(next((project.root / ".co-math/backups").iterdir()).read_bytes(), local_text)
        self.assertTrue(project_diagnosis(project.workspace)["matches_distribution"])
        archive_project(project)
        with self.assertRaisesRegex(ValueError, "archived"):
            register_member(project.workspace, "enumeration", name="Cycle enumeration", kind="agent")
        reopen_project(project)
        self.assertEqual(project_summary(project)["status"], "onboarding")

    def test_heading_checks_ignore_fenced_and_empty_sections(self):
        self.assertEqual(len(report_issues("```md\n## Provenance\nProof\n```\n## Failed Explorations\n")), 3)

    def test_material_only_project_enables_the_first_reading_action(self):
        project, _ = create_project("Sources", projects_home_path=self.base, initialize_git=False,
                                    material="A triangle with one pendant edge.", language="English")
        state = project_summary(project, mine="solo")
        self.assertEqual(state["research"]["question"]["material"], "A triangle with one pendant edge.")
        self.assertIn("已有材料", state["next_action"])
        self.assertFalse(state["research"]["complete"])


class GraphWorkflow(ProjectCase):
    def setUp(self):
        super().setUp()
        self.root = init_workspace(self.base / "workspace")
        write_text(self.base / "co-math.toml", 'name = "Co-Math regression checks"\nworkspace = "workspace"\n')
        self.project = read_project(self.base)
        # 使用旧格式的工具验收项，检查新版读取和迁移行为。测试不写用户确认记录。
        goals = read_yaml(Path(__file__).resolve().parents[1] / "workspace/project/GOALS.yaml")
        goals["goals"] = [{"id": "QA", "status": "approved",
                           "statement": "Validate the counterexample workflow with exact finite graph checks.",
                           "success_criteria": "Recompute connectivity, edge count and Hamilton cycles."}]
        goals["language_policy"]["status"] = "selected"
        save_goals(self.root, goals)
        register_member(self.root, "permutations", name="Exhaustive permutation verifier",
                        role="reviewer", kind="agent")
        self.materials = self.root / "project/materials"
        for key, edges in (("paw", PAW), ("K23", K23)):
            write_record(self.materials / f"{key}.json", {"edges": edges})

    def task(self, graph="paw", **options):
        return new_workstream(self.root, goal_id="QA", title=f"Check graph {graph}", kind="computation",
                              inputs=[f"project/materials/{graph}.json"], **options)

    def submit(self, task, key, *, revision=0, dependencies=None, submission="", **fields):
        graph = "K23" if "k23" in task.name else "paw"
        edges_path = f"project/materials/{graph}.json"
        edges = read_record(self.root / edges_path)["edges"]
        vertices = {v for edge in edges for v in edge}
        self.assertTrue(connected(edges, vertices))
        self.assertGreaterEqual(len(edges), len(vertices))
        if graph == "paw":
            self.assertEqual(sum(3 in edge for edge in edges), 1)
            proof = "Vertex 3 has one incident edge. Every vertex on a cycle requires two distinct incident edges."
        else:
            self.assertTrue(all((a < 2) != (b < 2) for a, b in edges))
            self.assertTrue(all(connected(edges, vertices - {v}) for v in vertices))
            proof = "A cycle alternates between the two parts. Their sizes 2 and 3 prevent a spanning cycle."
        text = (f"# {graph}\n\n{proof}\n\n## Provenance\n\nEdge list in {edges_path}.\n"
                "## Uncertainty\n\nOnly this graph was evaluated.\n"
                "## Failed Explorations\n\nEdge count does not establish Hamiltonicity.\n")
        write_text(task / "report.md", text, replace=True)
        record = {
            "statement": f"{graph} has a Hamilton cycle.", "judgment": "refuted",
            "assumptions": "Undirected simple graph with the given edges.",
            "dependencies": dependencies or [],
            "evidence": [{"kind": "counterexample", "path": edges_path, "scope": proof}], **fields,
        }
        return record_claim(self.root, key, workstream_id=task.name, record=record,
                            expected_revision=revision, submission_id=submission)

    def verify(self, task, claim_id="", resolves=None):
        study = Study(self.root)
        item = study.claims[claim_id] if claim_id else study.reports[task.name]
        sources = item["sources"]
        edges = read_record(self.root / sources["inputs"][0]["path"])["edges"]
        vertices = {v for edge in edges for v in edge}
        self.assertEqual(len(vertices), 4 if "paw" in task.name else 5)
        self.assertGreaterEqual(len(edges), len(vertices))
        self.assertTrue(connected(edges, vertices))
        cycles = enumerate_cycles(edges)
        self.assertEqual(cycles, 0)
        if claim_id:
            self.assertEqual(item["judgment"], "refuted")
        else:
            self.assertFalse(report_issues(study.texts[task.name]))
            self.assertTrue(all(study.claims[ref["id"]]["judgment"] == "refuted" for ref in sources["claims"]))
        return record_review(
            self.root, item["id"], target_kind=item["kind"], reviewer="permutations", decision="approve",
            expected_sha256=item["fingerprint"], resolves=resolves,
            comment=f"Checked connectivity and all cyclic orders of {len(vertices)} vertices. Hamilton cycles: {cycles}.",
        )

    def test_evidence_handoff_tracks_independent_review(self):
        task = self.task()
        self.submit(task, "C2")
        def export():
            result = self.run_cli("evidence", "C2", "--workspace", str(self.root))
            self.assertEqual(0, result.returncode, result.stdout)
            self.assertNotIn(str(self.root), result.stdout)
            return json.loads(result.stdout)
        pending = export()
        self.assertEqual("unverified", pending["claims"][0]["evidence"][0]["verification"])
        self.verify(task, "C2")
        checked = export()
        self.assertNotEqual(pending["revision"], checked["revision"])
        claim, = checked["claims"]
        self.assertEqual("approved", claim["review_status"])
        self.assertEqual("checked", claim["evidence"][0]["verification"])
        self.assertEqual("refuted", claim["judgment"])

    def test_parallel_tasks_preserve_shared_goal_and_input_versions(self):
        before = (self.root / "project/GOALS.yaml").read_bytes()
        with ThreadPoolExecutor(max_workers=2) as workers:
            tasks = list(workers.map(self.task, ("paw", "paw")))
        self.assertNotEqual(tasks[0].name, tasks[1].name)
        self.assertEqual(before, (self.root / "project/GOALS.yaml").read_bytes())
        self.assertEqual(len(task_records(self.root)), 2)
        for task in tasks:
            self.assertIn("SHA-256", (task / "inputs.md").read_text())
        with self.assertRaises(ValueError):
            new_workstream(self.root, goal_id="../QA", title="Check paths", kind="computation")
        with self.assertRaises(ValueError):
            new_workstream(self.root, goal_id="QA", title="Check paths", kind="computation",
                           inputs=["../co-math.toml"])
        self.assertEqual(len(task_records(self.root)), 2)

    def test_concurrent_claim_then_handoff(self):
        # 两个本地测试工作目录使用不同的职责编号，未登记真实人员身份。
        for key in ("enumeration-owner", "proof-owner"):
            register_member(self.root, key, name=key)
        task = self.task()

        def take(key):
            return self.run_cli("claim-workstream", task.name, "--workspace", str(self.root), "--member", key,
                                "--expected-revision", "1", "--json")

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(take, ("enumeration-owner", "proof-owner")))
        self.assertEqual(sorted(result.returncode for result in results), [0, 1])
        current = task_records(self.root)[task.name]
        actor = current["owner"]
        other = "proof-owner" if actor == "enumeration-owner" else "enumeration-owner"
        self.assertIn(actor, next(result.stdout for result in results if result.returncode))
        self.assertEqual(current["revision"], 2)
        change_task(self.root, task.name, action="handoff", actor=actor, to=other, expected_revision=2,
                    result="Degree obstruction.", unresolved="Recheck with enumeration.",
                    next_action="Enumerate cyclic orders.", criteria="No spanning cycle.")
        study = Study(self.root)
        self.assertEqual(personal(study, other)["next_action"], "Enumerate cyclic orders.")
        self.assertEqual(personal(study, actor)["active"], [])
        packet = handoff(study, task.name)
        self.assertEqual(packet["task"]["owner"], other)
        self.assertIn(actor, packet["task"]["authors"])
        self.assertTrue(packet["handoff"]["inputs"])

    def test_self_check_cannot_approve_and_review_expires_after_report_edit(self):
        task = self.task(owner="solo")
        self.submit(task, "C2")
        target = Study(self.root).claims["C2"]
        with self.assertRaisesRegex(ValueError, "contributed"):
            record_review(self.root, "C2", target_kind="claim", reviewer="solo", decision="approve",
                          expected_sha256=target["fingerprint"], comment="Degree obstruction.")
        record_review(self.root, "C2", target_kind="claim", reviewer="solo", decision="self-check",
                      expected_sha256=target["fingerprint"], comment="Vertex 3 has degree one.")
        self.assertEqual(Study(self.root).claims["C2"]["review_status"], "self_checked")
        self.assertFalse(check_gate(self.root, "final_render").passed)
        self.verify(task, "C2")
        self.assertEqual(len(review_queue(Study(self.root), "permutations")), 1)
        approved = self.verify(task)
        self.assertTrue(check_gate(self.root, "project_completion").passed)
        with (task / "report.md").open("a") as handle:
            handle.write("\nDeleting the leaf leaves a triangle.\n")
        self.assertFalse(check_gate(self.root, "project_completion").passed)
        self.assertEqual(Study(self.root).claims["C2"]["review_status"], "approved")
        with self.assertRaisesRegex(ValueError, "changed"):
            record_review(self.root, task.name, target_kind="report", reviewer="permutations",
                          decision="approve", expected_sha256=approved["fingerprint"], comment="Prior review")

    def test_revisions_candidates_cycle_rejection_and_impact(self):
        task = self.task(owner="solo")
        receipt = self.submit(task, "C1", submission="degree")
        self.assertEqual(receipt, self.submit(task, "C1", submission="degree"))
        with self.assertRaisesRegex(ValueError, "different content"):
            self.submit(task, "C1", submission="degree", notation="V = {0,1,2,3}")
        self.verify(task, "C1")
        self.submit(task, "C2", dependencies=["C1@1"],
                    statement="Every connected simple graph with m ≥ n is Hamiltonian.")
        self.verify(task, "C2")
        self.verify(task)
        path = render_final(self.root, complete=True)
        previous = path.read_bytes()
        self.assertEqual(project_summary(self.project)["status"], "final_ready")
        with self.assertRaises(CycleError):
            self.submit(task, "C1", dependencies=["C2@1"], revision=1)
        with self.assertRaisesRegex(ValueError, "outdated"):
            self.submit(task, "C2", dependencies=["C1@2"], revision=1)
        revised = self.submit(task, "C1", revision=1, notation="V = {0,1,2,3}")
        self.assertEqual(revised["affected"], ["C2"])
        candidate = self.submit(task, "C1", revision=1, submission="stale", notation="n = 4")
        self.assertEqual(candidate["status"], "candidate")
        self.assertIn("notation", candidate["differences"])
        self.assertEqual(Study(self.root).claims["C1"]["revision"], 2)
        impact = Study(self.root).impact("C1")
        self.assertEqual(impact["downstream"], ["C2"])
        self.assertTrue(impact["papers"][0]["outdated"])
        self.assertEqual(path.read_bytes(), previous)
        self.assertEqual(project_summary(self.project)["paper_status"], "needs_review")
        self.assertNotEqual(project_summary(self.project)["status"], "final_ready")

    def test_input_change_and_dispute_affect_only_dependent_work(self):
        paw = self.task(owner="solo")
        other = self.task("K23", owner="solo")
        self.submit(paw, "C2")
        self.verify(paw, "C2")
        self.verify(paw)
        partial = render_final(self.root)
        self.assertIn("status: partial", partial.read_text())
        self.assertFalse(check_gate(self.root, "project_completion").passed)
        with self.assertRaises(ValueError):
            render_final(self.root, complete=True, overwrite=True)
        self.submit(other, "C3")
        self.verify(other, "C3")
        self.verify(other)
        study = Study(self.root)
        self.assertTrue(study.coverage()["complete"])
        objection = record_review(
            self.root, "C3", target_kind="claim", reviewer="solo", decision="dispute",
            expected_sha256=study.claims["C3"]["fingerprint"], comment="Does the alternating order cover all five?",
            evidence="project/materials/K23.json", scope="Check the two part sizes against the edge list.",
        )
        self.assertEqual(Study(self.root).ready, [paw.name])
        self.verify(other, "C3", resolves=[objection["id"]])
        self.assertTrue(check_gate(self.root, "project_completion").passed)
        write_record(self.materials / "paw.json", {"edges": PAW, "leaf": 3}, replace=True)
        self.assertEqual(Study(self.root).ready, [other.name])
        self.assertTrue(any("Source changed" in s for s in Study(self.root).claims["C2"]["issues"]))
        change_task(self.root, paw.name, action="refresh", actor="solo", expected_revision=1,
                    reason="Leaf annotated in the edge list.")
        self.assertTrue(Study(self.root).claims["C2"]["issues"])
        self.assertFalse(check_gate(self.root, "project_completion").passed)

    def test_goal_revision_web_view_and_review_queue_use_same_live_files(self):
        task = self.task(owner="solo", reviewer="permutations")
        self.submit(task, "C2")
        service = WebService()
        key = service.register(self.project)
        data = service.dispatch("project.read", {"projectId": key})
        claim = data["research"]["claims"][0]
        path = self.root.name + "/" + claim["history"][0]
        original = service.dispatch("file.read", {"projectId": key, "path": path})
        self.assertEqual(json.loads(original["content"])["id"], "C2")
        queue = personal(Study(self.root), "permutations")
        self.assertEqual(queue["waiting"], [task.name])
        result = propose_goal(self.root, "QA", statement="Check connectivity after any vertex deletion.",
                              assumptions="K23", criteria="Every resulting graph is connected.", expected_revision=1)
        self.assertEqual(result["affected_workstreams"], [task.name])
        self.assertEqual(Study(self.root).claims["C2"]["review_status"], "needs_review")
        self.assertEqual(load_goals(self.root)["goals"][0]["history"][0]["id"], "QA")
        self.assertFalse(check_gate(self.root, "goal_approval", goal_id="QA").passed)

    def test_personal_project_can_transfer_an_existing_task_to_a_team(self):
        task = self.task()
        self.assertEqual(task_records(self.root)[task.name]["owner"], "solo")
        register_member(self.root, "proof-owner", name="Proof responsibility")
        move = self.run_cli(
            "handoff", task.name, "--workspace", str(self.root), "--member", "solo",
            "--to", "proof-owner", "--expected-revision", "1", "--result", "Leaf identified.",
            "--unresolved", "Check the proof.", "--next-action", "Verify all degrees.",
            "--criteria", "An explicit degree calculation.", "--json",
        )
        self.assertEqual(move.returncode, 0, move.stdout + move.stderr)
        current = json.loads(move.stdout)
        self.assertEqual(current["owner"], "proof-owner")
        self.assertIn("solo", current["authors"])
        next_result = self.run_cli("next", "--project", str(self.base), "--mine", "proof-owner", "--json")
        self.assertEqual(json.loads(next_result.stdout)["next_action"], "Verify all degrees.")

    def test_cli_preserves_input_versions_and_returns_a_candidate_on_conflict(self):
        result = self.run_cli(
            "new-workstream", "--workspace", str(self.root), "--goal-id", "QA", "--kind", "proof",
            "--title", "Paw graph", "--input", "project/materials/paw.json", "--json",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        task = json.loads(result.stdout)["id"]
        fields = [
            "record-claim", "C2", "--workspace", str(self.root), "--workstream-id", task,
            "--expected-revision", "0", "--statement", "The paw graph is Hamiltonian.",
            "--assumptions", "Simple undirected graph.", "--judgment", "refuted",
            "--type", "counterexample", "--evidence", "project/materials/paw.json", "--scope",
            "Vertex 3 has degree 1.", "--json",
        ]
        first = self.run_cli(*fields, "--submission-id", "first")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        repeat = self.run_cli(*fields, "--submission-id", "first")
        self.assertEqual(repeat.stdout, first.stdout)
        stale = self.run_cli(*fields, "--submission-id", "competing")
        self.assertEqual(stale.returncode, 2, stale.stdout + stale.stderr)
        self.assertEqual(json.loads(stale.stdout)["status"], "candidate")
        self.assertEqual(Study(self.root).claims["C2"]["revision"], 1)
        change_task(self.root, task, action="refresh", actor="solo", expected_revision=1,
                    reason="Check the stored input version again.")
        updated = [*fields]
        updated[updated.index("--expected-revision") + 1] = "1"
        prior_task = self.run_cli(*updated, "--expected-task-revision", "1", "--expected-goal-revision", "1")
        self.assertEqual(prior_task.returncode, 2, prior_task.stdout + prior_task.stderr)
        self.assertEqual(json.loads(prior_task.stdout)["current_task_revision"], 2)
        self.assertEqual(Study(self.root).claims["C2"]["revision"], 1)
        write_record(self.materials / "paw.json", {"edges": PAW, "leaf": 3}, replace=True)
        doctor = self.run_cli("doctor", "--project", str(self.base), "--check", "--json")
        self.assertEqual(doctor.returncode, 1)
        self.assertTrue(json.loads(doctor.stdout)["integration_issues"])

    def test_missing_evidence_and_unverified_code_do_not_justify_a_claim(self):
        task = self.task()
        with self.assertRaisesRegex(ValueError, "source"):
            self.submit(task, "C2", evidence=[])
        with self.assertRaisesRegex(ValueError, "verification"):
            self.submit(task, "C2", evidence=[{"kind": "computation", "scope": "Check all cyclic orders.",
                                               "path": "project/materials/paw.json"}])
        self.submit(task, "C2", evidence=[{"kind": "computation", "scope": "Check all cyclic orders.",
                                          "path": "project/materials/paw.json", "verification": "unverified"}])
        self.assertIn("unverified", Study(self.root).claims["C2"]["issues"][0])
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.verify(task, "C2")

    def test_human_review_policy_and_contributors(self):
        task = self.task(human_review=True)
        self.submit(task, "C2")
        with self.assertRaisesRegex(ValueError, "independent human"):
            self.verify(task, "C2")
        other = self.task("K23")
        self.submit(other, "C3", contributors={"permutations": "Exhaustive cyclic ordering check."})
        with self.assertRaisesRegex(ValueError, "contributed"):
            self.verify(other, "C3")
        self.assertFalse(check_gate(self.root, "final_render").passed)

    def test_legacy_review_is_preserved_without_counting_as_current(self):
        task = self.task()
        self.submit(task, "C2")
        self.verify(task, "C2")
        reviewed = self.verify(task)
        old = {key: reviewed[key] for key in ("reviewer", "comment", "severity", "approved")}
        write_record(task / "reviews" / (reviewed["id"] + ".json"), old, replace=True)
        state = Study(self.root)
        self.assertFalse(state.ready)
        self.assertEqual(state.reports[task.name]["reviews"][0]["decision"], "legacy")
        self.assertTrue(state.integration_issues())

    def test_missing_mandatory_claim_and_handwritten_paper_are_not_completion(self):
        data = load_goals(self.root)
        data["goals"][0]["required_claims"] = ["C2", "C3"]
        save_goals(self.root, data)
        task = self.task()
        self.submit(task, "C2")
        self.verify(task, "C2")
        self.verify(task)
        self.assertTrue(check_gate(self.root, "final_render").passed)
        self.assertIn("C3", check_gate(self.root, "project_completion").issues[0])
        paper = render_final(self.root)
        with self.assertRaises(FileExistsError):
            render_final(self.root)
        with paper.open("a") as handle:
            handle.write("\nThe second graph remains to be checked.\n")
        summary = project_summary(self.project)
        self.assertEqual(summary["paper_status"], "draft")
        self.assertNotEqual(summary["status"], "final_ready")

    def test_optional_work_preserves_a_completed_paper_and_join_exposes_latest_decision(self):
        task = self.task()
        self.submit(task, "C2")
        self.verify(task, "C2")
        self.verify(task)
        render_final(self.root, complete=True)
        decision = append_message(self.root, sender="solo", recipient="project", message_type="decision",
                                  content="Check the complete bipartite graph as a separate variant.")
        extra = self.task("K23", optional=True)
        self.assertEqual(project_summary(self.project)["status"], "final_ready")
        self.submit(extra, "C3")
        self.verify(extra, "C3")
        self.verify(extra)
        state = project_summary(self.project)
        self.assertEqual(state["research"]["latest_decision"]["content"], decision["content"])
        self.assertEqual(state["paper_status"], "complete")
        self.assertEqual(state["status"], "final_ready")
