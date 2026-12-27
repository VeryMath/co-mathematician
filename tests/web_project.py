from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from harness.co_math.goals import propose_goal
from harness.co_math.project import create_project


class ReadingService(unittest.TestCase):
    def test_production_app_and_live_project_versions(self):
        root = Path(__file__).resolve().parents[1]
        scratch = root / ".verification"
        scratch.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=scratch) as directory:
            home = Path(directory)
            project, _ = create_project(
                "Cycles", projects_home_path=home, initialize_git=False, language="English",
                question="Which connected simple graphs have Hamilton cycles?",
            )
            draft = dict(statement="Test the edge count condition.", assumptions="n ≥ 3, m ≥ n.",
                         criteria="A proof or a counterexample.", required_claims=["C2"])
            propose_goal(project.workspace, "G1", expected_revision=0, **draft)
            env = {**os.environ, "PORT": "0", "CO_MATH_PYTHON": sys.executable,
                   "TMPDIR": directory, "TMP": directory, "TEMP": directory,
                   "CO_MATH_PROJECTS_HOME": directory, "CO_MATH_CONFIG_HOME": str(home / "config")}
            with subprocess.Popen(["node", "server/index.mjs"], cwd=root, env=env, stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8") as server:
                try:
                    url = server.stdout.readline().strip().removeprefix("Co-Math: ")
                    self.assertTrue(url.startswith("http://127.0.0.1:"), url)

                    def read(endpoint):
                        with urlopen(url + endpoint, timeout=10) as response:
                            return json.load(response)

                    self.assertTrue(read("/api/health")["ready"])
                    entry, = read("/api/projects")["projects"]
                    self.assertEqual(entry["research"]["goals"][0]["revision"], 1)
                    self.assertFalse(entry["research"]["complete"])
                    endpoint = f"/api/projects/{entry['id']}"
                    draft["assumptions"] = "n ≥ 3, m ≥ n, no cut vertex."
                    propose_goal(project.workspace, "G1", expected_revision=1, **draft)
                    updated = read(endpoint)["research"]["goals"][0]
                    self.assertEqual(updated["revision"], 2)
                    document = read(endpoint + "/file?path=workspace/project/GOALS.yaml")
                    self.assertEqual(document["goalsView"]["goals"][0]["revision"], 2)
                    self.assertEqual(document["goalsView"]["goals"][0]["status"], "draft")
                    for module in ("app", "ProjectOverview", "GoalsView", "TextDocument", "ConversationHistory"):
                        with urlopen(f"{url}/assets/{module}.js", timeout=10) as response:
                            self.assertEqual(response.headers.get_content_type(), "text/javascript")
                            self.assertTrue(response.read())
                finally:
                    server.terminate()
                    server.wait(timeout=10)
