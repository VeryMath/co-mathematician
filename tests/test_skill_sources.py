import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from harness.co_math.project import archive_project, create_project
from harness.co_math.skill_handoff import read_skill_handoffs, record_skill_handoff
from harness.co_math.skills import locate, refresh_skill_registry, suggest_skills


ROOT = Path(__file__).resolve().parents[1]
SKILL = "co-mathematician"


class MethodDirectoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.project, _ = create_project("Graph cycles", projects_home_path=self.base,
                                         initialize_git=False, question="Which graphs have a spanning cycle?")
        self.root = self.project.root
        self.workspace = self.project.workspace

    def command(self, *args, check=True):
        return subprocess.run([sys.executable, "-m", "harness.co_math.cli", *args, "--project", self.root],
                              cwd=ROOT, env=dict(os.environ, CO_MATH_CONFIG_HOME=str(self.base / "config")),
                              capture_output=True, text=True, check=check)

    def test_source_registration_keeps_machine_paths_out_of_shared_records(self):
        self.command("skill-source", "add", "--repo", ROOT)
        directory = self.command("refresh-skills", "--json").stdout
        self.assertNotIn(str(ROOT), directory)
        entry, = json.loads(directory)["skills"]
        self.assertEqual(SKILL, entry["name"])
        self.assertEqual("VeryMath/co-mathematician", entry["repository"])
        path = self.command("skill-source", "locate", "--skill", SKILL).stdout.strip()
        self.assertTrue(Path(path).samefile(ROOT / ".agents/skills" / SKILL / "SKILL.md"))
        self.command("skill-source", "remove", "--repository", entry["repository"])
        self.assertEqual({}, json.loads(self.command("skill-source", "list").stdout))
        self.assertEqual("bundled", json.loads(self.command("refresh-skills", "--json").stdout)["skills"][0]["source_status"])

    def test_exact_names_tasks_and_no_match(self):
        refresh_skill_registry(self.workspace, repo_root=self.root)
        for query in [SKILL, "数学研究项目协作", "多成员协作", "Co-Math"]:
            match, = suggest_skills(self.workspace, query)
            self.assertEqual(SKILL, match["name"])
            self.assertTrue(match["input"] and match["check"] and match["matched"])
        self.assertEqual([], suggest_skills(self.workspace, "推荐一份番茄意面食谱"))
        with self.assertRaisesRegex(ValueError, "different task"):
            suggest_skills(self.workspace, SKILL, task="missing")
        with self.assertRaisesRegex(ValueError, "missing record"):
            locate(self.root, SKILL, task="missing")

    def test_handoff_output_and_archive(self):
        output = "project/PROJECT_STATUS.md"
        arguments = dict(skill=SKILL, repo_root=self.root, mode="quick_skill",
                         reason="Locate the current research question.")
        record = record_skill_handoff(self.workspace, **arguments, outputs=[output])
        self.assertEqual(hashlib.sha256((self.workspace / output).read_bytes()).hexdigest(),
                         record["outputs"][0]["sha256"])
        self.assertNotIn(str(self.root), json.dumps(record))
        for path in ("../co-math.toml", "project/absent.md"):
            with self.assertRaises(ValueError):
                record_skill_handoff(self.workspace, **arguments, outputs=[path])
        self.assertEqual([record], read_skill_handoffs(self.workspace))
        self.assertIn(output, self.command("resume").stdout)
        project_data = json.loads(self.command("status", "--json").stdout)
        self.assertEqual([], project_data["research"]["methods"][0]["issues"])
        (self.workspace / output).rename(self.workspace / "project/earlier-status.md")
        changed = json.loads(self.command("status", "--json").stdout)
        self.assertIn("Missing source", changed["research"]["methods"][0]["issues"][0])
        archive_project(self.project)
        with self.assertRaisesRegex(ValueError, "archived"):
            record_skill_handoff(self.workspace, **arguments)

    def test_duplicate_names_require_a_path(self):
        copied = self.root / ".agents/skills/research" / SKILL
        shutil.copytree(ROOT / ".agents/skills" / SKILL, copied)
        items = refresh_skill_registry(self.workspace, repo_root=self.root)["skills"]
        self.assertEqual(2, len(items))
        self.assertTrue(all(item["ambiguous"] for item in items))
        with self.assertRaisesRegex(ValueError, "2 matches"):
            locate(self.root, SKILL)
        self.assertEqual(copied / "SKILL.md", locate(self.root, SKILL,
                         skill_path=(copied / "SKILL.md").relative_to(self.root).as_posix())[0])

    def test_undeclared_symlink_is_rejected(self):
        (self.root / ".agents/skills/unlisted").symlink_to(self.workspace, target_is_directory=True)
        with self.assertRaises(ValueError):
            refresh_skill_registry(self.workspace, repo_root=self.root)
