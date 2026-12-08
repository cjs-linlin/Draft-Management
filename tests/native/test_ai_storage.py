"""Synthetic AI/history/maintenance fault and concurrency tests; no user data."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_storage import fixture
from test_migration import package, rewrite
from storage import BACKUP_FORMAT, DISK_MANIFEST, Storage, StorageError, ValidationError


META = {"mime_type": "image/png", "extension": "png", "width": 12, "height": 8}


class AIStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ai-storage-", dir=Path(__file__).parent)
        self.root = Path(self.temp.name)
        self.store = Storage(self.root / "db")
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda: self.store.close())
        self.state, self.blobs = fixture()
        self.store.save(self.state, self.blobs)

    def target(self):
        return self.store.capture_target("c-one", "p-one", "m-image")

    def history(self):
        return self.store._history()

    def bind(self):
        folder = self.root / "mirror"
        folder.mkdir()
        self.store.bind(folder)
        self.store.sync()
        return folder

    def backup_v1(self, state=None, blobs=None):
        path = self.root / "input.zip"
        path.write_bytes(package(state or self.state, blobs or self.blobs))
        return path

    def run_worker(self, callback):
        results, errors = [], []
        def run():
            try:
                results.append(callback())
            except BaseException as error:
                errors.append(error)
        worker = threading.Thread(target=run)
        worker.start()
        return worker, results, errors

    def join(self, worker):
        worker.join(10)
        self.assertFalse(worker.is_alive(), "local job deadlocked")

    def test_overwrite_keeps_identity_and_persistent_history_after_cleanup(self):
        old = deepcopy(self.state["categories"][0]["pages"][0]["media"][0])
        original = self.store.asset_path("m-image")
        result = self.store.apply_generated(self.target(), b"generated", META, "overwrite")
        card = result["state"]["categories"][0]["pages"][0]["media"][0]
        for field in ("id", "created", "title"):
            self.assertEqual(card[field], old[field])
        self.assertEqual(self.history()[0]["card"], old)
        self.assertEqual(self.history()[0]["sha256"], hashlib.sha256(self.blobs["m-image"]).hexdigest())
        self.store.close()
        self.store = Storage(self.root / "db")
        self.store.cleanup_orphans(self.store.revision)
        self.assertEqual(original.read_bytes(), self.blobs["m-image"])
        self.assertEqual(len(self.history()), 1)

    def test_new_image_uses_frozen_original_page_after_selection_change(self):
        target = self.target()
        state = self.store.state
        state["activeCategory"] = "c-two"
        self.store.save(state)
        result = self.store.apply_generated(target, b"new-candidate", META, "new")
        images = result["state"]["categories"][0]["pages"][0]["media"]
        self.assertEqual(images[-1]["id"], result["media_id"])
        self.assertEqual(images[0], self.state["categories"][0]["pages"][0]["media"][0])
        self.assertEqual(self.store.asset_path("m-image").read_bytes(), self.blobs["m-image"])
        self.assertEqual(self.history(), [])

    def test_deleted_changed_wrong_kind_and_restored_targets_are_rejected(self):
        with self.assertRaises(StorageError):
            self.store.capture_target("c-one", "p-one", "m-video")
        target = self.target()
        state = self.store.state
        state["categories"][0]["pages"][0]["media"][0]["size"] = 4
        self.store.save(state, {"m-image": b"swap"})
        with self.assertRaises(StorageError):
            self.store.apply_generated(target, b"late", META, "overwrite")
        target = self.target()
        state["categories"][0]["pages"][0]["media"].pop(0)
        self.store.save(state)
        with self.assertRaises(StorageError):
            self.store.apply_generated(target, b"late", META, "new")
        self.assertNotIn("m-image", {r[0] for r in self.store._db.execute("SELECT id FROM assets")})
        with self.assertRaises(StorageError):
            self.store.pin_asset("m-image")
        self.store.restore_backup(self.backup_v1(), self.store.revision)
        before_restore = self.target()
        self.store.restore_backup(self.backup_v1(), self.store.revision)
        with self.assertRaises(StorageError):
            self.store.apply_generated(before_restore, b"late", META, "new")

    def test_ingest_history_and_commit_faults_leave_state_history_and_mirror_intact(self):
        mirror = self.bind()
        before = self.store.describe()
        manifest = (mirror / "草稿箱文件" / DISK_MANIFEST).read_bytes()
        original_put = self.store._put
        for fail_key in ("state", "revision"):
            def fail(key, value):
                if key == fail_key:
                    raise OSError("synthetic commit fault")
                return original_put(key, value)
            with patch.object(self.store, "_put", side_effect=fail):
                with self.assertRaises(OSError):
                    self.store.apply_generated(self.target(), b"candidate", META, "overwrite")
            self.assertEqual(self.store.describe(), before)
            self.assertEqual(self.history(), [])
        self.store._db.execute("CREATE TRIGGER fail_history BEFORE INSERT ON asset_history BEGIN SELECT RAISE(ABORT, 'synthetic'); END")
        self.store._db.commit()
        with self.assertRaises(Exception):
            self.store.apply_generated(self.target(), b"candidate", META, "overwrite")
        self.store._db.execute("DROP TRIGGER fail_history")
        self.store._db.commit()
        with patch.object(self.store, "_ingest", side_effect=OSError("synthetic ingest fault")):
            with self.assertRaises(OSError):
                self.store.apply_generated(self.target(), b"candidate", META, "overwrite")
        self.assertEqual(self.store.describe(), before)
        self.assertEqual(self.history(), [])
        self.assertEqual((mirror / "草稿箱文件" / DISK_MANIFEST).read_bytes(), manifest)

    def test_backup_roundtrip_contains_history_only_and_keeps_empty_import_guard(self):
        self.store.apply_generated(self.target(), b"generated", META, "overwrite")
        for name in ("app-settings.json", "secret.log"):
            (self.store.data_dir / name).write_text("synthetic-excluded", encoding="utf-8")
        target = self.root / "backup.zip"
        self.store.export_backup(target)
        with zipfile.ZipFile(target) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["format"], BACKUP_FORMAT)
            self.assertEqual(len(manifest["history"]), 1)
            self.assertTrue(all(n == "manifest.json" or n.startswith("assets/") for n in archive.namelist()))
            self.assertNotIn(b"synthetic-excluded", target.read_bytes())
        other = Storage(self.root / "imported")
        self.addCleanup(other.close)
        other.import_package(target)
        self.assertEqual(other.state, self.store.state)
        self.assertEqual(other._history(), self.history())
        with self.assertRaises(StorageError):
            other.import_package(target)

    def test_restore_retains_local_binding_history_and_creates_recoverable_previous_package(self):
        self.bind()
        self.store.apply_generated(self.target(), b"local-generated", META, "overwrite")
        old_state, old_binding = self.store.state, self.store.binding
        old_revision, old_epoch = self.store.revision, self.store.storage_epoch
        result = self.store.restore_backup(self.backup_v1(), old_revision)
        self.assertEqual(self.store.state, self.state)
        self.assertEqual(self.store.binding, old_binding)
        self.assertEqual(self.store.revision, old_revision + 1)
        self.assertEqual(self.store.storage_epoch, old_epoch + 1)
        self.assertEqual(len(self.history()), 1)
        recovery = Path(result["backup_path"])
        self.assertEqual(recovery.parent, self.store.data_dir / "recovery")
        other = Storage(self.root / "previous-state")
        self.addCleanup(other.close)
        other.import_package(recovery)
        self.assertEqual(other.state, old_state)
        self.assertEqual(other._history(), self.history())

    def test_restore_stale_corrupt_cancel_backup_and_commit_failure_preserve_old_state(self):
        mirror = self.bind() / "草稿箱文件" / DISK_MANIFEST
        mirror_before = mirror.read_bytes()
        path = self.backup_v1()
        before = self.store.describe()
        epoch = self.store.storage_epoch
        with self.assertRaises(StorageError):
            self.store.restore_backup(path, self.store.revision - 1)
        path.write_bytes(b"bad zip")
        with self.assertRaises(ValidationError):
            self.store.restore_backup(path, self.store.revision)
        path = self.backup_v1()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(StorageError):
            self.store.restore_backup(path, self.store.revision, cancel)
        with patch.object(self.store, "_write_backup", side_effect=OSError("backup fails")):
            with self.assertRaises(OSError):
                self.store.restore_backup(path, self.store.revision)
        with patch.object(self.store, "_commit", side_effect=OSError("commit fails")):
            with self.assertRaises(OSError):
                self.store.restore_backup(path, self.store.revision)
        self.assertEqual(self.store.describe(), before)
        self.assertEqual(self.store.storage_epoch, epoch)
        self.assertEqual(mirror.read_bytes(), mirror_before)

    def test_restore_merges_package_history_and_rejects_conflicting_history_id(self):
        self.store.apply_generated(self.target(), b"local-image", META, "overwrite")
        remote = Storage(self.root / "remote")
        self.addCleanup(remote.close)
        remote.save(self.state, self.blobs)
        remote.apply_generated(remote.capture_target("c-one", "p-one", "m-image"), b"remote-image", META, "overwrite")
        path = self.root / "remote.zip"
        remote.export_backup(path)
        original = path.read_bytes()
        local_id = self.history()[0]["history_id"]
        before = self.store.describe()
        path.write_bytes(rewrite(original, lambda m, e: m["history"][0].update(history_id=local_id, created_at="different")))
        with self.assertRaises(ValidationError):
            self.store.restore_backup(path, self.store.revision)
        self.assertEqual(self.store.describe(), before)
        self.assertEqual(len(self.history()), 1)
        path.write_bytes(original)
        self.store.restore_backup(path, self.store.revision)
        self.assertEqual(self.store.asset_path("m-image").read_bytes(), b"remote-image")
        self.assertEqual(len(self.history()), 2)

    def test_cancel_after_publication_is_before_commit_and_commit_cancellation_reports_success(self):
        path = self.backup_v1()
        before = self.store.describe()
        cancel = threading.Event()
        publish = self.store._publish_package
        def publish_and_cancel(package):
            publish(package)
            cancel.set()
        with patch.object(self.store, "_publish_package", side_effect=publish_and_cancel):
            with self.assertRaises(StorageError):
                self.store.restore_backup(path, self.store.revision, cancel)
        self.assertEqual(self.store.describe(), before)
        cancel.clear()
        commit = self.store._commit
        def commit_and_cancel(*args, **kwargs):
            cancel.set()
            commit(*args, **kwargs)
        with patch.object(self.store, "_commit", side_effect=commit_and_cancel):
            result = self.store.restore_backup(path, self.store.revision, cancel)
        self.assertEqual(result["revision"], before["revision"] + 1)

    def test_bad_history_is_rejected_before_state_switch(self):
        self.store.apply_generated(self.target(), b"generated", META, "overwrite")
        path = self.root / "history.zip"
        self.store.export_backup(path)
        original = path.read_bytes()
        before = self.store.describe()
        attacks = [lambda m, e: m["history"][0].update(size=0),
                   lambda m, e: m["history"][0].update(path="../outside"),
                   lambda m, e: m["history"].append(deepcopy(m["history"][0])),
                   lambda m, e: m["history"][0]["card"].update(id="wrong")]
        for attack in attacks:
            path.write_bytes(rewrite(original, attack))
            with self.assertRaises(ValidationError):
                self.store.restore_backup(path, self.store.revision)
            self.assertEqual(self.store.describe(), before)

    def test_description_four_preferences_unbound_and_failed_sync_preserves_output(self):
        for grouped in (False, True):
            for absolute in (False, True):
                text = self.store.description_text(absolute, grouped)
                self.assertIn("保留\n\n卡片内空行", text)
                self.assertIn("01-中文分类/第1页/素材/01-素材 m-image.png", text)
                self.assertNotIn("绝对路径：", text)
                self.assertIn("## 中文分类" if grouped else "## 中文分类 / 第1页", text)
        self.bind()
        for grouped in (False, True):
            for absolute in (False, True):
                text = self.store.description_text(absolute, grouped)
                self.assertEqual("绝对路径：" in text, absolute)
        output = self.root / "description.md"
        self.store.export_description(output, True, True)
        old = output.read_bytes()
        state = self.store.state
        state["categories"][0]["name"] = "changed"
        self.store.save(state)
        with self.assertRaises(StorageError):
            self.store.export_description(output, True, True)
        self.assertEqual(output.read_bytes(), old)
        legacy = self.root / "legacy.json"
        self.store.export_index(legacy)
        self.assertEqual(json.loads(legacy.read_bytes())["format"], "draftbox-ai-index")

    def test_cleanup_protects_live_history_shared_sha_pin_unknown_links_and_staging(self):
        old = self.store.asset_path("m-image")
        lease = self.store.pin_asset("m-image")
        state = self.store.state
        state["categories"][0]["pages"][0]["media"].pop(0)
        self.store.save(state)
        orphan = self.store._ingest(b"orphan", 6)
        orphan_path = self.store._asset(orphan["sha256"])
        unknown = orphan_path.parent / "unknown.bin"
        unknown.write_bytes(b"unknown")
        staging = self.store._staging_dir / "active.asset"
        staging.write_bytes(b"active")
        hard = self.store._ingest(b"hard-linked", 11)
        hard_path = self.store._asset(hard["sha256"])
        os.link(hard_path, self.root / "external-hardlink.bin")
        result = self.store.cleanup_orphans(self.store.revision)
        self.assertEqual(result["count"], 1)
        self.assertFalse(orphan_path.exists())
        self.assertTrue(unknown.exists() and staging.exists() and hard_path.exists() and old.exists())
        lease.release()
        lease.release()
        self.store.cleanup_orphans(self.store.revision)
        self.assertFalse(old.exists())
        with self.assertRaises(StorageError):
            self.store.cleanup_orphans(self.store.revision - 1)

    def test_materialized_cache_cleanup_skips_external_reader_then_releases_cache_and_orphan(self):
        card = self.state["categories"][0]["pages"][0]["media"][0]
        cache = self.store.materialize_asset(card)
        source = self.store.asset_path(card["id"])
        state = self.store.state
        state["categories"][0]["pages"][0]["media"].pop(0)
        self.store.save(state)
        code = "import sys; f=open(sys.argv[1],'rb'); print('ready',flush=True); sys.stdin.readline(); f.close()"
        process = subprocess.Popen([sys.executable, "-c", code, str(cache)], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(process.stdout.readline().strip(), "ready")
            self.store.cleanup_orphans(self.store.revision)
            self.assertTrue(cache.exists() and source.exists())
        finally:
            process.communicate("release\n", timeout=10)
        result = self.store.cleanup_orphans(self.store.revision)
        self.assertEqual(result["count"], 2)
        self.assertFalse(cache.exists() or source.exists())

    def test_shared_sha_and_external_cas_reader_remain_protected(self):
        card = self.state["categories"][0]["pages"][0]["media"][0]
        duplicate = deepcopy(card)
        duplicate["id"] = "shared-image"
        state = self.store.state
        state["categories"][0]["pages"][0]["media"].append(duplicate)
        self.store.save(state, {duplicate["id"]: self.blobs[card["id"]]})
        shared = self.store.asset_path(card["id"])
        state["categories"][0]["pages"][0]["media"].pop(0)
        self.store.save(state)
        self.store.cleanup_orphans(self.store.revision)
        self.assertTrue(shared.exists())
        state["categories"][0]["pages"][0]["media"].pop()
        self.store.save(state)
        with shared.open("rb"):
            self.assertEqual(self.store.cleanup_orphans(self.store.revision)["count"], 0)
        self.assertEqual(self.store.cleanup_orphans(self.store.revision)["count"], 1)

    def test_unknown_cache_and_junction_targets_are_preserved(self):
        record = self.store._ingest(b"cache-content", 13)
        cache = self.store._cache_dir / record["sha256"]
        cache.mkdir()
        unknown = cache / "unknown.txt"
        unknown.write_bytes(b"unregistered-different-content")
        self.store.cleanup_orphans(self.store.revision)
        self.assertTrue(unknown.exists() and self.store._asset(record["sha256"]).exists())
        # Windows directory junctions need no symbolic-link privilege.
        if os.name != "nt":
            return
        outside = self.root / "junction-target"
        outside.mkdir()
        data = b"junction-protected"
        sha = hashlib.sha256(data).hexdigest()
        link = self.store._assets_dir / sha[:2]
        if link.exists():
            return
        protected = outside / (sha + ".bin")
        protected.write_bytes(data)
        created = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True)
        self.assertEqual(created.returncode, 0, created.stderr)
        try:
            self.store.cleanup_orphans(self.store.revision)
            self.assertEqual(protected.read_bytes(), data)
        finally:
            link.rmdir()

    def test_legacy_stale_mapping_cannot_resurrect_deleted_card(self):
        card = deepcopy(self.state["categories"][0]["pages"][0]["media"][0])
        old = self.store.asset_path(card["id"])
        state = self.store.state
        state["categories"][0]["pages"][0]["media"].pop(0)
        self.store.save(state)
        self.store._db.execute("INSERT INTO assets VALUES (?,?,?)", (card["id"], old.stem, card["size"]))
        self.store._db.commit()
        with self.assertRaises(StorageError):
            self.store.asset_path(card["id"])
        state["categories"][0]["pages"][0]["media"].insert(0, card)
        with self.assertRaises(ValidationError):
            self.store.save(state)

    def test_old_export_snapshot_is_readable_after_replace_while_cleanup_waits(self):
        entered, release = threading.Event(), threading.Event()
        original = self.store._verify_assets
        export_path = self.root / "old.zip"
        def verify(*args, **kwargs):
            if threading.current_thread().name == "export-job":
                entered.set()
                self.assertTrue(release.wait(10))
            return original(*args, **kwargs)
        with patch.object(self.store, "_verify_assets", side_effect=verify):
            results, errors = [], []
            def export():
                try:
                    results.append(self.store.export_backup(export_path))
                except BaseException as error:
                    errors.append(error)
            exporter = threading.Thread(target=export, name="export-job")
            exporter.start()
            self.assertTrue(entered.wait(10))
            try:
                state = self.store.state
                state["categories"][0]["pages"][0]["media"][0]["size"] = 7
                self.store.save(state, {"m-image": b"changed"})
                cleaner, _, cleaner_errors = self.run_worker(lambda: self.store.cleanup_orphans(self.store.revision))
                self.assertTrue(cleaner.is_alive())
            finally:
                release.set()
                self.join(exporter)
                self.join(cleaner)
        self.assertEqual(errors + cleaner_errors, [])
        other = Storage(self.root / "old-export")
        self.addCleanup(other.close)
        other.import_package(export_path)
        self.assertEqual(other.state, self.state)
        self.assertEqual(other.asset_path("m-image").read_bytes(), self.blobs["m-image"])

    def test_restore_waits_for_old_sync_and_queued_pre_restore_save_is_rejected(self):
        self.bind()
        path = self.backup_v1()
        entered, release = threading.Event(), threading.Event()
        original_copy = self.store._copy_asset
        def copy(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(10))
            return original_copy(*args, **kwargs)
        with patch.object(self.store, "_copy_asset", side_effect=copy):
            syncer, _, sync_errors = self.run_worker(self.store.sync)
            self.assertTrue(entered.wait(10))
            restorer, _, restore_errors = self.run_worker(lambda: self.store.restore_backup(path, self.store.revision))
            # Taking save_lock before waiting for sync is the declared lock order.
            for _ in range(10000):
                if self.store._save_lock.locked():
                    break
                threading.Event().wait(0.001)
            self.assertTrue(self.store._save_lock.locked())
            captured_epoch = threading.Event()
            class QueuedState(dict):
                def __deepcopy__(self, memo):
                    captured_epoch.set()
                    return deepcopy(dict(self), memo)
            stale = QueuedState(self.store.state)
            stale["categories"][0]["name"] = "queued stale edit"
            saver, _, save_errors = self.run_worker(lambda: self.store.save(stale))
            self.assertTrue(captured_epoch.wait(10))
            release.set()
            for worker in (syncer, restorer, saver):
                self.join(worker)
        self.assertEqual(sync_errors + restore_errors, [])
        self.assertEqual(len(save_errors), 1)
        self.assertIsInstance(save_errors[0], StorageError)
        self.assertEqual(self.store.state, self.state)

    def test_cleanup_and_restore_publish_serially_without_losing_package_blob(self):
        orphan = self.store._ingest(b"new-source", 10)
        new_state, new_blobs = deepcopy(self.state), dict(self.blobs)
        new_state["categories"][0]["pages"][0]["media"][0]["size"] = 10
        new_blobs["m-image"] = b"new-source"
        path = self.backup_v1(new_state, new_blobs)
        entered, release = threading.Event(), threading.Event()
        delete = self.store._delete_candidate
        def delayed(*args):
            entered.set()
            self.assertTrue(release.wait(10))
            return delete(*args)
        with patch.object(self.store, "_delete_candidate", side_effect=delayed):
            cleaner, _, cleanup_errors = self.run_worker(lambda: self.store.cleanup_orphans(self.store.revision))
            self.assertTrue(entered.wait(10))
            restorer, _, restore_errors = self.run_worker(lambda: self.store.restore_backup(path, self.store.revision))
            release.set()
            self.join(cleaner)
            self.join(restorer)
        self.assertEqual(cleanup_errors + restore_errors, [])
        self.assertEqual(self.store.asset_path("m-image").read_bytes(), b"new-source")
        self.assertEqual(self.store.describe()["media_count"], 3)

    def test_materialize_restore_and_pin_have_no_inverse_lock_deadlock(self):
        path = self.backup_v1()
        card = self.state["categories"][0]["pages"][0]["media"][0]
        entered, release = threading.Event(), threading.Event()
        copy = self.store._copy_asset
        def delayed(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(10))
            return copy(*args, **kwargs)
        with patch.object(self.store, "_copy_asset", side_effect=delayed):
            reader, paths, read_errors = self.run_worker(lambda: self.store.materialize_asset(card))
            self.assertTrue(entered.wait(10))
            restorer, _, restore_errors = self.run_worker(lambda: self.store.restore_backup(path, self.store.revision))
            pinner, leases, pin_errors = self.run_worker(lambda: self.store.pin_asset("m-image"))
            release.set()
            for worker in (reader, restorer, pinner):
                self.join(worker)
        self.assertEqual(read_errors + restore_errors + pin_errors, [])
        self.assertEqual(paths[0].read_bytes(), self.blobs["m-image"])
        self.assertEqual(leases[0].path.read_bytes(), self.blobs["m-image"])
        leases[0].release()

    def test_close_waits_for_active_materialize_reader(self):
        card = self.state["categories"][0]["pages"][0]["media"][0]
        entered, release, close_started, closed = (threading.Event() for _ in range(4))
        copy = self.store._copy_asset
        def delayed(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(10))
            return copy(*args, **kwargs)
        def close():
            close_started.set()
            self.store.close()
            closed.set()
        with patch.object(self.store, "_copy_asset", side_effect=delayed):
            reader, paths, read_errors = self.run_worker(lambda: self.store.materialize_asset(card))
            self.assertTrue(entered.wait(10))
            closer, _, close_errors = self.run_worker(close)
            self.assertTrue(close_started.wait(10))
            self.assertFalse(closed.is_set())
            release.set()
            self.join(reader)
            self.join(closer)
        self.assertEqual(read_errors + close_errors, [])
        self.assertTrue(closed.is_set())
        self.assertEqual(paths[0].read_bytes(), self.blobs["m-image"])


if __name__ == "__main__":
    unittest.main()
