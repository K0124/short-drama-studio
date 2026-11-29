#!/usr/bin/env python3
"""Prepare and optionally launch the next isolated Agent context."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import make_contact_sheet
import projectctl


AGENT_ENTRY = Path(__file__).resolve().parents[1] / "AGENTS.md"


def configure_stdio_utf8() -> None:
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="strict")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_all_keyframes(
    project: Path, state: dict[str, Any], unit: str
) -> list[dict[str, str]]:
    path = projectctl.unit_paths(project, state, unit)["keyframes"]
    if not path.is_file():
        raise projectctl.CtlError("缺少 keyframes.csv")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def read_keyframes(
    project: Path, state: dict[str, Any], unit: str, batch: str
) -> list[dict[str, str]]:
    rows = read_all_keyframes(project, state, unit)
    selected = [row for row in rows if row.get("batch_id") == batch]
    if not selected:
        raise projectctl.CtlError(f"批次 {batch} 没有关键帧")
    return selected


def read_keyframe_plan(
    project: Path, state: dict[str, Any], unit: str
) -> list[dict[str, str]]:
    path = projectctl.unit_paths(project, state, unit)["keyframe_plan"]
    if not path.is_file():
        raise projectctl.CtlError("缺少 keyframe-plan.csv")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        expected = (
            "keyframe_id",
            "shot_id",
            "type",
            "batch_id",
            "target_path",
        )
        if tuple(reader.fieldnames or ()) != expected:
            raise projectctl.CtlError(
                "keyframe-plan.csv 列必须为：" + ",".join(expected)
            )
        return list(reader)


def format_keyframe_tasks(tasks: list[dict[str, str]]) -> str:
    lines = []
    for number, task in enumerate(tasks, start=1):
        lines.append(
            f"{number}. 关键帧 {task['keyframe_id']}｜"
            f"镜头 {task['shot_id']}｜类型 {task['type']}｜"
            f"目标文件 {task['target_path']}"
        )
    return "\n".join(lines)


def write_contact_sheets(
    project: Path,
    batch: str,
    context_id: str,
    images: list[Path],
    title: str,
) -> Path:
    output = (
        projectctl.handoff_root(project)
        / "拼版"
        / f"第{batch}批-上下文{context_id}"
    )
    if output.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        output = output.parent / f"{output.name}-{stamp}"
    output.mkdir(parents=True, exist_ok=True)
    sheets = []
    max_per_sheet = 9
    for number, offset in enumerate(range(0, len(images), max_per_sheet), start=1):
        selected = images[offset : offset + max_per_sheet]
        sheets.append(
            make_contact_sheet.make_sheet(
                selected,
                output / f"拼版-{number:03d}.png",
                f"{title} · {number}",
                offset + 1,
                512,
            )
        )
    manifest = {
        "schema_version": 1,
        "created_at": now_iso(),
        "project": str(project),
        "batch_id": batch,
        "context_id": context_id,
        "source_count": len(images),
        "max_per_sheet": max_per_sheet,
        "sheets": sheets,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return output


def handoff_payload(project: Path, state: dict[str, Any]) -> dict[str, Any]:
    action = projectctl.next_action(state, project)
    return {
        "project": str(project),
        "current_unit": state.get("active_unit"),
        "next": action,
        "instruction": "只读取项目状态、当前 handoff、拼版和必要原图；不要加载旧对话或全部历史图片。",
        "agent_entry": str(AGENT_ENTRY),
        "resume_prompt": "先读取 AGENTS.md、SKILL.md 和 handoff.json，只推进当前下一步。",
    }


def child_prompt(
    handoff: Path,
    tasks: list[dict[str, str]],
    depth: int,
    runner: Path,
) -> str:
    max_depth = 3
    target_count = len(tasks)
    return (
        "继续当前短剧项目。\n"
        f"先完整读取 Agent 通用入口：{AGENT_ENTRY}\n"
        f"并读取同一仓库的 SKILL.md：{AGENT_ENTRY.parent / 'SKILL.md'}\n"
        f"先读取交接文件：{handoff}\n"
        "只查看该交接目录中的拼版和 manifest，按编号打开必要原图；"
        "每张拼版计 1 张图像阅读，拼版和后续原图在本上下文合计不得超过 10 张。"
        "manifest 是文本，不占图像额度。\n"
        f"本上下文只制作以下 {target_count} 张指定关键帧，不得少做、多做或替换：\n"
        f"{format_keyframe_tasks(tasks)}\n"
        f"第 {target_count} 张完成后立即生成拼版、manifest 和 handoff。\n"
        "如果计划总数尚未完成且当前 9 张批次仍有容量，再调用：\n"
        f"python \"{runner}\" --project \"<项目>\" --batch \"<批次>\" "
        f"--context-id \"<新上下文编号>\" --execute --depth {depth}\n"
        f"其中 depth 不得超过 {max_depth}；计划总数完成或当前批次达到 9 张时必须停止并请求 Gate K 用户确认。\n"
        "不要跳过审核闸门，不要扩大成本，不要发布，不要生成预告片。"
    )


def next_context_ids(current: str, count: int) -> list[str]:
    match = re.search(r"(\d+)$", current)
    if match:
        number_text = match.group(1)
        width = len(number_text)
        start = int(number_text)
        prefix = current[: match.start()]
        return [f"{prefix}{start + offset:0{width}d}" for offset in range(1, count + 1)]
    return [f"{current}-next-{offset}" for offset in range(1, count + 1)]


def opening_prompt(
    project: Path,
    handoff: Path,
    context_id: str,
    tasks: list[dict[str, str]],
    *,
    parallel: bool,
) -> str:
    target_count = len(tasks)
    output_dir = projectctl.handoff_root(project) / "并行" / f"并行-{context_id}"
    isolation = (
        f"这是并行生成的独立上下文。只在 {output_dir} 写入本上下文产物，"
        "不要修改 state.json、keyframes.csv 或其他上下文目录。"
        if parallel
        else "这是顺序生成的新对话。只完成交接说明指定的剩余张数。"
    )
    return (
        "继续短剧关键帧任务。\n"
        f"先完整读取 Agent 通用入口：{AGENT_ENTRY}\n"
        f"并读取同一仓库的 SKILL.md：{AGENT_ENTRY.parent / 'SKILL.md'}\n"
        f"项目目录：{project}\n"
        f"当前上下文：{context_id}\n"
        f"交接文件：{handoff}\n"
        f"{isolation}\n"
        "先看交接目录的拼版和 manifest；每张拼版计 1 张图像阅读，"
        "拼版和后续原图合计不超过 10 张。manifest 是文本，不占图像额度。\n"
        f"本对话只制作以下 {target_count} 张指定关键帧，不得少做、多做或替换：\n"
        f"{format_keyframe_tasks(tasks)}\n"
        f"第 {target_count} 张完成后立即按交接流程停止。\n"
        "不要跨过 Gate K，不要扩大成本，不要发布，不要制作预告片。"
    )


def write_opening_prompts(
    project: Path,
    handoff: Path,
    context_id: str,
    mode: str,
    task_groups: list[list[dict[str, str]]],
) -> list[Path]:
    groups = task_groups[:1] if mode == "manual_sequential" else task_groups
    ids = next_context_ids(context_id, len(groups))
    if mode == "manual_sequential":
        paths = []
        for item, tasks in zip(ids, groups, strict=True):
            path = handoff.parent / "下一次对话开场白.txt"
            path.write_text(
                opening_prompt(project, handoff, item, tasks, parallel=False),
                encoding="utf-8",
            )
            paths.append(path)
        return paths

    paths = []
    for item, tasks in zip(ids, groups, strict=True):
        path = handoff.parent / f"开场白-{item}.txt"
        path.write_text(
            opening_prompt(project, handoff, item, tasks, parallel=True),
            encoding="utf-8",
        )
        paths.append(path)
    index = handoff.parent / "开场白清单.json"
    index.write_text(
        json.dumps(
            {
                "mode": mode,
                "context_ids": ids,
                "context_sizes": [len(tasks) for tasks in groups],
                "keyframe_tasks": [
                    [task["keyframe_id"] for task in tasks]
                    for tasks in groups
                ],
                "prompts": [str(path) for path in paths],
                "note": "并行上下文只写各自目录；全部完成后由主对话合并。",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return paths


def main() -> int:
    configure_stdio_utf8()
    parser = argparse.ArgumentParser(description="为短剧关键帧准备或启动隔离的 Agent 上下文")
    parser.add_argument("--project", required=True)
    parser.add_argument("--unit", help="EP01 或 SHORT；默认当前单元")
    parser.add_argument("--batch", required=True, help="当前 Gate K 批次")
    parser.add_argument("--context-id", required=True, help="当前对话上下文的编号")
    parser.add_argument("--image", action="append", default=[], help="需要纳入拼版的额外图片")
    parser.add_argument("--title", default="关键帧上下文")
    parser.add_argument("--depth", type=int, default=0)
    parser.add_argument(
        "--mode",
        choices=(
            "subagent",
            "background",
            "manual_sequential",
            "manual_parallel",
        ),
        help="覆盖当前作品单元中的 context_mode",
    )
    parser.add_argument("--execute", action="store_true", help="实际启动后台 Agent 会话")
    parser.add_argument(
        "--agent-command",
        help="后台 Agent CLI 可执行文件；默认使用 codex",
    )
    parser.add_argument(
        "--agent-arg",
        action="append",
        help=(
            "后台 Agent 的一个参数，可重复；支持 {project}、{prompt}、"
            "{prompt_file} 占位符。未指定时使用 Codex 默认参数"
        ),
    )
    parser.add_argument("--codex", help=argparse.SUPPRESS)
    args = parser.parse_args()

    project, state = projectctl.load_project(args.project)
    unit = projectctl.resolve_unit(state, args.unit)
    if unit is None:
        raise projectctl.CtlError("项目没有当前作品单元")
    decisions = state["units"][unit]["decisions"]
    mode = args.mode or decisions.get("context_mode", "")
    if decisions.get("context_mode_confirmed") is not True:
        raise projectctl.CtlError("用户尚未确认关键帧制作途径")
    if mode not in {
        "subagent",
        "background",
        "manual_sequential",
        "manual_parallel",
    }:
        raise projectctl.CtlError("尚未确认 context_mode")
    if mode == "subagent":
        raise projectctl.CtlError(
            "subagent 模式请使用 scripts/keyframe_agents.py prepare / status / collect；"
            "context_runner.py 仅保留为旧模式兼容"
        )
    try:
        plan_total = int(state["units"][unit].get("keyframe_plan_total", 0))
    except (KeyError, TypeError, ValueError):
        plan_total = 0
    if plan_total <= 0:
        raise projectctl.CtlError("尚未记录计划关键帧总数")
    all_rows = read_all_keyframes(project, state, unit)
    plan_rows = read_keyframe_plan(project, state, unit)
    if len(plan_rows) != plan_total:
        raise projectctl.CtlError(
            f"keyframe-plan.csv 有 {len(plan_rows)} 行，计划总数为 {plan_total}"
        )
    generated_total = len(all_rows)
    if generated_total > plan_total:
        raise projectctl.CtlError(
            f"已生成 {generated_total} 张关键帧，超过计划总数 {plan_total}"
        )
    rows = read_keyframes(project, state, unit, args.batch)
    current = [row for row in rows if row.get("context_id") == args.context_id]
    if not current:
        raise projectctl.CtlError(f"上下文 {args.context_id} 没有关键帧")
    if len(current) > 3:
        raise projectctl.CtlError(
            f"上下文 {args.context_id} 已生成 {len(current)} 张关键帧，超过硬上限 3"
        )
    if len(current) < 3:
        current_ids = [row.get("keyframe_id", "") for row in current]
        all_ids = [row.get("keyframe_id", "") for row in all_rows]
        is_last_context = (
            len(all_ids) >= len(current_ids)
            and all_ids[-len(current_ids) :] == current_ids
        )
        if generated_total != plan_total or not is_last_context:
            raise projectctl.CtlError(
                f"上下文 {args.context_id} 只有 {len(current)} 张且不是计划最后一批；"
                "非最后上下文必须完成 3 张"
            )
    images: list[Path] = []
    seen: set[Path] = set()
    continuity_images = [row.get("path", "") for row in rows]
    for raw in [*args.image, *continuity_images]:
        candidate = (project / raw).resolve()
        try:
            candidate.relative_to(project)
        except ValueError as exc:
            raise projectctl.CtlError(f"拼版图片必须位于项目内：{raw}") from exc
        if not candidate.is_file():
            raise projectctl.CtlError(f"拼版图片不存在：{raw}")
        if candidate not in seen:
            seen.add(candidate)
            images.append(candidate)

    handoff_dir = write_contact_sheets(
        project, args.batch, args.context_id, images, args.title
    )
    handoff_path = handoff_dir / "handoff.json"
    handoff_path.write_text(
        json.dumps(handoff_payload(project, state), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if len(rows) >= 9 or generated_total >= plan_total:
        if len(rows) >= 9:
            message = "当前批次已满 9 张，请用户确认 Gate K；本轮不自动启动新会话。"
        else:
            message = "计划关键帧总数已完成，请用户确认最后一批 Gate K；本轮不自动启动新会话。"
        print(
            json.dumps(
                {
                    "status": "waiting_for_gate_k",
                    "handoff": str(handoff_path),
                    "manifest": str(handoff_dir / "manifest.json"),
                    "message": message,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    next_capacity = min(9 - len(rows), plan_total - generated_total)
    context_sizes = []
    remaining = next_capacity
    while remaining > 0:
        size = min(3, remaining)
        context_sizes.append(size)
        remaining -= size
    generated_ids = {row.get("keyframe_id", "") for row in all_rows}
    remaining_tasks = [
        task
        for task in plan_rows
        if task.get("batch_id") == args.batch
        and task.get("keyframe_id", "") not in generated_ids
    ]
    required_tasks = sum(context_sizes)
    if len(remaining_tasks) < required_tasks:
        raise projectctl.CtlError(
            f"批次 {args.batch} 只剩 {len(remaining_tasks)} 个计划任务，"
            f"无法安排 {required_tasks} 张关键帧"
        )
    task_groups = []
    offset = 0
    for size in context_sizes:
        task_groups.append(remaining_tasks[offset : offset + size])
        offset += size
    if mode != "background":
        prompts = write_opening_prompts(
            project, handoff_path, args.context_id, mode, task_groups
        )
        print(
            json.dumps(
                {
                    "status": mode,
                    "handoff": str(handoff_path),
                    "prompts": [str(path) for path in prompts],
                    "message": (
                        "已生成下一次顺序开场白。"
                        if mode == "manual_sequential"
                        else "已生成当前 Gate K 批次剩余并行开场白。"
                    ),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.depth >= 3:
        print(
            json.dumps(
                {
                    "status": "depth_limit",
                    "handoff": str(handoff_path),
                    "message": "已达到 3 个自动上下文上限，停止继续接力。",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    agent_command = args.agent_command or args.codex or "codex"
    executable = shutil.which(agent_command)
    if not executable:
        raise projectctl.CtlError(f"找不到后台 Agent CLI：{agent_command}")
    target_tasks = task_groups[0]
    target_count = len(target_tasks)
    prompt = child_prompt(
        handoff_path,
        target_tasks,
        args.depth + 1,
        Path(__file__).resolve(),
    )
    prompt_path = handoff_dir / "后台任务提示词.txt"
    prompt_path.write_text(prompt + "\n", encoding="utf-8")
    command_args = args.agent_arg or [
        "exec",
        "--skip-git-repo-check",
        "-C",
        "{project}",
        "-s",
        "workspace-write",
        "--json",
        "{prompt}",
    ]
    has_prompt_placeholder = any(
        "{prompt}" in item or "{prompt_file}" in item for item in command_args
    )
    formatted_args = [
        item.format(
            project=str(project),
            prompt=prompt,
            prompt_file=str(prompt_path),
        )
        for item in command_args
    ]
    if not has_prompt_placeholder:
        formatted_args.append(prompt)
    command = [executable, *formatted_args]
    record = {
        "created_at": now_iso(),
        "project": str(project),
        "batch_id": args.batch,
        "context_id": args.context_id,
        "depth": args.depth + 1,
        "mode": mode,
        "target_count": target_count,
        "keyframe_ids": [task["keyframe_id"] for task in target_tasks],
        "handoff": str(handoff_path),
        "manifest": str(handoff_dir / "manifest.json"),
        "prompt_file": str(prompt_path),
        "agent_command": agent_command,
        "command": command,
        "execute": args.execute,
    }
    if not args.execute:
        print(json.dumps(record, ensure_ascii=False, indent=2))
        print("\n未启动新会话。确认计划和费用后加 --execute。", file=sys.stderr)
        return 0

    log_path = handoff_dir / "上下文运行日志.log"
    with log_path.open("a", encoding="utf-8") as log:
        flags = 0
        if os.name == "nt":
            flags = (
                subprocess.CREATE_NEW_PROCESS_GROUP
                | subprocess.DETACHED_PROCESS
                | subprocess.CREATE_NO_WINDOW
            )
        process = subprocess.Popen(
            command,
            cwd=project,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
            close_fds=True,
        )
    record["pid"] = process.pid
    record["log"] = str(log_path)
    (handoff_dir / "启动记录.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (projectctl.CtlError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        raise SystemExit(2)
