"""Fix the DraftBox bound data directory under this project (read-only migration).

Copies every file from the current bound directory to the project-local
`草稿箱数据` folder, verifies hashes and file counts, then rebinds the native
store to the new path using Storage's own binding API. The original directory
is left untouched as a backup. Requires the DraftBox window to be closed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src" / "native"))
DEFAULT_TARGET = PROJECT / "草稿箱数据"


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def tree(root: Path) -> dict[str, str]:
    return {str(path.relative_to(root)).replace("\\", "/"): digest(path)
            for path in sorted(root.rglob("*")) if path.is_file()}


def current_binding(data_dir: Path):
    db = data_dir / "draftbox.sqlite3"
    if not db.is_file():
        raise SystemExit(f"未找到原生数据库：{db}")
    connection = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        row = connection.execute("SELECT value FROM kv WHERE key='binding'").fetchone()
    finally:
        connection.close()
    return json.loads(row[0]) if row and row[0] else None


def instance_running(data_dir: Path) -> bool:
    # The app holds an OS lock on instance.lock; opening it for append tells us.
    lock = data_dir / "instance.lock"
    if not lock.exists():
        return False
    try:
        import msvcrt
        with lock.open("a+b") as stream:
            stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return True
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        return False
    except OSError:
        return True


def copy_readonly(source: Path, target: Path) -> tuple[int, dict[str, str]]:
    if not source.is_dir():
        raise SystemExit(f"源目录不存在：{source}")
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise SystemExit(f"目标目录非空，已停止（不会覆盖）：{target}")
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        destination = target / relative
        if path.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
        elif path.is_file():
            destination.parent.mkdir(parents=True, exist_ok=True)
            # Copy bytes only; never write to the source directory.
            with path.open("rb") as reader, destination.open("wb") as writer:
                shutil.copyfileobj(reader, writer)
            source_info = path.stat()
            destination.touch()
            destination.chmod(source_info.st_mode & 0o777)
    expected = tree(source)
    actual = tree(target)
    if expected != actual:
        raise SystemExit("校验失败：新目录文件清单或哈希与旧目录不一致，未改绑定。")
    return len(actual), actual


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path,
                        default=Path(__import__("os").environ["LOCALAPPDATA"]) / "DraftBoxDesktop" / "Native")
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    args = parser.parse_args()
    data_dir = args.data_dir
    if instance_running(data_dir):
        raise SystemExit("草稿箱正在运行，请先正常关闭窗口后再执行。")
    binding = current_binding(data_dir)
    if not binding:
        raise SystemExit("当前没有绑定目录。")
    source = Path(binding["path"]).resolve()
    target = args.target.resolve()
    if source == target:
        print("绑定已指向目标目录，无需迁移。")
        return
    count, _ = copy_readonly(source, target)
    from storage import Storage  # imported after copy so no DB handle outlives the lock check
    store = Storage(data_dir)
    try:
        if store.binding != binding:
            raise SystemExit("绑定在迁移期间被修改，已停止。")
        store.bind(target, expected_root_id=binding["rootId"])
        result = store.sync()
    finally:
        store.close()
    print(f"已复制 {count} 个文件并校验一致。")
    print(f"绑定已更新：{str(source)} -> {result['root']}")
    print("旧目录保留未删除。")


if __name__ == "__main__":
    main()
