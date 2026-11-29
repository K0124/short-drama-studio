from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROJECTCTL = ROOT / "scripts" / "projectctl.py"
CONTEXT_RUNNER = ROOT / "scripts" / "context_runner.py"


class InitCommandContractTest(unittest.TestCase):
    def run_ctl(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(PROJECTCTL), *args],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )

    def test_skill_example_uses_supported_duration_flag(self) -> None:
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("--target-duration 600", skill)
        self.assertNotIn("--total-duration", skill)

    def test_skill_and_master_requirements_versions_match(self) -> None:
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        master = (ROOT / "references" / "master-requirements.md").read_text(
            encoding="utf-8"
        )
        skill_match = re.search(r'(?m)^\s*version:\s*"([^"]+)"', skill)
        master_match = re.search(r"(?m)^版本：v?([0-9.]+)\s*$", master)
        self.assertIsNotNone(skill_match)
        self.assertIsNotNone(master_match)
        self.assertEqual(skill_match.group(1), master_match.group(1))

    def test_agent_neutral_entrypoints_exist(self) -> None:
        for relative in (
            "AGENTS.md",
            "CLAUDE.md",
            "GEMINI.md",
            ".github/copilot-instructions.md",
            "references/agent-operating-model.md",
            "references/agent-compatibility.md",
        ):
            self.assertTrue((ROOT / relative).is_file(), relative)

    def test_context_runner_exposes_generic_agent_command(self) -> None:
        result = subprocess.run(
            [sys.executable, "-X", "utf8", str(CONTEXT_RUNNER), "--help"],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--agent-command", result.stdout)
        self.assertIn("--agent-arg", result.stdout)

    def test_story_source_supports_agent_and_legacy_values(self) -> None:
        source = PROJECTCTL.read_text(encoding="utf-8")
        self.assertIn('"agent_proposals"', source)
        self.assertIn('"codex_proposals"', source)

    def test_init_accepts_target_duration(self) -> None:
        with tempfile.TemporaryDirectory(prefix="short-drama-init-") as temp:
            project = Path(temp) / "project"
            result = self.run_ctl(
                "init",
                str(project),
                "--title",
                "CLI 契约测试",
                "--format",
                "standalone",
                "--target-duration",
                "60",
                "--aspect-ratio",
                "16:9",
                "--audience",
                "测试",
                "--platform",
                "本地",
                "--genre",
                "剧情",
                "--language",
                "中文",
                "--visual-style",
                "写实",
                "--budget-cap",
                "不设上限",
                "--deadline",
                "不设截止",
                "--reviewer",
                "测试用户",
                "--rights-clearance",
                "not_applicable",
                "--ai-disclosure",
                "not_required",
                "--production-mode",
                "ai_video",
            )
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            self.assertTrue((project / "_系统文件" / "state.json").is_file())
            self.assertTrue((project / "_系统文件" / "project.yaml").is_file())
            self.assertTrue((project / "02_图片总览").is_dir())


if __name__ == "__main__":
    unittest.main()
