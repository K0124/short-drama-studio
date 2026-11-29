#!/usr/bin/env python3
"""Prepare and merge isolated subagent work for AI-video keyframes."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import projectctl


PLAN_HEADER = ("keyframe_id", "shot_id", "type", "batch_id", "target_path")
GENERATED_HEADER = (
    "keyframe_id",
    "shot_id",
    "type",
    "path",
    "batch_id",
    "context_id",
    "status",
)
MAX_CONTEXT_KEYFRAMES = 3
MAX_BATCH_KEYFRAMES = 9
MAX_CONCURRENT_AGENTS = 3


def configure_stdio_utf8() -> None:
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def safe_component(value: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "-", value).strip("-")
    return cleaned or "batch"


def natural_key(value: str) -> tuple[tuple[int, object], ...]:
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in re.split(r"(\d+)", value)
        if part
    )


def read_rows(path: Path, header: tuple[str, ...]) -> list[dict[str, str]]:
    if not path.is_file():
        raise projectctl.CtlError(f"缺少文件：{path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != header:
            raise projectctl.CtlError(
                f"{path.name} 列必须为：{','.join(header)}"
            )
        return list(reader)


def project_path(project: Path, raw: str, label: str) -> Path:
    value = raw.strip()
    if not value:
        raise projectctl.CtlError(f"{label} 路径为空")
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = project / candidate
    resolved = candidate.resolve()
    try:
        relative = resolved.relative_to(project)
    except ValueError as exc:
        raise projectctl.CtlError(f"{label} 必须位于项目内：{raw}") from exc
    if not projectctl.is_media_source_path(relative):
        raise projectctl.CtlError(
            f"{label} 必须位于项目主素材目录中，不能使用图片总览副本：{raw}"
        )
    return resolved


def relative_path(project: Path, path: Path) -> str:
    return path.resolve().relative_to(project).as_posix()


def load_keyframe_inputs(
    project: Path, state: dict[str, Any], unit: str
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    paths = projectctl.unit_paths(project, state, unit)
    plan_rows = read_rows(paths["keyframe_plan"], PLAN_HEADER)
    keyframe_path = paths["keyframes"]
    if keyframe_path.is_file():
        generated_rows = read_rows(keyframe_path, GENERATED_HEADER)
    else:
        generated_rows = []

    try:
        planned_total = int(state["units"][unit].get("keyframe_plan_total", 0))
    except (TypeError, ValueError):
        planned_total = 0
    if planned_total <= 0:
        raise projectctl.CtlError("尚未用 projectctl.py keyframes 记录计划总数")
    if len(plan_rows) != planned_total:
        raise projectctl.CtlError(
            f"keyframe-plan.csv 有 {len(plan_rows)} 行，计划总数为 {planned_total}"
        )

    plan_ids: set[str] = set()
    target_paths: set[str] = set()
    batch_counts: dict[str, int] = {}
    for index, row in enumerate(plan_rows, start=2):
        keyframe_id = row.get("keyframe_id", "").strip()
        if not keyframe_id:
            raise projectctl.CtlError(f"keyframe-plan.csv 第 {index} 行缺少 keyframe_id")
        if keyframe_id in plan_ids:
            raise projectctl.CtlError(f"关键帧编号重复：{keyframe_id}")
        plan_ids.add(keyframe_id)
        for field in ("shot_id", "type", "batch_id", "target_path"):
            if not row.get(field, "").strip():
                raise projectctl.CtlError(f"{keyframe_id} 缺少 {field}")
        if row["type"] not in projectctl.KEYFRAME_TYPE_LABELS:
            raise projectctl.CtlError(
                f"{keyframe_id} 类型必须为 start、end 或 middle"
            )
        target_key = relative_path(
            project, project_path(project, row["target_path"], keyframe_id)
        )
        if target_key in target_paths:
            raise projectctl.CtlError(f"关键帧目标文件重复：{target_key}")
        target_paths.add(target_key)
        batch_id = row["batch_id"].strip()
        batch_counts[batch_id] = batch_counts.get(batch_id, 0) + 1

    for batch_id, count in batch_counts.items():
        if count > MAX_BATCH_KEYFRAMES:
            raise projectctl.CtlError(
                f"计划批次 {batch_id} 有 {count} 张，超过 9 张"
            )

    generated_ids: set[str] = set()
    for row in generated_rows:
        keyframe_id = row.get("keyframe_id", "")
        if keyframe_id in generated_ids:
            raise projectctl.CtlError(f"keyframes.csv 关键帧编号重复：{keyframe_id}")
        generated_ids.add(keyframe_id)
    return plan_rows, generated_rows


def select_batch(
    plan_rows: list[dict[str, str]],
    generated_rows: list[dict[str, str]],
    requested: str | None,
) -> str:
    generated_ids = {row.get("keyframe_id", "") for row in generated_rows}
    batches = sorted(
        {row.get("batch_id", "") for row in plan_rows},
        key=natural_key,
    )
    if requested:
        if requested not in batches:
            raise projectctl.CtlError(f"计划中不存在批次 {requested}")
        return requested
    for batch_id in batches:
        ids = {
            row.get("keyframe_id", "")
            for row in plan_rows
            if row.get("batch_id", "") == batch_id
        }
        if ids - generated_ids:
            return batch_id
    raise projectctl.CtlError("所有计划关键帧均已登记")


def load_run_plan(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise projectctl.CtlError(f"缺少子 agent 运行计划：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise projectctl.CtlError(f"子 agent 运行计划无法读取：{path}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise projectctl.CtlError(f"子 agent 运行计划格式无效：{path}")
    return data


def batch_root(project: Path, batch_id: str) -> Path:
    return (
        projectctl.handoff_root(project)
        / "子Agent"
        / f"批次-{safe_component(batch_id)}"
    )


def run_directories(project: Path, batch_id: str) -> list[Path]:
    root = batch_root(project, batch_id)
    if not root.is_dir():
        return []
    return sorted(
        [
            path
            for path in root.iterdir()
            if path.is_dir() and re.fullmatch(r"运行-\d{3}", path.name)
        ],
        key=lambda path: path.name,
    )


def latest_run_plan(
    project: Path, batch_id: str, run_name: str | None, *, require_unmerged: bool
) -> tuple[Path, dict[str, Any]]:
    runs = run_directories(project, batch_id)
    if run_name:
        runs = [path for path in runs if path.name == run_name]
    if not runs:
        raise projectctl.CtlError(f"批次 {batch_id} 没有可用的子 agent 运行记录")
    if run_name is None:
        for run_dir in reversed(runs):
            plan = load_run_plan(run_dir / "批次计划.json")
            if not require_unmerged or plan.get("status") != "merged":
                return run_dir, plan
        raise projectctl.CtlError(f"批次 {batch_id} 的运行记录均已合并")
    run_dir = runs[0]
    return run_dir, load_run_plan(run_dir / "批次计划.json")


def source_files(project: Path, state: dict[str, Any], unit: str) -> list[str]:
    paths = projectctl.stage_files(project, state, unit, "P4")
    paths += [
        projectctl.story_file(project, "visual"),
        projectctl.story_file(project, "characters"),
        projectctl.story_file(project, "locations"),
    ]
    return [relative_path(project, path) for path in paths if path.is_file()]


def prompt_text(
    project: Path,
    task_file: Path,
    task: dict[str, Any],
) -> str:
    agent_root = Path(__file__).resolve().parents[1]
    lines = [
        "# 短剧关键帧子 Agent 任务",
        "",
        "只完成本任务包中的关键帧。",
        f"先完整读取 Agent 通用入口：{agent_root / 'AGENTS.md'}",
        f"并读取同一仓库的 SKILL.md：{agent_root / 'SKILL.md'}",
        f"项目：{project}",
        f"任务文件：{task_file}",
        "",
        "## 硬边界",
        "",
        f"- 只制作 {len(task['tasks'])} 张指定关键帧，不得少做、多做或替换；"
        f"本上下文最多 3 张。",
        "- 不得修改 `state.json`、`project.yaml`、`keyframes.csv`、"
        "`keyframe-plan.csv` 或其他 agent 的目录。",
        "- 不得调用 `stage` 或 `gate`；Gate K 只能由主控在用户确认后记录。",
        "- 不得再创建下级子 agent；按当前任务包完成指定图片后结束。",
        "- 只读取任务文件、已批准分镜/提示词、视觉设定和完成本任务所需的最少参考图。",
        "- 单一上下文合计最多查看 10 张图像；不要加载旧对话或全部历史图片。",
        "- 文件必须保存到任务 JSON 指定的主素材目标路径，不得保存到图片总览，"
        "不得覆盖已有文件。",
        "- 不得新增剧情、角色、服装、场景结构或道具；无法执行时记录阻塞，不自创补丁。",
        "",
        "## 指定任务",
        "",
    ]
    for index, item in enumerate(task["tasks"], start=1):
        lines.append(
            f"{index}. `{item['keyframe_id']}`｜镜头 `{item['shot_id']}`｜"
            f"类型 `{item['type']}`｜目标 `{item['target_path']}`"
        )
    lines += [
        "",
        "## 完成条件",
        "",
        "1. 全部目标图片真实存在、可解码、短边为 1080 像素。",
        "2. 更新自己的 `result.json`：顶层 `status` 改为 `ready`，"
        "每个任务状态改为 `ready`，路径保持与任务完全一致。",
        "3. 汇报实际文件、失败项和需要主控处理的问题后立即结束。",
        "4. 不生成拼版、不合并 CSV、不请求 Gate K。",
        "",
    ]
    return "\n".join(lines)


def cmd_prepare(args: argparse.Namespace) -> int:
    project, state = projectctl.load_project(args.project)
    unit = projectctl.resolve_unit(state, args.unit)
    if unit is None:
        raise projectctl.CtlError("当前项目还没有作品单元")
    if state["production_mode"] != "ai_video":
        raise projectctl.CtlError("只有 AI 视频分支使用关键帧子 agent")
    decisions = state["units"][unit]["decisions"]
    if decisions.get("context_mode") != "subagent":
        raise projectctl.CtlError(
            "请先运行 context-mode --set subagent"
        )
    if decisions.get("context_mode_confirmed") is not True:
        raise projectctl.CtlError("用户尚未确认关键帧制作途径")
    if state["units"][unit]["gates"]["B"]["status"] != "approved":
        raise projectctl.CtlError("Gate B 尚未通过，不能启动关键帧子 agent")
    if state["units"][unit]["gates"]["K"]["status"] == "approved":
        raise projectctl.CtlError("Gate K 已通过，不能继续创建关键帧任务")
    if not 1 <= args.agents <= MAX_CONCURRENT_AGENTS:
        raise projectctl.CtlError("同时启动的 agent 数必须为 1—3")

    plan_rows, generated_rows = load_keyframe_inputs(project, state, unit)
    batch_id = select_batch(plan_rows, generated_rows, args.batch)
    generated_ids = {row.get("keyframe_id", "") for row in generated_rows}
    batch_rows = [
        row for row in plan_rows if row.get("batch_id", "") == batch_id
    ]
    generated_in_batch = sum(
        row.get("keyframe_id", "") in generated_ids for row in batch_rows
    )
    remaining = [
        row for row in batch_rows if row.get("keyframe_id", "") not in generated_ids
    ]
    if not remaining:
        raise projectctl.CtlError(f"批次 {batch_id} 已全部生成")

    free_batch_slots = MAX_BATCH_KEYFRAMES - generated_in_batch
    task_limit = min(
        len(remaining),
        free_batch_slots,
        args.agents * MAX_CONTEXT_KEYFRAMES,
    )
    selected = remaining[:task_limit]
    for row in selected:
        target = project_path(project, row["target_path"], row["keyframe_id"])
        if target.exists():
            raise projectctl.CtlError(
                f"{row['keyframe_id']} 的目标文件已存在但未登记："
                f"{row['target_path']}"
            )

    root = batch_root(project, batch_id)
    existing_runs = run_directories(project, batch_id)
    if existing_runs:
        last_plan = load_run_plan(existing_runs[-1] / "批次计划.json")
        if last_plan.get("status") != "merged":
            raise projectctl.CtlError(
                f"上一次运行 {existing_runs[-1].name} 尚未 collect；"
                "先收集结果，再准备下一组 agent"
            )
    next_number = (
        max(int(path.name.split("-")[1]) for path in existing_runs) + 1
        if existing_runs
        else 1
    )
    run_dir = root / f"运行-{next_number:03d}"
    run_dir.mkdir(parents=True, exist_ok=False)

    source_list = source_files(project, state, unit)
    group_count = min(args.agents, len(selected))
    base_size, larger_groups = divmod(len(selected), group_count)
    groups: list[list[dict[str, str]]] = []
    offset = 0
    for group_index in range(group_count):
        size = base_size + (1 if group_index < larger_groups else 0)
        groups.append(selected[offset : offset + size])
        offset += size
    agents: list[dict[str, Any]] = []
    used_contexts = {row.get("context_id", "") for row in generated_rows}
    for index, group in enumerate(groups, start=1):
        context_id = f"kf-b{safe_component(batch_id)}-r{next_number:03d}-a{index:03d}"
        if context_id in used_contexts:
            raise projectctl.CtlError(f"context_id 已存在：{context_id}")
        task_name = (
            f"kf_b{safe_component(batch_id).replace('-', '_')}_"
            f"r{next_number:03d}_a{index:03d}"
        ).lower()
        agent_dir = run_dir / f"agent-{index:03d}"
        agent_dir.mkdir(parents=True, exist_ok=False)
        result_path = agent_dir / "result.json"
        task_file = agent_dir / "任务.json"
        tasks = [
            {
                "keyframe_id": row["keyframe_id"],
                "shot_id": row["shot_id"],
                "type": row["type"],
                "target_path": row["target_path"],
            }
            for row in group
        ]
        task = {
            "schema_version": 1,
            "task_name": task_name,
            "project": str(project),
            "unit": unit,
            "batch_id": batch_id,
            "context_id": context_id,
            "source_files": source_list,
            "tasks": tasks,
            "allowed_writes": [
                *[item["target_path"] for item in tasks],
                relative_path(project, result_path),
                relative_path(project, agent_dir / "备注.md"),
            ],
            "result_path": relative_path(project, result_path),
        }
        task_file.write_text(
            json.dumps(task, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        result_template = {
            "schema_version": 1,
            "context_id": context_id,
            "batch_id": batch_id,
            "status": "pending",
            "tasks": [
                {
                    **item,
                    "path": item["target_path"],
                    "status": "pending",
                    "notes": "",
                }
                for item in tasks
            ],
            "notes": "",
        }
        result_path.write_text(
            json.dumps(result_template, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        prompt_path = agent_dir / "启动提示词.md"
        prompt_path.write_text(
            prompt_text(project, task_file, task),
            encoding="utf-8",
        )
        agents.append(
            {
                "index": index,
                "task_name": task_name,
                "context_id": context_id,
                "task_file": relative_path(project, task_file),
                "prompt_file": relative_path(project, prompt_path),
                "result_file": relative_path(project, result_path),
                "keyframe_ids": [item["keyframe_id"] for item in tasks],
            }
        )

    run_plan = {
        "schema_version": 1,
        "status": "prepared",
        "project": str(project),
        "unit": unit,
        "batch_id": batch_id,
        "run": run_dir.name,
        "created_at": now_iso(),
        "agents": agents,
    }
    plan_path = run_dir / "批次计划.json"
    plan_path.write_text(
        json.dumps(run_plan, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "status": "prepared",
                "batch_id": batch_id,
                "run_plan": str(plan_path),
                "agents": agents,
                "message": (
                    f"已准备 {len(agents)} 个子 agent，共 {len(selected)} 张。"
                    "由主控逐个启动；全部返回后运行 collect。"
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    project, state = projectctl.load_project(args.project)
    unit = projectctl.resolve_unit(state, args.unit)
    if unit is None:
        raise projectctl.CtlError("当前项目还没有作品单元")
    plan_rows, generated_rows = load_keyframe_inputs(project, state, unit)
    batch_id = select_batch(plan_rows, generated_rows, args.batch)
    run_dir, plan = latest_run_plan(
        project, batch_id, args.run, require_unmerged=False
    )
    agents = []
    for item in plan.get("agents", []):
        result_path = project / item["result_file"]
        status = "missing"
        if result_path.is_file():
            try:
                result = json.loads(result_path.read_text(encoding="utf-8"))
                status = str(result.get("status", "unknown"))
            except (OSError, json.JSONDecodeError):
                status = "invalid"
        agents.append(
            {
                "task_name": item["task_name"],
                "context_id": item["context_id"],
                "keyframe_ids": item["keyframe_ids"],
                "result_status": status,
            }
        )
    print(
        json.dumps(
            {
                "batch_id": batch_id,
                "run": run_dir.name,
                "run_status": plan.get("status"),
                "agents": agents,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def validate_image(path: Path) -> None:
    try:
        from PIL import Image
    except ImportError as exc:
        raise projectctl.CtlError("合并关键帧需要 Pillow") from exc
    try:
        with Image.open(path) as image:
            image.load()
            width, height = image.size
            image_format = image.format or ""
    except Exception as exc:
        raise projectctl.CtlError(f"关键帧无法解码：{path}") from exc
    if min(width, height) != 1080:
        raise projectctl.CtlError(
            f"关键帧不是 1080p：{path}（{width}x{height}）"
        )
    if image_format.upper() not in {"PNG", "JPEG", "WEBP"}:
        raise projectctl.CtlError(
            f"关键帧格式不受支持：{path}（{image_format or 'unknown'}）"
        )


def cmd_collect(args: argparse.Namespace) -> int:
    project, state = projectctl.load_project(args.project)
    unit = projectctl.resolve_unit(state, args.unit)
    if unit is None:
        raise projectctl.CtlError("当前项目还没有作品单元")
    plan_rows, generated_rows = load_keyframe_inputs(project, state, unit)
    batch_id = args.batch or select_batch(plan_rows, generated_rows, None)
    run_dir, run_plan = latest_run_plan(
        project, batch_id, args.run, require_unmerged=True
    )
    if run_plan.get("status") == "merged":
        raise projectctl.CtlError(f"{run_dir.name} 已经合并")

    plan_by_id = {row["keyframe_id"]: row for row in plan_rows}
    generated_ids = {row["keyframe_id"] for row in generated_rows}
    merged_rows: list[dict[str, str]] = []
    result_summaries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for agent in run_plan.get("agents", []):
        result_path = project / agent["result_file"]
        if not result_path.is_file():
            raise projectctl.CtlError(f"缺少 agent 结果：{agent['result_file']}")
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise projectctl.CtlError(
                f"agent 结果不是有效 JSON：{agent['result_file']}"
            ) from exc
        if result.get("status") != "ready":
            raise projectctl.CtlError(
                f"agent {agent['task_name']} 状态为 {result.get('status')}，尚未 ready"
            )
        result_tasks = result.get("tasks")
        if not isinstance(result_tasks, list):
            raise projectctl.CtlError(
                f"{agent['result_file']} 缺少 tasks 数组"
            )
        by_id = {
            str(item.get("keyframe_id", "")): item
            for item in result_tasks
            if isinstance(item, dict)
        }
        expected_ids = set(agent["keyframe_ids"])
        if set(by_id) != expected_ids:
            raise projectctl.CtlError(
                f"agent {agent['task_name']} 的结果编号与任务不一致"
            )
        for keyframe_id in agent["keyframe_ids"]:
            if keyframe_id in seen or keyframe_id in generated_ids:
                raise projectctl.CtlError(
                    f"关键帧已经合并或重复出现：{keyframe_id}"
                )
            seen.add(keyframe_id)
            item = by_id[keyframe_id]
            if item.get("status") != "ready":
                raise projectctl.CtlError(
                    f"{keyframe_id} 结果状态不是 ready"
                )
            planned = plan_by_id[keyframe_id]
            target = project_path(project, item.get("path", ""), keyframe_id)
            expected = project_path(
                project, planned["target_path"], keyframe_id
            )
            if target != expected:
                raise projectctl.CtlError(
                    f"{keyframe_id} 输出路径与计划不一致：{item.get('path', '')}"
                )
            if not target.is_file() or target.stat().st_size == 0:
                raise projectctl.CtlError(f"{keyframe_id} 图片不存在或为空：{item.get('path', '')}")
            validate_image(target)
            merged_rows.append(
                {
                    "keyframe_id": keyframe_id,
                    "shot_id": planned["shot_id"],
                    "type": planned["type"],
                    "path": planned["target_path"],
                    "batch_id": batch_id,
                    "context_id": agent["context_id"],
                    "status": "generated",
                }
            )
        result_summaries.append(
            {
                "task_name": agent["task_name"],
                "context_id": agent["context_id"],
                "keyframe_ids": agent["keyframe_ids"],
            }
        )

    context_counts: dict[str, int] = {}
    for row in [*generated_rows, *merged_rows]:
        context_id = row.get("context_id", "")
        context_counts[context_id] = context_counts.get(context_id, 0) + 1
    for context_id, count in context_counts.items():
        if count > MAX_CONTEXT_KEYFRAMES:
            raise projectctl.CtlError(
                f"上下文 {context_id} 合并后达到 {count} 张，超过 3"
            )
    batch_count = sum(
        row.get("batch_id", "") == batch_id
        for row in [*generated_rows, *merged_rows]
    )
    if batch_count > MAX_BATCH_KEYFRAMES:
        raise projectctl.CtlError(f"批次 {batch_id} 合并后达到 {batch_count} 张，超过 9")

    keyframe_path = projectctl.unit_paths(project, state, unit)["keyframes"]
    temp_path = keyframe_path.with_suffix(".csv.tmp")
    with temp_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=GENERATED_HEADER)
        writer.writeheader()
        writer.writerows([*generated_rows, *merged_rows])
    temp_path.replace(keyframe_path)
    overview_copies = []
    for row in merged_rows:
        source = project / row["path"]
        destination = projectctl.sync_image_copy(project, source)
        if destination is not None:
            overview_copies.append(
                destination.relative_to(project).as_posix()
            )

    merge_record = {
        "schema_version": 1,
        "merged_at": now_iso(),
        "batch_id": batch_id,
        "run": run_dir.name,
        "keyframes_csv": relative_path(project, keyframe_path),
        "merged_keyframes": [row["keyframe_id"] for row in merged_rows],
        "overview_copies": overview_copies,
        "agents": result_summaries,
    }
    (run_dir / "合并记录.json").write_text(
        json.dumps(merge_record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    run_plan["status"] = "merged"
    run_plan["merged_at"] = merge_record["merged_at"]
    (run_dir / "批次计划.json").write_text(
        json.dumps(run_plan, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "status": "merged",
                "batch_id": batch_id,
                "run": run_dir.name,
                "merged_count": len(merged_rows),
                "generated_total": len(generated_rows) + len(merged_rows),
                "planned_total": len(plan_rows),
                "message": (
                    "主控现应生成本批拼版，运行 P5A validate；"
                    "达到 9 张或计划总数后再请求 Gate K。"
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="准备、检查并合并关键帧子 agent 结果")
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare", help="为下一轮子 agent 创建独立任务包")
    prepare.add_argument("--project", required=True)
    prepare.add_argument("--unit")
    prepare.add_argument("--batch")
    prepare.add_argument("--agents", type=int, default=MAX_CONCURRENT_AGENTS)
    prepare.set_defaults(func=cmd_prepare)

    status = sub.add_parser("status", help="检查某个子 agent 运行的结果状态")
    status.add_argument("--project", required=True)
    status.add_argument("--unit")
    status.add_argument("--batch")
    status.add_argument("--run")
    status.set_defaults(func=cmd_status)

    collect = sub.add_parser("collect", help="校验并合并全部子 agent 结果")
    collect.add_argument("--project", required=True)
    collect.add_argument("--unit")
    collect.add_argument("--batch")
    collect.add_argument("--run")
    collect.set_defaults(func=cmd_collect)
    return parser


def main() -> int:
    configure_stdio_utf8()
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except (projectctl.CtlError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
