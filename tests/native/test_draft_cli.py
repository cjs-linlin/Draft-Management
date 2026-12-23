"""Pure mock CLI checks for build/cli_draftbox.py using isolated temp storage."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

PROJECT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT / "build" / "cli_draftbox.py"
sys.path.insert(0, str(PROJECT / "src" / "native"))
from storage import Storage


def png_bytes(width=32, height=24, color=(200, 80, 60)):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))
    raw = b"".join(b"\x00" + bytes(color) * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


class DraftCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="draft-cli-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.bound = self.root / "bound"
        self.bound.mkdir()
        store = Storage(self.data)
        store.bind(self.bound)
        state = store.state
        state["categories"][0]["pages"][0]["text"] = [
            {"id": "text-1", "text": "人工已有文字，不得覆盖", "created": 1}]
        store.save(state)
        store.sync()
        store.close()
        self.manual = self.bound / "草稿箱文件" / "01-小标题 1" / "人工便签.txt"
        self.manual.write_text("保留人工文件", encoding="utf-8")

    def run_cli(self, *args):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        return subprocess.run([sys.executable, str(SCRIPT), "--data-dir", str(self.data), *args],
                              capture_output=True, text=True, encoding="utf-8", env=env)

    def write_image(self, name="gen.png", data=None):
        path = self.root / name
        path.write_bytes(data if data is not None else png_bytes())
        return path

    def test_list_shows_categories_and_pages(self):
        result = self.run_cli("--list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[01] 小标题 1", result.stdout)
        self.assertIn("保存目录：" + str(self.bound), result.stdout)
        self.assertIn("第 1 页：文字 1 条，素材 0 个", result.stdout)
        self.assertIn("第 3 页", result.stdout)

    def test_add_image_creates_card_and_mirrors_file_without_touching_manual_data(self):
        image = self.write_image("生成图.png")
        result = self.run_cli("--add-image", "--category", "小标题 1",
                              "--page", "1", "--file", str(image))
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["title"], "AI 生图 1")
        self.assertEqual(payload["category"], "小标题 1")
        self.assertEqual(payload["page"], 1)
        self.assertEqual((payload["width"], payload["height"]), (32, 24))
        self.assertEqual(payload["mime_type"], "image/png")
        mirrored = Path(payload["mirrored_path"])
        self.assertEqual(mirrored, (self.bound / "草稿箱文件" / "01-小标题 1"
                                    / "第1页" / "素材" / "01-AI 生图 1.png").resolve())
        self.assertEqual(mirrored.read_bytes(), image.read_bytes())
        # Database and disk agree; existing text and unowned manual files survive.
        store = Storage(self.data)
        self.addCleanup(store.close)
        page = store.state["categories"][0]["pages"][0]
        card = page["media"][-1]
        self.assertEqual(card["id"], payload["media_id"])
        self.assertEqual(card["title"], "AI 生图 1")
        self.assertEqual(card["kind"], "image")
        self.assertEqual(card["width"], 32)
        self.assertEqual(card["height"], 24)
        self.assertEqual(store.revision, payload["revision"])
        text_file = mirrored.parent.parent / "文字.txt"
        self.assertIn("人工已有文字，不得覆盖", text_file.read_text(encoding="utf-8-sig"))
        self.assertEqual(self.manual.read_text(encoding="utf-8"), "保留人工文件")
        # Second image uses the next title and index; page 1 asset list reflects both.
        second = self.run_cli("--add-image", "--category", "01-小标题 1",
                              "--page", "第1页", "--file", str(self.write_image("second.png", png_bytes(48, 30, (20, 90, 180)))))
        self.assertEqual(second.returncode, 0, second.stderr)
        second_payload = json.loads(second.stdout)
        self.assertEqual(second_payload["title"], "AI 生图 2")
        self.assertTrue(Path(second_payload["mirrored_path"]).is_file())
        self.assertEqual(Path(second_payload["mirrored_path"]).name, "02-AI 生图 2.png")
        self.assertEqual(self.manual.read_text(encoding="utf-8"), "保留人工文件")

    def test_existing_manual_file_with_same_name_blocks_without_overwrite(self):
        first = self.run_cli("--add-image", "--category", "小标题 1",
                             "--page", "1", "--file", str(self.write_image()))
        self.assertEqual(first.returncode, 0, first.stderr)
        assets = self.bound / "草稿箱文件" / "01-小标题 1" / "第1页" / "素材"
        collision = assets / "02-AI 生图 2.png"
        collision.write_bytes(b"manual-content")
        result = self.run_cli("--add-image", "--category", "小标题 1",
                              "--page", "1", "--file", str(self.write_image("next.png")))
        self.assertEqual(result.returncode, 2)
        self.assertIn("目标素材文件已存在", result.stderr)
        self.assertEqual(collision.read_bytes(), b"manual-content")
        store = Storage(self.data)
        self.addCleanup(store.close)
        self.assertEqual(len(store.state["categories"][0]["pages"][0]["media"]), 1)

    def test_invalid_inputs_report_errors_and_missing_app_lock_refuses_write(self):
        bad = self.run_cli("--add-image", "--category", "不存在",
                           "--page", "1", "--file", str(self.write_image()))
        self.assertEqual(bad.returncode, 2)
        self.assertIn("未找到分类", bad.stderr)
        not_image = self.write_image("fake.png", b"not an image")
        bad_image = self.run_cli("--add-image", "--category", "小标题 1",
                                 "--page", "1", "--file", str(not_image))
        self.assertEqual(bad_image.returncode, 2)
        self.assertIn("不支持的图片格式", bad_image.stderr)
        bad_page = self.run_cli("--add-image", "--category", "小标题 1",
                                "--page", "99", "--file", str(self.write_image("ok.png")))
        self.assertEqual(bad_page.returncode, 2)
        self.assertIn("超出范围", bad_page.stderr)
        if os.name == "nt":
            import msvcrt
            lock = self.data / "instance.lock"
            with lock.open("a+b") as stream:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                try:
                    blocked = self.run_cli("--add-image", "--category", "小标题 1",
                                           "--page", "1", "--file", str(self.write_image("locked.png")))
                finally:
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            self.assertEqual(blocked.returncode, 2)
            self.assertIn("草稿箱正在运行", blocked.stderr)
            store = Storage(self.data)
            self.addCleanup(store.close)
            self.assertEqual(len(store.state["categories"][0]["pages"][0]["media"]), 0)


if __name__ == "__main__":
    unittest.main()
