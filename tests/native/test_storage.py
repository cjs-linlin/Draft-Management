"""Synthetic-only native storage checks; no desktop or real draft access."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "native"))
import storage
from storage import AI_INDEX, DISK_MANIFEST, DISK_ROOT, Storage, StorageError, ValidationError


def fixture():
    blobs = {"m-image": b"synthetic-image\x00\xff", "m-video": b"synthetic-video\x00\xfe", "m-empty": b""}
    def media(key, kind, ext):
        return {"id": key, "kind": kind, "name": "原始." + ext, "title": "素材 " + key,
                "ext": ext, "type": {"image": "image/png", "video": "video/mp4", "document": "application/pdf"}[kind],
                "size": len(blobs[key]), "created": 1234567890}
    state = {"version": 1, "activeCategory": "c-two", "categories": [
        {"id": "c-one", "name": "中文分类", "activePage": "p-two", "pages": [
            {"id": "p-one", "text": [{"id": "t-one", "text": "保留\n\n卡片内空行", "created": 123},
                                         {"id": "t-two", "text": "第二卡", "created": 456}],
             "media": [media("m-image", "image", "png"), media("m-video", "video", "mp4")]},
            {"id": "p-two", "text": [], "media": []}]},
        {"id": "c-two", "name": "CON", "activePage": "p-three", "pages": [
            {"id": "p-three", "text": [], "media": [media("m-empty", "document", "pdf")]}]}]}
    return state, blobs


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="storage-", dir=Path(__file__).parent)
        self.root = Path(self.temp.name)
        self.store = Storage(self.root / "db")
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda: self.store.close())

    def seed(self):
        state, blobs = fixture()
        self.store.save(state, blobs)
        return state, blobs

    def bind(self):
        target = self.root / "mirror"
        target.mkdir()
        self.store.bind(target)
        return target / DISK_ROOT

    def test_complete_state_persists_and_snapshot_is_independent(self):
        state, blobs = self.seed()
        old = self.store.state
        old["categories"][0]["pages"][0]["text"][0]["text"] = "not saved"
        self.assertEqual(self.store.state, state)
        description = self.store.describe()
        self.store.close()
        self.store = Storage(self.root / "db")
        self.assertEqual(self.store.state, state)
        self.assertEqual(self.store.describe(), description)
        for key, value in blobs.items():
            self.assertEqual(self.store.asset_path(key).read_bytes(), value)
        self.assertEqual(description["state_sha256"], hashlib.sha256(json.dumps(
            state, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest())

    def test_materialized_extension_and_content_addressed_dedup(self):
        state, blobs = self.seed()
        card = state["categories"][0]["pages"][0]["media"][0]
        path = self.store.materialize_asset(card)
        self.assertEqual(path.suffix, ".png")
        self.assertEqual(path.read_bytes(), blobs[card["id"]])
        duplicate = deepcopy(card)
        duplicate["id"] = "m-duplicate"
        state["categories"][0]["pages"][0]["media"].append(duplicate)
        self.store.save(state, {duplicate["id"]: blobs[card["id"]]})
        self.assertEqual(self.store.asset_path(card["id"]), self.store.asset_path(duplicate["id"]))

    def test_failed_asset_or_database_commit_preserves_previous_revision(self):
        state, _ = self.seed()
        before = self.store.describe()
        state["categories"][0]["pages"][0]["media"][0]["size"] = 500
        with self.assertRaises(ValidationError):
            self.store.save(state, {"m-image": b"short"})
        self.assertEqual(before, self.store.describe())
        state, _ = fixture()
        state["categories"][0]["pages"][0]["text"][0]["text"] = "transaction fails"
        original = self.store._put
        def fail_revision(key, value):
            if key == "revision":
                raise OSError("synthetic database failure")
            original(key, value)
        with patch.object(self.store, "_put", side_effect=fail_revision):
            with self.assertRaises(OSError):
                self.store.save(state)
        self.assertEqual(before, self.store.describe())
        self.store.close()
        self.store = Storage(self.root / "db")
        self.assertEqual(before, self.store.describe())

    def test_replacement_keeps_previous_asset_bytes(self):
        state, _ = self.seed()
        old = self.store.asset_path("m-image")
        old_bytes = old.read_bytes()
        new = b"replacement-data"
        state["categories"][0]["pages"][0]["media"][0]["size"] = len(new)
        self.store.save(state, {"m-image": new})
        self.assertEqual(old.read_bytes(), old_bytes)
        self.assertEqual(self.store.asset_path("m-image").read_bytes(), new)

    def test_corrupted_asset_refused_by_save_describe_export(self):
        state, _ = self.seed()
        path = self.store.asset_path("m-image")
        path.write_bytes(b"X" * path.stat().st_size)
        for function in (lambda: self.store.save(state), self.store.describe,
                         lambda: self.store.export_backup(self.root / "bad.zip")):
            with self.assertRaises(StorageError):
                function()
        self.assertFalse((self.root / "bad.zip").exists())

    def test_bind_requires_identity_and_protects_initial_state(self):
        self.seed()
        root = self.bind()
        self.store.sync()
        identity = self.store.binding["rootId"]
        other = Storage(self.root / "second-db")
        self.addCleanup(other.close)
        with self.assertRaises(StorageError):
            other.bind(root.parent)
        with self.assertRaises(StorageError):
            other.bind(root.parent, expected_root_id=identity)
        self.assertIsNone(other.binding)
        self.assertTrue((root / AI_INDEX).exists())

    def test_unknown_files_case_collision_and_manifest_attack_are_not_overwritten(self):
        self.seed()
        root = self.bind()
        path = root / AI_INDEX.upper()
        path.write_bytes(b"external user file")
        with self.assertRaises(StorageError):
            self.store.sync()
        self.assertEqual(path.read_bytes(), b"external user file")
        path.unlink()
        manifest_path = root / DISK_MANIFEST
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"] = ["../outside.txt"]
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(ValidationError):
            self.store.sync()

    def test_unknown_directory_is_not_adopted(self):
        self.seed()
        root = self.bind()
        foreign = root / "01-中文分类"
        foreign.mkdir()
        (foreign / "私有.txt").write_text("keep", encoding="utf-8")
        with self.assertRaises(StorageError):
            self.store.page_directory("c-one", "p-one")
        with self.assertRaises(StorageError):
            self.store.sync()
        self.assertEqual((foreign / "私有.txt").read_text(encoding="utf-8"), "keep")

    def test_mirror_compatibility_and_fast_current_page(self):
        state, blobs = self.seed()
        root = self.bind()
        current = self.store.page_directory("c-one", "p-one")
        self.assertEqual(current, root / "01-中文分类" / "第1页")
        self.assertFalse((current / "文字.txt").exists())
        with self.assertRaises(ValidationError):
            self.store.page_directory("c-two", "p-one")
        result = self.store.sync()
        self.assertEqual(result["revision"], 1)
        self.assertEqual((current / "文字.txt").read_bytes(), "\ufeff保留\n\n卡片内空行\r\n\r\n第二卡".encode())
        index = json.loads((root / AI_INDEX).read_text(encoding="utf-8"))
        self.assertEqual(index["categories"][0]["pages"][0]["text_cards"][0]["content"],
                         state["categories"][0]["pages"][0]["text"][0]["text"])
        self.assertEqual(index["file_count"], 6)
        self.assertEqual((current / "素材" / "01-素材 m-image.png").read_bytes(), blobs["m-image"])
        self.assertEqual(self.store.index_path(), root / AI_INDEX)
        self.assertEqual(self.store.page_directory("c-two", "p-three"), root / "02-_CON" / "第1页")

    def test_offline_or_changed_identity_preserves_binding_and_local_save(self):
        state, _ = self.seed()
        root = self.bind()
        binding = self.store.binding
        root.parent.rename(self.root / "offline")
        with self.assertRaises(StorageError):
            self.store.sync()
        self.assertEqual(self.store.binding, binding)
        state["categories"][0]["pages"][0]["text"][0]["text"] = "offline edit"
        self.store.save(state)
        self.assertEqual(self.store.state, state)
        (self.root / "offline").rename(root.parent)
        manifest_path = root / DISK_MANIFEST
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["rootId"] = "different-root-id"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(StorageError):
            self.store.sync()
        self.assertEqual(self.store.binding, binding)

    def test_sync_does_not_block_save_or_current_page_and_uses_consistent_revision(self):
        state, _ = self.seed()
        self.bind()
        copying, proceed = threading.Event(), threading.Event()
        copy = self.store._copy_asset
        results, errors = [], []
        def delayed(source, target, record, **kwargs):
            copying.set()
            if not proceed.wait(10):
                raise TimeoutError("test synchronization timeout")
            copy(source, target, record, **kwargs)
        def run_sync():
            try:
                results.append(self.store.sync())
            except BaseException as exc:
                errors.append(exc)
        with patch.object(self.store, "_copy_asset", side_effect=delayed):
            thread = threading.Thread(target=run_sync)
            thread.start()
            self.assertTrue(copying.wait(10))
            try:
                state["categories"][0]["pages"][0]["text"][0]["text"] = "new revision"
                completed = threading.Event()
                def save():
                    self.store.save(state)
                    completed.set()
                saver = threading.Thread(target=save)
                saver.start()
                self.assertTrue(completed.wait(2), "save blocked on slow folder copying")
                saver.join(2)
                self.assertTrue(self.store.page_directory("c-two", "p-three").is_dir())
            finally:
                proceed.set()
                thread.join(10)
        self.assertEqual(errors, [])
        self.assertEqual(results[0]["revision"], 1)
        self.assertEqual(self.store.revision, 2)
        self.assertNotIn(b"new revision", (Path(results[0]["root"]) / "01-中文分类" / "第1页" / "文字.txt").read_bytes())
        self.assertEqual(self.store.sync()["revision"], 2)

    def test_sync_failure_does_not_delete_old_files_or_change_authoritative_state(self):
        state, _ = self.seed()
        root = self.bind()
        self.store.sync()
        old = root / "01-中文分类" / "第1页" / "素材" / "01-素材 m-image.png"
        state["categories"][0]["name"] = "重命名"
        self.store.save(state)
        before = self.store.describe()
        with patch.object(self.store, "_copy_asset", side_effect=OSError("synthetic offline")):
            with self.assertRaises(OSError):
                self.store.sync()
        self.assertTrue(old.exists())
        self.assertEqual(self.store.describe(), before)
        # Journaled completed files are verified by bytes and the interrupted
        # mirror can finish without treating its own files as foreign.
        self.assertEqual(self.store.sync()["revision"], 2)
        self.assertFalse(old.exists())

    def test_changed_pending_or_concurrently_created_foreign_file_is_preserved(self):
        self.seed()
        root = self.bind()
        copy = self.store._copy_asset
        foreign_bytes = b"new unrelated file during copy"
        def foreign_during_copy(source, target, record, **kwargs):
            target.write_bytes(foreign_bytes)
            copy(source, target, record, **kwargs)
        with patch.object(self.store, "_copy_asset", side_effect=foreign_during_copy):
            with self.assertRaises(FileExistsError):
                self.store.sync()
        target = root / "01-中文分类" / "第1页" / "素材" / "01-素材 m-image.png"
        self.assertEqual(target.read_bytes(), foreign_bytes)
        with self.assertRaises(StorageError):
            self.store.sync()
        self.assertEqual(target.read_bytes(), foreign_bytes)

    def test_export_index_unbound_and_private_data_protection(self):
        self.seed()
        target = self.root / "index.json"
        self.store.export_index(target)
        index = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(index["path_source"], "relative_only")
        self.assertIsNone(index["root_path"])
        self.assertIsNone(index["categories"][0]["pages"][0]["assets"][0]["absolute_path"])
        with self.assertRaises(StorageError):
            self.store.export_backup(self.store.data_dir / "draftbox.sqlite3-wal")
        with self.assertRaises(StorageError):
            self.store.export_index(self.store.data_dir / "draftbox.sqlite3")

    def test_linked_binding_or_managed_file_is_refused(self):
        self.seed()
        root = self.bind()
        outside = self.root / "outside"
        outside.mkdir()
        link = root / AI_INDEX
        try:
            link.symlink_to(outside / "valuable.txt")
        except OSError:
            self.skipTest("Windows symlink privilege unavailable")
        with self.assertRaises(StorageError):
            self.store.sync()


if __name__ == "__main__":
    unittest.main()
