#!/usr/bin/env python3
"""Create compact, labeled contact sheets for context handoffs."""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


def configure_stdio_utf8() -> None:
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="strict")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\msyhbd.ttc"),
        Path(r"C:\Windows\Fonts\arial.ttf"),
    )
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def target_directory(raw: str, overwrite: bool) -> Path:
    requested = Path(raw).expanduser().resolve()
    if not requested.exists():
        return requested
    if overwrite:
        return requested
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return requested.parent / f"{requested.name}-{stamp}"


def load_image(path: Path, tile_size: int) -> tuple[Image.Image, int, int]:
    with Image.open(path) as source:
        source.load()
        original_size = source.size
        image = ImageOps.exif_transpose(source).convert("RGB")
    image.thumbnail((tile_size, tile_size), Image.Resampling.LANCZOS)
    return image, original_size[0], original_size[1]


def make_sheet(
    paths: list[Path],
    output: Path,
    title: str,
    start_index: int,
    tile_size: int,
) -> dict[str, object]:
    columns = 3
    label_height = 56
    gap = 14
    rows = math.ceil(len(paths) / columns)
    width = columns * tile_size + (columns + 1) * gap
    title_offset = 38
    height = title_offset + rows * (tile_size + label_height) + (rows + 1) * gap
    canvas = Image.new("RGB", (width, height), (22, 22, 22))
    draw = ImageDraw.Draw(canvas)
    title_font = load_font(22)
    label_font = load_font(15)
    draw.text((gap, 8), title, fill=(255, 255, 255), font=title_font)

    items: list[dict[str, object]] = []
    top_offset = title_offset
    for offset, source in enumerate(paths):
        row, column = divmod(offset, columns)
        x = gap + column * (tile_size + gap)
        y = top_offset + gap + row * (tile_size + label_height + gap)
        image, source_width, source_height = load_image(source, tile_size)
        left = x + (tile_size - image.width) // 2
        top = y + (tile_size - image.height) // 2
        canvas.paste(image, (left, top))
        number = start_index + offset
        label = f"{number:03d}  {source.name}"
        draw.text((x, y + tile_size + 7), label, fill=(235, 235, 235), font=label_font)
        items.append(
            {
                "index": number,
                "label": label,
                "source": str(source),
                "source_width": source_width,
                "source_height": source_height,
            }
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, format="PNG", optimize=True)
    return {
        "path": str(output),
        "width": width,
        "height": height,
        "items": items,
    }


def main() -> int:
    configure_stdio_utf8()
    parser = argparse.ArgumentParser(
        description="把已有图片合成为带编号的拼版，供新对话低成本恢复视觉上下文。"
    )
    parser.add_argument("images", nargs="+")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--title", default="项目视觉上下文")
    parser.add_argument("--max-per-sheet", type=int, default=9)
    parser.add_argument("--tile-size", type=int, default=512)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    if not 1 <= args.max_per_sheet <= 9:
        parser.error("--max-per-sheet 必须在 1—9 之间")
    if args.tile_size < 128:
        parser.error("--tile-size 不能小于 128")

    paths = [Path(value).expanduser().resolve() for value in args.images]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        print("缺失图片：\n" + "\n".join(missing), file=sys.stderr)
        return 2

    output_dir = target_directory(args.output_dir, args.overwrite)
    output_dir.mkdir(parents=True, exist_ok=True)
    sheets = []
    for batch_number, offset in enumerate(
        range(0, len(paths), args.max_per_sheet), start=1
    ):
        batch = paths[offset : offset + args.max_per_sheet]
        output = output_dir / f"拼版-{batch_number:03d}.png"
        sheets.append(
            make_sheet(
                batch,
                output,
                f"{args.title} · {batch_number}",
                offset + 1,
                args.tile_size,
            )
        )

    manifest = {
        "schema_version": 1,
        "created_at": now_iso(),
        "title": args.title,
        "source_count": len(paths),
        "max_per_sheet": args.max_per_sheet,
        "sheets": sheets,
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(output_dir)
    for sheet in sheets:
        print(sheet["path"])
    print(manifest_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
