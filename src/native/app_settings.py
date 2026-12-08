"""Independent application preferences; credentials never enter draft snapshots."""
from __future__ import annotations

import base64
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import threading
import uuid
import stat
import weakref
from urllib.parse import urlsplit

import win32crypt

try:
    from .ai_config import DEFAULT_STYLES, migrate_legacy_styles, normalize_styles, style_entries
except ImportError:
    from ai_config import DEFAULT_STYLES, migrate_legacy_styles, normalize_styles, style_entries

STYLE_PRESETS = [(item["id"], item["name"], item["prompt"])
                 for item in style_entries({"styles": DEFAULT_STYLES})]
RATIO_CHOICES = [("original", "跟随原图"), ("1:1", "1:1"), ("4:3", "4:3"),
                 ("3:4", "3:4"), ("16:9", "16:9"), ("9:16", "9:16")]
DEFAULT_ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/images/generations"
DEFAULT_MODEL = "doubao-seedream-4-0-20260415"
_DEFAULTS = {
    "version": 2, "export_directory": "",
    "description_include_absolute_paths": True, "description_grouped": True,
    "always_on_top": False, "paste_image_naming": "sequence",
    "api_endpoint": DEFAULT_ENDPOINT, "generation_model": DEFAULT_MODEL,
    "refinement_model": "", "default_ratio": "original", "default_beautify_save": "new",
    "styles": deepcopy(DEFAULT_STYLES),
}
DEFAULTS = deepcopy(_DEFAULTS)
DEFAULTS["style_prompts"] = {key: prompt for key, _label, prompt in STYLE_PRESETS}
_KEY_FIELD = "protected_api_key"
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


def _validate(values: dict) -> dict:
    if not isinstance(values, dict):
        raise SettingsError("设置字段无效。")
    result = deepcopy(values)
    if type(result.get("version")) is not int or result["version"] not in (1, 2):
        raise SettingsError("设置版本不受支持。")
    expected = set(_DEFAULTS)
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
            result["version"] = 2
        else:
            result["styles"] = normalize_styles(result["styles"])
    except ValueError as exc:
        raise SettingsError(str(exc)) from None
    for key in ("description_include_absolute_paths", "description_grouped", "always_on_top"):
        if type(result[key]) is not bool:
            raise SettingsError("设置选项无效。")
    limits = {"export_directory": 32767, "api_endpoint": 2048,
              "generation_model": 256, "refinement_model": 256}
    for key, limit in limits.items():
        value = result[key]
        if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
            raise SettingsError("设置内容无效。")
    try:
        endpoint = urlsplit(result["api_endpoint"])
        valid_url = (endpoint.scheme == "https" and endpoint.hostname and endpoint.username is None
                     and endpoint.password is None and not endpoint.fragment and endpoint.port != 0
                     and not any(c.isspace() for c in result["api_endpoint"])
                     and "\\" not in result["api_endpoint"])
    except ValueError:
        valid_url = False
    if not valid_url:
        raise SettingsError("API地址须为有效的HTTPS地址。")
    if not result["generation_model"].strip():
        raise SettingsError("请填写生成模型。")
    if result["paste_image_naming"] not in ("sequence", "timestamp"):
        raise SettingsError("图片命名方式无效。")
    if not isinstance(result["default_ratio"], str) or result["default_ratio"] not in dict(RATIO_CHOICES):
        raise SettingsError("图片比例无效。")
    if result["default_beautify_save"] not in ("new", "overwrite"):
        raise SettingsError("美化保存方式无效。")
    return result


class AppSettings:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "app-settings.json"
        self._lock = _settings_lock(self.path)
        self._values = deepcopy(_DEFAULTS)
        self._protected = ""
        self._source_bytes = None
        self.load_error = ""
        try:
            raw = _read_existing(self.path)
            if raw is not None:
                if len(raw) > _MAX_FILE_BYTES:
                    raise ValueError
                value = json.loads(raw)
                if not isinstance(value, dict) or _KEY_FIELD not in value:
                    raise ValueError
                protected = value.pop(_KEY_FIELD)
                if not isinstance(protected, str):
                    raise ValueError
                if protected:
                    base64.b64decode(protected, validate=True)
                self._values = _validate(value)
                self._protected = protected
                self._source_bytes = raw
        except (OSError, ValueError, TypeError, UnicodeError):
            self._values = deepcopy(_DEFAULTS)
            self._protected = ""
            self.load_error = "设置文件无法读取，原文件已保留。"

    def snapshot(self) -> dict:
        with self._lock:
            result = deepcopy(self._values)
            result["style_prompts"] = {item["id"]: item["prompt"]
                                       for item in style_entries(result)}
            return result

    def has_api_key(self) -> bool:
        with self._lock:
            return bool(self._protected)

    def get_api_key(self) -> str:
        with self._lock:
            if self.load_error:
                raise SettingsError(self.load_error)
            if not self._protected:
                return ""
            try:
                _description, data = win32crypt.CryptUnprotectData(
                    base64.b64decode(self._protected, validate=True), _ENTROPY,
                    None, None, _UI_FORBIDDEN)
                result = data.decode("utf-8")
                if not result or len(result) > 8192 or any(ord(c) < 33 or ord(c) > 126 for c in result):
                    raise ValueError
                return result
            except Exception:
                raise SettingsError("API密钥无法解密，原设置已保留。") from None

    def update(self, changes: dict, api_key=None) -> dict:
        with self._lock:
            if self.load_error:
                raise SettingsError(self.load_error)
            if not isinstance(changes, dict) or set(changes) - set(DEFAULTS):
                raise SettingsError("设置字段无效。")
            if "styles" in changes and "style_prompts" in changes:
                raise SettingsError("风格设置不能同时使用两种格式。")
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
            values.update(updates)
            values = _validate(values)
            protected = self._protected
            repair_credential = False
            # An explicit replacement/clear can repair a foreign or damaged credential,
            # but first preserve the complete old configuration as a private backup.
            if protected:
                try:
                    self.get_api_key()
                except SettingsError:
                    if api_key is None:
                        raise
                    repair_credential = True
            if api_key is not None:
                if not isinstance(api_key, str) or len(api_key) > 8192:
                    raise SettingsError("API密钥格式无效。")
                if api_key and any(ord(c) < 33 or ord(c) > 126 for c in api_key):
                    raise SettingsError("API密钥格式无效。")
                protected = ""
                if api_key:
                    try:
                        encrypted = win32crypt.CryptProtectData(api_key.encode("utf-8"),
                            "DraftBox API credential", _ENTROPY, None, None, _UI_FORBIDDEN)
                        protected = base64.b64encode(encrypted).decode("ascii")
                    except Exception:
                        raise SettingsError("API密钥无法加密，原设置已保留。") from None
            payload = dict(values, **{_KEY_FIELD: protected})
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
                os.replace(temporary, self.path)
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
