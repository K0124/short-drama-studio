from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROJECTCTL = ROOT / "scripts" / "projectctl.py"


class UnitScopedArtifactsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="short-drama-unit-")
        self.project = Path(self.temp.name) / "project"
        self.run_ctl(
            "init",
            str(self.project),
            "--title",
            "分集隔离测试",
            "--format",
            "series",
            "--target-duration",
            "110",
            "--episode-duration",
            "55",
            "--episodes",
            "2",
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
        brief_path.write_text(
            brief_path.read_text(encoding="utf-8").replace(
                "[待填写]", "已完成的项目信息"
            ),
            encoding="utf-8",
        )
        self.advance_to_units()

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

    def assert_ok(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(
            result.returncode,
            0,
            (result.stderr or "") + (result.stdout or ""),
        )

    def advance_to_units(self) -> None:
        self.assert_ok(
            self.run_ctl(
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
        )
        self.assert_ok(
            self.run_ctl(
                "gate",
                "--project",
                str(self.project),
                "--gate",
                "S",
                "--approve",
                "--reviewer",
                "测试用户",
            )
        )
        self.assert_ok(
            self.run_ctl(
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
        )
        story = (
            "# 故事圣经\n\n"
            "## 主角\n\n一名想找回遗失记忆的年轻人，"
            "在调查过程中不断发现现有生活并不像表面那样稳定。\n\n"
            "## 核心冲突\n\n"
            "他必须在追查真相与保护现有关系之间作出选择，"
            "每次接近答案都会付出新的关系代价。\n\n"
            "## 结尾\n\n"
            "他接受不完整的过去，并主动走向能够共同面对未来的新生活。\n"
        )
        outline = (
            "# 总大纲\n\n"
            "### EP01\n\n主角发现线索并跨出调查的第一步。\n\n"
            "### EP02\n\n主角面对真相并完成最终选择。\n\n"
            "两集分别围绕调查和抉择展开，上一集的结果直接触发下一集冲突；"
            "每集都保留独立的目标、阻碍、价值变化和结尾结果。"
        )
        (self.project / "01_故事与设定" / "故事圣经.md").write_text(
            story, encoding="utf-8"
        )
        (self.project / "01_故事与设定" / "总大纲.md").write_text(
            outline, encoding="utf-8"
        )
        self.assert_ok(
            self.run_ctl(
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
        )
        self.assert_ok(
            self.run_ctl(
                "gate",
                "--project",
                str(self.project),
                "--gate",
                "A1",
                "--approve",
                "--reviewer",
                "测试用户",
            )
        )

    def test_edit_qc_delivery_are_isolated_per_unit(self) -> None:
        self.assertFalse((self.project / "edit").exists())
        self.assertFalse((self.project / "qc").exists())
        self.assertFalse((self.project / "delivery").exists())
        for unit in ("EP01", "EP02"):
            label = "第01集" if unit == "EP01" else "第02集"
            unit_root = self.project / "04_分集制作" / f"{unit}_{label}"
            self.assertTrue(
                (unit_root / "07_剪辑" / "timeline.csv").is_file()
            )
            self.assertTrue((unit_root / "08_质检" / "qc-media.csv").is_file())
            self.assertTrue(
                (unit_root / "09_交付" / "delivery-manifest.yaml").is_file()
            )
            self.assertIn(
                f"作品单元：{unit}",
                (unit_root / "07_剪辑" / "edit-plan.md").read_text(
                    encoding="utf-8"
                ),
            )
            self.assertNotIn(
                "{{UNIT_",
                (unit_root / "09_交付" / "delivery-manifest.yaml").read_text(
                    encoding="utf-8"
                ),
            )
        ep02 = self.project / "04_分集制作" / "EP02_第02集"
        self.assertTrue((ep02 / "03_提示词" / "第02集-Seedance制作包-v001.md").is_file())
        self.assertIn(
            "04_分集制作/EP02_第02集/08_质检/qc-report.md",
            (ep02 / "09_交付" / "delivery-manifest.yaml").read_text(
                encoding="utf-8"
            ),
        )
        (self.project / "04_分集制作" / "EP01_第01集" / "07_剪辑" / "timeline.csv").write_text(
            "EP01-only\n", encoding="utf-8"
        )
        (self.project / "04_分集制作" / "EP02_第02集" / "07_剪辑" / "timeline.csv").write_text(
            "EP02-only\n", encoding="utf-8"
        )
        self.assertNotEqual(
            (self.project / "04_分集制作" / "EP01_第01集" / "07_剪辑" / "timeline.csv").read_text(
                encoding="utf-8"
            ),
            (self.project / "04_分集制作" / "EP02_第02集" / "07_剪辑" / "timeline.csv").read_text(
                encoding="utf-8"
            ),
        )

    def test_context_and_editing_decisions_are_isolated_per_unit(self) -> None:
        self.assert_ok(
            self.run_ctl(
                "context-mode",
                "--project",
                str(self.project),
                "--unit",
                "EP01",
                "--set",
                "subagent",
                "--reviewer",
                "测试用户",
            )
        )
        self.assert_ok(
            self.run_ctl(
                "context-mode",
                "--project",
                str(self.project),
                "--unit",
                "EP02",
                "--set",
                "manual_sequential",
                "--reviewer",
                "测试用户",
            )
        )
        self.assert_ok(
            self.run_ctl(
                "editing-owner",
                "--project",
                str(self.project),
                "--unit",
                "EP01",
                "--set",
                "remotion",
                "--reviewer",
                "测试用户",
            )
        )
        self.assert_ok(
            self.run_ctl(
                "editing-owner",
                "--project",
                str(self.project),
                "--unit",
                "EP02",
                "--set",
                "user",
                "--reviewer",
                "测试用户",
            )
        )
        state = json.loads(
            (self.project / "_系统文件" / "state.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            state["units"]["EP01"]["decisions"]["context_mode"], "subagent"
        )
        self.assertEqual(
            state["units"]["EP02"]["decisions"]["context_mode"],
            "manual_sequential",
        )
        self.assertEqual(
            state["units"]["EP01"]["decisions"]["editing_owner"], "remotion"
        )
        self.assertEqual(
            state["units"]["EP02"]["decisions"]["editing_owner"], "user"
        )

    def test_legacy_project_artifacts_can_be_migrated_explicitly(self) -> None:
        ep01 = self.project / "04_分集制作" / "EP01_第01集"
        for source_name, legacy_name in (
            ("07_剪辑", "edit"),
            ("08_质检", "qc"),
            ("09_交付", "delivery"),
        ):
            shutil.move(str(ep01 / source_name), str(self.project / legacy_name))
        result = self.run_ctl(
            "migrate-unit-artifacts",
            "--project",
            str(self.project),
            "--unit",
            "EP01",
            "--confirm",
        )
        self.assert_ok(result)
        for name in ("edit", "qc", "delivery"):
            self.assertFalse((self.project / name).exists())
        self.assertTrue((ep01 / "07_剪辑").is_dir())
        self.assertTrue((ep01 / "08_质检").is_dir())
        self.assertTrue((ep01 / "09_交付").is_dir())

    def test_schema_three_state_gains_per_unit_decisions(self) -> None:
        state_path = self.project / "_系统文件" / "state.json"
        legacy = json.loads(state_path.read_text(encoding="utf-8"))
        legacy["schema_version"] = 3
        for unit in legacy["units"].values():
            unit.pop("decisions", None)
        state_path.write_text(
            json.dumps(legacy, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        self.assert_ok(
            self.run_ctl(
                "editing-owner",
                "--project",
                str(self.project),
                "--unit",
                "EP01",
                "--set",
                "user",
                "--reviewer",
                "测试用户",
            )
        )
        upgraded = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual(upgraded["schema_version"], 5)
        self.assertEqual(
            upgraded["units"]["EP01"]["decisions"]["editing_owner"], "user"
        )
        self.assertEqual(
            upgraded["units"]["EP02"]["decisions"]["editing_owner"], "pending"
        )


if __name__ == "__main__":
    unittest.main()
