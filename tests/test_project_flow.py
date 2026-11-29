from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROJECTCTL = ROOT / "scripts" / "projectctl.py"


class ProjectGateFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="short-drama-flow-")
        self.project = Path(self.temp.name) / "project"
        self.run_ctl(
            "init",
            str(self.project),
            "--title",
            "流程测试",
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
        brief_path = self.project / "00_项目首页" / "创作简报.md"
        brief = brief_path.read_text(encoding="utf-8")
        self.assertIn("[待填写]", brief)
        brief_path.write_text(
            brief.replace("[待填写]", "已完成的项目信息"),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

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

    def next_action(self) -> dict[str, str]:
        result = self.run_ctl("next", "--project", str(self.project), "--json")
        self.assertEqual(
            result.returncode,
            0,
            (result.stderr or "") + (result.stdout or ""),
        )
        return json.loads(result.stdout)

    def mark_p0_ready(self) -> None:
        result = self.run_ctl(
            "stage",
            "--project",
            str(self.project),
            "--stage",
            "P0",
            "--status",
            "ready",
            "--note",
            "P0 已完成",
        )
        self.assertEqual(
            result.returncode,
            0,
            (result.stderr or "") + (result.stdout or ""),
        )

    def approve_gate_s(self) -> None:
        result = self.run_ctl(
            "gate",
            "--project",
            str(self.project),
            "--gate",
            "S",
            "--approve",
            "--reviewer",
            "测试用户",
            "--note",
            "规格已确认",
        )
        self.assertEqual(
            result.returncode,
            0,
            (result.stderr or "") + (result.stdout or ""),
        )

    def mark_p1_ready(self) -> None:
        decision = self.run_ctl(
            "decide",
            "--project",
            str(self.project),
            "--key",
            "story_source",
            "--value",
            "user_material",
            "--reviewer",
            "测试用户",
        )
        self.assertEqual(
            decision.returncode,
            0,
            (decision.stderr or "") + (decision.stdout or ""),
        )
        story = (
            "# 故事圣经\n\n"
            "## 主角\n\n"
            "一名想找回遗失记忆的年轻人。他表面上生活稳定，"
            "却一直无法解释童年照片里缺失的那个人是谁。\n\n"
            "## 核心冲突\n\n"
            "他必须在追查真相与保护现有关系之间作出选择。"
            "每接近一条线索，他都会伤害一个仍然信任他的人。\n\n"
            "## 结尾\n\n"
            "他接受不完整的过去，不再用旧记忆定义自己，"
            "并主动走向一段能够共同面对未来的新关系。\n"
        )
        outline = "# 总大纲\n\n" + ("他调查线索、面对阻碍并完成选择。" * 8)
        (self.project / "01_故事与设定" / "故事圣经.md").write_text(
            story, encoding="utf-8"
        )
        (self.project / "01_故事与设定" / "总大纲.md").write_text(
            outline, encoding="utf-8"
        )
        result = self.run_ctl(
            "stage",
            "--project",
            str(self.project),
            "--stage",
            "P1",
            "--status",
            "ready",
            "--note",
            "P1 已完成",
        )
        self.assertEqual(
            result.returncode,
            0,
            (result.stderr or "") + (result.stdout or ""),
        )

    def test_initial_next_starts_at_p0(self) -> None:
        self.assertEqual(self.next_action()["stage"], "P0")

    def test_p0_ready_waits_at_gate_s(self) -> None:
        self.mark_p0_ready()
        action = self.next_action()
        self.assertEqual(action["action"], "review_gate")
        self.assertEqual(action["gate"], "S")

    def test_gate_s_approval_unlocks_p1(self) -> None:
        self.mark_p0_ready()
        self.approve_gate_s()
        action = self.next_action()
        self.assertEqual(action["action"], "work_stage")
        self.assertEqual(action["stage"], "P1")

    def test_p1_ready_waits_at_gate_a1(self) -> None:
        self.mark_p0_ready()
        self.approve_gate_s()
        self.mark_p1_ready()
        action = self.next_action()
        self.assertEqual(action["action"], "review_gate")
        self.assertEqual(action["gate"], "A1")


if __name__ == "__main__":
    unittest.main()
