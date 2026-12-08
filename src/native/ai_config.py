"""Validated, ordered image styles; the final no-style entry is virtual."""
from __future__ import annotations

from copy import deepcopy
import unicodedata


DEFAULT_STYLES = [
    {"id": "enhance", "name": "高清增强", "prompt": "在保持主体、构图和原意的前提下提升清晰度、细节和画面质量，避免过度锐化。"},
    {"id": "minimal", "name": "极简高级", "prompt": "保持主体和原意，以克制的色彩、简洁的背景和精致细节呈现极简高级质感。"},
    {"id": "soft_light", "name": "柔和光影", "prompt": "保持主体和原意，优化柔和自然的光影与色彩，呈现舒适通透的画面。"},
    {"id": "commercial", "name": "商业质感", "prompt": "保持主体和原意，优化材质、光影和细节，呈现专业商业摄影质感。"},
    {"id": "illustration", "name": "插画风", "prompt": "保持主体特征与画面信息，将画面转化为协调、精致的插画风格。"},
]
_LEGACY_STYLES = deepcopy(DEFAULT_STYLES)
_NONE = {"id": "none", "name": "无", "prompt": ""}


def _valid_label(value):
    return (isinstance(value, str) and bool(value.strip())
            and not any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in value))


def normalize_styles(items) -> list:
    """Validate without renaming IDs, dropping entries, or mutating the caller."""
    if not isinstance(items, list):
        raise ValueError("风格列表无效。")
    result, seen = [], set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"id", "name", "prompt"}:
            raise ValueError("风格内容无效。")
        key, name, prompt = item["id"], item["name"], item["prompt"]
        if not _valid_label(key) or key == "none" or key in seen:
            raise ValueError("风格标识无效。")
        if not _valid_label(name):
            raise ValueError("请填写有效的风格名称。")
        if (not isinstance(prompt, str) or len(prompt) > 8000 or "\x00" in prompt
                or any(unicodedata.category(c) == "Cs" for c in prompt)):
            raise ValueError("风格模板内容无效。")
        seen.add(key)
        result.append({"id": key, "name": name, "prompt": prompt})
    return result


def migrate_legacy_styles(mapping) -> list:
    """Retain v1 templates and their original labels, including empty prompts."""
    allowed = {item["id"] for item in _LEGACY_STYLES} | {"none"}
    if not isinstance(mapping, dict) or set(mapping) - allowed or mapping.get("none", "") != "":
        raise ValueError("风格模板无效。")
    result = deepcopy(_LEGACY_STYLES)
    for item in result:
        if item["id"] in mapping:
            item["prompt"] = mapping[item["id"]]
    return normalize_styles(result)


def style_entries(config) -> list:
    """Return detached configurable entries followed by the fixed no-style item."""
    if not isinstance(config, dict):
        raise ValueError("风格配置无效。")
    items = (normalize_styles(config["styles"]) if "styles" in config
             else migrate_legacy_styles(config.get("style_prompts", {})))
    return items + [dict(_NONE)]


def style_prompt(config, style_id) -> str:
    return next((item["prompt"] for item in style_entries(config)
                 if item["id"] == style_id), "")
