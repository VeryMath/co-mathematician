from pathlib import Path
import json
import tempfile
import unittest

from check_skill_version import check_version, git, output

ROOT = Path(__file__).resolve().parents[1]


class VersionTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / ".verification"
        scratch.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.remote = self.base / "upstream"
        self.remote.mkdir()
        git(self.remote, "init", "-b", "main")
        git(self.remote, "config", "user.name", "Version Test")
        git(self.remote, "config", "user.email", "version-test@example.invalid")
        self.config = {
            "repository": "VeryMath/version-test", "ref": "main",
            "skills": {"skills/a/SKILL.md": "skills/a",
                       "skills/a/skills/sub/SKILL.md": "skills/a"},
            "readmes": ["README.md"],
        }
        for path, content in {
            "skills/a/SKILL.md": "Initial Skill instructions\n",
            "skills/a/reference.md": "Original mathematical reference\n",
            "skills/a/skills/sub/SKILL.md": "Nested Skill\n",
            "skills/b/SKILL.md": "Unrelated Skill\n",
            "scripts/check_skill_version.py": (ROOT / "scripts/check_skill_version.py").read_text(),
            "scripts/skill-version.json": json.dumps(self.config),
            "README.md": "# Version test\n",
        }.items():
            target = self.remote / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        self.commit("Initial installation")
        self.local = self.base / "installed"
        git(self.base, "clone", str(self.remote), str(self.local))
        self.task = self.base / "task"

    def commit(self, message):
        git(self.remote, "add", "-A")
        git(self.remote, "commit", "-m", message)

    def check(self, skill="skills/a/SKILL.md", task=None, pin=False):
        return check_version(self.local, self.config, skill, task, pin,
                             source_url=str(self.remote))

    def test_independent_tree_versions(self):
        self.assertEqual(self.check()["status"], "up_to_date")
        (self.remote / "skills/b/SKILL.md").write_text("Unrelated change")
        self.commit("Update unrelated Skill")
        self.assertEqual(self.check()["status"], "up_to_date")
        (self.remote / "skills/a/reference.md").write_text("Updated reference")
        self.commit("Update reference")
        result = self.check()
        self.assertEqual(result["status"], "update_available")
        self.assertNotEqual(result["local"]["tree_sha"], result["remote"]["tree_sha"])
        self.assertIn("Update reference", " ".join(result["changes"]))
        self.assertEqual(output(self.local, "status", "--porcelain"), "")

    def test_update_requires_selection_and_preserves_local_changes(self):
        (self.remote / "skills/a/reference.md").write_text("Updated reference")
        self.commit("Update reference")
        result = self.check(task=self.task)
        self.assertFalse(result["pinned"])
        self.assertFalse(self.task.exists())
        file = self.local / "skills/a/reference.md"
        file.write_text("User modification")
        result = self.check(task=self.task)
        self.assertEqual(result["status"], "locally_modified")
        self.assertEqual(result["upstream_status"], "update_available")
        self.assertEqual(file.read_text(), "User modification")
        self.assertTrue(self.check(task=self.task, pin=True)["pinned"])
        file.write_text("Further modification")
        self.assertEqual(self.check(task=self.task)["status"], "task_version_changed")

    def test_nested_skill_reuses_task_pin(self):
        first = self.check(task=self.task)
        self.assertTrue(first["pinned"])
        self.remote.rename(self.base / "offline")
        second = self.check("skills/a/skills/sub/SKILL.md", task=self.task)
        self.assertEqual(second["status"], "pinned")
        self.assertEqual(first["record"], second["record"])
        (self.local / "skills/a/new.md").write_text("Untracked addition")
        self.assertEqual(self.check(task=self.task)["status"], "task_version_changed")

    def test_unknown_and_removed(self):
        self.remote.rename(self.base / "offline")
        result = self.check(task=self.task)
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(result["pinned"])
        self.assertTrue(self.check(task=self.task, pin=True)["pinned"])
        (self.base / "offline").rename(self.remote)
        git(self.remote, "rm", "-r", "skills/a")
        self.commit("Remove Skill")
        self.assertEqual(self.check()["status"], "stale")

    def test_pinned_checkout_becomes_unavailable(self):
        self.assertTrue(self.check(task=self.task)["pinned"])
        (self.local / ".git").rename(self.local / ".git-unavailable")
        self.assertEqual(self.check(task=self.task)["status"], "task_version_changed")

    def test_source_without_git_is_unknown(self):
        archive = self.base / "archive"
        archive.mkdir()
        (archive / "skills/a").mkdir(parents=True)
        (archive / "skills/a/SKILL.md").write_text("Copied Skill")
        result = check_version(archive, self.config, "skills/a/SKILL.md")
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(result["pinned"])


if __name__ == "__main__":
    unittest.main()
