"""Lightweight DraftBox CLI for listing drafts and ingesting generated images.

Standard library only. Uses the normal Storage.create_generated path and mirrors
through Storage.sync() into the bound 草稿箱数据 folder. Refuses to write while
the DraftBox window is running so an in-memory UI state cannot overwrite it.

Examples:
    python build/cli_draftbox.py --list
    python build/cli_draftbox.py --add-image --category "小标题 1" --page 1 --file out.png
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import struct
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src" / "native"))
from storage import DISK_ROOT, Storage, StorageError, ValidationError, safe_name

MAX_INPUT_BYTES = 512 * 1024 * 1024


class CliError(RuntimeError):
    pass


def default_data_dir() -> Path:
    return (Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
            / "DraftBoxDesktop" / "Native")


def instance_running(data_dir: Path) -> bool:
    """True when the running DraftBox app holds the OS lock on instance.lock."""
    lock = data_dir / "instance.lock"
    if not lock.exists():
        return False
    try:
        import msvcrt
    except ImportError:
        return False
    try:
        with lock.open("a+b") as stream:
            stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return True
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        return False
    except OSError:
        return True


def read_storage_readonly(data_dir: Path):
    db = data_dir / "draftbox.sqlite3"
    if not db.is_file():
        raise CliError(f"未找到草稿箱数据库：{db}")
    connection = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        values = dict(connection.execute("SELECT key, value FROM kv"))
    finally:
        connection.close()
    if "state" not in values:
        raise CliError("草稿箱数据库尚未初始化状态。")
    try:
        state = json.loads(values["state"])
        revision = json.loads(values.get("revision", "0"))
        binding = json.loads(values.get("binding", "null"))
    except ValueError as exc:
        raise CliError("草稿箱数据库内容无效。") from exc
    return state, revision, binding


def list_drafts(data_dir: Path) -> int:
    state, revision, binding = read_storage_readonly(data_dir)
    print(f"数据目录：{data_dir}")
    if binding:
        print(f"保存目录：{binding.get('path', '')}")
    print(f"修订号：{revision}")
    categories = state.get("categories", [])
    if not categories:
        print("（暂无分类）")
        return 0
    for ci, category in enumerate(categories, 1):
        pages = category.get("pages", [])
        active = category.get("activePage")
        print(f"[{ci:02d}] {category.get('name', '')}（{len(pages)} 页）")
        for pi, page in enumerate(pages, 1):
            mark = "（当前页）" if page.get("id") == active else ""
            print(f"  第 {pi} 页：文字 {len(page.get('text', []))} 条，"
                  f"素材 {len(page.get('media', []))} 个{mark}")
    return 0


def resolve_category(state, value: str):
    categories = state.get("categories", [])
    text = (value or "").strip()
    if not text:
        raise CliError("请通过 --category 指定分类名称。")
    exact = [(i, c) for i, c in enumerate(categories) if c.get("name") == text]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise CliError(f"存在多个同名分类「{text}」，无法确定目标。")
    folded = [(i, c) for i, c in enumerate(categories)
              if str(c.get("name", "")).casefold() == text.casefold()]
    if len(folded) == 1:
        return folded[0]
    prefixed = [(i, c) for i, c in enumerate(categories)
                if f"{i + 1:02d}-{safe_name(c.get('name', ''))}".casefold() == text.casefold()]
    if len(prefixed) == 1:
        return prefixed[0]
    names = "、".join(f"「{c.get('name', '')}」" for c in categories) or "（无）"
    raise CliError(f"未找到分类「{text}」。当前分类：{names}")


def resolve_page(category, value: str):
    pages = category.get("pages", [])
    text = (value or "").strip()
    match = re.fullmatch(r"第?\s*([1-9][0-9]*)\s*页?", text)
    if match:
        number = int(match.group(1))
        if 1 <= number <= len(pages):
            return number - 1, pages[number - 1]
        raise CliError(f"分类「{category.get('name', '')}」共有 {len(pages)} 页，"
                       f"页码 {number} 超出范围。")
    for index, page in enumerate(pages):
        if page.get("id") == text:
            return index, page
    raise CliError(f"无效页码「{text}」，请使用 1 到 {len(pages)} 的页码。")


def image_metadata(data: bytes):
    """Return (mime_type, extension, width, height) using stdlib parsing only."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(data) >= 24 and data[12:16] == b"IHDR":
            width, height = struct.unpack(">II", data[16:24])
            if width and height:
                return "image/png", "png", width, height
        raise CliError("PNG 文件头损坏，无法读取尺寸。")
    if data[:3] == b"\xff\xd8\xff":
        index = 2
        sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
               0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
        while index + 4 <= len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            index += 2
            if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
                continue
            if marker == 0xDA:
                break
            if index + 2 > len(data):
                break
            length = int.from_bytes(data[index:index + 2], "big")
            if length < 2:
                break
            if marker in sof and index + 7 <= len(data):
                height = int.from_bytes(data[index + 3:index + 5], "big")
                width = int.from_bytes(data[index + 5:index + 7], "big")
                if width and height:
                    return "image/jpeg", "jpg", width, height
            index += length
        raise CliError("JPEG 文件头损坏，无法读取尺寸。")
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        width, height = struct.unpack("<HH", data[6:10])
        if width and height:
            return "image/gif", "gif", width, height
    if data[:2] == b"BM" and len(data) >= 26:
        width = struct.unpack("<i", data[18:22])[0]
        height = struct.unpack("<i", data[22:26])[0]
        if width > 0 and height != 0:
            return "image/bmp", "bmp", width, abs(height)
    raise CliError("不支持的图片格式（支持 PNG / JPEG / GIF / BMP）。")


def add_image(data_dir: Path, category_name: str, page_arg: str, file_path: Path) -> int:
    if instance_running(data_dir):
        raise CliError("草稿箱正在运行。请先正常关闭草稿箱窗口再入库，"
                       "以免未保存的界面状态覆盖数据库。")
    source = Path(file_path).expanduser()
    if not source.is_file():
        raise CliError(f"图片文件不存在：{source}")
    size = source.stat().st_size
    if size <= 0:
        raise CliError("图片文件为空。")
    if size > MAX_INPUT_BYTES:
        raise CliError("图片文件过大。")
    data = source.read_bytes()
    mime_type, extension, width, height = image_metadata(data)

    store = None
    try:
        store = Storage(data_dir)
        state = store.state
        category_index, category = resolve_category(state, category_name)
        page_index, page = resolve_page(category, page_arg)
        binding = store.binding
        if not binding:
            raise CliError("草稿箱尚未绑定保存目录，无法同步到草稿箱数据。")
        root = Path(binding["path"]) / DISK_ROOT
        if not root.is_dir():
            raise CliError(f"绑定保存目录不可用：{root}")
        # Flush/verify the mirror first; failures abort before any database write.
        store.sync()

        number = 1
        existing_titles = {card.get("title") for card in page.get("media", [])}
        while f"AI 生图 {number}" in existing_titles:
            number += 1
        title = f"AI 生图 {number}"
        category_rel = f"{category_index + 1:02d}-" + safe_name(category["name"])
        base_rel = category_rel + f"/第{page_index + 1}页"
        filename = (f"{len(page.get('media', [])) + 1:02d}-"
                    + safe_name(title)[:82] + "." + safe_name(extension)[:16])
        target = root / Path(base_rel) / "素材" / filename
        if target.exists():
            raise CliError(f"目标素材文件已存在，未覆盖、未入库：{target}")

        result = store.create_generated(
            category["id"], page["id"], data,
            {"mime_type": mime_type, "extension": extension,
             "width": width, "height": height})
        try:
            store.sync()
        except Exception as exc:
            raise CliError(
                f"数据库已入库（media_id={result.get('media_id')}，revision={result.get('revision')}），"
                f"但磁盘同步失败：{exc}。请检查绑定目录后重新打开草稿箱同步。") from exc
        if not target.is_file():
            raise CliError(f"同步后未找到镜像文件：{target}")
        if hashlib.sha256(target.read_bytes()).hexdigest() != hashlib.sha256(data).hexdigest():
            raise CliError(f"镜像文件哈希与入库数据不一致：{target}")

        output = {
            "ok": True,
            "action": "add-image",
            "media_id": result.get("media_id"),
            "title": title,
            "category": category["name"],
            "page": page_index + 1,
            "revision": store.revision,
            "mime_type": mime_type,
            "width": width,
            "height": height,
            "bytes": len(data),
            "source_file": str(source.resolve()),
            "mirrored_path": str(target.resolve()),
            "data_dir": str(store.data_dir),
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    finally:
        if store is not None:
            store.close()


def build_parser():
    parser = argparse.ArgumentParser(description="草稿箱轻量 CLI：列分类页面、图片正规入库")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir(),
                        help="草稿箱应用数据目录（默认 %%LOCALAPPDATA%%\\DraftBoxDesktop\\Native）")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true", help="列出所有分类与页码")
    mode.add_argument("--add-image", action="store_true", help="将图片正规入库并同步到绑定目录")
    parser.add_argument("--category", help="分类名称（--add-image 必填）")
    parser.add_argument("--page", help="页码，从 1 开始（--add-image 必填）")
    parser.add_argument("--file", type=Path, help="待入库图片路径（--add-image 必填）")
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir).expanduser()
    try:
        if args.list:
            return list_drafts(data_dir)
        missing = [flag for flag, value in (("--category", args.category),
                                            ("--page", args.page),
                                            ("--file", args.file)) if value in (None, "")]
        if missing:
            parser.error("--add-image 需要同时提供 " + "、".join(missing))
        return add_image(data_dir, args.category, args.page, args.file)
    except (CliError, StorageError, ValidationError, OSError) as exc:
        print("错误：" + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
