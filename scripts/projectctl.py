#!/usr/bin/env python3
"""Persistent project controller for the generic short-drama workflow."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from fractions import Fraction
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


SCHEMA_VERSION = 5
SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_ROOT = SKILL_ROOT / "assets" / "project-template"
PROJECT_HOME_DIR = "00_项目首页"
STORY_DIR = "01_故事与设定"
IMAGE_OVERVIEW_DIR = "02_图片总览"
SHARED_ASSETS_DIR = "03_共享素材"
UNITS_DIR = "04_分集制作"
DELIVERY_DIR = "05_交付成片"
ARCHIVE_DIR = "95_旧版与返工"
SYSTEM_DIR = "_系统文件"
HANDOFF_DIR = Path(SYSTEM_DIR) / "交接记录"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
PROJECT_STAGES = ("P0", "P1")
UNIT_STAGES = ("P2", "P3", "P4", "P5A", "P5B", "P6", "P7", "P8")
ALL_STAGES = PROJECT_STAGES + UNIT_STAGES
DONE = {"ready", "approved", "locked", "skipped"}
AI_SEQUENCE = ("P2", "A2", "P3", "P4", "B", "P5A", "K", "P5B", "P6", "P7", "C", "P8")
STAGE_NAMES = {
    "P0": "立项",
    "P1": "故事设计",
    "P2": "剧本",
    "P3": "视觉素材",
    "P4": "分镜预演",
    "P5A": "AI 视频关键帧",
    "P5B": "Seedance 制作与回传",
    "P6": "剪辑制作",
    "P7": "成片质检",
    "P8": "本地交付",
}
KEYFRAME_TYPE_LABELS = {
    "start": "起始关键帧",
    "end": "结束关键帧",
    "middle": "中间关键帧",
}
PROJECT_GATES = ("S", "A1")
UNIT_GATES = ("A2", "B", "K", "C")
GATE_STAGES = {
    "S": ("P0",),
    "A1": ("P1",),
    "A2": ("P2",),
    "B": ("P3", "P4"),
    "K": ("P5A",),
    "C": ("P7",),
}
DECISION_VALUES = {
    "story_source": {
        "user_material",
        "agent_proposals",
        "codex_proposals",
        "mixed",
    },
    "narration_mode": {"allowed", "not_used"},
    "character_assets_source": {"user_provided", "generate", "mixed"},
    "style_alignment": {"keep", "convert", "not_applicable"},
    "image_api_approval": {"approved"},
}
PLACEHOLDERS = (
    re.compile(r"\[待填写\]"),
    re.compile(r"(?<![A-Za-z])TODO(?![A-Za-z])"),
    re.compile(r"\{\{[A-Z0-9_]+\}\}"),
)
SHOT_RE = re.compile(r"EP\d{2,}-SH\d{3,}")
SCENE_RE = re.compile(r"EP\d{2,}-SC\d{3,}")
DURATION_RE = re.compile(r"预计时长[：:]\s*(\d+(?:\.\d+)?)\s*秒")
SECRET_RELATIVE = Path(SYSTEM_DIR) / ".secrets" / "image-api.local"
VOICE_OMISSION_RE = re.compile(
    r"同上|见[^\n，。；]{0,8}总表|沿用上文|同前述|同前音色|same\s+as\s+above|see\s+above",
    re.IGNORECASE,
)
FORBIDDEN_ARTIFACT_ZH = (
    "预告",
    "先导",
    "宣传片",
    "片花",
    "营销混剪",
    "混剪",
    "封面",
    "缩略图",
    "海报",
    "片头",
    "片尾",
    "整季合并",
    "整季合集",
    "合并版",
    "合集",
)
FORBIDDEN_ARTIFACT_EN = re.compile(
    r"(?<![a-z])(?:trailer|teaser|promo|promotion|cover|thumbnail|poster|opening|closing|compilation)(?![a-z])",
    re.IGNORECASE,
)
BINARY_SUFFIXES = {
    ".aac",
    ".avi",
    ".flac",
    ".m4a",
    ".mkv",
    ".mov",
    ".mp3",
    ".mp4",
    ".wav",
    ".webm",
}


class CtlError(RuntimeError):
    pass


def configure_stdio_utf8() -> None:
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="strict")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def timestamp() -> str:
    return now_iso()


def record() -> dict[str, str]:
    return {"status": "pending", "note": "", "updated_at": timestamp()}


def gate_record() -> dict[str, Any]:
    return {
        "status": "pending",
        "reviewer": "",
        "decided_at": "",
        "note": "",
        "approved_batches": [],
    }


def unit_state() -> dict[str, Any]:
    stages = {stage: record() for stage in UNIT_STAGES}
    return {
        "keyframe_plan_total": 0,
        "decisions": {
            "context_mode": "pending",
            "context_mode_confirmed": False,
            "editing_owner": "pending",
        },
        "stages": stages,
        "gates": {gate: gate_record() for gate in UNIT_GATES},
    }


def load_project(raw: str) -> tuple[Path, dict[str, Any]]:
    project = Path(raw).expanduser().resolve()
    state_path = project / SYSTEM_DIR / "state.json"
    if not state_path.is_file() and (project / "state.json").is_file():
        raise CtlError(
            "检测到旧版目录结构；请先运行 "
            "projectctl.py migrate-layout --project \"<项目>\" --confirm"
        )
    if not state_path.is_file():
        raise CtlError(f"不是已初始化的项目：{project}")
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CtlError(f"无法读取 state.json：{exc}") from exc
    schema_version = state.get("schema_version")
    if schema_version not in {3, 4, SCHEMA_VERSION}:
        raise CtlError("state.json 版本不兼容；请从本项目模板重新初始化或迁移")
    for data in state.get("units", {}).values():
        data.setdefault("keyframe_plan_total", 0)
        decisions = data.setdefault("decisions", {})
        decisions.setdefault("context_mode", "pending")
        decisions.setdefault("context_mode_confirmed", False)
        decisions.setdefault("editing_owner", "pending")
    state["schema_version"] = SCHEMA_VERSION
    return project, state


def save(project: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = timestamp()
    target = project / SYSTEM_DIR / "state.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(target)


def log_event(state: dict[str, Any], action: str, **payload: Any) -> None:
    state.setdefault("history", []).append({"at": timestamp(), "action": action, **payload})


def scalar(text: str, key: str) -> str:
    match = re.search(rf"(?m)^\s*{re.escape(key)}:\s*(.*?)\s*$", text)
    if not match:
        return ""
    value = match.group(1).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value.replace('\\"', '"')


def labeled_value(text: str, label: str) -> str:
    match = re.search(
        rf"(?m)^[ \t]*[-*][ \t]*{re.escape(label)}[ \t]*[:：][ \t]*(.*?)[ \t]*$",
        text,
    )
    return match.group(1).strip() if match else ""


def config(project: Path) -> dict[str, str]:
    path = project / SYSTEM_DIR / "project.yaml"
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8-sig")
    keys = (
        "title",
        "format",
        "production_mode",
        "language",
        "aspect_ratio",
        "target_total_seconds",
        "episode_duration_seconds",
        "episode_count",
        "audience",
        "platform",
        "genre",
        "visual_style",
        "budget_cap",
        "deadline",
        "reviewer",
        "rights_clearance",
        "ai_disclosure",
        "story_source",
        "narration_mode",
        "character_assets_source",
        "style_alignment",
        "image_api_approval",
        "image_api_provider",
        "voice_mode",
        "seedance_model",
    )
    return {key: scalar(text, key) for key in keys}


def set_config(project: Path, key: str, value: str) -> None:
    path = project / SYSTEM_DIR / "project.yaml"
    text = path.read_text(encoding="utf-8-sig")
    replacement = f'{key}: "{value}"' if not re.fullmatch(r"-?\d+(?:\.\d+)?", value) else f"{key}: {value}"
    updated, count = re.subn(rf"(?m)^\s*{re.escape(key)}:.*$", replacement, text, count=1)
    if count != 1:
        raise CtlError(f"project.yaml 缺少字段：{key}")
    path.write_text(updated, encoding="utf-8")


def unit_label(unit: str) -> str:
    if unit == "SHORT":
        return "独立短片"
    match = re.fullmatch(r"EP(\d+)", unit)
    return f"第{int(match.group(1)):02d}集" if match else unit


def unit_folder_name(unit: str) -> str:
    return f"{unit}_{unit_label(unit)}"


def unit_dir(project: Path, state: dict[str, Any], unit: str) -> Path:
    return project / UNITS_DIR / unit_folder_name(unit)


def unit_paths(project: Path, state: dict[str, Any], unit: str) -> dict[str, Path]:
    root = unit_dir(project, state, unit)
    return {
        "root": root,
        "screenplay": root / "01_剧本" / "screenplay.md",
        "storyboard": root / "02_分镜" / "storyboard.md",
        "prompt_draft": root / "03_提示词" / "prompt-draft.md",
        "prompt_dir": root / "03_提示词",
        "generation_units": root / "03_提示词" / "generation-units.csv",
        "references": root / "03_提示词" / "references.csv",
        "returned_videos": root / "03_提示词" / "returned-videos.csv",
        "keyframe_dir": root / "04_关键帧",
        "keyframe_plan": root / "04_关键帧" / "keyframe-plan.csv",
        "keyframes": root / "04_关键帧" / "keyframes.csv",
        "raw_video_dir": root / "05_视频" / "01_原始生成",
        "cut_video_dir": root / "05_视频" / "02_裁切镜头",
        "voice_dir": root / "06_声音" / "01_配音",
        "sfx_dir": root / "06_声音" / "02_音效",
        "edit_dir": root / "07_剪辑",
        "edit_plan": root / "07_剪辑" / "edit-plan.md",
        "timeline": root / "07_剪辑" / "timeline.csv",
        "sound_cues": root / "07_剪辑" / "sound-cues.csv",
        "remotion_dir": root / "07_剪辑" / "remotion",
        "qc_dir": root / "08_质检",
        "qc_report": root / "08_质检" / "qc-report.md",
        "qc_state": root / "08_质检" / "qc-state.yaml",
        "qc_media": root / "08_质检" / "qc-media.csv",
        "delivery_dir": root / "09_交付",
        "delivery_manifest": root / "09_交付" / "delivery-manifest.yaml",
        "retrospective": root / "09_交付" / "retrospective.md",
        "archive_dir": root / "归档" / "Seedance制作包",
    }


def unit_final_dir(project: Path, unit: str) -> Path:
    return project / DELIVERY_DIR / unit_folder_name(unit)


def story_file(project: Path, key: str) -> Path:
    names = {
        "story": "故事圣经.md",
        "outline": "总大纲.md",
        "visual": "视觉设定.md",
        "characters": "人物设定.yaml",
        "locations": "场景设定.yaml",
    }
    return project / STORY_DIR / names[key]


def handoff_root(project: Path) -> Path:
    return project / HANDOFF_DIR


def ensure_media_dirs(project: Path, unit: str | None = None) -> None:
    for relative in (
        PROJECT_HOME_DIR,
        STORY_DIR,
        Path(IMAGE_OVERVIEW_DIR) / "01_人物三视图",
        Path(IMAGE_OVERVIEW_DIR) / "02_场景图",
        Path(IMAGE_OVERVIEW_DIR) / "03_关键帧",
        Path(SHARED_ASSETS_DIR) / "人物",
        Path(SHARED_ASSETS_DIR) / "场景",
        Path(SHARED_ASSETS_DIR) / "用户原始素材",
        UNITS_DIR,
        DELIVERY_DIR,
        ARCHIVE_DIR,
        Path(SYSTEM_DIR) / "制作记录",
        handoff_root(project),
    ):
        (project / relative).mkdir(parents=True, exist_ok=True)
    if unit:
        label = unit_folder_name(unit)
        root = project / UNITS_DIR / label
        for relative in (
            "01_剧本",
            "02_分镜",
            "03_提示词",
            "04_关键帧",
            "05_视频/01_原始生成",
            "05_视频/02_裁切镜头",
            "06_声音/01_配音",
            "06_声音/02_音效",
            "07_剪辑/remotion",
            "08_质检",
            "09_交付",
            "归档/Seedance制作包",
        ):
            (root / relative).mkdir(parents=True, exist_ok=True)
        unit_final_dir(project, unit).mkdir(parents=True, exist_ok=True)
        (project / IMAGE_OVERVIEW_DIR / "03_关键帧" / label).mkdir(
            parents=True, exist_ok=True
        )


def seedance_package_candidates(
    project: Path, state: dict[str, Any], unit: str
) -> list[Path]:
    directory = unit_paths(project, state, unit)["prompt_dir"]
    label = unit_label(unit)
    pattern = re.compile(
        rf"^{re.escape(label)}-Seedance制作包-v(\d+)\.md$",
        re.IGNORECASE,
    )
    if not directory.is_dir():
        return []
    return [
        path
        for path in directory.iterdir()
        if path.is_file() and pattern.fullmatch(path.name)
    ]


def stage_files(project: Path, state: dict[str, Any], unit: str, stage: str) -> list[Path]:
    paths = unit_paths(project, state, unit)
    ud = paths["root"]
    label = unit_label(unit)
    package_candidates = seedance_package_candidates(project, state, unit)
    package_path = (
        max(
            package_candidates,
            key=lambda path: int(
                re.search(r"-v(\d+)\.md$", path.name, re.IGNORECASE).group(1)
            ),
        )
        if package_candidates
        else paths["prompt_dir"] / f"{label}-Seedance制作包-v001.md"
    )
    mapping = {
        "P0": [
            project / SYSTEM_DIR / "project.yaml",
            project / PROJECT_HOME_DIR / "创作简报.md",
        ],
        "P1": [story_file(project, "story"), story_file(project, "outline")],
        "P2": [paths["screenplay"]],
        "P3": [
            story_file(project, "visual"),
            story_file(project, "characters"),
            story_file(project, "locations"),
        ],
        "P4": [paths["storyboard"], paths["prompt_draft"]],
        "P5A": [paths["keyframes"], paths["keyframe_plan"]],
        "P5B": [
            package_path,
            paths["generation_units"],
            paths["references"],
            paths["returned_videos"],
        ],
        "P6": [
            paths["edit_plan"],
            paths["timeline"],
            paths["sound_cues"],
        ],
        "P7": [
            paths["qc_report"],
            paths["qc_state"],
            paths["qc_media"],
        ],
        "P8": [
            paths["delivery_manifest"],
            paths["retrospective"],
        ],
    }
    return mapping[stage]


def read_file(path: Path, issues: list[dict[str, str]]) -> str | None:
    if not path.is_file():
        issues.append({"severity": "error", "code": "MISSING_FILE", "message": f"缺少文件：{path}"})
        return None
    if path.suffix.lower() in BINARY_SUFFIXES:
        if path.stat().st_size == 0:
            issues.append({"severity": "error", "code": "EMPTY_FILE", "message": f"文件为空：{path}"})
            return None
        return ""
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        issues.append({"severity": "error", "code": "EMPTY_FILE", "message": f"文件为空：{path}"})
        return None
    return text


def no_placeholders(path: Path, text: str, issues: list[dict[str, str]]) -> None:
    if any(pattern.search(text) for pattern in PLACEHOLDERS):
        issues.append(
            {"severity": "error", "code": "PLACEHOLDER", "message": f"仍有占位内容：{path}"}
        )


def yaml_entries(text: str) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in text.splitlines():
        match = re.match(r"^\s*-\s+([A-Za-z_][\w-]*):\s*(.*?)\s*$", line)
        if match:
            if current:
                result.append(current)
            current = {match.group(1): match.group(2).strip().strip("\"'")}
        elif current:
            match = re.match(r"^\s+([A-Za-z_][\w-]*):\s*(.*?)\s*$", line)
            if match:
                current[match.group(1)] = match.group(2).strip().strip("\"'")
    if current:
        result.append(current)
    return result


def project_ref(project: Path, value: str) -> Path | None:
    value = value.strip()
    if not value or urlparse(value).scheme in {"http", "https"}:
        return None
    path = (project / value).resolve()
    try:
        path.relative_to(project)
    except ValueError:
        return None
    return path


def require_ref(project: Path, value: str, label: str, issues: list[dict[str, str]]) -> None:
    path = project_ref(project, value)
    if path is None:
        issues.append(
            {"severity": "error", "code": "BAD_REFERENCE", "message": f"{label} 路径无效：{value}"}
        )
    elif not path.is_file():
        issues.append(
            {"severity": "error", "code": "MISSING_ASSET", "message": f"{label} 文件不存在：{value}"}
        )


def require_media_ref(
    project: Path, value: str, label: str, issues: list[dict[str, str]]
) -> None:
    before = len(issues)
    require_ref(project, value, label, issues)
    if len(issues) != before:
        return
    path = project_ref(project, value)
    if path is None:
        return
    relative = path.relative_to(project)
    source_roots = {SHARED_ASSETS_DIR, UNITS_DIR, DELIVERY_DIR}
    if not relative.parts or relative.parts[0] not in source_roots:
        issues.append(
            {
                "severity": "error",
                "code": "MEDIA_OUTSIDE_ROOT",
                "message": (
                    f"{label} 必须放在 {SHARED_ASSETS_DIR}、{UNITS_DIR} "
                    f"或 {DELIVERY_DIR} 中；{IMAGE_OVERVIEW_DIR} 仅用于查看"
                ),
            }
        )


def is_media_source_path(relative: Path) -> bool:
    return bool(relative.parts) and relative.parts[0] in {
        SHARED_ASSETS_DIR,
        UNITS_DIR,
        DELIVERY_DIR,
    }


def overview_path(project: Path, source: Path) -> Path | None:
    try:
        relative = source.resolve().relative_to(project.resolve())
    except ValueError:
        return None
    if len(relative.parts) >= 3 and relative.parts[0] == SHARED_ASSETS_DIR:
        if relative.parts[1] == "人物" and (
            "三视图" in relative.parts[:-1] or "三视图" in source.name
        ):
            return project / IMAGE_OVERVIEW_DIR / "01_人物三视图" / source.name
        if relative.parts[1] == "场景" and source.suffix.lower() in IMAGE_SUFFIXES:
            return project / IMAGE_OVERVIEW_DIR / "02_场景图" / source.name
    if (
        len(relative.parts) >= 4
        and relative.parts[0] == UNITS_DIR
        and relative.parts[2] == "04_关键帧"
        and source.suffix.lower() in IMAGE_SUFFIXES
    ):
        return (
            project
            / IMAGE_OVERVIEW_DIR
            / "03_关键帧"
            / relative.parts[1]
            / source.name
        )
    return None


def files_equivalent(left: Path, right: Path) -> bool:
    if not left.is_file() or not right.is_file():
        return False
    try:
        if left.samefile(right):
            return True
    except OSError:
        pass
    if left.stat().st_size != right.stat().st_size:
        return False
    return file_sha256(left) == file_sha256(right)


def sync_image_copy(project: Path, source: Path) -> Path | None:
    destination = overview_path(project, source)
    if destination is None or not source.is_file():
        return None
    if files_equivalent(source, destination):
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.tmp")
    if temporary.exists():
        temporary.unlink()
    try:
        os.link(source, temporary)
    except OSError:
        shutil.copy2(source, temporary)
    temporary.replace(destination)
    return destination


def sync_image_overview(project: Path) -> list[Path]:
    created: list[Path] = []
    roots = [
        project / SHARED_ASSETS_DIR / "人物",
        project / SHARED_ASSETS_DIR / "场景",
        project / UNITS_DIR,
    ]
    for root in roots:
        if not root.is_dir():
            continue
        for source in root.rglob("*"):
            if not source.is_file() or source.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            destination = sync_image_copy(project, source)
            if destination is not None:
                created.append(destination)
    return created


def read_csv(path: Path, header: tuple[str, ...], issues: list[dict[str, str]]) -> list[dict[str, str]]:
    if not path.is_file():
        issues.append({"severity": "error", "code": "MISSING_FILE", "message": f"缺少文件：{path}"})
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != header:
            issues.append(
                {
                    "severity": "error",
                    "code": "CSV_HEADER",
                    "message": f"{path.name} 列必须为：{','.join(header)}",
                }
            )
        return list(reader)


def duration_total(text: str) -> list[float]:
    return [float(value) for value in DURATION_RE.findall(text)]


def forbidden_artifact_term(value: str) -> str | None:
    lowered = value.lower()
    for term in FORBIDDEN_ARTIFACT_ZH:
        if term in value:
            return term
    match = FORBIDDEN_ARTIFACT_EN.search(lowered)
    return match.group(0) if match else None


def parse_srt_time(value: str) -> float | None:
    match = re.fullmatch(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})", value.strip())
    if not match:
        return None
    hours, minutes, seconds, milliseconds = (int(part) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds + milliseconds / 1000


def parse_ass_time(value: str) -> float | None:
    match = re.fullmatch(r"(\d+):(\d{2}):(\d{2})[.](\d{2})", value.strip())
    if not match:
        return None
    hours, minutes, seconds, centiseconds = (int(part) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds + centiseconds / 100


def validate_subtitle(
    path: Path,
    max_duration: float | None,
    issues: list[dict[str, str]],
) -> None:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        issues.append(
            {
                "severity": "error",
                "code": "SUBTITLE_FORMAT",
                "message": f"无法读取字幕文件 {path}：{exc}",
            }
        )
        return
    if not text.strip():
        issues.append(
            {
                "severity": "error",
                "code": "SUBTITLE_EMPTY",
                "message": f"字幕文件为空：{path}",
            }
        )
        return

    valid_cues = 0
    if path.suffix.lower() == ".srt":
        lines = text.splitlines()
        index = 0
        while index < len(lines):
            if "-->" not in lines[index]:
                index += 1
                continue
            left, right = lines[index].split("-->", 1)
            end_token = right.strip().split(maxsplit=1)[0]
            start_value = parse_srt_time(left)
            end_value = parse_srt_time(end_token)
            index += 1
            body: list[str] = []
            while index < len(lines) and lines[index].strip():
                body.append(lines[index].strip())
                index += 1
            body_text = " ".join(body).strip()
            if start_value is None or end_value is None:
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_TIME",
                        "message": f"SRT 时间码无效：{path}",
                    }
                )
                continue
            if start_value >= end_value:
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_TIME",
                        "message": f"SRT 字幕起止时间顺序错误：{path}",
                    }
                )
                continue
            if (
                max_duration is not None
                and end_value > max_duration + 0.5
            ):
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_TOO_LONG",
                        "message": (
                            f"SRT 字幕结束于 {end_value:g} 秒，"
                            f"超过成片 {max_duration:g} 秒：{path}"
                        ),
                    }
                )
                continue
            if not body_text:
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_EMPTY",
                        "message": f"SRT 字幕块没有台词：{path}",
                    }
                )
                continue
            valid_cues += 1
    elif path.suffix.lower() == ".ass":
        in_events = False
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                in_events = stripped.lower() == "[events]"
                continue
            if not in_events or not stripped.lower().startswith("dialogue:"):
                continue
            fields = stripped.split(":", 1)[1].split(",", 9)
            if len(fields) != 10:
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_FORMAT",
                        "message": f"ASS Dialogue 字段不足：{path}",
                    }
                )
                continue
            start_value = parse_ass_time(fields[1])
            end_value = parse_ass_time(fields[2])
            body_text = re.sub(r"\{[^}]*\}", "", fields[9]).strip()
            if start_value is None or end_value is None:
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_TIME",
                        "message": f"ASS 时间码无效：{path}",
                    }
                )
                continue
            if start_value >= end_value:
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_TIME",
                        "message": f"ASS 字幕起止时间顺序错误：{path}",
                    }
                )
                continue
            if (
                max_duration is not None
                and end_value > max_duration + 0.5
            ):
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_TOO_LONG",
                        "message": (
                            f"ASS 字幕结束于 {end_value:g} 秒，"
                            f"超过成片 {max_duration:g} 秒：{path}"
                        ),
                    }
                )
                continue
            if not body_text:
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_EMPTY",
                        "message": f"ASS 字幕没有台词：{path}",
                    }
                )
                continue
            valid_cues += 1
    else:
        issues.append(
            {
                "severity": "error",
                "code": "SUBTITLE_FORMAT",
                "message": f"只支持 SRT 或 ASS 外挂字幕：{path}",
            }
        )
        return

    if valid_cues == 0:
        issues.append(
            {
                "severity": "error",
                "code": "SUBTITLE_EMPTY",
                "message": f"字幕文件没有有效台词：{path}",
            }
        )


def probe_media(
    ffprobe: str,
    path: Path,
    issues: list[dict[str, str]],
) -> dict[str, Any] | None:
    command = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration,format_name:stream=index,codec_type,codec_name,width,height",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        issues.append(
            {
                "severity": "error",
                "code": "FFPROBE_FAILED",
                "message": f"无法读取媒体文件 {path}：{exc}",
            }
        )
        return None
    if result.returncode != 0:
        issues.append(
            {
                "severity": "error",
                "code": "FFPROBE_FAILED",
                "message": f"ffprobe 无法解码 {path}：{result.stderr.strip()}",
            }
        )
        return None
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        issues.append(
            {
                "severity": "error",
                "code": "FFPROBE_JSON",
                "message": f"ffprobe 输出无法解析：{path}：{exc}",
            }
        )
        return None


def expected_video_dimensions(aspect_ratio: str) -> tuple[int, int] | None:
    parts = re.split(r"[:/xX]", aspect_ratio.strip())
    if len(parts) != 2:
        return None
    try:
        width_units = Fraction(parts[0].strip())
        height_units = Fraction(parts[1].strip())
        ratio = width_units / height_units
    except (ValueError, ZeroDivisionError):
        return None
    if ratio <= 0:
        return None
    if ratio >= 1:
        width = int(float(ratio) * 360 + 0.5) * 2
        return width, 720
    height = int(float(360 / ratio) + 0.5) * 2
    return 720, height


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def media_files_equivalent(first: Path, second: Path) -> bool:
    if first.resolve() == second.resolve():
        return True
    if not first.is_file() or not second.is_file():
        return False
    return file_sha256(first) == file_sha256(second)


def validate_video_probe(
    role: str,
    probe: dict[str, Any],
    cfg: dict[str, str],
    expected_dimensions: tuple[int, int] | None,
    issues: list[dict[str, str]],
) -> float | None:
    format_data = probe.get("format", {})
    streams = probe.get("streams", [])
    if "mp4" not in str(format_data.get("format_name", "")).lower():
        issues.append(
            {
                "severity": "error",
                "code": "QC_CONTAINER",
                "message": f"{role} 实际封装不是 MP4：{format_data.get('format_name', '')}",
            }
        )
    video_streams = [
        stream for stream in streams if stream.get("codec_type") == "video"
    ]
    audio_streams = [
        stream for stream in streams if stream.get("codec_type") == "audio"
    ]
    if not video_streams:
        issues.append(
            {
                "severity": "error",
                "code": "QC_VIDEO_STREAM",
                "message": f"{role} 没有视频流",
            }
        )
    else:
        video = video_streams[0]
        if video.get("codec_name") != "h264":
            issues.append(
                {
                    "severity": "error",
                    "code": "QC_VIDEO_CODEC",
                    "message": f"{role} 视频编码不是 H.264：{video.get('codec_name', '')}",
                }
            )
        width = int(video.get("width") or 0)
        height = int(video.get("height") or 0)
        if expected_dimensions is None:
            issues.append(
                {
                    "severity": "error",
                    "code": "QC_ASPECT_RATIO",
                    "message": f"无法从项目画幅计算 720p 尺寸：{cfg.get('aspect_ratio', '')}",
                }
            )
        elif (width, height) != expected_dimensions:
            expected_width, expected_height = expected_dimensions
            issues.append(
                {
                    "severity": "error",
                    "code": "QC_RESOLUTION",
                    "message": (
                        f"{role} 尺寸 {width}x{height} 与项目画幅 "
                        f"{cfg.get('aspect_ratio', '')} 对应的 "
                        f"{expected_width}x{expected_height} 不一致"
                    ),
                }
            )
    if not audio_streams:
        issues.append(
            {
                "severity": "error",
                "code": "QC_AUDIO_STREAM",
                "message": f"{role} 没有音频流",
            }
        )
    elif not any(stream.get("codec_name") == "aac" for stream in audio_streams):
        issues.append(
            {
                "severity": "error",
                "code": "QC_AUDIO_CODEC",
                "message": f"{role} 音频编码不是 AAC",
            }
        )
    try:
        duration = float(format_data.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= 0:
        issues.append(
            {
                "severity": "error",
                "code": "QC_DURATION",
                "message": f"{role} 无法读取有效时长",
            }
        )
        return None
    if cfg.get("format") == "series" and not 50 <= duration <= 60:
        issues.append(
            {
                "severity": "error",
                "code": "QC_DURATION",
                "message": f"{role} 时长 {duration:g} 秒，不在 50—60 秒",
            }
        )
    if cfg.get("format") == "standalone":
        target = float(cfg.get("target_total_seconds") or 0)
        if target and abs(duration - target) > 3:
            issues.append(
                {
                    "severity": "error",
                    "code": "QC_DURATION",
                    "message": f"{role} 时长 {duration:g} 秒，目标 {target:g} 秒",
                }
            )
    return duration


def validate_config(project: Path, issues: list[dict[str, str]]) -> dict[str, str]:
    cfg = config(project)
    required = (
        "title",
        "format",
        "production_mode",
        "language",
        "aspect_ratio",
        "target_total_seconds",
        "audience",
        "platform",
        "genre",
        "visual_style",
        "budget_cap",
        "deadline",
        "reviewer",
        "rights_clearance",
        "ai_disclosure",
    )
    for key in required:
        if not cfg.get(key) or cfg[key] in {"pending", "待确认", "待推荐"}:
            issues.append(
                {
                    "severity": "error",
                    "code": "CONFIG_MISSING",
                    "message": f"project.yaml 字段未确认：{key}",
                }
            )
    if cfg.get("format") not in {"series", "standalone"}:
        issues.append({"severity": "error", "code": "FORMAT", "message": "format 必须为 series 或 standalone"})
    if cfg.get("production_mode") != "ai_video":
        issues.append({"severity": "error", "code": "MODE", "message": "production_mode 必须为 ai_video"})
    if cfg.get("rights_clearance") not in {"confirmed", "not_applicable"}:
        issues.append(
            {
                "severity": "error",
                "code": "RIGHTS_DECISION",
                "message": "rights_clearance 必须为 confirmed 或 not_applicable",
            }
        )
    if cfg.get("ai_disclosure") not in {
        "not_required",
        "metadata_only",
        "on_screen",
    }:
        issues.append(
            {
                "severity": "error",
                "code": "DISCLOSURE_DECISION",
                "message": "ai_disclosure 必须为用户确认的披露方式",
            }
        )
    return cfg


def require_decision(
    cfg: dict[str, str],
    key: str,
    label: str,
    issues: list[dict[str, str]],
) -> None:
    if cfg.get(key, "") not in DECISION_VALUES[key]:
        issues.append(
            {
                "severity": "error",
                "code": "DECISION_PENDING",
                "message": f"{label}尚未由用户明确选择",
            }
        )


def validate_stage(
    project: Path, state: dict[str, Any], unit: str | None, stage: str
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    cfg = config(project)
    texts: dict[Path, str] = {}
    if stage not in PROJECT_STAGES and unit is None:
        issues.append({"severity": "error", "code": "UNIT_REQUIRED", "message": f"{stage} 需要一个作品单元"})
        return issues
    for path in stage_files(project, state, unit or "SHORT", stage):
        text = read_file(path, issues)
        if text is not None:
            texts[path] = text
            if path.suffix.lower() in {".md", ".yaml", ".csv"}:
                no_placeholders(path, text, issues)

    if stage == "P0":
        cfg = validate_config(project, issues)
        brief = texts.get(project / PROJECT_HOME_DIR / "创作简报.md", "")
        for heading in ("一句话故事", "主角与核心冲突", "制作边界", "风险清单"):
            if heading not in brief:
                issues.append(
                    {"severity": "error", "code": "BRIEF_SECTION", "message": f"创作简报缺少：{heading}"}
                )
        if cfg.get("format") == "series":
            duration = float(cfg.get("episode_duration_seconds") or 0)
            if not 50 <= duration <= 60:
                issues.append(
                    {"severity": "error", "code": "EPISODE_DURATION", "message": "分集短剧单集目标必须在 50—60 秒"}
                )

    if stage == "P1":
        require_decision(cfg, "story_source", "故事来源", issues)
        story = texts.get(story_file(project, "story"), "")
        outline = texts.get(story_file(project, "outline"), "")
        if len(story) < 100 or len(outline) < 80:
            issues.append(
                {"severity": "error", "code": "STORY_THIN", "message": "故事圣经或总大纲内容过少"}
            )
        if cfg.get("format") == "series":
            count_text = cfg.get("episode_count", "")
            try:
                count = int(count_text)
            except ValueError:
                count = 0
            headings = len(set(re.findall(r"^###\s+(EP\d{2,})\b", outline, re.MULTILINE)))
            if count <= 0:
                issues.append(
                    {"severity": "error", "code": "EPISODE_COUNT", "message": "分集项目必须确认 episode_count"}
                )
            if count and headings != count:
                issues.append(
                    {
                        "severity": "error",
                        "code": "OUTLINE_COUNT",
                        "message": f"总大纲有 {headings} 集，配置为 {count} 集",
                    }
                )
            total = float(cfg.get("target_total_seconds") or 0)
            if count and not (50 * count <= total <= 60 * count):
                issues.append(
                    {
                        "severity": "error",
                        "code": "TOTAL_DURATION",
                        "message": "目标总时长不满足 50×集数 ≤ 总秒数 ≤ 60×集数",
                    }
                )
        for label in ("核心冲突", "主角", "结尾"):
            if label not in story:
                issues.append(
                    {"severity": "error", "code": "STORY_SECTION", "message": f"故事圣经缺少：{label}"}
                )

    if stage == "P2":
        require_decision(cfg, "narration_mode", "旁白使用方案", issues)
        screenplay = next(iter(texts.values()), "")
        scenes = sorted(set(SCENE_RE.findall(screenplay)))
        if not scenes:
            issues.append({"severity": "error", "code": "NO_SCENES", "message": "剧本没有 EPxx-SCxxx 场次"})
        if "目标时长" not in screenplay:
            issues.append({"severity": "error", "code": "TARGET_MISSING", "message": "剧本缺少目标时长"})
        values = duration_total(screenplay)
        if not values:
            issues.append({"severity": "error", "code": "DURATION_UNVERIFIED", "message": "找不到“预计时长：X 秒”"})
        else:
            total = sum(values)
            if cfg.get("format") == "series" and not 50 <= total <= 60:
                issues.append(
                    {"severity": "error", "code": "DURATION_RANGE", "message": f"剧本合计 {total:g} 秒，不在 50—60 秒"}
                )
            if cfg.get("format") == "standalone":
                target = float(cfg.get("target_total_seconds") or 0)
                if target and abs(total - target) > 3:
                    issues.append(
                        {"severity": "error", "code": "DURATION_TARGET", "message": f"剧本合计 {total:g} 秒，目标 {target:g} 秒"}
                    )

    if stage == "P3":
        require_decision(cfg, "character_assets_source", "人物素材来源", issues)
        require_decision(cfg, "style_alignment", "人物与项目画风一致性处理", issues)
        require_decision(cfg, "image_api_approval", "生图接口授权", issues)
        if cfg.get("image_api_provider", "") in {"", "pending", "待确认"}:
            issues.append(
                {
                    "severity": "error",
                    "code": "IMAGE_API_PENDING",
                    "message": "尚未记录用户选择的生图接口",
                }
            )
        chars = yaml_entries(texts.get(story_file(project, "characters"), ""))
        locs = yaml_entries(texts.get(story_file(project, "locations"), ""))
        if not chars:
            issues.append({"severity": "error", "code": "NO_CHARACTERS", "message": "characters.yaml 没有角色"})
        for item in chars:
            label = item.get("character_id", "角色")
            for key in ("character_id", "name", "costume_id", "turnaround"):
                if not item.get(key):
                    issues.append({"severity": "error", "code": "CHARACTER_FIELD", "message": f"{label} 缺少 {key}"})
            if item.get("visual_status") not in {"approved", "locked"}:
                issues.append({"severity": "error", "code": "CHARACTER_APPROVAL", "message": f"{label} 的三视图未通过"})
            if item.get("turnaround"):
                require_media_ref(project, item["turnaround"], f"{label} 三视图", issues)
                source = project_ref(project, item["turnaround"])
                copy = overview_path(project, source) if source else None
                if copy is None or not files_equivalent(source, copy):
                    issues.append(
                        {
                            "severity": "error",
                            "code": "OVERVIEW_TURNAROUND_MISSING",
                            "message": f"{label} 三视图尚未同步到 {IMAGE_OVERVIEW_DIR}/01_人物三视图",
                        }
                    )
            if item.get("full_body"):
                require_media_ref(project, item["full_body"], f"{label} 全身照", issues)
            if set(re.findall(r"front|side|back", item.get("turnaround_views", ""))) != {"front", "side", "back"}:
                issues.append({"severity": "error", "code": "TURNAROUND_VIEWS", "message": f"{label} 三视图必须含 front/side/back"})
        if not locs:
            issues.append({"severity": "error", "code": "NO_LOCATIONS", "message": "locations.yaml 没有场景"})
        by_location: dict[str, list[dict[str, str]]] = {}
        for item in locs:
            by_location.setdefault(item.get("location_id", "?"), []).append(item)
            if item.get("status") not in {"approved", "locked"}:
                issues.append({"severity": "error", "code": "LOCATION_APPROVAL", "message": f"{item.get('view_id', '场景')} 未通过"})
            if item.get("path"):
                require_media_ref(project, item["path"], item.get("view_id", "场景视角"), issues)
                source = project_ref(project, item["path"])
                copy = overview_path(project, source) if source else None
                if copy is None or not files_equivalent(source, copy):
                    issues.append(
                        {
                            "severity": "error",
                            "code": "OVERVIEW_SCENE_MISSING",
                            "message": f"{item.get('view_id', '场景视角')} 尚未同步到 {IMAGE_OVERVIEW_DIR}/02_场景图",
                        }
                    )
        for location, views in by_location.items():
            if len(views) > 3:
                issues.append({"severity": "error", "code": "TOO_MANY_VIEWS", "message": f"{location} 有 {len(views)} 个视角，超过 3"})
            if not any("基础" in item.get("purpose", "") for item in views):
                issues.append({"severity": "error", "code": "BASE_VIEW", "message": f"{location} 缺少基础视角"})

    if stage == "P4":
        board_path, prompt_path = stage_files(project, state, unit or "SHORT", "P4")
        board = texts.get(board_path, "")
        prompt = texts.get(prompt_path, "")
        shots = sorted(set(SHOT_RE.findall(board)))
        if not shots:
            issues.append({"severity": "error", "code": "NO_SHOTS", "message": "分镜没有 EPxx-SHxxx"})
        if cfg.get("format") == "series" and not 7 <= len(shots) <= 12:
            issues.append({"severity": "error", "code": "SHOT_BUDGET", "message": f"单集 {len(shots)} 镜，不在 7—12"})
        for shot in shots:
            if shot not in prompt:
                issues.append({"severity": "error", "code": "PROMPT_DRAFT", "message": f"镜头级提示词草稿缺少 {shot}"})
        for section in ("【主体】", "【场景】", "【时间轴】", "【参考】"):
            if section not in prompt:
                issues.append({"severity": "error", "code": "PROMPT_SECTION", "message": f"提示词草稿缺少 {section}"})
        values = duration_total(board)
        if values:
            total = sum(values)
            if cfg.get("format") == "series" and not 50 <= total <= 60:
                issues.append({"severity": "error", "code": "BOARD_DURATION", "message": f"分镜合计 {total:g} 秒，不在 50—60"})
        else:
            issues.append({"severity": "error", "code": "BOARD_DURATION", "message": "分镜缺少预计时长"})

    paths = unit_paths(project, state, unit or "SHORT")
    ud = paths["root"]
    if stage == "P5A":
        if unit is None:
            return issues
        decisions = state["units"][unit]["decisions"]
        if decisions.get("context_mode") not in {
            "subagent",
            "background",
            "manual_sequential",
            "manual_parallel",
        }:
            issues.append(
                {
                    "severity": "error",
                    "code": "CONTEXT_MODE",
                    "message": "尚未确认关键帧上下文模式",
                }
            )
        if decisions.get("context_mode_confirmed") is not True:
            issues.append(
                {
                    "severity": "error",
                    "code": "CONTEXT_MODE_CONFIRMATION",
                    "message": "进入 P5A 前必须由用户选择关键帧制作途径并记录确认",
                }
            )
        rows = read_csv(
            paths["keyframes"],
            ("keyframe_id", "shot_id", "type", "path", "batch_id", "context_id", "status"),
            issues,
        )
        planned_rows = read_csv(
            paths["keyframe_plan"],
            ("keyframe_id", "shot_id", "type", "batch_id", "target_path"),
            issues,
        )
        if not rows:
            issues.append({"severity": "error", "code": "NO_KEYFRAMES", "message": "没有关键帧记录"})
        try:
            plan_total = int(state["units"][unit].get("keyframe_plan_total", 0))
        except (TypeError, ValueError):
            plan_total = 0
        if plan_total <= 0:
            issues.append(
                {
                    "severity": "error",
                    "code": "KEYFRAME_PLAN_MISSING",
                    "message": "尚未记录计划关键帧总数，不能进入 Gate K",
                }
            )
        elif len(rows) > plan_total:
            issues.append(
                {
                    "severity": "error",
                    "code": "KEYFRAME_PLAN_EXCEEDED",
                    "message": f"已登记 {len(rows)} 张关键帧，超过计划总数 {plan_total}",
                }
            )
        if planned_rows and len(planned_rows) != plan_total:
            issues.append(
                {
                    "severity": "error",
                    "code": "KEYFRAME_PLAN_COUNT",
                    "message": (
                        f"keyframe-plan.csv 有 {len(planned_rows)} 行，"
                        f"计划总数为 {plan_total}"
                    ),
                }
            )
        planned_ids: set[str] = set()
        planned_by_id: dict[str, dict[str, str]] = {}
        for index, row in enumerate(planned_rows, start=2):
            keyframe_id = row.get("keyframe_id", "")
            if not keyframe_id:
                issues.append(
                    {
                        "severity": "error",
                        "code": "KEYFRAME_PLAN_FIELD",
                        "message": f"keyframe-plan.csv 第 {index} 行缺少 keyframe_id",
                    }
                )
            elif keyframe_id in planned_ids:
                issues.append(
                    {
                        "severity": "error",
                        "code": "KEYFRAME_PLAN_DUPLICATE",
                        "message": f"keyframe-plan.csv 关键帧编号重复：{keyframe_id}",
                    }
                )
            else:
                planned_ids.add(keyframe_id)
                planned_by_id[keyframe_id] = row
            for key in ("shot_id", "type", "batch_id", "target_path"):
                if not row.get(key):
                    issues.append(
                        {
                            "severity": "error",
                            "code": "KEYFRAME_PLAN_FIELD",
                            "message": f"{keyframe_id or f'第 {index} 行'} 缺少 {key}",
                        }
                    )
            if row.get("type") and row.get("type") not in KEYFRAME_TYPE_LABELS:
                issues.append(
                    {
                        "severity": "error",
                        "code": "KEYFRAME_PLAN_TYPE",
                        "message": (
                            f"{keyframe_id or f'第 {index} 行'} 类型必须为 "
                            "start、end 或 middle"
                        ),
                    }
                )
        contexts: dict[str, int] = {}
        batches: dict[str, int] = {}
        generated_ids: set[str] = set()
        for row in rows:
            keyframe_id = row.get("keyframe_id", "")
            context_id = row.get("context_id", "")
            if not context_id:
                issues.append(
                    {
                        "severity": "error",
                        "code": "CONTEXT_ID_MISSING",
                        "message": f"{keyframe_id or '关键帧'} 缺少 context_id",
                    }
                )
            contexts[context_id] = contexts.get(context_id, 0) + 1
            batches[row.get("batch_id", "")] = batches.get(row.get("batch_id", ""), 0) + 1
            if keyframe_id in generated_ids:
                issues.append(
                    {
                        "severity": "error",
                        "code": "KEYFRAME_DUPLICATE",
                        "message": f"keyframes.csv 关键帧编号重复：{keyframe_id}",
                    }
                )
            else:
                generated_ids.add(keyframe_id)
            if planned_ids and keyframe_id not in planned_ids:
                issues.append(
                    {
                        "severity": "error",
                        "code": "KEYFRAME_NOT_PLANNED",
                        "message": (
                            f"keyframes.csv 中的 {keyframe_id} "
                            "未登记在 keyframe-plan.csv"
                        ),
                    }
                )
            planned = planned_by_id.get(keyframe_id)
            if planned:
                planned_fields = {
                    "type": "KEYFRAME_TYPE_MISMATCH",
                    "shot_id": "KEYFRAME_SHOT_MISMATCH",
                    "batch_id": "KEYFRAME_BATCH_MISMATCH",
                    "path": "KEYFRAME_PATH_MISMATCH",
                }
                expected_values = {
                    "type": planned.get("type", ""),
                    "shot_id": planned.get("shot_id", ""),
                    "batch_id": planned.get("batch_id", ""),
                    "path": planned.get("target_path", ""),
                }
                for field, code in planned_fields.items():
                    if row.get(field, "") != expected_values[field]:
                        issues.append(
                            {
                                "severity": "error",
                                "code": code,
                                "message": (
                                    f"{keyframe_id} 实际 {field} {row.get(field, '')} "
                                    f"与计划 {expected_values[field]} 不一致"
                                ),
                            }
                        )
            require_media_ref(project, row.get("path", ""), keyframe_id or "关键帧", issues)
            source = project_ref(project, row.get("path", ""))
            copy = overview_path(project, source) if source else None
            if copy is None or not files_equivalent(source, copy):
                issues.append(
                    {
                        "severity": "error",
                        "code": "OVERVIEW_KEYFRAME_MISSING",
                        "message": f"{keyframe_id or '关键帧'} 尚未同步到 "
                        f"{IMAGE_OVERVIEW_DIR}/03_关键帧",
                    }
                )
        for context_id, count in contexts.items():
            if count > 3:
                issues.append({"severity": "error", "code": "CONTEXT_BATCH", "message": f"子 agent 上下文 {context_id} 生成 {count} 张，超过 3"})
        for batch_id, count in batches.items():
            if count > 9:
                issues.append({"severity": "error", "code": "KEYFRAME_BATCH", "message": f"确认批次 {batch_id} 有 {count} 张，超过 9"})
        planned_batches: dict[str, int] = {}
        for row in planned_rows:
            batch_id = row.get("batch_id", "")
            planned_batches[batch_id] = planned_batches.get(batch_id, 0) + 1
        for batch_id, count in planned_batches.items():
            if count > 9:
                issues.append(
                    {
                        "severity": "error",
                        "code": "KEYFRAME_PLAN_BATCH",
                        "message": f"计划确认批次 {batch_id} 有 {count} 张，超过 9",
                    }
                )
        if (
            plan_total > 0
            and len(rows) >= plan_total
            and (project / SECRET_RELATIVE).exists()
        ):
            issues.append({"severity": "error", "code": "CREDENTIALS_REMAIN", "message": "全部关键帧完成后必须删除生图凭证"})

    if stage == "P5B":
        if unit is None:
            return issues
        if cfg.get("seedance_model") in {"", "pending", "待确认"}:
            issues.append({"severity": "error", "code": "MODEL_PENDING", "message": "Seedance 模型尚未锁定"})
        if cfg.get("voice_mode") not in {"prompt_only", "first_clip_anchor"}:
            issues.append(
                {
                    "severity": "error",
                    "code": "VOICE_MODE",
                    "message": "尚未确认角色音色采用固定提示词还是首段截取锚点",
                }
            )
        refs = read_csv(
            paths["references"],
            ("generation_id", "reference_no", "kind", "path", "owner_id", "purpose", "required", "duration_seconds"),
            issues,
        )
        generation_units = read_csv(
            paths["generation_units"],
            ("generation_id", "shot_ids", "scene_ids", "character_ids"),
            issues,
        )
        grouped: dict[str, list[dict[str, str]]] = {}
        for row in refs:
            grouped.setdefault(row.get("generation_id", "?"), []).append(row)
            require_media_ref(project, row.get("path", ""), f"{row.get('generation_id', '生成单元')} 参考", issues)
        for generation_id, rows in grouped.items():
            total = len(rows)
            images = sum(row.get("kind") == "image" for row in rows)
            videos = sum(row.get("kind") == "video" for row in rows)
            audios = sum(row.get("kind") == "audio" for row in rows)
            media_seconds = sum(
                float(row.get("duration_seconds") or 0)
                for row in rows
                if row.get("kind") in {"video", "audio"}
            )
            if total > 10 or images > 9 or videos > 3 or audios > 3 or media_seconds > 15:
                issues.append(
                    {
                        "severity": "error",
                        "code": "REFERENCE_LIMIT",
                        "message": f"{generation_id} 参考超限：total={total}, image={images}, video={videos}, audio={audios}, media={media_seconds:g}s",
                    }
                )
        unit_plan: dict[str, dict[str, str]] = {}
        for row in generation_units:
            generation_id = row.get("generation_id", "")
            if generation_id in unit_plan:
                issues.append(
                    {
                        "severity": "error",
                        "code": "DUPLICATE_GENERATION_UNIT",
                        "message": f"生成单元清单重复：{generation_id}",
                    }
                )
            else:
                unit_plan[generation_id] = row
        for generation_id in grouped:
            plan = unit_plan.get(generation_id)
            if not plan:
                issues.append(
                    {
                        "severity": "error",
                        "code": "GENERATION_UNIT_PLAN_MISSING",
                        "message": f"生成单元清单缺少 {generation_id} 的场景和人物范围",
                    }
                )
                continue
            scene_ids = [
                value
                for value in re.split(r"[;,|、\s]+", plan.get("scene_ids", ""))
                if value
            ]
            character_ids = [
                value
                for value in re.split(r"[;,|、\s]+", plan.get("character_ids", ""))
                if value
            ]
            if not scene_ids:
                issues.append(
                    {
                        "severity": "error",
                        "code": "GENERATION_SCENE_MISSING",
                        "message": f"{generation_id} 未登记当前场景",
                    }
                )
            for scene_id in scene_ids:
                has_scene = any(
                    row.get("kind") == "image"
                    and row.get("owner_id") == scene_id
                    and row.get("required", "").lower() in {"yes", "true", "1", "必需"}
                    for row in grouped[generation_id]
                )
                if not has_scene:
                    issues.append(
                        {
                            "severity": "error",
                            "code": "GENERATION_REFERENCE_MISSING",
                            "message": f"{generation_id} 缺少必需场景参考 {scene_id}",
                        }
                    )
            for character_id in character_ids:
                has_turnaround = any(
                    row.get("kind") == "image"
                    and row.get("owner_id") == character_id
                    and row.get("required", "").lower() in {"yes", "true", "1", "必需"}
                    and (
                        "三视图" in row.get("purpose", "")
                        or "三视图" in row.get("path", "")
                    )
                    for row in grouped[generation_id]
                )
                if not has_turnaround:
                    issues.append(
                        {
                            "severity": "error",
                            "code": "GENERATION_REFERENCE_MISSING",
                            "message": f"{generation_id} 缺少必需人物三视图 {character_id}",
                        }
                    )
        for generation_id in unit_plan:
            if generation_id not in grouped:
                issues.append(
                    {
                        "severity": "error",
                        "code": "GENERATION_REFERENCES_EMPTY",
                        "message": f"{generation_id} 没有任何参考文件",
                    }
                )
        outputs = read_csv(
            paths["returned_videos"],
            ("generation_id", "path", "status", "notes"),
            issues,
        )
        if not outputs:
            issues.append({"severity": "error", "code": "NO_RETURNED_VIDEO", "message": "尚未登记用户回传视频"})
        returned = {row.get("generation_id", "") for row in outputs if row.get("status") == "approved"}
        for generation_id in grouped:
            if generation_id not in returned:
                issues.append({"severity": "error", "code": "VIDEO_UNRETURNED", "message": f"{generation_id} 尚无已验收视频"})
        for row in outputs:
            require_media_ref(project, row.get("path", ""), f"{row.get('generation_id', '')} 回传视频", issues)
        package_candidates = seedance_package_candidates(project, state, unit)
        if len(package_candidates) > 1:
            issues.append(
                {
                    "severity": "error",
                    "code": "MULTIPLE_CURRENT_PACKAGES",
                    "message": (
                        "当前目录存在多个 Seedance 总制作包；请只保留一个，"
                        "其余移入 归档/Seedance制作包："
                        + "、".join(path.name for path in package_candidates)
                    ),
                }
            )
        for path in paths["prompt_dir"].iterdir():
            if not path.is_file() or path.suffix.lower() != ".md":
                continue
            if path.name == "prompt-draft.md" or path in package_candidates:
                continue
            if (
                path.name.lower() == "prompt.md"
                or "提示词" in path.name
                or "Seedance制作包" in path.name
            ):
                issues.append(
                    {
                        "severity": "error",
                        "code": "EXTRA_PROMPT_PACKAGE",
                        "message": f"发现分散提示词或非标准总包：{path.name}",
                    }
                )
        package_path = stage_files(project, state, unit, "P5B")[0]
        package_text = texts.get(package_path, "")
        if "音色方案：" not in package_text or "角色音色提示词" not in package_text:
            issues.append(
                {
                    "severity": "error",
                    "code": "VOICE_PROFILE_MISSING",
                    "message": "中文总制作包缺少音色方案或角色音色提示词总表",
                }
            )
        for generation_id in grouped:
            if generation_id not in package_text:
                issues.append(
                    {
                        "severity": "error",
                        "code": "PACKAGE_PROMPT_MISSING",
                        "message": f"中文总制作包缺少生成单元 {generation_id} 的提示词",
                    }
                )
            section = re.search(
                rf"(?ms)^###\s+{re.escape(generation_id)}\s*$.*?(?=^###\s+|\Z)",
                package_text,
            )
            voice_section = (
                re.search(
                    r"【音色】\s*(.*?)(?=\n【[^】\n]+】|\Z)",
                    section.group(0),
                    re.DOTALL,
                )
                if section
                else None
            )
            if not voice_section:
                issues.append(
                    {
                        "severity": "error",
                        "code": "VOICE_PROMPT_MISSING",
                        "message": f"生成单元 {generation_id} 的提示词缺少【音色】段",
                    }
                )
            elif VOICE_OMISSION_RE.search(voice_section.group(1)):
                issues.append(
                    {
                        "severity": "error",
                        "code": "VOICE_PROMPT_OMITTED",
                        "message": (
                            f"生成单元 {generation_id} 的【音色】段使用了省略写法；"
                            "必须重复写入完整音色提示词"
                        ),
                    }
                )
        for row in refs:
            reference_path = row.get("path", "")
            if reference_path and reference_path not in package_text:
                issues.append(
                    {
                        "severity": "error",
                        "code": "PACKAGE_REFERENCE_MISSING",
                        "message": f"中文总制作包缺少参考文件：{reference_path}",
                    }
                )
        target_duration = (
            float(cfg.get("episode_duration_seconds") or 0)
            if cfg.get("format") == "series"
            else float(cfg.get("target_total_seconds") or 0)
        )
        model = cfg.get("seedance_model", "").lower()
        max_seconds = 10 if "mini" in model else 15 if "fast" in model else 0
        if max_seconds and target_duration:
            minimum_calls = math.ceil(target_duration / max_seconds)
            if len(grouped) < minimum_calls:
                issues.append(
                    {
                        "severity": "error",
                        "code": "GENERATION_COUNT_IMPOSSIBLE",
                        "message": f"当前目标至少需要 {minimum_calls} 个生成单元，制作包只有 {len(grouped)} 个",
                    }
                )
            elif len(grouped) > minimum_calls and "增加生成次数原因" not in package_text:
                issues.append(
                    {
                        "severity": "error",
                        "code": "GENERATION_COUNT_REASON",
                        "message": "生成次数高于理论最小值，中文总包必须写明增加生成次数原因",
                    }
                )

    if stage == "P6":
        if unit is None:
            return issues
        decisions = state["units"][unit]["decisions"]
        if decisions.get("editing_owner") not in {"remotion", "user"}:
            issues.append(
                {
                    "severity": "error",
                    "code": "EDIT_OWNER",
                    "message": "剪辑方式必须重新确认为 remotion 或 user",
                }
            )
        if decisions.get("editing_owner") == "remotion":
            require_ref(
                project,
                f"{paths['remotion_dir'].relative_to(project).as_posix()}/package.json",
                "Remotion 工程 package.json",
                issues,
            )
            require_ref(
                project,
                f"{paths['remotion_dir'].relative_to(project).as_posix()}/src/Root.tsx",
                "Remotion 工程 Root.tsx",
                issues,
            )
            edit_plan = texts.get(paths["edit_plan"], "")
            if "## Remotion 环境预检" not in edit_plan:
                issues.append(
                    {
                        "severity": "error",
                        "code": "REMOTION_PREFLIGHT_SECTION",
                        "message": "edit-plan.md 缺少 Remotion 环境预检章节",
                    }
                )
            for label in (
                "Node.js",
                "npm",
                "npx",
                "Git",
                "Remotion 版本",
                "ffprobe",
                "Studio 地址",
                "画幅、尺寸与帧率",
                "失败原因与处理",
            ):
                value = labeled_value(edit_plan, label)
                if not value or value.lower() in {"pending", "待填写", "待确认"}:
                    issues.append(
                        {
                            "severity": "error",
                            "code": "REMOTION_PREFLIGHT_INCOMPLETE",
                            "message": f"Remotion 预检缺少：{label}",
                        }
                    )
            expected_master = f"{unit}-Master"
            expected_release = f"{unit}-Release"
            if expected_master not in labeled_value(edit_plan, "Master Composition"):
                issues.append(
                    {
                        "severity": "error",
                        "code": "REMOTION_MASTER_COMPOSITION",
                        "message": f"Remotion 预检未确认 {expected_master}",
                    }
                )
            if expected_release not in labeled_value(edit_plan, "Release Composition"):
                issues.append(
                    {
                        "severity": "error",
                        "code": "REMOTION_RELEASE_COMPOSITION",
                        "message": f"Remotion 预检未确认 {expected_release}",
                    }
                )
        timeline_path = paths["timeline"]
        rows = read_csv(
            timeline_path,
            ("order", "shot_id", "in_seconds", "out_seconds", "transition", "audio_notes", "subtitle_notes", "asset_path"),
            issues,
        )
        board = paths["storyboard"]
        shots = sorted(set(SHOT_RE.findall(board.read_text(encoding="utf-8-sig")))) if board.is_file() else []
        timeline_shots = {row.get("shot_id", "") for row in rows}
        for shot in shots:
            if shot not in timeline_shots:
                issues.append({"severity": "error", "code": "TIMELINE_SHOT", "message": f"时间线缺少 {shot}"})
        for row in rows:
            pair = ("in_seconds", "out_seconds")
            try:
                if float(row.get(pair[1]) or 0) <= float(row.get(pair[0]) or 0):
                    raise ValueError
            except ValueError:
                issues.append({"severity": "error", "code": "TIMELINE_TIME", "message": f"时间码无效：{row.get('shot_id', '')}"})
            require_media_ref(project, row.get("asset_path", ""), "时间线素材", issues)

    if stage == "P7":
        qc_path = paths["qc_state"]
        qc = texts.get(qc_path, "")
        expected = {
            "blocking_open": "0",
            "pending_sfx": "0",
            "release_blocked": "false",
            "watched_full_render": "true",
            "technical_specs_verified": "true",
            "rights_verified": "true",
            "background_music_present": "false",
            "model_text_present": "false",
            "trailer_present": "false",
        }
        for key, value in expected.items():
            if scalar(qc, key).lower() != value:
                issues.append(
                    {"severity": "error", "code": "QC_BLOCKED", "message": f"qc-state.yaml 要求 {key}: {value}"}
                )
        media_rows = read_csv(
            paths["qc_media"],
            ("role", "path"),
            issues,
        )
        media_by_role: dict[str, dict[str, str]] = {}
        for row in media_rows:
            role = row.get("role", "")
            if role in media_by_role:
                issues.append(
                    {
                        "severity": "error",
                        "code": "QC_MEDIA_DUPLICATE",
                        "message": f"qc-media.csv 重复登记：{role}",
                    }
                )
            else:
                media_by_role[role] = row
        for role in ("无字幕母版", "烧录字幕版"):
            if role not in media_by_role:
                issues.append(
                    {
                        "severity": "error",
                        "code": "QC_MEDIA_MISSING",
                        "message": f"qc-media.csv 缺少：{role}",
                    }
                )
        ffprobe_value = os.environ.get("FFPROBE_PATH", "").strip()
        ffprobe = shutil.which(ffprobe_value) if ffprobe_value else shutil.which("ffprobe")
        if not ffprobe:
            issues.append(
                {
                    "severity": "error",
                    "code": "FFPROBE_MISSING",
                    "message": "P7 需要 ffprobe；请安装后加入 PATH 或设置 FFPROBE_PATH",
                }
            )
        expected_dimensions = expected_video_dimensions(cfg.get("aspect_ratio", ""))
        measured_durations: list[float] = []
        for role in ("无字幕母版", "烧录字幕版"):
            row = media_by_role.get(role)
            if not row:
                continue
            raw_path = row.get("path", "")
            before = len(issues)
            require_media_ref(project, raw_path, role, issues)
            media_path = project_ref(project, raw_path)
            if len(issues) != before or media_path is None:
                continue
            if media_path.suffix.lower() != ".mp4":
                issues.append(
                    {
                        "severity": "error",
                        "code": "QC_CONTAINER",
                        "message": f"{role} 必须是 MP4：{raw_path}",
                    }
                )
                continue
            if not ffprobe:
                continue
            probe = probe_media(ffprobe, media_path, issues)
            if probe is None:
                continue
            duration = validate_video_probe(
                role,
                probe,
                cfg,
                expected_dimensions,
                issues,
            )
            if duration is not None:
                measured_durations.append(duration)
        if len(measured_durations) == 2 and abs(measured_durations[0] - measured_durations[1]) > 0.5:
            issues.append(
                {
                    "severity": "error",
                    "code": "QC_DURATION_MISMATCH",
                    "message": "无字幕母版和烧录字幕版时长相差超过 0.5 秒",
                }
            )

    if stage == "P8":
        path = paths["delivery_manifest"]
        manifest = texts.get(path, "")
        entries = yaml_entries(manifest)
        delivery_versions: set[int] = set()
        for name in ("无字幕母版", "烧录字幕版", "外挂字幕", "素材清单", "质检报告"):
            item = next((row for row in entries if row.get("name") == name), None)
            if not item:
                issues.append({"severity": "error", "code": "DELIVERY_ITEM", "message": f"交付清单缺少：{name}"})
                continue
            if name in {"无字幕母版", "烧录字幕版", "外挂字幕"}:
                require_media_ref(project, item.get("path", ""), name, issues)
            else:
                require_ref(project, item.get("path", ""), name, issues)
            if item.get("status") not in {"ready", "approved", "locked"}:
                issues.append({"severity": "error", "code": "DELIVERY_STATUS", "message": f"{name} 尚未就绪"})
            if name in {"无字幕母版", "烧录字幕版", "外挂字幕"}:
                declared = item.get("version", "").strip()
                declared_match = re.fullmatch(r"v(\d+)", declared, re.IGNORECASE)
                if not declared_match:
                    issues.append(
                        {
                            "severity": "error",
                            "code": "DELIVERY_VERSION_MISSING",
                            "message": f"{name} 缺少有效 version：{declared or '空'}",
                        }
                    )
                    continue
                declared_number = int(declared_match.group(1))
                path_versions = re.findall(
                    r"v(\d+)(?=\.[^.]+$)",
                    item.get("path", ""),
                    re.IGNORECASE,
                )
                if not path_versions:
                    issues.append(
                        {
                            "severity": "error",
                            "code": "DELIVERY_VERSION_MISSING",
                            "message": f"{name} 文件名缺少 vNNN 版本：{item.get('path', '')}",
                        }
                    )
                    continue
                path_number = int(path_versions[-1])
                delivery_versions.add(declared_number)
                delivery_versions.add(path_number)
                if declared_number != path_number:
                    issues.append(
                        {
                            "severity": "error",
                            "code": "DELIVERY_VERSION_MISMATCH",
                            "message": (
                                f"{name} 清单版本 {declared} 与文件名版本 "
                                f"v{path_number:03d} 不一致"
                            ),
                        }
                    )
        manifest_version_text = scalar(manifest, "version").strip()
        manifest_version_match = re.fullmatch(
            r"v(\d+)", manifest_version_text, re.IGNORECASE
        )
        if manifest_version_match:
            delivery_versions.add(int(manifest_version_match.group(1)))
        elif manifest:
            issues.append(
                {
                    "severity": "error",
                    "code": "DELIVERY_VERSION_MISSING",
                    "message": "交付清单顶层 version 缺失或无效",
                }
            )
        if len(delivery_versions) > 1:
            issues.append(
                {
                    "severity": "error",
                    "code": "DELIVERY_VERSION_MISMATCH",
                    "message": "无字幕母版、烧录字幕版和外挂字幕必须使用同一版本",
                }
            )
        qc_rows = read_csv(
            paths["qc_media"],
            ("role", "path"),
            issues,
        )
        qc_by_role: dict[str, dict[str, str]] = {}
        for row in qc_rows:
            role = row.get("role", "")
            if role in qc_by_role:
                issues.append(
                    {
                        "severity": "error",
                        "code": "DELIVERY_QC_DUPLICATE",
                        "message": f"qc-media.csv 重复登记：{role}",
                    }
                )
            else:
                qc_by_role[role] = row

        ffprobe_value = os.environ.get("FFPROBE_PATH", "").strip()
        ffprobe = (
            shutil.which(ffprobe_value)
            if ffprobe_value
            else shutil.which("ffprobe")
        )
        if not ffprobe:
            issues.append(
                {
                    "severity": "error",
                    "code": "FFPROBE_MISSING",
                    "message": "P8 校验最终交付视频需要 ffprobe",
                }
            )
        expected_dimensions = expected_video_dimensions(cfg.get("aspect_ratio", ""))
        delivery_media = {
            row.get("name", ""): row
            for row in entries
            if row.get("name") in {"无字幕母版", "烧录字幕版"}
        }
        delivery_durations: dict[str, float] = {}
        for role in ("无字幕母版", "烧录字幕版"):
            item = delivery_media.get(role)
            if not item:
                continue
            delivery_path = project_ref(project, item.get("path", ""))
            qc_row = qc_by_role.get(role)
            qc_path = (
                project_ref(project, qc_row.get("path", ""))
                if qc_row
                else None
            )
            if qc_row is None:
                issues.append(
                    {
                        "severity": "error",
                        "code": "DELIVERY_QC_MISSING",
                        "message": f"qc-media.csv 缺少交付媒体：{role}",
                    }
                )
            elif qc_path is None or not qc_path.is_file():
                issues.append(
                    {
                        "severity": "error",
                        "code": "DELIVERY_QC_FILE_MISSING",
                        "message": f"P7 登记的 {role} 文件不存在：{qc_row.get('path', '')}",
                    }
                )
            elif (
                delivery_path is not None
                and qc_path is not None
                and delivery_path.is_file()
                and qc_path.is_file()
                and not media_files_equivalent(delivery_path, qc_path)
            ):
                issues.append(
                    {
                        "severity": "error",
                        "code": "DELIVERY_MEDIA_MISMATCH",
                        "message": (
                            f"{role} 的交付文件与 P7 登记文件不一致，"
                            "且路径或哈希无法对应"
                        ),
                    }
                )
            if delivery_path is None or not delivery_path.is_file() or not ffprobe:
                continue
            probe = probe_media(ffprobe, delivery_path, issues)
            if probe is None:
                continue
            duration = validate_video_probe(
                role,
                probe,
                cfg,
                expected_dimensions,
                issues,
            )
            if duration is not None:
                delivery_durations[role] = duration
            declared_checksum = item.get("checksum", "").strip().lower()
            if declared_checksum:
                if declared_checksum.startswith("sha256:"):
                    declared_checksum = declared_checksum.split(":", 1)[1]
                actual_checksum = file_sha256(delivery_path)
                if declared_checksum != actual_checksum:
                    issues.append(
                        {
                            "severity": "error",
                            "code": "DELIVERY_CHECKSUM_MISMATCH",
                            "message": f"{role} 的 checksum 与实际文件不一致",
                        }
                    )

        subtitle_item = next(
            (row for row in entries if row.get("name") == "外挂字幕"),
            None,
        )
        subtitle_path = (
            project_ref(project, subtitle_item.get("path", ""))
            if subtitle_item
            else None
        )
        if subtitle_path and subtitle_path.is_file():
            subtitle_duration = delivery_durations.get(
                "烧录字幕版"
            ) or delivery_durations.get("无字幕母版")
            if subtitle_duration is None:
                issues.append(
                    {
                        "severity": "error",
                        "code": "SUBTITLE_VIDEO_DURATION",
                        "message": "无法从最终交付视频取得时长，不能校验字幕范围",
                    }
                )
            validate_subtitle(subtitle_path, subtitle_duration, issues)
        for root in (
            project / SHARED_ASSETS_DIR,
            project / UNITS_DIR,
            project / DELIVERY_DIR,
            paths["delivery_dir"],
        ):
            if not root.is_dir():
                continue
            for candidate in root.rglob("*"):
                relative = candidate.relative_to(project)
                if "用户原始素材" in relative.parts:
                    continue
                term = forbidden_artifact_term(relative.as_posix())
                if candidate.is_file() and term:
                    issues.append(
                        {
                            "severity": "error",
                            "code": "FORBIDDEN_DELIVERY_ARTIFACT",
                            "message": f"发现禁止的交付物“{term}”：{relative}",
                        }
                    )
        for item in entries:
            artifact_text = f"{item.get('name', '')} {item.get('path', '')}"
            term = forbidden_artifact_term(artifact_text)
            if term:
                issues.append(
                    {
                        "severity": "error",
                        "code": "FORBIDDEN_DELIVERY_ARTIFACT",
                        "message": f"交付清单包含禁止的交付物“{term}”：{item.get('name', '')}",
                    }
                )
        if (project / SECRET_RELATIVE).exists():
            issues.append({"severity": "error", "code": "CREDENTIALS_REMAIN", "message": "交付前仍存在生图凭证"})

    return issues


def stage_record(state: dict[str, Any], stage: str, unit: str | None) -> dict[str, Any]:
    if stage in PROJECT_STAGES:
        return state["project_stages"][stage]
    if unit is None:
        raise CtlError("当前项目没有可操作的作品单元")
    return state["units"][unit]["stages"][stage]


def gate_store(state: dict[str, Any], gate: str, unit: str | None) -> dict[str, Any]:
    if gate in PROJECT_GATES:
        return state["project_gates"][gate]
    if unit is None:
        raise CtlError("当前项目没有可操作的作品单元")
    return state["units"][unit]["gates"][gate]


def print_issues(project: Path, state: dict[str, Any], unit: str | None, stage: str) -> bool:
    issues = validate_stage(project, state, unit, stage)
    errors = sum(item["severity"] == "error" for item in issues)
    warnings = sum(item["severity"] == "warning" for item in issues)
    scope = f"{stage} {STAGE_NAMES[stage]}" + (f" / {unit}" if unit else "")
    print(f"{scope}: {errors} 个错误，{warnings} 个警告")
    for item in issues:
        print(f"[{item['severity'].upper()}] {item['code']}: {item['message']}")
    return errors == 0


def pending_keyframe_batch(project: Path, state: dict[str, Any], unit: str) -> str | None:
    path = unit_paths(project, state, unit)["keyframes"]
    if not path.is_file():
        return None
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    approved = set(state["units"][unit]["gates"]["K"].get("approved_batches", []))

    def natural_key(value: str) -> tuple[tuple[int, object], ...]:
        return tuple(
            (0, int(part)) if part.isdigit() else (1, part.lower())
            for part in re.split(r"(\d+)", value)
            if part
        )

    pending = sorted(
        {row.get("batch_id", "") for row in rows if row.get("batch_id", "") not in approved},
        key=natural_key,
    )
    return pending[0] if pending else None


def branch_sequence(state: dict[str, Any]) -> tuple[str, ...]:
    return AI_SEQUENCE


def unit_complete(state: dict[str, Any], unit: str) -> bool:
    data = state["units"][unit]
    for token in branch_sequence(state):
        if token.startswith("P"):
            if data["stages"][token]["status"] not in DONE:
                return False
        elif data["gates"][token]["status"] != "approved":
            return False
    return True


def next_action(state: dict[str, Any], project: Path) -> dict[str, str]:
    for stage, gate in (("P0", "S"), ("P1", "A1")):
        item = state["project_stages"][stage]
        if item["status"] == "blocked":
            return {"action": "resolve_blocker", "stage": stage, "message": f"{stage} 被阻塞"}
        if item["status"] not in DONE:
            return {"action": "work_stage", "stage": stage, "message": f"完成 {stage} {STAGE_NAMES[stage]}"}
        if state["project_gates"][gate]["status"] != "approved":
            return {"action": "review_gate", "gate": gate, "message": f"等待 Gate {gate} 用户确认"}

    if state["format"] == "series" and not state["units"]:
        return {"action": "create_units", "message": "使用 episodes --set-count <N> 按总大纲创建剧集"}
    active = state.get("active_unit")
    if not active:
        active = next(iter(state["units"]), None)
    if not active:
        return {"action": "complete", "message": "全部工作完成"}
    completed = [unit_id for unit_id in state["units"] if unit_complete(state, unit_id)]
    if active in completed:
        remaining = [key for key in state["units"] if key not in completed]
        if remaining:
            return {"action": "activate_unit", "unit": remaining[0], "message": f"切换到 {remaining[0]}"}
        return {"action": "complete", "message": "全部作品单元已完成"}

    data = state["units"][active]
    sequence = branch_sequence(state)
    for token in sequence:
        if token.startswith("P"):
            item = data["stages"][token]
            if item["status"] == "blocked":
                return {"action": "resolve_blocker", "stage": token, "unit": active, "message": f"{active} {token} 被阻塞"}
            if item["status"] not in DONE:
                return {"action": "work_stage", "stage": token, "unit": active, "message": f"完成 {active} {token} {STAGE_NAMES[token]}"}
        else:
            gate = data["gates"][token]
            if gate["status"] != "approved":
                if token == "K":
                    batch = pending_keyframe_batch(project, state, active)
                    try:
                        planned_total = int(
                            state["units"][active].get("keyframe_plan_total", 0)
                        )
                    except (TypeError, ValueError):
                        planned_total = 0
                    keyframe_path = unit_paths(project, state, active)["keyframes"]
                    keyframe_rows: list[dict[str, str]] = []
                    generated_total = 0
                    if keyframe_path.is_file():
                        with keyframe_path.open(
                            "r", encoding="utf-8-sig", newline=""
                        ) as handle:
                            keyframe_rows = list(csv.DictReader(handle))
                    generated_total = len(keyframe_rows)
                    pending_count = sum(
                        row.get("batch_id", "") == batch for row in keyframe_rows
                    ) if batch else 0
                    if batch and (
                        pending_count >= 9
                        or (planned_total and generated_total >= planned_total)
                    ):
                        return {
                            "action": "review_gate",
                            "gate": "K",
                            "batch": batch,
                            "unit": active,
                            "message": f"等待用户确认关键帧批次 {batch}",
                        }
                    if planned_total and generated_total < planned_total:
                        return {
                            "action": "work_stage",
                            "stage": "P5A",
                            "unit": active,
                            "message": (
                                f"继续制作 {active} P5A 关键帧："
                                f"已生成 {generated_total}/{planned_total} 张"
                            ),
                        }
                return {
                    "action": "review_gate",
                    "gate": token,
                    "unit": active,
                    "message": f"等待 Gate {token} 用户确认",
                }
    return {"action": "complete", "unit": active, "message": f"{active} 已完成"}


def ensure_units(project: Path, state: dict[str, Any], count: int | None = None) -> None:
    if state["format"] == "standalone":
        if "SHORT" not in state["units"]:
            copy_unit(project, state, "SHORT")
            state["units"]["SHORT"] = unit_state()
            state["active_unit"] = "SHORT"
        return
    if count is None:
        try:
            count = int(config(project).get("episode_count", "0"))
        except ValueError:
            count = 0
    if count <= 0:
        return
    for number in range(1, count + 1):
        episode = f"EP{number:02d}"
        if episode not in state["units"]:
            copy_unit(project, state, episode)
            state["units"][episode] = unit_state()
    if not state.get("active_unit"):
        state["active_unit"] = "EP01"


def copy_unit(project: Path, state: dict[str, Any], unit: str) -> None:
    source = TEMPLATE_ROOT / "episodes" / "EP01"
    target = unit_dir(project, state, unit)
    if target.exists():
        ensure_media_dirs(project, unit)
        return
    shutil.copytree(source, target)
    paths = unit_paths(project, state, unit)
    destinations = {
        "screenplay.md": paths["screenplay"],
        "storyboard.md": paths["storyboard"],
        "prompt-draft.md": paths["prompt_draft"],
        "generation-units.csv": paths["generation_units"],
        "references.csv": paths["references"],
        "returned-videos.csv": paths["returned_videos"],
        "keyframe-plan.csv": paths["keyframe_plan"],
        "keyframes.csv": paths["keyframes"],
        "edit/edit-plan.md": paths["edit_plan"],
        "edit/timeline.csv": paths["timeline"],
        "edit/sound-cues.csv": paths["sound_cues"],
        "qc/qc-report.md": paths["qc_report"],
        "qc/qc-state.yaml": paths["qc_state"],
        "qc/qc-media.csv": paths["qc_media"],
        "delivery/delivery-manifest.yaml": paths["delivery_manifest"],
        "delivery/retrospective.md": paths["retrospective"],
    }
    for relative, destination in destinations.items():
        source_file = target / relative
        if not source_file.is_file():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        source_file.replace(destination)
    package_prefix = "第01集"
    package_destination = (
        paths["prompt_dir"]
        / (
            "独立短片-Seedance制作包-v001.md"
            if state["format"] == "standalone"
            else f"{unit_label(unit)}-Seedance制作包-v001.md"
        )
    )
    template_package = target / f"{package_prefix}-Seedance制作包-v001.md"
    if template_package.is_file():
        package_destination.parent.mkdir(parents=True, exist_ok=True)
        template_package.replace(package_destination)
    for relative in ("edit", "qc", "delivery"):
        directory = target / relative
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
    tokens = {
        "{{TITLE}}": config(project).get("title", ""),
        "{{UNIT_ID}}": unit,
        "{{UNIT_LABEL}}": unit_label(unit),
        "{{UNIT_DIR}}": target.relative_to(project).as_posix(),
    }
    for path in target.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".md", ".csv", ".yaml", ".txt"}:
            continue
        text = path.read_text(encoding="utf-8")
        updated = text
        for old, new in tokens.items():
            updated = updated.replace(old, new)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
    ensure_media_dirs(project, unit)


def cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.project_dir).expanduser().resolve()
    if target == SKILL_ROOT or SKILL_ROOT in target.parents:
        raise CtlError("项目必须存放在独立目录，不能写进通用 Skill")
    if target.exists() and any(target.iterdir()):
        raise CtlError(f"目标目录非空：{target}")
    if args.format == "series":
        if args.episode_duration is None:
            raise CtlError("分集短剧必须提供 --episode-duration")
        if not 50 <= args.episode_duration <= 60:
            raise CtlError("分集短剧单集目标必须在 50—60 秒")
        episode_duration = args.episode_duration
    else:
        episode_duration = args.target_duration
    if args.target_duration <= 0:
        raise CtlError("目标总时长必须大于 0")
    target.mkdir(parents=True, exist_ok=True)
    tokens = {
        "TITLE": args.title.replace('"', '\\"'),
        "FORMAT": args.format,
        "MODE": args.production_mode,
        "LANGUAGE": args.language,
        "ASPECT_RATIO": args.aspect_ratio,
        "TARGET_SECONDS": str(args.target_duration),
        "EPISODE_SECONDS": str(episode_duration),
        "EPISODE_COUNT": str(args.episodes) if args.episodes else "pending",
        "AUDIENCE": args.audience.replace('"', '\\"'),
        "PLATFORM": args.platform.replace('"', '\\"'),
        "GENRE": args.genre.replace('"', '\\"'),
        "VISUAL_STYLE": args.visual_style.replace('"', '\\"'),
        "BUDGET_CAP": args.budget_cap.replace('"', '\\"'),
        "DEADLINE": args.deadline.replace('"', '\\"'),
        "REVIEWER": args.reviewer.replace('"', '\\"'),
        "RIGHTS_CLEARANCE": args.rights_clearance.replace('"', '\\"'),
        "AI_DISCLOSURE": args.ai_disclosure.replace('"', '\\"'),
    }
    ensure_media_dirs(target)
    mappings = {
        ".gitignore": target / ".gitignore",
        "project.yaml": target / SYSTEM_DIR / "project.yaml",
        "00_brief.md": target / PROJECT_HOME_DIR / "创作简报.md",
        "story/story-bible.md": story_file(target, "story"),
        "story/outline.md": story_file(target, "outline"),
        "visual/visual-bible.md": story_file(target, "visual"),
        "visual/characters.yaml": story_file(target, "characters"),
        "visual/locations.yaml": story_file(target, "locations"),
        "production/assets.csv": target / SYSTEM_DIR / "制作记录" / "assets.csv",
        "production/generation-log.md": target
        / SYSTEM_DIR
        / "制作记录"
        / "generation-log.md",
    }
    for relative, destination in mappings.items():
        source = TEMPLATE_ROOT / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix.lower() in {".md", ".yaml", ".csv", ".txt"}:
            text = source.read_text(encoding="utf-8")
            for key, value in tokens.items():
                text = text.replace("{{" + key + "}}", value)
            destination.write_text(text, encoding="utf-8")
        else:
            shutil.copy2(source, destination)
    (target / PROJECT_HOME_DIR / "从这里开始.md").write_text(
        "\n".join(
            [
                f"# 《{args.title}》项目首页",
                "",
                "建议按以下顺序查看：",
                "",
                f"1. `{STORY_DIR}`：故事、人物与场景设定。",
                f"2. `{IMAGE_OVERVIEW_DIR}`：人物三视图、场景图和关键帧总览。",
                f"3. `{UNITS_DIR}`：当前作品单元的制作文件。",
                f"4. `{DELIVERY_DIR}`：通过质检的最终成片。",
                f"5. `{ARCHIVE_DIR}`：旧版和返工文件。",
                f"6. `{SYSTEM_DIR}`：状态、任务和迁移记录，通常无需手动修改。",
                "",
                "查看用图片副本不参与计数、版本和制作参考；实际制作以主文件为准。",
                "",
            ]
        ),
        encoding="utf-8",
    )
    stamp = timestamp()
    state: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "created_at": stamp,
        "updated_at": stamp,
        "revision": 0,
        "format": args.format,
        "production_mode": args.production_mode,
        "active_unit": None,
        "project_stages": {stage: record() for stage in PROJECT_STAGES},
        "project_gates": {gate: gate_record() for gate in PROJECT_GATES},
        "units": {},
        "history": [],
    }
    if args.format == "standalone":
        ensure_units(target, state)
    save(target, state)
    print(f"项目已创建：{target}")
    print(next_action(state, target)["message"])
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    action = next_action(state, project)
    if args.json:
        print(json.dumps({"project": str(project), "state": state, "next": action}, ensure_ascii=False, indent=2))
        return 0
    print(f"项目：{config(project).get('title', project.name)}")
    print(f"目录：{project}")
    print(f"形态：{state['format']}  方式：{state['production_mode']}  当前单元：{state.get('active_unit') or '未建立'}")
    print("\n项目阶段")
    for stage in PROJECT_STAGES:
        print(f"  {stage:<3} {STAGE_NAMES[stage]:<8} {state['project_stages'][stage]['status']}")
    for gate in PROJECT_GATES:
        print(f"  Gate {gate:<2} {state['project_gates'][gate]['status']}")
    if state.get("active_unit"):
        unit = state["active_unit"]
        print(f"\n当前单元 {unit}")
        for stage in UNIT_STAGES:
            print(f"  {stage:<3} {STAGE_NAMES[stage]:<16} {state['units'][unit]['stages'][stage]['status']}")
        for gate, item in state["units"][unit]["gates"].items():
            print(f"  Gate {gate:<2} {item['status']}")
    print(f"\n下一步：{action['message']}")
    return 0


def cmd_next(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    action = next_action(state, project)
    print(json.dumps(action, ensure_ascii=False, indent=2) if args.json else action["message"])
    return 0


def resolve_unit(state: dict[str, Any], requested: str | None) -> str | None:
    unit = requested or state.get("active_unit")
    if unit is None:
        return None
    if unit not in state["units"]:
        raise CtlError(f"不存在的作品单元：{unit}")
    return unit


def cmd_validate(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    action = next_action(state, project)
    stage = args.stage or action.get("stage")
    if not stage and action.get("action") == "review_gate":
        stage = GATE_STAGES[action["gate"]][-1]
    if stage not in ALL_STAGES:
        stage = "P0"
    ok = print_issues(project, state, unit, stage)
    return 0 if ok else 1


def cmd_stage(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    if args.stage not in ALL_STAGES:
        raise CtlError("未知阶段")
    if args.status == "ready" and args.stage in {"P3", "P5A"}:
        sync_image_overview(project)
    item = stage_record(state, args.stage, unit)
    if args.status == "ready" and not print_issues(project, state, unit, args.stage):
        raise CtlError("校验未通过，不能标记 ready")
    if args.status == "blocked" and not args.note.strip():
        raise CtlError("blocked 状态必须填写 note")
    item["status"] = args.status
    item["note"] = args.note
    item["updated_at"] = timestamp()
    log_event(state, "stage_status", stage=args.stage, unit=unit, status=args.status, note=args.note)
    save(project, state)
    print(f"{args.stage} 已标记为 {args.status}")
    return 0


def approve_keyframe_batch(
    project: Path,
    state: dict[str, Any],
    unit: str,
    batch: str,
    reviewer: str,
    note: str,
) -> bool:
    stage = state["units"][unit]["stages"]["P5A"]
    if stage["status"] not in DONE:
        raise CtlError("P5A 尚未 ready，不能确认关键帧")
    try:
        plan_total = int(state["units"][unit].get("keyframe_plan_total", 0))
    except (TypeError, ValueError):
        plan_total = 0
    if plan_total <= 0:
        raise CtlError("尚未记录计划关键帧总数；先运行 keyframes --set-planned-total")
    gate = state["units"][unit]["gates"]["K"]
    if batch in gate["approved_batches"]:
        raise CtlError(f"批次 {batch} 已经确认")
    path = unit_paths(project, state, unit)["keyframes"]
    if not path.is_file():
        raise CtlError("缺少 keyframes.csv")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = tuple(reader.fieldnames or ())
        rows = list(reader)
    if "batch_id" not in header or "status" not in header:
        raise CtlError("keyframes.csv 缺少 batch_id 或 status")
    selected = [row for row in rows if row.get("batch_id") == batch]
    if not selected:
        raise CtlError(f"批次 {batch} 没有关键帧")
    if len(selected) > 9:
        raise CtlError(f"批次 {batch} 超过 9 张")
    if len(rows) > plan_total:
        raise CtlError(f"已登记 {len(rows)} 张关键帧，超过计划总数 {plan_total}")
    issues: list[dict[str, str]] = []
    for row in selected:
        require_ref(project, row.get("path", ""), row.get("keyframe_id", "关键帧"), issues)
        row["status"] = "approved"
    if issues:
        raise CtlError("；".join(item["message"] for item in issues))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)
    gate["approved_batches"].append(batch)
    gate.update({"reviewer": reviewer, "decided_at": timestamp(), "note": note})
    unapproved_batches = {
        row.get("batch_id", "")
        for row in rows
        if row.get("batch_id", "") not in gate["approved_batches"]
    }
    plan_complete = len(rows) == plan_total
    if plan_complete and not unapproved_batches:
        gate["status"] = "approved"
        state["units"][unit]["stages"]["P5A"]["status"] = "approved"
        return True
    gate["status"] = "partial"
    if unapproved_batches:
        state["units"][unit]["stages"]["P5A"]["status"] = "ready"
    else:
        state["units"][unit]["stages"]["P5A"]["status"] = "active"
    return False


def cmd_gate(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    gate_name = args.gate
    if not args.approve or not args.reviewer.strip():
        raise CtlError("用户批准时必须提供 --approve 和 --reviewer")
    required_stages = GATE_STAGES[gate_name]
    if gate_name in UNIT_GATES and unit is None:
        raise CtlError("当前项目还没有作品单元")
    gate_complete = True
    if gate_name == "K":
        if not args.batch:
            raise CtlError("Gate K 必须用 --batch 指定当前 9 张以内的确认批次")
        gate_complete = approve_keyframe_batch(
            project, state, unit, args.batch, args.reviewer, args.note
        )
    else:
        for stage in required_stages:
            item = stage_record(state, stage, unit)
            if item["status"] not in DONE:
                raise CtlError(f"{stage} 尚未 ready")
            if not print_issues(project, state, unit, stage):
                raise CtlError(f"{stage} 校验未通过")
        if gate_name in {"S", "A1"}:
            state["project_stages"][required_stages[0]]["status"] = "approved"
        else:
            for stage in required_stages:
                state["units"][unit]["stages"][stage]["status"] = "approved"
        gate = gate_store(state, gate_name, unit)
        gate.update(
            {
                "status": "approved",
                "reviewer": args.reviewer,
                "decided_at": timestamp(),
                "note": args.note,
            }
        )
    if gate_name == "A1":
        ensure_units(project, state)
    event = "gate_approved" if gate_complete else "gate_batch_approved"
    log_event(
        state,
        event,
        gate=gate_name,
        unit=unit,
        reviewer=args.reviewer,
        batch=args.batch,
    )
    save(project, state)
    if gate_complete:
        print(f"Gate {gate_name} 已记录批准")
    else:
        print(f"Gate {gate_name} 批次 {args.batch} 已记录批准，Gate K 尚未完成")
    print(next_action(state, project)["message"])
    return 0


def cmd_episodes(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    if not args.reviewer.strip():
        raise CtlError("确认集数必须提供 --reviewer")
    if state["format"] != "series":
        raise CtlError("独立短片不能设置集数")
    if args.set_count <= 0:
        raise CtlError("集数必须大于 0")
    total = float(config(project).get("target_total_seconds") or 0)
    if not 50 * args.set_count <= total <= 60 * args.set_count:
        raise CtlError("目标总时长不满足 50×集数 ≤ 总秒数 ≤ 60×集数")
    if state["units"]:
        raise CtlError("项目单元已经创建；集数变化请先重开 P1 并明确迁移")
    set_config(project, "episode_count", str(args.set_count))
    log_event(
        state,
        "confirm_episode_count",
        count=args.set_count,
        reviewer=args.reviewer,
    )
    save(project, state)
    print(f"已设置 {args.set_count} 集；通过 Gate A1 后自动建立作品单元")
    return 0


def cmd_keyframe_plan(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    if unit is None:
        raise CtlError("当前项目还没有作品单元")
    if state["production_mode"] != "ai_video":
        raise CtlError("只有 AI 视频分支需要设置关键帧计划总数")
    if args.set_planned_total <= 0:
        raise CtlError("计划关键帧总数必须大于 0")
    data = state["units"][unit]
    if data["gates"]["K"].get("approved_batches"):
        raise CtlError("Gate K 已开始分批确认，不能修改计划关键帧总数")
    path = unit_paths(project, state, unit)["keyframes"]
    generated = 0
    if path.is_file():
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            generated = sum(1 for _ in csv.DictReader(handle))
    if args.set_planned_total < generated:
        raise CtlError(f"计划总数不能小于已经登记的 {generated} 张关键帧")
    data["keyframe_plan_total"] = args.set_planned_total
    log_event(
        state,
        "set_keyframe_plan_total",
        unit=unit,
        planned_total=args.set_planned_total,
    )
    save(project, state)
    print(f"{unit} 计划关键帧总数已设置为 {args.set_planned_total}")
    return 0


def cmd_image_overview(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    ensure_media_dirs(project)
    copies = sync_image_overview(project)
    log_event(
        state,
        "sync_image_overview",
        copies=[path.relative_to(project).as_posix() for path in copies],
    )
    save(project, state)
    print(f"已同步 {len(copies)} 张查看图片到 {IMAGE_OVERVIEW_DIR}")
    return 0


def cmd_archive_seedance(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    if unit is None:
        raise CtlError("当前项目还没有作品单元")
    paths = unit_paths(project, state, unit)
    directory = paths["prompt_dir"].resolve()
    candidates = {path.resolve() for path in seedance_package_candidates(project, state, unit)}
    archive_dir = paths["archive_dir"]
    sources: list[Path] = []
    for raw in args.file:
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = project / candidate
        source = candidate.resolve()
        if source.parent != directory:
            raise CtlError(f"只能归档当前作品单元“03_提示词”中的制作包：{raw}")
        if source not in candidates:
            raise CtlError(f"文件不是当前 Seedance 总制作包：{raw}")
        if source in sources:
            raise CtlError(f"文件重复：{raw}")
        sources.append(source)
    planned: list[tuple[Path, Path]] = []
    for source in sources:
        destination = archive_dir / source.name
        if destination.exists():
            raise CtlError(f"归档目标已存在，不覆盖：{destination}")
        planned.append((source, destination))
    archive_dir.mkdir(parents=True, exist_ok=True)
    for source, destination in planned:
        shutil.move(str(source), str(destination))
        print(f"已归档：{source.name} -> {destination}")
    log_event(
        state,
        "archive_seedance_packages",
        unit=unit,
        files=[destination.relative_to(project).as_posix() for _, destination in planned],
    )
    save(project, state)
    return 0


def cmd_migrate_layout(args: argparse.Namespace) -> int:
    project = Path(args.project).expanduser().resolve()
    if not args.confirm:
        raise CtlError("迁移旧版目录必须提供 --confirm")
    old_state_path = project / "state.json"
    old_config_path = project / "project.yaml"
    if not old_state_path.is_file() or not old_config_path.is_file():
        raise CtlError("没有检测到旧版根目录 state.json 与 project.yaml")
    if (project / SYSTEM_DIR / "state.json").exists():
        raise CtlError("目标结构已存在 state.json，不能重复迁移")
    try:
        state = json.loads(old_state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CtlError(f"无法读取旧版 state.json：{exc}") from exc

    ensure_media_dirs(project)
    planned: list[tuple[Path, Path]] = []

    def move_file(source: Path, destination: Path) -> None:
        if not source.exists():
            return
        if destination.exists():
            raise CtlError(f"迁移目标已存在：{destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))
        planned.append((source, destination))

    def merge_directory(source: Path, destination: Path) -> None:
        if not source.is_dir():
            return
        destination.mkdir(parents=True, exist_ok=True)
        for child in list(source.iterdir()):
            target = destination / child.name
            if target.exists():
                if child.is_dir() and target.is_dir():
                    merge_directory(child, target)
                    continue
                raise CtlError(f"迁移目标已存在：{target}")
            shutil.move(str(child), str(target))
            planned.append((child, target))
        if not any(source.iterdir()):
            source.rmdir()

    def remove_empty_tree(root: Path) -> None:
        if not root.is_dir():
            return
        for path in sorted(root.rglob("*"), key=lambda item: len(item.parts), reverse=True):
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        if root.is_dir() and not any(root.iterdir()):
            root.rmdir()

    fixed_files = {
        old_config_path: project / SYSTEM_DIR / "project.yaml",
        project / "00_brief.md": project / PROJECT_HOME_DIR / "创作简报.md",
        project / "story" / "story-bible.md": story_file(project, "story"),
        project / "story" / "outline.md": story_file(project, "outline"),
        project / "visual" / "visual-bible.md": story_file(project, "visual"),
        project / "visual" / "characters.yaml": story_file(project, "characters"),
        project / "visual" / "locations.yaml": story_file(project, "locations"),
        project / "production" / "assets.csv": project
        / SYSTEM_DIR
        / "制作记录"
        / "assets.csv",
        project / "production" / "generation-log.md": project
        / SYSTEM_DIR
        / "制作记录"
        / "generation-log.md",
    }
    for source, destination in fixed_files.items():
        move_file(source, destination)

    old_secrets = project / ".secrets"
    if old_secrets.is_dir():
        merge_directory(old_secrets, project / SYSTEM_DIR / ".secrets")
    merge_directory(project / "交接记录", handoff_root(project))

    generated = project / "生成素材"
    merge_directory(
        generated / "角色", project / SHARED_ASSETS_DIR / "人物"
    )
    merge_directory(
        generated / "场景", project / SHARED_ASSETS_DIR / "场景"
    )
    merge_directory(
        generated / "用户原始素材",
        project / SHARED_ASSETS_DIR / "用户原始素材",
    )
    merge_directory(
        generated / "交接拼版",
        handoff_root(project) / "拼版",
    )

    for unit in state.get("units", {}):
        paths = unit_paths(project, state, unit)
        label = unit_label(unit)
        old_unit = (
            project / "short"
            if state.get("format") == "standalone"
            else project / "episodes" / unit
        )
        if old_unit.is_dir():
            direct = {
                "screenplay.md": paths["screenplay"],
                "storyboard.md": paths["storyboard"],
                "prompt-draft.md": paths["prompt_draft"],
                "generation-units.csv": paths["generation_units"],
                "references.csv": paths["references"],
                "returned-videos.csv": paths["returned_videos"],
                "keyframe-plan.csv": paths["keyframe_plan"],
                "keyframes.csv": paths["keyframes"],
            }
            for name, destination in direct.items():
                move_file(old_unit / name, destination)
            for child in list(old_unit.glob("*Seedance制作包-v*.md")):
                move_file(child, paths["prompt_dir"] / child.name)
            for name, destination in (
                ("edit", paths["edit_dir"]),
                ("qc", paths["qc_dir"]),
                ("delivery", paths["delivery_dir"]),
                ("归档", paths["root"] / "归档"),
            ):
                merge_directory(old_unit / name, destination)
            for child in list(old_unit.iterdir()):
                move_file(child, paths["root"] / child.name)
            if old_unit.is_dir() and not any(old_unit.iterdir()):
                old_unit.rmdir()

        per_unit = {
            f"关键帧/{label}": paths["keyframe_dir"],
            f"视频/原始生成/{label}": paths["raw_video_dir"],
            f"视频/已裁切/{label}": paths["cut_video_dir"],
            f"配音/{label}": paths["voice_dir"],
            f"音效/{label}": paths["sfx_dir"],
            f"成片/{label}": unit_final_dir(project, unit),
        }
        for relative, destination in per_unit.items():
            merge_directory(generated / relative, destination)

    if generated.is_dir():
        leftovers = list(generated.rglob("*"))
        if any(path.is_file() for path in leftovers):
            fallback = project / ARCHIVE_DIR / "旧目录生成素材未分类"
            merge_directory(generated, fallback)
        remove_empty_tree(generated)
    for old_root in (
        project / "story",
        project / "visual",
        project / "production",
        project / "交接记录",
        project / "episodes",
        project / "short",
    ):
        remove_empty_tree(old_root)

    replacements = {
        "00_brief.md": f"{PROJECT_HOME_DIR}/创作简报.md",
        "project.yaml": f"{SYSTEM_DIR}/project.yaml",
        "state.json": f"{SYSTEM_DIR}/state.json",
        "story/story-bible.md": f"{STORY_DIR}/故事圣经.md",
        "story/outline.md": f"{STORY_DIR}/总大纲.md",
        "visual/visual-bible.md": f"{STORY_DIR}/视觉设定.md",
        "visual/characters.yaml": f"{STORY_DIR}/人物设定.yaml",
        "visual/locations.yaml": f"{STORY_DIR}/场景设定.yaml",
        "production/assets.csv": f"{SYSTEM_DIR}/制作记录/assets.csv",
        "production/generation-log.md": f"{SYSTEM_DIR}/制作记录/generation-log.md",
        "交接记录/": f"{HANDOFF_DIR.as_posix()}/",
        "生成素材/角色/": f"{SHARED_ASSETS_DIR}/人物/",
        "生成素材/场景/": f"{SHARED_ASSETS_DIR}/场景/",
        "生成素材/用户原始素材/": f"{SHARED_ASSETS_DIR}/用户原始素材/",
        ".secrets/": f"{SYSTEM_DIR}/.secrets/",
    }
    for unit in state.get("units", {}):
        paths = unit_paths(project, state, unit)
        label = unit_label(unit)
        old_root = "short" if state.get("format") == "standalone" else f"episodes/{unit}"
        replacements.update(
            {
                f"{old_root}/screenplay.md": paths["screenplay"]
                .relative_to(project)
                .as_posix(),
                f"{old_root}/storyboard.md": paths["storyboard"]
                .relative_to(project)
                .as_posix(),
                f"{old_root}/prompt-draft.md": paths["prompt_draft"]
                .relative_to(project)
                .as_posix(),
                f"{old_root}/generation-units.csv": paths["generation_units"]
                .relative_to(project)
                .as_posix(),
                f"{old_root}/references.csv": paths["references"]
                .relative_to(project)
                .as_posix(),
                f"{old_root}/returned-videos.csv": paths["returned_videos"]
                .relative_to(project)
                .as_posix(),
                f"{old_root}/keyframe-plan.csv": paths["keyframe_plan"]
                .relative_to(project)
                .as_posix(),
                f"{old_root}/keyframes.csv": paths["keyframes"]
                .relative_to(project)
                .as_posix(),
                f"{old_root}/edit/": f"{paths['edit_dir'].relative_to(project).as_posix()}/",
                f"{old_root}/qc/": f"{paths['qc_dir'].relative_to(project).as_posix()}/",
                f"{old_root}/delivery/": f"{paths['delivery_dir'].relative_to(project).as_posix()}/",
                f"生成素材/关键帧/{label}/": f"{paths['keyframe_dir'].relative_to(project).as_posix()}/",
                f"生成素材/视频/原始生成/{label}/": f"{paths['raw_video_dir'].relative_to(project).as_posix()}/",
                f"生成素材/视频/已裁切/{label}/": f"{paths['cut_video_dir'].relative_to(project).as_posix()}/",
                f"生成素材/配音/{label}/": f"{paths['voice_dir'].relative_to(project).as_posix()}/",
                f"生成素材/音效/{label}/": f"{paths['sfx_dir'].relative_to(project).as_posix()}/",
                f"生成素材/成片/{label}/": f"{unit_final_dir(project, unit).relative_to(project).as_posix()}/",
            }
        )
    ordered_replacements = sorted(
        replacements.items(), key=lambda item: len(item[0]), reverse=True
    )
    for path in project.rglob("*"):
        if (
            not path.is_file()
            or path.suffix.lower() not in {".md", ".csv", ".yaml", ".yml", ".json", ".txt"}
            or SECRET_RELATIVE.as_posix() in path.relative_to(project).as_posix()
        ):
            continue
        text = path.read_text(encoding="utf-8-sig")
        updated = text
        for old, new in ordered_replacements:
            updated = updated.replace(old, new)
        if updated != text:
            path.write_text(updated, encoding="utf-8")

    state["schema_version"] = SCHEMA_VERSION
    log_event(
        state,
        "migrate_layout",
        files=[
            {
                "source": source.relative_to(project).as_posix(),
                "destination": destination.relative_to(project).as_posix(),
            }
            for source, destination in planned
        ],
    )
    move_file(old_state_path, project / SYSTEM_DIR / "state.json")
    (project / SYSTEM_DIR / "state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    ensure_media_dirs(project)
    for unit in state.get("units", {}):
        ensure_media_dirs(project, unit)
    sync_image_overview(project)
    print(f"旧版目录已迁移到整洁结构：{project}")
    print(f"图片查看副本已同步到：{project / IMAGE_OVERVIEW_DIR}")
    return 0


def cmd_migrate_unit_artifacts(args: argparse.Namespace) -> int:
    if not args.confirm:
        raise CtlError("迁移作品单元文件必须提供 --confirm")
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    if unit is None:
        raise CtlError("当前项目还没有作品单元")

    paths = unit_paths(project, state, unit)
    unit_root = paths["root"]
    planned: list[tuple[Path, Path]] = []
    empty_sources: list[Path] = []
    destinations = {
        "edit": paths["edit_dir"],
        "qc": paths["qc_dir"],
        "delivery": paths["delivery_dir"],
    }
    for name, reference_target in destinations.items():
        source = project / name
        if not source.is_dir():
            continue
        target = reference_target
        children = list(source.iterdir())
        if not children:
            empty_sources.append(source)
            continue
        if target.exists():
            conflicts = [child.name for child in children if (target / child.name).exists()]
            if conflicts:
                raise CtlError(
                    f"{name} 迁移存在同名冲突，未移动任何文件："
                    + "、".join(conflicts)
                )
        for child in children:
            planned.append((child, target / child.name))

    if not planned and not empty_sources:
        raise CtlError("项目根目录没有需要迁移的 edit、qc 或 delivery 文件")

    for source, target in planned:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
    for source in empty_sources:
        source.rmdir()
    for name in destinations:
        source = project / name
        if source.is_dir() and not any(source.iterdir()):
            source.rmdir()

    log_event(
        state,
        "migrate_unit_artifacts",
        unit=unit,
        files=[
            {
                "source": source.relative_to(project).as_posix(),
                "destination": target.relative_to(project).as_posix(),
            }
            for source, target in planned
        ],
    )
    save(project, state)
    print(f"已将旧版项目级 edit/qc/delivery 迁移到 {unit} 的 07_剪辑、08_质检、09_交付")
    return 0


def cmd_context_mode(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    if unit is None:
        raise CtlError("当前项目还没有作品单元")
    if not args.reviewer.strip():
        raise CtlError("记录关键帧途径必须提供 --reviewer")
    decisions = state["units"][unit]["decisions"]
    decisions["context_mode"] = args.set
    decisions["context_mode_confirmed"] = True
    log_event(
        state,
        "confirm_context_mode",
        mode=args.set,
        unit=unit,
        reviewer=args.reviewer,
    )
    save(project, state)
    print(f"{unit} 的关键帧上下文模式已设置为 {args.set}")
    return 0


def cmd_voice_mode(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    if not args.reviewer.strip():
        raise CtlError("记录音色方案必须提供 --reviewer")
    set_config(project, "voice_mode", args.set)
    log_event(state, "confirm_voice_mode", mode=args.set, reviewer=args.reviewer)
    save(project, state)
    print(f"角色音色模式已设置为 {args.set}")
    return 0


def cmd_seedance_model(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    if not args.reviewer.strip():
        raise CtlError("记录 Seedance 模型必须提供 --reviewer")
    model = f"seedance-2.0-{args.set}"
    set_config(project, "seedance_model", model)
    log_event(state, "confirm_seedance_model", model=model, reviewer=args.reviewer)
    save(project, state)
    print(f"Seedance 模型已锁定为 {model}")
    return 0


def cmd_image_api(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    if not args.reviewer.strip():
        raise CtlError("记录生图接口必须提供 --reviewer")
    provider = args.provider.strip()
    if not provider:
        raise CtlError("--provider 不能为空")
    set_config(project, "image_api_provider", provider)
    set_config(project, "image_api_approval", "approved")
    log_event(
        state,
        "confirm_image_api",
        provider=provider,
        reviewer=args.reviewer,
    )
    save(project, state)
    print(f"生图接口已记录为 {provider}")
    return 0


def cmd_editing_owner(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    if unit is None:
        raise CtlError("当前项目还没有作品单元")
    if not args.reviewer.strip():
        raise CtlError("记录剪辑方式必须提供 --reviewer")
    state["units"][unit]["decisions"]["editing_owner"] = args.set
    log_event(
        state,
        "confirm_editing_owner",
        owner=args.set,
        unit=unit,
        reviewer=args.reviewer,
    )
    save(project, state)
    print(f"{unit} 的剪辑方式已设置为 {args.set}")
    return 0


def cmd_decision(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    if not args.reviewer.strip():
        raise CtlError("记录阶段决策必须提供 --reviewer")
    allowed = DECISION_VALUES.get(args.key)
    if allowed is None:
        raise CtlError(f"未知决策项：{args.key}")
    if args.value not in allowed:
        raise CtlError(
            f"{args.key} 的取值必须是：{', '.join(sorted(allowed))}"
        )
    set_config(project, args.key, args.value)
    log_event(
        state,
        "confirm_stage_decision",
        key=args.key,
        value=args.value,
        reviewer=args.reviewer,
    )
    save(project, state)
    print(f"{args.key} 已记录为 {args.value}")
    return 0


def cmd_activate(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    state["active_unit"] = unit
    log_event(state, "activate_unit", unit=unit)
    save(project, state)
    print(f"当前作品单元：{unit}")
    return 0


def cmd_reopen(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    unit = resolve_unit(state, args.unit)
    start = args.from_stage
    if start == "P0":
        state["project_stages"]["P0"].update(record())
        state["project_stages"]["P1"].update(record())
        for gate in state["project_gates"].values():
            gate.update(gate_record())
        for data in state["units"].values():
            data["keyframe_plan_total"] = 0
            for item in data["stages"].values():
                item.update(record())
            for gate in data["gates"].values():
                gate.update(gate_record())
    elif start == "P1":
        state["project_stages"]["P1"].update(record())
        state["project_gates"]["A1"].update(gate_record())
        for data in state["units"].values():
            data["keyframe_plan_total"] = 0
            for item in data["stages"].values():
                item.update(record())
            for gate in data["gates"].values():
                gate.update(gate_record())
    else:
        if unit is None:
            raise CtlError("需要一个作品单元")
        sequence = AI_SEQUENCE
        if start not in sequence:
            raise CtlError(f"当前流程没有阶段 {start}")
        if sequence.index(start) <= sequence.index("P5A"):
            state["units"][unit]["keyframe_plan_total"] = 0
        started = False
        for token in sequence:
            if token == start:
                started = True
            if not started:
                continue
            if token.startswith("P"):
                state["units"][unit]["stages"][token].update(record())
            else:
                state["units"][unit]["gates"][token].update(gate_record())
    state["revision"] += 1
    log_event(state, "reopen", unit=unit, from_stage=start, reason=args.reason, revision=state["revision"])
    save(project, state)
    print(f"已从 {start} 重开，修订号 {state['revision']}；旧文件保留")
    return 0


def cmd_credentials(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    path = project / SECRET_RELATIVE
    if args.action == "status":
        print("存在" if path.is_file() else "不存在")
        return 0
    if not args.confirm:
        raise CtlError("删除凭证必须加 --confirm")
    if path.exists():
        path.unlink()
    log_event(state, "credentials_purged", path=str(SECRET_RELATIVE), deleted_at=timestamp())
    save(project, state)
    print("生图凭证已删除")
    return 0


def cmd_handoff(args: argparse.Namespace) -> int:
    project, state = load_project(args.project)
    action = next_action(state, project)
    payload = {
        "project": str(project),
        "current_unit": state.get("active_unit"),
        "next": action,
        "credential_file": str(project / SECRET_RELATIVE),
        "instruction": "只读取项目状态、交接记录和当前任务文件；不要依赖旧对话。",
        "agent_entry": str(SKILL_ROOT / "AGENTS.md"),
        "resume_prompt": "先读取 AGENTS.md、SKILL.md 和 handoff.json，只推进下一步。",
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        target = Path(args.output).expanduser().resolve()
        try:
            target.relative_to(project)
        except ValueError as exc:
            raise CtlError("交接文件必须保存在项目目录内") from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(target)
    else:
        print(text, end="")
    return 0


def add_project(parser: argparse.ArgumentParser, required: bool = True) -> None:
    parser.add_argument("--project", required=required)


def add_unit(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--unit", help="EP01 或 SHORT；默认当前单元")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="短剧项目状态机")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="创建短剧项目")
    init.add_argument("project_dir")
    init.add_argument("--title", required=True)
    init.add_argument("--format", required=True, choices=("series", "standalone"))
    init.add_argument("--target-duration", type=float, required=True)
    init.add_argument("--episode-duration", type=float)
    init.add_argument("--episodes", type=int)
    init.add_argument("--aspect-ratio", required=True)
    init.add_argument("--audience", required=True)
    init.add_argument("--platform", required=True)
    init.add_argument("--genre", required=True)
    init.add_argument("--language", required=True)
    init.add_argument("--budget-cap", required=True)
    init.add_argument("--deadline", required=True)
    init.add_argument("--reviewer", required=True)
    init.add_argument(
        "--rights-clearance",
        required=True,
        choices=("confirmed", "not_applicable"),
    )
    init.add_argument(
        "--ai-disclosure",
        required=True,
        choices=("not_required", "metadata_only", "on_screen"),
    )
    init.add_argument("--production-mode", choices=("ai_video",), required=True)
    init.add_argument("--visual-style", required=True)
    init.set_defaults(func=cmd_init)

    for name, func in (("status", cmd_status), ("next", cmd_next)):
        cmd = sub.add_parser(name)
        add_project(cmd)
        cmd.add_argument("--json", action="store_true")
        cmd.set_defaults(func=func)

    validate = sub.add_parser("validate")
    add_project(validate)
    validate.add_argument("--stage", choices=ALL_STAGES)
    add_unit(validate)
    validate.set_defaults(func=cmd_validate)

    stage = sub.add_parser("stage")
    add_project(stage)
    stage.add_argument("--stage", required=True, choices=ALL_STAGES)
    stage.add_argument("--status", required=True, choices=("pending", "active", "ready", "blocked"))
    stage.add_argument("--note", default="")
    add_unit(stage)
    stage.set_defaults(func=cmd_stage)

    gate = sub.add_parser("gate")
    add_project(gate)
    gate.add_argument("--gate", required=True, choices=("S", "A1", "A2", "B", "K", "C"))
    gate.add_argument("--approve", action="store_true")
    gate.add_argument("--reviewer", required=True)
    gate.add_argument("--note", default="")
    gate.add_argument("--batch")
    add_unit(gate)
    gate.set_defaults(func=cmd_gate)

    episodes = sub.add_parser("episodes")
    add_project(episodes)
    episodes.add_argument("--set-count", type=int, required=True)
    episodes.add_argument("--reviewer", required=True)
    episodes.set_defaults(func=cmd_episodes)

    keyframes = sub.add_parser("keyframes")
    add_project(keyframes)
    keyframes.add_argument("--set-planned-total", type=int, required=True)
    add_unit(keyframes)
    keyframes.set_defaults(func=cmd_keyframe_plan)

    image_overview = sub.add_parser(
        "image-overview", help="同步三视图、场景图和关键帧查看副本"
    )
    add_project(image_overview)
    image_overview.set_defaults(func=cmd_image_overview)

    archive_seedance = sub.add_parser("archive-seedance")
    add_project(archive_seedance)
    archive_seedance.add_argument("--file", action="append", required=True)
    add_unit(archive_seedance)
    archive_seedance.set_defaults(func=cmd_archive_seedance)

    migrate_layout = sub.add_parser(
        "migrate-layout", help="把旧版项目迁移到整洁目录结构"
    )
    add_project(migrate_layout)
    migrate_layout.add_argument("--confirm", action="store_true")
    migrate_layout.set_defaults(func=cmd_migrate_layout)

    migrate_artifacts = sub.add_parser("migrate-unit-artifacts")
    add_project(migrate_artifacts)
    add_unit(migrate_artifacts)
    migrate_artifacts.add_argument("--confirm", action="store_true")
    migrate_artifacts.set_defaults(func=cmd_migrate_unit_artifacts)

    context_mode = sub.add_parser("context-mode")
    add_project(context_mode)
    add_unit(context_mode)
    context_mode.add_argument(
        "--set",
        required=True,
        choices=(
            "subagent",
            "background",
            "manual_sequential",
            "manual_parallel",
        ),
    )
    context_mode.add_argument("--reviewer", required=True)
    context_mode.set_defaults(func=cmd_context_mode)

    voice_mode = sub.add_parser("voice-mode")
    add_project(voice_mode)
    voice_mode.add_argument(
        "--set",
        required=True,
        choices=("prompt_only", "first_clip_anchor"),
    )
    voice_mode.add_argument("--reviewer", required=True)
    voice_mode.set_defaults(func=cmd_voice_mode)

    seedance_model = sub.add_parser("seedance-model")
    add_project(seedance_model)
    seedance_model.add_argument("--set", required=True, choices=("mini", "fast"))
    seedance_model.add_argument("--reviewer", required=True)
    seedance_model.set_defaults(func=cmd_seedance_model)

    image_api = sub.add_parser("image-api")
    add_project(image_api)
    image_api.add_argument("--provider", required=True)
    image_api.add_argument("--reviewer", required=True)
    image_api.set_defaults(func=cmd_image_api)

    editing_owner = sub.add_parser("editing-owner")
    add_project(editing_owner)
    add_unit(editing_owner)
    editing_owner.add_argument("--set", required=True, choices=("remotion", "user"))
    editing_owner.add_argument("--reviewer", required=True)
    editing_owner.set_defaults(func=cmd_editing_owner)

    decision = sub.add_parser("decide")
    add_project(decision)
    decision.add_argument("--key", required=True, choices=tuple(DECISION_VALUES))
    decision.add_argument("--value", required=True)
    decision.add_argument("--reviewer", required=True)
    decision.set_defaults(func=cmd_decision)

    activate = sub.add_parser("activate")
    add_project(activate)
    add_unit(activate)
    activate.set_defaults(func=cmd_activate)

    reopen = sub.add_parser("reopen")
    add_project(reopen)
    reopen.add_argument("--from", dest="from_stage", required=True, choices=ALL_STAGES)
    reopen.add_argument("--reason", required=True)
    add_unit(reopen)
    reopen.set_defaults(func=cmd_reopen)

    credentials = sub.add_parser("credentials")
    credentials.add_argument("action", choices=("status", "purge"))
    add_project(credentials)
    credentials.add_argument("--confirm", action="store_true")
    credentials.set_defaults(func=cmd_credentials)

    handoff = sub.add_parser("handoff")
    add_project(handoff)
    handoff.add_argument("--output", help="保存 handoff.json 的项目内路径")
    handoff.set_defaults(func=cmd_handoff)

    return parser


def main() -> int:
    configure_stdio_utf8()
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except CtlError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
