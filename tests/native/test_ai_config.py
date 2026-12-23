"""Real current-user DPAPI against isolated synthetic configuration only."""
import base64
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
from image_platforms import default_profiles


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
        self.assertEqual(value["version"], 4)
        self.assertEqual(value["styles"], DEFAULT_STYLES)
        self.assertEqual([x[0] for x in STYLE_PRESETS],
                         ["enhance", "minimal", "soft_light", "commercial", "illustration", "none"])
        self.assertEqual(RATIO_CHOICES[0], ("original", "跟随原图"))
        value["style_prompts"]["enhance"] = "mutated"
        value["styles"][0]["name"] = "mutated"
        value["profiles"]["minimax"]["generation_model"] = "mutated"
        self.assertEqual(self.store.snapshot()["profiles"], default_profiles())
        self.assertEqual(value["selected_provider"], "volcengine")
        self.assertEqual(value["api_endpoint"], default_profiles()["volcengine"]["api_endpoint"])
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
        self.assertNotIn("protected_api_keys", snapshot)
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
        value["protected_api_keys"]["volcengine"] = "YnJva2Vu"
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
        self.assertEqual(loaded.snapshot()["version"], 4)
        with self.assertRaises(SettingsError):
            loaded.update({})
        self.assertEqual(self.store.path.read_bytes(), before)

    def write_legacy(self, version=1):
        # Build the exact old shape with a real, synthetic current-user DPAPI blob.
        key = "synthetic-migration-key-234"
        self.store.update({}, api_key=key)
        disk = json.loads(self.store.path.read_text(encoding="utf-8"))
        value = {key: value for key, value in self.store.snapshot().items()
                 if key not in ("profiles", "selected_provider", "style_prompts", "text_ai")}
        value["version"] = version
        value["api_endpoint"] = "https://synthetic.invalid/custom/images"
        value["generation_model"] = "synthetic-deployment-id"
        value["refinement_model"] = "synthetic-refinement-id"
        value["protected_api_key"] = disk["protected_api_keys"]["volcengine"]
        if version == 1:
            value.pop("styles")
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
        self.assertEqual(snapshot["version"], 4)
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
        self.assertEqual(saved["version"], 4)
        self.assertNotIn("style_prompts", saved)
        self.assertNotIn("protected_api_key", saved)
        self.assertEqual(saved["protected_api_keys"]["volcengine"], old["protected_api_key"])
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
        self.write_legacy(version=2)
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


class MultiProviderSettingsTests(unittest.TestCase):
    setUp = SettingsTests.setUp

    def seed_keys(self):
        keys = {"volcengine": "synthetic-volcengine-key", "minimax": "synthetic-minimax-key",
                "siliconflow": "synthetic-siliconflow-key"}
        self.store.update({}, api_keys=keys)
        return keys

    def assert_keys(self, store, expected):
        for provider, key in expected.items():
            self.assertEqual(store.get_api_key(provider), key)
            self.assertEqual(store.has_api_key(provider), bool(key))

    def test_schema3_disk_shape_and_detached_secret_free_compatibility_snapshot(self):
        keys = self.seed_keys()
        disk = json.loads(self.store.path.read_bytes())
        self.assertEqual(disk["version"], 4)
        self.assertEqual(disk["profiles"], default_profiles())
        self.assertEqual(set(disk["protected_api_keys"]), set(keys) | {"openai_compat", "text_ai"})
        self.assertFalse({"api_endpoint", "generation_model", "refinement_model",
                          "protected_api_key", "style_prompts"}.intersection(disk))
        self.assertEqual(set(app_settings.DEFAULTS["profiles"]), set(keys) | {"openai_compat"})
        self.assertEqual(app_settings.DEFAULTS["generation_model"],
                         default_profiles()["volcengine"]["generation_model"])
        for provider in keys:
            snapshot = self.store.update({"selected_provider": provider})
            self.assertEqual(snapshot["profiles"], default_profiles())
            self.assertFalse({"protected_api_key", "protected_api_keys"}.intersection(snapshot))
            for field, value in default_profiles()[provider].items():
                self.assertEqual(snapshot[field], value)
            snapshot["profiles"][provider]["generation_model"] = "unsaved-cancelled"
            snapshot["style_prompts"]["enhance"] = "unsaved-cancelled"
            for key in keys.values():
                self.assertNotIn(key, repr(snapshot))
                self.assertNotIn(key.encode(), self.store.path.read_bytes())
            for ciphertext in disk["protected_api_keys"].values():
                if ciphertext:
                    self.assertNotIn(ciphertext, repr(snapshot))
            loaded = AppSettings(self.root)
            self.assert_keys(loaded, keys)
            self.assertEqual(loaded.snapshot()["profiles"], default_profiles())
            self.assertEqual(loaded.get_api_key(), keys[provider])

    def test_three_state_map_and_legacy_key_follow_new_selected_provider(self):
        keys = self.seed_keys()
        self.store.update({"selected_provider": "minimax"}, api_key="synthetic-minimax-replaced")
        keys["minimax"] = "synthetic-minimax-replaced"
        self.assertEqual(self.store.get_api_key(), keys["minimax"])
        self.assert_keys(AppSettings(self.root), keys)
        before = json.loads(self.store.path.read_bytes())["protected_api_keys"]
        self.store.update({"selected_provider": "siliconflow"}, api_keys={
            "volcengine": None, "minimax": "", "siliconflow": "synthetic-siliconflow-new"})
        keys.update(minimax="", siliconflow="synthetic-siliconflow-new")
        after = json.loads(self.store.path.read_bytes())["protected_api_keys"]
        self.assertEqual(before["volcengine"], after["volcengine"])
        self.assertEqual(after["minimax"], "")
        self.assert_keys(AppSettings(self.root), keys)
        self.store.update({}, api_key="")
        keys["siliconflow"] = ""
        self.assertFalse(self.store.has_api_key())
        self.assert_keys(AppSettings(self.root), keys)

    def test_dpapi_provider_binding_prevents_ciphertext_reuse(self):
        self.seed_keys()
        value = json.loads(self.store.path.read_bytes())
        ciphertexts = value["protected_api_keys"]
        _description, data = app_settings.win32crypt.CryptUnprotectData(
            base64.b64decode(ciphertexts["volcengine"]), b"DraftBox.Native.AppSettings.v1",
            None, None, 1)
        self.assertEqual(data.decode("utf-8"), "synthetic-volcengine-key")
        for provider in ("minimax", "siliconflow"):
            with self.subTest(provider=provider):
                with self.assertRaises(Exception):
                    app_settings.win32crypt.CryptUnprotectData(
                        base64.b64decode(ciphertexts[provider]), b"DraftBox.Native.AppSettings.v1",
                        None, None, 1)
        value["protected_api_keys"] = {
            "volcengine": ciphertexts["minimax"], "minimax": ciphertexts["siliconflow"],
            "siliconflow": ciphertexts["volcengine"]}
        self.store.path.write_text(json.dumps(value), encoding="utf-8")
        loaded = AppSettings(self.root)
        self.assertFalse(loaded.load_error)
        for provider in ("volcengine", "minimax", "siliconflow"):
            with self.assertRaises(SettingsError):
                loaded.get_api_key(provider)
        before = loaded.path.read_bytes()
        with self.assertRaises(SettingsError):
            loaded.update({})
        self.assertEqual(before, loaded.path.read_bytes())

    def test_multi_key_encryption_failure_rolls_back_every_key_and_preference(self):
        keys = self.seed_keys()
        before, snapshot = self.store.path.read_bytes(), self.store.snapshot()
        original = app_settings.win32crypt.CryptProtectData
        count = 0
        def fail_second(*args):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError("synthetic-should-never-appear")
            return original(*args)
        with patch.object(app_settings.win32crypt, "CryptProtectData", side_effect=fail_second):
            with self.assertRaises(SettingsError) as caught:
                self.store.update({"selected_provider": "minimax", "always_on_top": True}, api_keys={
                    "volcengine": "synthetic-first-new", "minimax": "synthetic-second-new",
                    "siliconflow": ""})
        self.assertEqual(count, 2)
        self.assertNotIn("synthetic", str(caught.exception))
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(self.store.snapshot(), snapshot)
        self.assert_keys(self.store, keys)
        self.assert_keys(AppSettings(self.root), keys)
        self.assertEqual(list(self.root.glob(".app-settings-*.tmp")), [])

    def test_multi_key_replace_failure_rolls_back_every_key_and_profile(self):
        keys = self.seed_keys()
        before, snapshot = self.store.path.read_bytes(), self.store.snapshot()
        profiles = default_profiles()
        profiles["minimax"]["api_endpoint"] = "https://synthetic.invalid/edits"
        with patch.object(app_settings.os, "replace", side_effect=OSError("synthetic-secret")):
            with self.assertRaises(SettingsError) as caught:
                self.store.update({"profiles": profiles, "selected_provider": "minimax"}, api_keys={
                    "volcengine": "", "minimax": "synthetic-new", "siliconflow": None})
        self.assertNotIn("synthetic", str(caught.exception))
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(self.store.snapshot(), snapshot)
        self.assert_keys(self.store, keys)
        self.assertEqual(list(self.root.glob(".app-settings-*.tmp")), [])

    def test_invalid_maps_and_api_formats_are_rejected_before_encryption(self):
        self.seed_keys()
        before, snapshot = self.store.path.read_bytes(), self.store.snapshot()
        invalid = [[], "synthetic", {"zhipu": "synthetic"}, {"unknown": None},
                   {"minimax": False}, {"minimax": []}, {"minimax": "x" * 8193},
                   {"minimax": "synthetic\nsecret"}, {"minimax": "synthetic secret"},
                   {"minimax": "非ASCII"}, {"minimax": "synthetic\x7fsecret"},
                   {"volcengine": "synthetic-valid", "minimax": "invalid\tkey"}]
        with patch.object(app_settings.win32crypt, "CryptProtectData",
                          side_effect=AssertionError("invalid input must not encrypt")):
            for updates in invalid:
                with self.subTest(updates=repr(updates)[:80]):
                    with self.assertRaises(SettingsError):
                        self.store.update({"selected_provider": "siliconflow"}, api_keys=updates)
                    self.assertEqual(self.store.path.read_bytes(), before)
                    self.assertEqual(self.store.snapshot(), snapshot)
        for old_key, key_map in (("synthetic", {}), ("", {}), ("synthetic", {"minimax": None})):
            with self.assertRaises(SettingsError):
                self.store.update({}, api_key=old_key, api_keys=key_map)
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_legacy_flat_updates_target_selected_profile_and_reject_ambiguity(self):
        profiles = default_profiles()
        self.store.update({"selected_provider": "minimax", "api_endpoint": "https://synthetic.invalid/edit",
                           "generation_model": "future-reference-model", "refinement_model": "future-refiner"})
        profiles["minimax"].update(api_endpoint="https://synthetic.invalid/edit",
                                    generation_model="future-reference-model", refinement_model="future-refiner")
        self.assertEqual(self.store.snapshot()["profiles"], profiles)
        self.assertEqual(self.store.snapshot()["generation_model"], "future-reference-model")
        self.store.update({"generation_model": "later-reference-model"})
        profiles["minimax"]["generation_model"] = "later-reference-model"
        self.assertEqual(AppSettings(self.root).snapshot()["profiles"], profiles)
        before = self.store.path.read_bytes()
        for field in ("api_endpoint", "generation_model", "refinement_model"):
            with self.assertRaises(SettingsError):
                self.store.update({"profiles": profiles, field: profiles["minimax"][field]})
            self.assertEqual(self.store.path.read_bytes(), before)

    def test_fixed_profile_shape_and_common_endpoint_model_limits_preserve(self):
        self.store.update({})
        before, snapshot = self.store.path.read_bytes(), self.store.snapshot()
        invalid_profiles = [None, [], {}, {"volcengine": default_profiles()["volcengine"]},
                            dict(default_profiles(), zhipu=default_profiles()["volcengine"])]
        for field, value in (("api_endpoint", "http://synthetic.invalid"),
                             ("api_endpoint", "https://user:pass@synthetic.invalid"),
                             ("api_endpoint", "https://synthetic.invalid:0"),
                             ("api_endpoint", "https://synthetic.invalid#fragment"),
                             ("api_endpoint", "https://synthetic.invalid/" + "x" * 2048),
                             ("api_endpoint", "https://synthetic.invalid\\evil"),
                             ("generation_model", ""), ("generation_model", "   "),
                             ("generation_model", "x" * 257), ("generation_model", "x\n"),
                             ("refinement_model", "x" * 257), ("refinement_model", "\ud800"),
                             ("refinement_model", []), ("api_key", "synthetic-key"),
                             ("protected_api_keys", {})):
            for provider in default_profiles():
                profiles = default_profiles()
                profiles[provider][field] = value
                invalid_profiles.append(profiles)
        profiles = default_profiles()
        del profiles["minimax"]["refinement_model"]
        invalid_profiles.append(profiles)
        profiles = default_profiles()
        profiles["minimax"] = []
        invalid_profiles.append(profiles)
        for profiles in invalid_profiles:
            with self.subTest(profiles=repr(profiles)[:100]):
                with self.assertRaises(SettingsError):
                    self.store.update({"profiles": profiles})
                self.assertEqual(self.store.path.read_bytes(), before)
                self.assertEqual(self.store.snapshot(), snapshot)
        for provider in ("zhipu", "", [], False):
            for method in (self.store.has_api_key, self.store.get_api_key):
                with self.assertRaises(SettingsError):
                    method(provider)
            with self.assertRaises(SettingsError):
                self.store.update({"selected_provider": provider})
        for field in ("api_keys", "api_key", "protected_api_keys", "protected_api_key"):
            with self.assertRaises(SettingsError):
                self.store.update({field: {}})
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_corrupt_one_platform_requires_explicit_repair_of_that_platform(self):
        keys = self.seed_keys()
        value = json.loads(self.store.path.read_bytes())
        value["protected_api_keys"]["minimax"] = base64.b64encode(b"synthetic-broken-dpapi").decode("ascii")
        self.store.path.write_text(json.dumps(value), encoding="utf-8")
        loaded = AppSettings(self.root)
        before, snapshot = loaded.path.read_bytes(), loaded.snapshot()
        self.assertTrue(loaded.has_api_key("minimax"))
        self.assertEqual(loaded.get_api_key("volcengine"), keys["volcengine"])
        for updates in (None, {"minimax": None}, {"volcengine": "synthetic-another"}):
            with self.assertRaises(SettingsError):
                loaded.update({"selected_provider": "siliconflow"}, api_keys=updates)
            self.assertEqual(loaded.path.read_bytes(), before)
            self.assertEqual(loaded.snapshot(), snapshot)
        loaded.update({"selected_provider": "minimax"}, api_key="")
        keys["minimax"] = ""
        self.assert_keys(AppSettings(self.root), keys)
        backups = list(self.root.glob("app-settings.corrupt-*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), before)
        for key in ("synthetic-volcengine-key", "synthetic-minimax-key", "synthetic-siliconflow-key"):
            self.assertNotIn(key.encode(), backups[0].read_bytes())
            self.assertNotIn(key, repr(loaded.snapshot()))

    def test_repair_failure_preserves_all_ciphertexts_and_no_secret_backup(self):
        self.seed_keys()
        value = json.loads(self.store.path.read_bytes())
        value["protected_api_keys"]["minimax"] = "YnJva2Vu"
        value["protected_api_keys"]["siliconflow"] = "YnJva2Vu"
        self.store.path.write_text(json.dumps(value), encoding="utf-8")
        loaded = AppSettings(self.root)
        before, snapshot = loaded.path.read_bytes(), loaded.snapshot()
        with self.assertRaises(SettingsError):
            loaded.update({}, api_keys={"minimax": "synthetic-fixed"})
        self.assertEqual(list(self.root.glob("app-settings.corrupt-*.bak")), [])
        with patch.object(app_settings.os, "replace", side_effect=OSError("synthetic-new-key")):
            with self.assertRaises(SettingsError) as caught:
                loaded.update({}, api_keys={"minimax": "synthetic-fixed", "siliconflow": ""})
        self.assertNotIn("synthetic", str(caught.exception))
        self.assertEqual(loaded.path.read_bytes(), before)
        self.assertEqual(loaded.snapshot(), snapshot)
        backups = list(self.root.glob("app-settings.corrupt-*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), before)
        self.assertNotIn(b"synthetic-fixed", backups[0].read_bytes())
        self.assertEqual(list(self.root.glob(".app-settings-*.tmp")), [])
        loaded.update({}, api_keys={"minimax": "synthetic-fixed", "siliconflow": ""})
        self.assertEqual(AppSettings(self.root).get_api_key("minimax"), "synthetic-fixed")
        self.assertFalse(AppSettings(self.root).has_api_key("siliconflow"))

    def test_v2_migration_keeps_styles_flat_fields_and_ciphertext_without_writing(self):
        key, old, before = SettingsTests.write_legacy(self, version=2)
        old["styles"] = [{"id": "custom-a", "name": "旧自定风格", "prompt": "旧模板\n第二行"}]
        self.store.path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
        before = self.store.path.read_bytes()
        loaded = AppSettings(self.root)
        self.assertFalse(loaded.load_error)
        snapshot = loaded.snapshot()
        self.assertEqual(snapshot["styles"], old["styles"])
        self.assertEqual(snapshot["version"], 4)
        for field in ("api_endpoint", "generation_model", "refinement_model"):
            self.assertEqual(snapshot[field], old[field])
            self.assertEqual(snapshot["profiles"]["volcengine"][field], old[field])
        self.assertEqual(snapshot["profiles"]["minimax"], default_profiles()["minimax"])
        self.assertEqual(snapshot["profiles"]["siliconflow"], default_profiles()["siliconflow"])
        self.assertEqual(loaded.get_api_key(), key)
        self.assertEqual(loaded.path.read_bytes(), before)
        with patch.object(app_settings.win32crypt, "CryptProtectData",
                          side_effect=AssertionError("migration must retain ciphertext")):
            loaded.update({"selected_provider": "minimax"})
        saved = json.loads(loaded.path.read_bytes())
        self.assertEqual(saved["protected_api_keys"]["volcengine"], old["protected_api_key"])
        self.assertEqual(saved["profiles"]["volcengine"]["generation_model"], old["generation_model"])
        self.assertEqual(AppSettings(self.root).get_api_key("volcengine"), key)
        self.assertFalse(AppSettings(self.root).has_api_key())

    def test_adding_new_key_during_v1_migration_preserves_legacy_key(self):
        key, old, _before = SettingsTests.write_legacy(self)
        loaded = AppSettings(self.root)
        loaded.update({"selected_provider": "minimax"}, api_keys={"minimax": "synthetic-new-minimax"})
        disk = json.loads(loaded.path.read_bytes())
        self.assertEqual(disk["version"], 4)
        self.assertEqual(disk["protected_api_keys"]["volcengine"], old["protected_api_key"])
        self.assert_keys(AppSettings(self.root), {"volcengine": key, "minimax": "synthetic-new-minimax",
                                                "siliconflow": ""})
        self.assertEqual(style_prompt(loaded.snapshot(), "enhance"), old["style_prompts"]["enhance"])

    def test_schema3_unknown_or_malformed_credentials_preserve_original(self):
        self.seed_keys()
        valid = json.loads(self.store.path.read_bytes())
        invalid = []
        for value in (None, [], "synthetic", {"zhipu": ""}, {"minimax": None}, {"minimax": "not-base64"}):
            case = deepcopy(valid)
            case["protected_api_keys"] = value
            invalid.append(case)
        case = deepcopy(valid)
        case["protected_api_key"] = valid["protected_api_keys"]["volcengine"]
        invalid.append(case)
        case = deepcopy(valid)
        del case["protected_api_keys"]
        invalid.append(case)
        case = deepcopy(valid)
        case["api_endpoint"] = "https://synthetic.invalid/ambiguous"
        invalid.append(case)
        for value in invalid:
            self.store.path.write_text(json.dumps(value), encoding="utf-8")
            before = self.store.path.read_bytes()
            loaded = AppSettings(self.root)
            self.assertTrue(loaded.load_error)
            self.assertNotIn("synthetic", loaded.load_error)
            with self.assertRaises(SettingsError):
                loaded.get_api_key("minimax")
            with self.assertRaises(SettingsError):
                loaded.update({}, api_keys={"minimax": "synthetic-repair"})
            self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(list(self.root.glob("app-settings.corrupt-*.bak")), [])

    def test_schema3_partial_credential_map_fills_empty_without_reencrypting(self):
        self.seed_keys()
        value = json.loads(self.store.path.read_bytes())
        ciphertext = value["protected_api_keys"]["volcengine"]
        value["protected_api_keys"] = {"volcengine": ciphertext}
        self.store.path.write_text(json.dumps(value), encoding="utf-8")
        before = self.store.path.read_bytes()
        loaded = AppSettings(self.root)
        self.assertFalse(loaded.load_error)
        self.assert_keys(loaded, {"volcengine": "synthetic-volcengine-key", "minimax": "", "siliconflow": ""})
        self.assertEqual(loaded.path.read_bytes(), before)
        with patch.object(app_settings.win32crypt, "CryptProtectData",
                          side_effect=AssertionError("must retain existing ciphertext")):
            loaded.update({})
        saved = json.loads(loaded.path.read_bytes())
        self.assertEqual(saved["protected_api_keys"], {"volcengine": ciphertext, "minimax": "", "siliconflow": "",
                                                          "openai_compat": "", "text_ai": ""})

    def test_multi_provider_concurrent_stale_stores_cannot_drop_other_credentials(self):
        keys = self.seed_keys()
        original = json.loads(self.store.path.read_bytes())["protected_api_keys"]
        stores = [AppSettings(self.root), AppSettings(self.root)]
        barrier = threading.Barrier(2)
        def save(store, provider):
            barrier.wait(timeout=3)
            try:
                store.update({"selected_provider": provider}, api_keys={provider: "synthetic-updated-" + provider})
                return provider
            except SettingsError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(save, stores[0], "minimax"), pool.submit(save, stores[1], "siliconflow")]
            winners = [future.result(timeout=5) for future in results]
        self.assertEqual(winners.count(None), 1)
        provider = next(item for item in winners if item is not None)
        keys[provider] = "synthetic-updated-" + provider
        loaded = AppSettings(self.root)
        self.assert_keys(loaded, keys)
        self.assertEqual(loaded.snapshot()["selected_provider"], provider)
        saved = json.loads(loaded.path.read_bytes())["protected_api_keys"]
        for key_provider in keys:
            if key_provider != provider:
                self.assertEqual(saved[key_provider], original[key_provider])

    def test_same_store_serializes_independent_key_updates(self):
        keys = self.seed_keys()
        barrier = threading.Barrier(2)
        def save(provider):
            barrier.wait(timeout=3)
            self.store.update({"selected_provider": provider}, api_keys={provider: "synthetic-concurrent-" + provider})
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(save, provider) for provider in ("minimax", "siliconflow")]
            for future in futures:
                future.result(timeout=5)
        keys.update(minimax="synthetic-concurrent-minimax", siliconflow="synthetic-concurrent-siliconflow")
        self.assert_keys(AppSettings(self.root), keys)

    def test_winerror_transient_replace_retries_without_changing_atomic_contract(self):
        keys = self.seed_keys()
        before, snapshot = self.store.path.read_bytes(), self.store.snapshot()
        ciphertexts = json.loads(before)["protected_api_keys"]
        stale = AppSettings(self.root)
        original = app_settings.os.replace
        original_sleep = app_settings.time.sleep
        denied = PermissionError(13, "synthetic-secret-must-not-leak")
        denied.winerror = 5
        attempts, sleeps = [], []
        def once(*args):
            self.assertEqual(self.store.path.read_bytes(), before)
            self.assertEqual(self.store.snapshot(), snapshot)
            if not attempts:
                attempts.append(("injected", 5))
                raise denied
            try:
                result = original(*args)
            except OSError as exc:
                attempts.append(("real_failure", getattr(exc, "winerror", None)))
                raise
            attempts.append(("success", None))
            return result
        def observe_sleep(delay):
            sleeps.append(delay)
            original_sleep(delay)
        with patch.object(app_settings.os, "replace", side_effect=once), \
                patch.object(app_settings.time, "sleep", side_effect=observe_sleep):
            self.store.update({"selected_provider": "minimax"}, api_keys={"minimax": "synthetic-after-retry"})
        # Full-suite Windows runs can add a real scanner denial after the injected one.
        self.assertEqual(attempts[0], ("injected", 5))
        self.assertEqual(attempts[-1], ("success", None))
        self.assertEqual(sum(kind == "injected" for kind, _code in attempts), 1)
        self.assertEqual(sum(kind == "success" for kind, _code in attempts), 1)
        for kind, code in attempts[1:-1]:
            self.assertEqual(kind, "real_failure")
            self.assertIn(code, (5, 32))
        self.assertLessEqual(len(attempts), 4)
        self.assertEqual(sleeps, [0.02, 0.05, 0.1][:len(attempts) - 1])
        self.assertLessEqual(sum(sleeps), 0.2)
        keys["minimax"] = "synthetic-after-retry"
        committed = self.store.path.read_bytes()
        saved = json.loads(committed)
        self.assertEqual(saved["selected_provider"], "minimax")
        self.assertEqual(saved["profiles"], snapshot["profiles"])
        for provider in ("volcengine", "siliconflow"):
            self.assertEqual(saved["protected_api_keys"][provider], ciphertexts[provider])
        self.assertNotEqual(saved["protected_api_keys"]["minimax"], ciphertexts["minimax"])
        loaded = AppSettings(self.root)
        self.assert_keys(loaded, keys)
        self.assertEqual(self.store.snapshot(), loaded.snapshot())
        with self.assertRaises(SettingsError):
            stale.update({"selected_provider": "siliconflow"}, api_keys={"siliconflow": "synthetic-stale-key"})
        self.assertEqual(self.store.path.read_bytes(), committed)
        self.assert_keys(AppSettings(self.root), keys)
        self.assertEqual(list(self.root.glob(".app-settings-*.tmp")), [])

    def test_persistent_winerror_replace_preserves_disk_memory_and_keys(self):
        keys = self.seed_keys()
        before, snapshot = self.store.path.read_bytes(), self.store.snapshot()
        denied = PermissionError(13, "synthetic-secret-must-not-leak")
        denied.winerror = 32
        with patch.object(app_settings.os, "replace", side_effect=denied) as replace:
            with self.assertRaises(SettingsError) as caught:
                self.store.update({"selected_provider": "siliconflow"}, api_keys={"minimax": "", "siliconflow": "synthetic-retry"})
        self.assertEqual(replace.call_count, 4)
        self.assertNotIn("synthetic", str(caught.exception))
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(self.store.snapshot(), snapshot)
        self.assert_keys(self.store, keys)
        self.assertEqual(list(self.root.glob(".app-settings-*.tmp")), [])
        other_error = PermissionError(13, "synthetic-unrelated-failure")
        other_error.winerror = 87
        with patch.object(app_settings.os, "replace", side_effect=other_error) as replace:
            with self.assertRaises(SettingsError):
                self.store.update({}, api_keys={"minimax": "synthetic-new"})
        self.assertEqual(replace.call_count, 1)
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assert_keys(self.store, keys)

    def test_replace_retry_rechecks_conflicts_instead_of_overwriting_external_update(self):
        keys = self.seed_keys()
        snapshot = self.store.snapshot()
        denied = PermissionError(13, "synthetic-secret-must-not-leak")
        denied.winerror = 5
        def replace_and_change(*args):
            self.store.path.write_bytes(b"external-change-during-retry")
            raise denied
        with patch.object(app_settings.os, "replace", side_effect=replace_and_change) as replace:
            with self.assertRaises(SettingsError):
                self.store.update({"selected_provider": "minimax"}, api_keys={"minimax": "synthetic-new"})
        self.assertEqual(replace.call_count, 1)
        self.assertEqual(self.store.path.read_bytes(), b"external-change-during-retry")
        self.assertEqual(self.store.snapshot(), snapshot)
        self.assert_keys(self.store, keys)
        self.assertEqual(list(self.root.glob(".app-settings-*.tmp")), [])

    def test_maximum_valid_key_and_profile_text_and_oversized_file(self):
        profiles = default_profiles()
        profiles["minimax"]["api_endpoint"] = "https://synthetic.invalid/" + "x" * (2048 - len("https://synthetic.invalid/"))
        profiles["minimax"]["generation_model"] = "x" * 256
        profiles["minimax"]["refinement_model"] = "r" * 256
        self.store.update({"profiles": profiles}, api_keys={"minimax": "k" * 8192})
        loaded = AppSettings(self.root)
        self.assertEqual(loaded.get_api_key("minimax"), "k" * 8192)
        self.assertEqual(loaded.snapshot()["profiles"], profiles)
        oversized = b"x" * (256 * 1024 + 1)
        self.store.path.write_bytes(oversized)
        loaded = AppSettings(self.root)
        self.assertTrue(loaded.load_error)
        with self.assertRaises(SettingsError):
            loaded.update({}, api_keys={"minimax": "synthetic-fix"})
        self.assertEqual(self.store.path.read_bytes(), oversized)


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
