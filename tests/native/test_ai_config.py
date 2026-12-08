"""Real current-user DPAPI against isolated synthetic configuration only."""
import json
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "native"))
import app_settings
from app_settings import AppSettings, SettingsError, STYLE_PRESETS, RATIO_CHOICES
from ai_config import DEFAULT_STYLES, migrate_legacy_styles, normalize_styles, style_entries, style_prompt


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ai-config-", dir=Path(__file__).parent)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = AppSettings(self.root)

    def test_defaults_and_deep_snapshot(self):
        value = self.store.snapshot()
        self.assertEqual(value["default_ratio"], "original")
        self.assertEqual(value["default_beautify_save"], "new")
        self.assertEqual(value["refinement_model"], "")
        self.assertEqual(value["version"], 2)
        self.assertEqual(value["styles"], DEFAULT_STYLES)
        self.assertEqual([x[0] for x in STYLE_PRESETS],
                         ["enhance", "minimal", "soft_light", "commercial", "illustration", "none"])
        self.assertEqual(RATIO_CHOICES[0], ("original", "跟随原图"))
        value["style_prompts"]["enhance"] = "mutated"
        value["styles"][0]["name"] = "mutated"
        self.assertNotEqual(self.store.snapshot()["styles"][0]["name"], "mutated")
        self.assertNotEqual(self.store.snapshot()["style_prompts"]["enhance"], "mutated")
        self.assertFalse(self.store.has_api_key())
        self.assertEqual(self.store.get_api_key(), "")
        self.assertFalse(self.store.path.exists())

    def test_dpapi_three_states_and_no_secret_snapshot(self):
        key = "synthetic-credential-never-real-1234"
        snapshot = self.store.update({"always_on_top": True}, api_key=key)
        disk = self.store.path.read_bytes()
        self.assertNotIn(key.encode(), disk)
        self.assertNotIn("protected_api_key", snapshot)
        self.assertNotIn(key, repr(self.store))
        loaded = AppSettings(self.root)
        self.assertTrue(loaded.has_api_key())
        self.assertEqual(loaded.get_api_key(), key)
        loaded.update({"description_grouped": False})
        self.assertEqual(loaded.get_api_key(), key)
        loaded.update({}, api_key="replacement-synthetic")
        self.assertEqual(AppSettings(self.root).get_api_key(), "replacement-synthetic")
        loaded.update({}, api_key="")
        self.assertFalse(AppSettings(self.root).has_api_key())

    def test_atomic_failure_preserves_disk_and_memory(self):
        self.store.update({}, api_key="synthetic-first")
        before, snapshot = self.store.path.read_bytes(), self.store.snapshot()
        with patch.object(app_settings.os, "replace", side_effect=OSError("synthetic-first")):
            with self.assertRaises(SettingsError) as caught:
                self.store.update({"always_on_top": True}, api_key="synthetic-second")
        self.assertNotIn("synthetic", str(caught.exception))
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(self.store.snapshot(), snapshot)
        self.assertEqual(self.store.get_api_key(), "synthetic-first")
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_corrupt_and_undecryptable_preserved(self):
        self.store.path.write_bytes(b"bad json synthetic-secret")
        damaged = AppSettings(self.root)
        self.assertTrue(damaged.load_error)
        self.assertNotIn("synthetic-secret", damaged.load_error)
        self.assertEqual(damaged.snapshot()["default_ratio"], "original")
        with self.assertRaises(SettingsError):
            damaged.update({}, api_key="replacement")
        with self.assertRaises(SettingsError):
            damaged.get_api_key()
        self.assertEqual(self.store.path.read_bytes(), b"bad json synthetic-secret")
        self.store.path.unlink()
        self.store.update({}, api_key="synthetic-only")
        value = json.loads(self.store.path.read_text(encoding="utf-8"))
        value["protected_api_key"] = "YnJva2Vu"
        self.store.path.write_text(json.dumps(value), encoding="utf-8")
        corrupt = AppSettings(self.root)
        before = corrupt.path.read_bytes()
        with self.assertRaises(SettingsError):
            corrupt.get_api_key()
        with self.assertRaises(SettingsError):
            corrupt.update({"always_on_top": True})
        self.assertEqual(corrupt.path.read_bytes(), before)
        corrupt.update({}, api_key="synthetic-repaired")
        self.assertEqual(corrupt.get_api_key(), "synthetic-repaired")
        backups = list(self.root.glob("app-settings.corrupt-*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), before)

    def test_validation_and_external_mutation_preserve(self):
        self.store.update({"style_prompts": {"enhance": "本地模板"}})
        before = self.store.path.read_bytes()
        for changes in ({"api_key": "leak"}, {"api_endpoint": "http://example.invalid"},
                        {"api_endpoint": "https://user:pass@example.invalid"},
                        {"api_endpoint": "https://@example.invalid"},
                        {"api_endpoint": "https://a b.invalid"},
                        {"default_ratio": []},
                        {"default_ratio": "2:1"}, {"always_on_top": "true"},
                        {"style_prompts": {"none": "not empty"}}):
            with self.assertRaises(SettingsError):
                self.store.update(changes)
            self.assertEqual(before, self.store.path.read_bytes())
        self.store.path.write_bytes(b"external modification")
        with self.assertRaises(SettingsError):
            self.store.update({"always_on_top": True})
        self.assertEqual(self.store.path.read_bytes(), b"external modification")

    def test_dpapi_uses_current_user_ui_forbidden_and_failed_protect_preserves(self):
        original_protect = app_settings.win32crypt.CryptProtectData
        with patch.object(app_settings.win32crypt, "CryptProtectData", wraps=original_protect) as protect:
            self.store.update({}, api_key="synthetic-flags")
            flags = protect.call_args.args[-1]
            self.assertEqual(flags & 1, 1)
            self.assertEqual(flags & 4, 0)  # CRYPTPROTECT_LOCAL_MACHINE must never be set.
        before = self.store.path.read_bytes()
        with patch.object(app_settings.win32crypt, "CryptProtectData", side_effect=OSError("synthetic-flags")):
            with self.assertRaises(SettingsError) as caught:
                self.store.update({}, api_key="synthetic-replacement")
        self.assertNotIn("synthetic", str(caught.exception))
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_unknown_version_keeps_file_but_main_preferences_remain_available(self):
        self.store.update({})
        value = json.loads(self.store.path.read_text(encoding="utf-8"))
        value["version"] = 999
        self.store.path.write_text(json.dumps(value), encoding="utf-8")
        before = self.store.path.read_bytes()
        loaded = AppSettings(self.root)
        self.assertTrue(loaded.load_error)
        self.assertEqual(loaded.snapshot()["version"], 2)
        with self.assertRaises(SettingsError):
            loaded.update({})
        self.assertEqual(self.store.path.read_bytes(), before)

    def write_legacy(self):
        # Build the exact old shape with a real, synthetic current-user DPAPI blob.
        key = "synthetic-migration-key-234"
        self.store.update({}, api_key=key)
        value = json.loads(self.store.path.read_text(encoding="utf-8"))
        value.pop("styles")
        value["version"] = 1
        value["style_prompts"] = {key: prompt for key, _name, prompt in STYLE_PRESETS}
        value["style_prompts"]["enhance"] = "用户改过的旧模板\n保留第二行"
        value["style_prompts"]["minimal"] = ""
        self.store.path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return key, value, self.store.path.read_bytes()

    def test_real_legacy_dpapi_migration_only_writes_on_explicit_save(self):
        key, old, before = self.write_legacy()
        loaded = AppSettings(self.root)
        self.assertFalse(loaded.load_error)
        snapshot = loaded.snapshot()
        self.assertEqual(snapshot["version"], 2)
        self.assertEqual([item["name"] for item in snapshot["styles"]],
                         [name for _key, name, _prompt in STYLE_PRESETS[:-1]])
        self.assertEqual(style_prompt(snapshot, "enhance"), old["style_prompts"]["enhance"])
        self.assertEqual(style_prompt(snapshot, "minimal"), "")
        self.assertEqual(loaded.get_api_key(), key)
        self.assertEqual(loaded.path.read_bytes(), before)
        snapshot["styles"][0]["prompt"] = "取消未保存"
        self.assertEqual(AppSettings(self.root).path.read_bytes(), before)
        with patch.object(app_settings.win32crypt, "CryptProtectData",
                          side_effect=AssertionError("migration must retain ciphertext")):
            loaded.update({"always_on_top": True})
        saved = json.loads(loaded.path.read_bytes())
        self.assertEqual(saved["version"], 2)
        self.assertNotIn("style_prompts", saved)
        self.assertEqual(saved["protected_api_key"], old["protected_api_key"])
        self.assertEqual(AppSettings(self.root).get_api_key(), key)
        self.assertNotIn(key, repr(loaded.snapshot()))

    def test_failed_legacy_upgrade_preserves_old_bytes_key_and_memory(self):
        key, _old, before = self.write_legacy()
        loaded = AppSettings(self.root)
        snapshot = loaded.snapshot()
        with patch.object(app_settings.os, "replace", side_effect=OSError("synthetic")):
            with self.assertRaises(SettingsError):
                loaded.update({"styles": []})
        self.assertEqual(loaded.snapshot(), snapshot)
        self.assertEqual(loaded.path.read_bytes(), before)
        self.assertEqual(loaded.get_api_key(), key)
        self.assertEqual(list(self.root.glob(".app-settings-*.tmp")), [])

    def test_add_rename_edit_delete_all_and_reload_styles(self):
        items = [{"id": "custom-a", "name": "自定风格", "prompt": "第一段\n第二段"},
                 {"id": "custom-b", "name": "另一个", "prompt": ""}]
        self.store.update({"styles": items})
        items[0]["name"] = "本地未保存"
        loaded = AppSettings(self.root)
        value = loaded.snapshot()
        self.assertEqual(value["styles"][0]["name"], "自定风格")
        self.assertEqual(list(value["style_prompts"]), ["custom-a", "custom-b", "none"])
        changed = value["styles"][1:]
        changed[0].update(name="重命名", prompt="修改后的提示")
        loaded.update({"styles": changed})
        self.assertEqual(AppSettings(self.root).snapshot()["styles"], changed)
        loaded.update({"styles": []})
        empty = AppSettings(self.root).snapshot()
        self.assertEqual(empty["styles"], [])
        self.assertEqual(empty["style_prompts"], {"none": ""})
        self.assertEqual(style_entries(empty), [{"id": "none", "name": "无", "prompt": ""}])
        self.assertEqual(style_prompt(empty, "custom-a"), "")

    def test_legacy_partial_update_is_compatible_but_cannot_conflict_or_resurrect(self):
        self.store.update({"style_prompts": {"enhance": "改写", "none": ""}})
        value = self.store.snapshot()
        self.assertEqual(style_prompt(value, "enhance"), "改写")
        self.assertEqual(style_prompt(value, "minimal"), DEFAULT_STYLES[1]["prompt"])
        with self.assertRaises(SettingsError):
            self.store.update({"styles": [], "style_prompts": {}})
        self.store.update({"styles": []})
        before = self.store.path.read_bytes()
        with self.assertRaises(SettingsError):
            self.store.update({"style_prompts": {"enhance": "不能复活"}})
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_invalid_styles_and_total_limit_preserve_file(self):
        self.store.update({})
        before, snapshot = self.store.path.read_bytes(), self.store.snapshot()
        item = {"id": "custom", "name": "测试", "prompt": "模板"}
        invalid = [None, {}, [item, item], [dict(item, id="none")],
                   [dict(item, id="")], [dict(item, name=" \t")],
                   [dict(item, name="不可\n换行")], [dict(item, name="\x7f")],
                   [dict(item, prompt="x" * 8001)], [dict(item, prompt="\x00")],
                   [dict(item, prompt=[])] , [dict(item, extra=True)],
                   [dict(item, id=["bad"])], [dict(item, prompt="\ud800")]]
        for items in invalid:
            with self.subTest(items=repr(items)[:80]):
                with self.assertRaises(SettingsError):
                    self.store.update({"styles": items})
                self.assertEqual(self.store.path.read_bytes(), before)
                self.assertEqual(self.store.snapshot(), snapshot)
        large = [dict(item, id=f"custom-{i}", prompt="中" * 8000) for i in range(12)]
        with self.assertRaises(SettingsError):
            self.store.update({"styles": large})
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_malformed_v2_file_refuses_save_and_keeps_original(self):
        self.store.update({})
        valid = json.loads(self.store.path.read_bytes())
        for styles in ([{"id": "none", "name": "无", "prompt": ""}],
                       [dict(DEFAULT_STYLES[0]), dict(DEFAULT_STYLES[0])], None):
            value = deepcopy(valid)
            value["styles"] = styles
            self.store.path.write_text(json.dumps(value), encoding="utf-8")
            before = self.store.path.read_bytes()
            damaged = AppSettings(self.root)
            self.assertTrue(damaged.load_error)
            with self.assertRaises(SettingsError):
                damaged.update({"styles": []})
            self.assertEqual(self.store.path.read_bytes(), before)

    def test_concurrent_stale_stores_reject_one_and_same_store_serializes(self):
        self.store.update({})
        stores = [AppSettings(self.root), AppSettings(self.root)]
        barrier = threading.Barrier(2)
        def save(store, name):
            barrier.wait(timeout=3)
            try:
                store.update({"styles": [{"id": name, "name": name, "prompt": "并发"}]})
                return "saved"
            except SettingsError:
                return "stale"
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(save, store, str(i)) for i, store in enumerate(stores)]
            self.assertCountEqual([future.result(timeout=5) for future in futures], ["saved", "stale"])
        latest = AppSettings(self.root)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(latest.update, {"always_on_top": True})
            second = pool.submit(latest.update, {"description_grouped": False})
            first.result(timeout=5)
            second.result(timeout=5)
        saved = AppSettings(self.root).snapshot()
        self.assertTrue(saved["always_on_top"])
        self.assertFalse(saved["description_grouped"])

    def test_external_change_during_staging_is_not_overwritten(self):
        self.store.update({})
        original_fsync = app_settings.os.fsync
        def change_file(fd):
            original_fsync(fd)
            self.store.path.write_bytes(b"external-during-staging")
        with patch.object(app_settings.os, "fsync", side_effect=change_file):
            with self.assertRaises(SettingsError):
                self.store.update({"styles": []})
        self.assertEqual(self.store.path.read_bytes(), b"external-during-staging")
        self.assertEqual(list(self.root.glob(".app-settings-*.tmp")), [])


class StyleFunctionTests(unittest.TestCase):
    def test_virtual_none_stable_ids_detached_entries_and_legacy_names(self):
        styles = [{"id": "stable-id", "name": "同名", "prompt": "模板"},
                  {"id": "another-id", "name": "同名", "prompt": ""}]
        self.assertEqual(normalize_styles(styles), styles)
        entries = style_entries({"styles": styles, "style_prompts": {"enhance": "过时"}})
        self.assertEqual([item["id"] for item in entries], ["stable-id", "another-id", "none"])
        entries[0]["name"] = "仅快照"
        self.assertEqual(styles[0]["name"], "同名")
        self.assertEqual(style_prompt({"styles": styles}, "stable-id"), "模板")
        self.assertEqual(style_prompt({"styles": styles}, "missing"), "")
        self.assertEqual(style_prompt({"styles": styles}, "none"), "")
        legacy = migrate_legacy_styles({"enhance": "旧编辑", "minimal": "", "none": ""})
        self.assertEqual(legacy[0], {"id": "enhance", "name": "高清增强", "prompt": "旧编辑"})
        self.assertEqual(legacy[1]["prompt"], "")
        self.assertEqual(style_entries({"style_prompts": {"enhance": "旧编辑"}})[0], legacy[0])


if __name__ == "__main__":
    unittest.main()
