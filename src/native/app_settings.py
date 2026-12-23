"""Independent application preferences; credentials never enter draft snapshots."""
from __future__ import annotations

import base64
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import uuid
import stat
import weakref
from urllib.parse import urlsplit

import win32crypt

try:
    from .ai_config import DEFAULT_STYLES, migrate_legacy_styles, normalize_styles, style_entries
    from .image_platforms import (ALL_PROVIDER_DEFAULTS, PROVIDER_DEFAULTS,
                                  default_profiles)
except ImportError:
    from ai_config import DEFAULT_STYLES, migrate_legacy_styles, normalize_styles, style_entries
    from image_platforms import ALL_PROVIDER_DEFAULTS, PROVIDER_DEFAULTS, default_profiles

STYLE_PRESETS = [(item["id"], item["name"], item["prompt"])
                 for item in style_entries({"styles": DEFAULT_STYLES})]
RATIO_CHOICES = [("original", "跟随原图"), ("1:1", "1:1"), ("4:3", "4:3"),
                 ("3:4", "3:4"), ("16:9", "16:9"), ("9:16", "9:16")]
DEFAULT_ENDPOINT = PROVIDER_DEFAULTS["volcengine"]["api_endpoint"]
DEFAULT_MODEL = PROVIDER_DEFAULTS["volcengine"]["generation_model"]
_API_FIELDS = {"api_endpoint", "generation_model", "refinement_model"}
_TEXT_AI_FIELDS = {"api_endpoint", "model"}
# Example defaults for an OpenAI-compatible text helper; any endpoint/model may replace them.
TEXT_AI_DEFAULTS = {"api_endpoint": "https://api.deepseek.com", "model": "deepseek-chat"}
# Credential namespaces: image providers plus the text AI helper (optional key).
CREDENTIAL_PROVIDERS = tuple(ALL_PROVIDER_DEFAULTS) + ("text_ai",)
_DEFAULTS = {
    "version": 4, "export_directory": "",
    "description_include_absolute_paths": True, "description_grouped": True,
    "always_on_top": False, "paste_image_naming": "sequence",
    "selected_provider": "volcengine", "profiles": default_profiles(),
    "text_ai": deepcopy(TEXT_AI_DEFAULTS),
    "default_ratio": "original", "default_beautify_save": "new",
    "styles": deepcopy(DEFAULT_STYLES),
}
DEFAULTS = deepcopy(_DEFAULTS)
DEFAULTS.update(DEFAULTS["profiles"][DEFAULTS["selected_provider"]])
DEFAULTS["style_prompts"] = {key: prompt for key, _label, prompt in STYLE_PRESETS}
_KEY_FIELD = "protected_api_key"
_KEYS_FIELD = "protected_api_keys"
_ENTROPY = b"DraftBox.Native.AppSettings.v1"
_UI_FORBIDDEN = 1  # CRYPTPROTECT_UI_FORBIDDEN, current-user scope (no LOCAL_MACHINE).
_MAX_FILE_BYTES = 256 * 1024
_PATH_LOCKS = weakref.WeakValueDictionary()
_PATH_LOCKS_GUARD = threading.Lock()


def _settings_lock(path):
    # Serialise separate stores for the same file before the optimistic byte check.
    key = os.path.normcase(os.path.abspath(path))
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[key] = lock
        return lock


class SettingsError(ValueError):
    """A safe, fixed message suitable for showing in the settings dialog."""


def _read_existing(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or path.is_symlink()
            or getattr(info, "st_file_attributes", 0) & 0x400 or info.st_size > _MAX_FILE_BYTES):
        raise SettingsError("设置文件无法读取，原文件已保留。")
    with path.open("rb") as stream:
        data = stream.read(_MAX_FILE_BYTES + 1)
    if len(data) > _MAX_FILE_BYTES:
        raise SettingsError("设置文件无法读取，原文件已保留。")
    return data


def _replace_checked(temporary, path, source_bytes):
    # Windows scanners can briefly deny a replace after reading the old JSON.
    # Retry only those transient Windows errors, checking for conflicts each time.
    delays = (0.02, 0.05, 0.1)
    for attempt in range(len(delays) + 1):
        if _read_existing(path) != source_bytes:
            raise SettingsError("设置文件已变化，请重新打开设置。")
        try:
            os.replace(temporary, path)
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 32) or attempt == len(delays):
                raise
            time.sleep(delays[attempt])


def _validate(values: dict) -> dict:
    if not isinstance(values, dict):
        raise SettingsError("设置字段无效。")
    result = deepcopy(values)
    if type(result.get("version")) is not int or result["version"] not in (1, 2, 3, 4):
        raise SettingsError("设置版本不受支持。")
    expected = set(_DEFAULTS)
    if result["version"] < 4:
        expected = expected - {"text_ai"}
    if result["version"] < 3:
        expected = expected - {"selected_provider", "profiles"} | _API_FIELDS
    if result["version"] == 1:
        expected = expected - {"styles"} | {"style_prompts"}
    if set(result) != expected:
        raise SettingsError("设置字段无效。")
    try:
        if result["version"] == 1:
            prompts = result.pop("style_prompts")
            if not isinstance(prompts, dict) or set(prompts) != set(DEFAULTS["style_prompts"]):
                raise ValueError("风格模板无效。")
            result["styles"] = migrate_legacy_styles(prompts)
        else:
            result["styles"] = normalize_styles(result["styles"])
    except ValueError as exc:
        raise SettingsError(str(exc)) from None
    for key in ("description_include_absolute_paths", "description_grouped", "always_on_top"):
        if type(result[key]) is not bool:
            raise SettingsError("设置选项无效。")
    if result["version"] < 3:
        profiles = default_profiles()
        profiles["volcengine"] = {key: result.pop(key) for key in _API_FIELDS}
        result.update(selected_provider="volcengine", profiles=profiles)
    if result["version"] < 4:
        # v3 files predate the openai_compat profile; add any missing profiles.
        profiles = result["profiles"]
        for provider, defaults in ALL_PROVIDER_DEFAULTS.items():
            profiles.setdefault(provider, deepcopy(defaults))
        result["text_ai"] = deepcopy(TEXT_AI_DEFAULTS)
    result["version"] = 4
    _validate_text(result["export_directory"], 32767)
    _validate_provider(result["selected_provider"])
    if not isinstance(result["profiles"], dict) or set(result["profiles"]) != set(ALL_PROVIDER_DEFAULTS):
        raise SettingsError("平台设置无效。")
    for provider, profile in result["profiles"].items():
        _validate_profile(profile)
    _validate_text_ai(result["text_ai"])
    if not isinstance(result["paste_image_naming"], str) or result["paste_image_naming"] not in ("sequence", "timestamp"):
        raise SettingsError("图片命名方式无效。")
    if not isinstance(result["default_ratio"], str) or result["default_ratio"] not in dict(RATIO_CHOICES):
        raise SettingsError("图片比例无效。")
    if not isinstance(result["default_beautify_save"], str) or result["default_beautify_save"] not in ("new", "overwrite"):
        raise SettingsError("美化保存方式无效。")
    return result


def _validate_text(value, limit):
    if (not isinstance(value, str) or len(value) > limit
            or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise SettingsError("设置内容无效。")


def _validate_provider(provider):
    if not isinstance(provider, str) or provider not in ALL_PROVIDER_DEFAULTS:
        raise SettingsError("平台设置无效。")
    return provider


def _validate_credential(provider):
    if not isinstance(provider, str) or provider not in CREDENTIAL_PROVIDERS:
        raise SettingsError("平台设置无效。")
    return provider


def _valid_https_url(value):
    _validate_text(value, 2048)
    try:
        endpoint = urlsplit(value)
        return bool(endpoint.scheme == "https" and endpoint.hostname and endpoint.username is None
                    and endpoint.password is None and not endpoint.fragment and endpoint.port != 0
                    and not any(c.isspace() for c in value) and "\\" not in value)
    except ValueError:
        return False


def _validate_profile(profile):
    if not isinstance(profile, dict) or set(profile) != _API_FIELDS:
        raise SettingsError("平台设置字段无效。")
    for key in _API_FIELDS:
        _validate_text(profile[key], 2048 if key == "api_endpoint" else 256)
    if not _valid_https_url(profile["api_endpoint"]):
        raise SettingsError("API地址须为有效的HTTPS地址。")
    if not profile["generation_model"].strip():
        raise SettingsError("请填写生成模型。")


def _valid_http_url(value):
    _validate_text(value, 2048)
    try:
        endpoint = urlsplit(value)
        return bool(endpoint.scheme in ("http", "https") and endpoint.hostname
                    and endpoint.username is None and endpoint.password is None
                    and not endpoint.fragment and endpoint.port != 0
                    and not any(c.isspace() for c in value) and "\\" not in value)
    except ValueError:
        return False


def _validate_text_ai(config):
    if not isinstance(config, dict) or set(config) != _TEXT_AI_FIELDS:
        raise SettingsError("文本AI设置字段无效。")
    _validate_text(config["api_endpoint"], 2048)
    _validate_text(config["model"], 256)
    if not _valid_http_url(config["api_endpoint"]):
        raise SettingsError("文本AI地址须为有效的HTTP(S)地址。")
    if not config["model"].strip():
        raise SettingsError("请填写文本AI模型。")


def _entropy(provider):
    # Keep existing Volcengine blobs readable without re-encrypting on migration.
    return _ENTROPY if provider == "volcengine" else _ENTROPY + b":" + provider.encode("ascii")


def _validate_api_key(api_key):
    if (not isinstance(api_key, str) or len(api_key) > 8192
            or any(ord(c) < 33 or ord(c) > 126 for c in api_key)):
        raise SettingsError("API密钥格式无效。")


def _decrypt(protected, provider):
    if not protected:
        return ""
    try:
        _description, data = win32crypt.CryptUnprotectData(
            base64.b64decode(protected, validate=True), _entropy(provider),
            None, None, _UI_FORBIDDEN)
        result = data.decode("utf-8")
        _validate_api_key(result)
        if not result:
            raise ValueError
        return result
    except Exception:
        raise SettingsError("API密钥无法解密，原设置已保留。") from None


class AppSettings:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "app-settings.json"
        self._lock = _settings_lock(self.path)
        self._values = deepcopy(_DEFAULTS)
        self._protected = dict.fromkeys(CREDENTIAL_PROVIDERS, "")
        self._source_bytes = None
        self.load_error = ""
        try:
            raw = _read_existing(self.path)
            if raw is not None:
                if len(raw) > _MAX_FILE_BYTES:
                    raise ValueError
                value = json.loads(raw)
                if not isinstance(value, dict):
                    raise ValueError
                if value.get("version") in (1, 2):
                    protected = {"volcengine": value.pop(_KEY_FIELD)}
                else:
                    protected = value.pop(_KEYS_FIELD)
                if (not isinstance(protected, dict)
                        or set(protected) - set(CREDENTIAL_PROVIDERS)):
                    raise ValueError
                for ciphertext in protected.values():
                    if not isinstance(ciphertext, str):
                        raise ValueError
                    if ciphertext:
                        base64.b64decode(ciphertext, validate=True)
                self._values = _validate(value)
                self._protected.update(protected)
                self._source_bytes = raw
        except (OSError, ValueError, TypeError, KeyError, UnicodeError):
            self._values = deepcopy(_DEFAULTS)
            self._protected = dict.fromkeys(CREDENTIAL_PROVIDERS, "")
            self.load_error = "设置文件无法读取，原文件已保留。"

    def snapshot(self) -> dict:
        with self._lock:
            result = deepcopy(self._values)
            result.update(result["profiles"][result["selected_provider"]])
            result["style_prompts"] = {item["id"]: item["prompt"]
                                       for item in style_entries(result)}
            return result

    def has_api_key(self, provider=None) -> bool:
        with self._lock:
            provider = self._values["selected_provider"] if provider is None else _validate_credential(provider)
            return bool(self._protected[provider])

    def get_api_key(self, provider=None) -> str:
        with self._lock:
            if self.load_error:
                raise SettingsError(self.load_error)
            provider = self._values["selected_provider"] if provider is None else _validate_credential(provider)
            return _decrypt(self._protected[provider], provider)

    def update(self, changes: dict, api_key=None, api_keys=None) -> dict:
        with self._lock:
            if self.load_error:
                raise SettingsError(self.load_error)
            if not isinstance(changes, dict) or set(changes) - set(DEFAULTS):
                raise SettingsError("设置字段无效。")
            if "styles" in changes and "style_prompts" in changes:
                raise SettingsError("风格设置不能同时使用两种格式。")
            if "profiles" in changes and _API_FIELDS.intersection(changes):
                raise SettingsError("平台设置不能同时使用两种格式。")
            if api_key is not None and api_keys is not None:
                raise SettingsError("API密钥不能同时使用两种格式。")
            values = deepcopy(self._values)
            updates = deepcopy(changes)
            if "style_prompts" in updates:
                prompts = updates["style_prompts"]
                allowed = {item["id"] for item in values["styles"]} | {"none"}
                if (not isinstance(prompts, dict) or set(prompts) - allowed
                        or prompts.get("none", "") != ""):
                    raise SettingsError("风格模板无效。")
                for item in values["styles"]:
                    if item["id"] in prompts:
                        item["prompt"] = prompts[item["id"]]
                del updates["style_prompts"]
            provider = _validate_provider(updates.get("selected_provider", values["selected_provider"]))
            for key in _API_FIELDS.intersection(updates):
                values["profiles"][provider][key] = updates.pop(key)
            values.update(updates)
            values = _validate(values)
            if api_keys is not None and (not isinstance(api_keys, dict)
                                         or set(api_keys) - set(CREDENTIAL_PROVIDERS)):
                raise SettingsError("API密钥平台无效。")
            key_updates = dict(api_keys or {})
            if api_key is not None:
                key_updates[provider] = api_key
            for key in key_updates.values():
                if key is not None:
                    _validate_api_key(key)
            protected = dict(self._protected)
            repair_credential = False
            # An explicit replacement/clear can repair a foreign or damaged credential,
            # but first preserve the complete old configuration as a private backup.
            for key_provider, ciphertext in protected.items():
                if not ciphertext:
                    continue
                try:
                    _decrypt(ciphertext, key_provider)
                except SettingsError:
                    if key_updates.get(key_provider) is None:
                        raise
                    repair_credential = True
            for key_provider, key in key_updates.items():
                if key is None:
                    continue
                protected[key_provider] = ""
                if key:
                    try:
                        encrypted = win32crypt.CryptProtectData(key.encode("utf-8"),
                            "DraftBox API credential", _entropy(key_provider), None, None, _UI_FORBIDDEN)
                        protected[key_provider] = base64.b64encode(encrypted).decode("ascii")
                    except Exception:
                        raise SettingsError("API密钥无法加密，原设置已保留。") from None
            payload = dict(values, **{_KEYS_FIELD: protected})
            encoded = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
            if len(encoded) > _MAX_FILE_BYTES:
                raise SettingsError("设置内容超过大小限制。")
            temporary = None
            try:
                current = _read_existing(self.path)
                if current != self._source_bytes:
                    raise SettingsError("设置文件已变化，请重新打开设置。")
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fd, name = tempfile.mkstemp(prefix=".app-settings-", suffix=".tmp", dir=self.path.parent)
                temporary = Path(name)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(encoded)
                    stream.flush()
                    os.fsync(stream.fileno())
                if _read_existing(self.path) != self._source_bytes:
                    raise SettingsError("设置文件已变化，请重新打开设置。")
                if repair_credential:
                    backup = self.path.with_name("app-settings.corrupt-" + uuid.uuid4().hex + ".bak")
                    with backup.open("xb") as stream:
                        stream.write(self._source_bytes)
                        stream.flush()
                        os.fsync(stream.fileno())
                _replace_checked(temporary, self.path, self._source_bytes)
                temporary = None
            except SettingsError:
                raise
            except OSError:
                raise SettingsError("设置保存失败，原设置已保留。") from None
            finally:
                if temporary is not None:
                    try:
                        temporary.unlink(missing_ok=True)
                    except OSError:
                        pass
            self._values, self._protected, self._source_bytes = values, protected, encoded
            return self.snapshot()
