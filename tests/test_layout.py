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


class CleanLayoutTest(unittest.TestCase):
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

    def init_standalone(self, project: Path) -> None:
        result = self.run_ctl(
            "init",
            str(project),
            "--title",
            "目录结构测试",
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
            "无",
            "--deadline",
            "无",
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

    def test_init_creates_clean_layout_and_image_overview(self) -> None:
        with tempfile.TemporaryDirectory(prefix="short-drama-layout-") as temp:
            project = Path(temp) / "project"
            self.init_standalone(project)
            for name in (
                "00_项目首页",
                "01_故事与设定",
                "02_图片总览",
                "03_共享素材",
                "04_分集制作",
                "05_交付成片",
                "95_旧版与返工",
                "_系统文件",
            ):
                self.assertTrue((project / name).is_dir(), name)
            for name in ("story", "visual", "episodes", "生成素材"):
                self.assertFalse((project / name).exists(), name)

            unit = project / "04_分集制作" / "SHORT_独立短片"
            self.assertTrue((unit / "04_关键帧" / "keyframes.csv").is_file())
            self.assertTrue((unit / "07_剪辑" / "timeline.csv").is_file())
            self.assertTrue((unit / "08_质检" / "qc-media.csv").is_file())
            self.assertTrue(
                (unit / "09_交付" / "delivery-manifest.yaml").is_file()
            )

            turnaround = (
                project
                / "03_共享素材"
                / "人物"
                / "CHR-001_林默"
                / "服装A"
                / "三视图_v001.png"
            )
            scene = (
                project
                / "03_共享素材"
                / "场景"
                / "LOC-001_咖啡馆"
                / "基础视角A_v001.png"
            )
            keyframe = (
                unit / "04_关键帧" / "EP01_KF001_SH001_起始_v001.png"
            )
            for path in (turnaround, scene, keyframe):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"image-bytes")

            result = self.run_ctl(
                "image-overview", "--project", str(project)
            )
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            overview = project / "02_图片总览"
            copies = (
                overview / "01_人物三视图" / turnaround.name,
                overview / "02_场景图" / scene.name,
                overview / "03_关键帧" / "SHORT_独立短片" / keyframe.name,
            )
            for source, copy in zip(
                (turnaround, scene, keyframe), copies, strict=True
            ):
                self.assertTrue(copy.is_file())
                self.assertEqual(source.read_bytes(), copy.read_bytes())

    def test_legacy_root_layout_can_be_migrated(self) -> None:
        with tempfile.TemporaryDirectory(prefix="short-drama-migrate-") as temp:
            project = Path(temp) / "project"
            project.mkdir()
            state = {
                "schema_version": 4,
                "created_at": "2026-01-01T00:00:00+08:00",
                "updated_at": "2026-01-01T00:00:00+08:00",
                "revision": 0,
                "format": "standalone",
                "production_mode": "ai_video",
                "active_unit": "SHORT",
                "project_stages": {},
                "project_gates": {},
                "units": {
                    "SHORT": {
                        "keyframe_plan_total": 0,
                        "decisions": {},
                        "stages": {},
                        "gates": {},
                    }
                },
                "history": [],
            }
            (project / "state.json").write_text(
                json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            (project / "project.yaml").write_text(
                'title: "迁移测试"\nformat: standalone\n',
                encoding="utf-8",
            )
            old_files = {
                "00_brief.md": "# 创作简报\n",
                "story/story-bible.md": "# 故事圣经\n",
                "story/outline.md": "# 总大纲\n",
                "visual/visual-bible.md": "# 视觉设定\n",
                "visual/characters.yaml": "characters: []\n",
                "visual/locations.yaml": "locations: []\n",
                "production/assets.csv": "asset_id\n",
                "short/screenplay.md": "# 剧本\n",
                "short/storyboard.md": "# 分镜\n",
                "short/prompt-draft.md": "# 提示词\n",
                "short/keyframe-plan.csv": "keyframe_id,shot_id,type,batch_id,target_path\n",
                "short/keyframes.csv": "keyframe_id,shot_id,type,path,batch_id,context_id,status\n",
                "short/edit/timeline.csv": "order,shot_id\n1,SHORT-SH001\n",
                "生成素材/角色/三视图/三视图_v001.png": "turnaround",
                "生成素材/场景/基础视角/scene_v001.png": "scene",
            }
            for relative, content in old_files.items():
                path = project / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            result = self.run_ctl(
                "migrate-layout",
                "--project",
                str(project),
                "--confirm",
            )
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            self.assertFalse((project / "state.json").exists())
            self.assertFalse((project / "project.yaml").exists())
            self.assertTrue((project / "_系统文件" / "state.json").is_file())
            self.assertTrue((project / "_系统文件" / "project.yaml").is_file())
            self.assertTrue((project / "02_图片总览").is_dir())
            self.assertTrue((project / "01_故事与设定" / "故事圣经.md").is_file())
            self.assertTrue(
                (
                    project
                    / "04_分集制作"
                    / "SHORT_独立短片"
                    / "07_剪辑"
                    / "timeline.csv"
                ).is_file()
            )
            self.assertTrue(
                (
                    project
                    / "02_图片总览"
                    / "01_人物三视图"
                    / "三视图_v001.png"
                ).is_file()
            )
            self.assertFalse((project / "生成素材").exists())


if __name__ == "__main__":
    unittest.main()
