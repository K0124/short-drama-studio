from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROJECTCTL = ROOT / "scripts" / "projectctl.py"
sys.path.insert(0, str(ROOT / "scripts"))
import projectctl  # noqa: E402


class RemotionPreflightTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="short-drama-preflight-")
        self.project = Path(self.temp.name) / "project"
        self.run_ctl(
            "init",
            str(self.project),
            "--title",
            "Remotion 预检测试",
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
        self.run_ctl(
            "editing-owner",
            "--project",
            str(self.project),
            "--set",
            "remotion",
            "--reviewer",
            "测试用户",
        )
        self.unit = self.project / "04_分集制作" / "SHORT_独立短片"
        (self.unit / "07_剪辑" / "remotion" / "src").mkdir(parents=True)
        (self.unit / "07_剪辑" / "remotion" / "package.json").write_text(
            "{}\n", encoding="utf-8"
        )
        (self.unit / "07_剪辑" / "remotion" / "src" / "Root.tsx").write_text(
            "export const Root = null;\n", encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def run_ctl(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        result = subprocess.run(
            [sys.executable, "-X", "utf8", str(PROJECTCTL), *args],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        self.assertEqual(
            result.returncode,
            0,
            (result.stderr or "") + (result.stdout or ""),
        )
        return result

    def validate_p6_codes(self) -> set[str]:
        loaded_project, state = projectctl.load_project(str(self.project))
        issues = projectctl.validate_stage(loaded_project, state, "SHORT", "P6")
        return {item["code"] for item in issues}

    def test_p6_requires_remotion_environment_results(self) -> None:
        codes = self.validate_p6_codes()
        self.assertIn("REMOTION_PREFLIGHT_INCOMPLETE", codes)

    def test_p6_accepts_completed_environment_results(self) -> None:
        plan_path = self.unit / "07_剪辑" / "edit-plan.md"
        plan = plan_path.read_text(encoding="utf-8").replace(
            "[待填写]", "无"
        )
        replacements = {
            "- Node.js：": "- Node.js：22",
            "- npm：": "- npm：10",
            "- npx：": "- npx：10",
            "- Git：": "- Git：2",
            "- Remotion 版本：": "- Remotion 版本：4.0.506",
            "- ffprobe：": "- ffprobe：6.0",
            "- Studio 地址：": "- Studio 地址：http://localhost:3000",
            "- Master Composition：": "- Master Composition：SHORT-Master",
            "- Release Composition：": "- Release Composition：SHORT-Release",
            "- 画幅、尺寸与帧率：": "- 画幅、尺寸与帧率：16:9 / 1280x720 / 30fps",
            "- 失败原因与处理：": "- 失败原因与处理：无",
        }
        for old, new in replacements.items():
            plan = plan.replace(old, new)
        plan_path.write_text(plan, encoding="utf-8")

        codes = self.validate_p6_codes()
        self.assertNotIn("REMOTION_PREFLIGHT_INCOMPLETE", codes)
        self.assertNotIn("REMOTION_MASTER_COMPOSITION", codes)
        self.assertNotIn("REMOTION_RELEASE_COMPOSITION", codes)


if __name__ == "__main__":
    unittest.main()
