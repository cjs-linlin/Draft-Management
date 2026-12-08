"""Production importer/exporter adversarial tests against isolated synthetic ZIPs."""
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
import warnings
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_storage import fixture
import storage
from storage import AI_INDEX, DISK_ROOT, Storage, StorageError, ValidationError


def package(state, blobs):
    stream, records = io.BytesIO(), []
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
        for number, (key, value) in enumerate(blobs.items()):
            relative = f"assets/{number}.bin"
            archive.writestr(relative, value)
            records.append({"id": key, "path": relative, "size": len(value), "sha256": hashlib.sha256(value).hexdigest()})
        archive.writestr("manifest.json", json.dumps({"format": "draftbox-migration-v1", "state": state, "media": records,
                                                      "binding": {"name": "fixture", "rootId": "synthetic-root-id"}}, ensure_ascii=False))
    return stream.getvalue()


def rewrite(data, change):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(entries["manifest.json"])
    change(manifest, entries)
    entries["manifest.json"] = json.dumps(manifest, ensure_ascii=False).encode()
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, value in entries.items():
            archive.writestr(name, value)
    return stream.getvalue()


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="migration-", dir=Path(__file__).parent)
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.store = Storage(self.root / "db")
        self.addCleanup(self.store.close)
        self.state, self.blobs = fixture()
        self.valid = package(self.state, self.blobs)
        self.path = self.root / "input.zip"

    def import_bytes(self, data, **kwargs):
        self.path.write_bytes(data)
        return self.store.import_package(self.path, **kwargs)

    def test_complete_package_and_native_export_roundtrip(self):
        result = self.import_bytes(self.valid)
        self.assertTrue(result["verified"])
        self.assertEqual(result["package_sha256"], hashlib.sha256(self.valid).hexdigest())
        self.assertEqual(self.store.state, self.state)
        self.assertIsNone(self.store.binding)
        self.assertEqual(self.path.read_bytes(), self.valid)
        for key, value in self.blobs.items():
            self.assertEqual(self.store.asset_path(key).read_bytes(), value)
        target = self.root / "backup.zip"
        self.store.export_backup(target)
        other = Storage(self.root / "restored")
        self.addCleanup(other.close)
        other.import_package(target)
        self.assertEqual(self.store.describe(), other.describe())
        self.assertEqual(other.state, self.state)
        with self.assertRaises(StorageError):
            other.import_package(target)

    def test_corruption_identity_reference_path_and_capacity_attacks_leave_empty_database(self):
        attacks = {
            "missing_asset": lambda m, e: e.pop("assets/0.bin"),
            "wrong_hash": lambda m, e: e.update({"assets/0.bin": b"X" * len(e["assets/0.bin"])}),
            "wrong_record_size": lambda m, e: m["media"][0].update(size=0),
            "wrong_state_size": lambda m, e: m["state"]["categories"][0]["pages"][0]["media"][0].update(size=0),
            "escape": lambda m, e: m["media"][0].update(path="../outside.bin"),
            "backslash": lambda m, e: m["media"][0].update(path="assets\\0.bin"),
            "absolute": lambda m, e: m["media"][0].update(path="C:/outside.bin"),
            "duplicate_asset_id": lambda m, e: m["media"][1].update(id="m-image"),
            "duplicate_asset_path": lambda m, e: m["media"][1].update(path="assets/0.bin"),
            "unregistered": lambda m, e: e.update({"assets/999.bin": b"unregistered"}),
            "duplicate_text_id": lambda m, e: m["state"]["categories"][0]["pages"][0]["text"][1].update(id="t-one"),
            "cross_kind_id": lambda m, e: m["state"]["categories"][0]["pages"][0]["media"][0].update(id="p-one"),
            "missing_category": lambda m, e: m["state"].update(activeCategory="missing"),
            "foreign_page": lambda m, e: m["state"]["categories"][0].update(activePage="p-three"),
            "created_lost": lambda m, e: m["state"]["categories"][0]["pages"][0]["text"][0].pop("created"),
            "invalid_kind": lambda m, e: m["state"]["categories"][0]["pages"][0]["media"][0].update(kind="executable"),
            "invalid_extension": lambda m, e: m["state"]["categories"][0]["pages"][0]["media"][0].update(ext="../exe"),
            "extra_asset_ref": lambda m, e: m["state"]["categories"][0]["pages"][0]["media"].append(
                {**m["state"]["categories"][0]["pages"][0]["media"][0], "id": "m-new"}),
            "boolean_version": lambda m, e: m["state"].update(version=True),
            "bad_binding_id": lambda m, e: m["binding"].update(rootId="../../escape"),
        }
        before = self.store.describe()
        for name, attack in attacks.items():
            with self.subTest(name=name):
                with self.assertRaises((ValidationError, StorageError)):
                    self.import_bytes(rewrite(self.valid, attack))
                self.assertEqual(self.store.describe(), before)
                self.assertEqual(list((self.store.data_dir / "staging").iterdir()), [])
        with patch.object(storage, "MAX_ASSET_BYTES", 1):
            with self.assertRaises(ValidationError):
                self.import_bytes(self.valid)
        with patch.object(storage, "MAX_TOTAL_BYTES", 1):
            with self.assertRaises(ValidationError):
                self.import_bytes(self.valid)
        with patch.object(storage, "MAX_ENTRIES", 1):
            with self.assertRaises(ValidationError):
                self.import_bytes(self.valid)
        with patch.object(storage, "MAX_MANIFEST_BYTES", 1):
            with self.assertRaises(ValidationError):
                self.import_bytes(self.valid)

    def test_duplicate_zip_entry_case_collision_symlink_and_unlisted_path(self):
        for entry in ("assets/0.bin", "ASSETS/0.BIN", "../outside.txt", "assets/", "/absolute"):
            with self.subTest(entry=entry):
                stream = io.BytesIO(self.valid)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    with zipfile.ZipFile(stream, "a") as archive:
                        archive.writestr(entry, b"bad")
                with self.assertRaises(ValidationError):
                    self.import_bytes(stream.getvalue())
        stream = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.valid)) as original, zipfile.ZipFile(stream, "w") as archive:
            for item in original.infolist():
                if item.filename == "assets/0.bin":
                    item.create_system = 3
                    item.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(item, original.read(item.filename))
        with self.assertRaises(ValidationError):
            self.import_bytes(stream.getvalue())

    def test_duplicate_json_keys_rejected(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("manifest.json", '{"format":"wrong","format":"draftbox-migration-v1"}')
        with self.assertRaises(ValidationError):
            self.import_bytes(stream.getvalue())

    def test_import_database_failure_is_retryable_without_published_state(self):
        before = self.store.describe()
        put = self.store._put
        def fail_revision(key, value):
            if key == "revision":
                raise OSError("synthetic commit failure")
            put(key, value)
        with patch.object(self.store, "_put", side_effect=fail_revision):
            with self.assertRaises(OSError):
                self.import_bytes(self.valid)
        self.assertEqual(self.store.describe(), before)
        self.assertEqual(list((self.store.data_dir / "staging").iterdir()), [])
        self.import_bytes(self.valid)
        self.assertEqual(self.store.state, self.state)

    def test_import_binding_is_config_only_until_explicit_sync(self):
        target = self.root / "mirror"
        target.mkdir()
        owner = Storage(self.root / "owner")
        self.addCleanup(owner.close)
        owner.save(self.state, self.blobs)
        owner.bind(target)
        owner.sync()
        root_id = owner.binding["rootId"]
        root = target / DISK_ROOT
        before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        valid = rewrite(self.valid, lambda m, e: m["binding"].update(rootId=root_id))
        self.import_bytes(valid, binding_path=target, expected_root_id=root_id)
        self.assertEqual(self.store.binding, owner.binding)
        self.assertEqual(before, {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()})
        self.assertEqual(self.store.sync()["revision"], 1)

    def test_import_wrong_binding_rolls_back_everything(self):
        target = self.root / "mirror"
        target.mkdir()
        owner = Storage(self.root / "owner")
        self.addCleanup(owner.close)
        owner.bind(target)
        with self.assertRaises(StorageError):
            self.import_bytes(self.valid, binding_path=target, expected_root_id="different-root-id")
        self.assertEqual(self.store.revision, 0)
        self.assertIsNone(self.store.binding)

    def test_import_new_binding_does_not_create_directory_until_sync_even_after_restart(self):
        target = self.root / "new-mirror"
        target.mkdir()
        self.import_bytes(self.valid, binding_path=target)
        self.assertFalse((target / DISK_ROOT).exists())
        description = self.store.describe()
        self.store.close()
        self.store = Storage(self.root / "db")
        self.addCleanup(self.store.close)
        self.assertEqual(self.store.describe(), description)
        self.assertFalse((target / DISK_ROOT).exists())
        self.store.sync()
        self.assertTrue((target / DISK_ROOT / AI_INDEX).is_file())


if __name__ == "__main__":
    unittest.main()
