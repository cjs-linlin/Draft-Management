"""Real current-user DPAPI against isolated synthetic configuration only."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "native"))
import app_settings
from app_settings import AppSettings, SettingsError, STYLE_PRESETS, RATIO_CHOICES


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
        self.assertEqual([x[0] for x in STYLE_PRESETS],
                         ["enhance", "minimal", "soft_light", "commercial", "illustration", "none"])
        self.assertEqual(RATIO_CHOICES[0], ("original", "跟随原图"))
        value["style_prompts"]["enhance"] = "mutated"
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
        self.assertEqual(loaded.snapshot()["version"], 1)
        with self.assertRaises(SettingsError):
            loaded.update({})
        self.assertEqual(self.store.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
