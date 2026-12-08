"""One-time, application-level legacy export. Never opens a Chrome profile."""
from __future__ import annotations

import json
import hashlib
from pathlib import Path
import re
import zipfile

FORMAT = "draftbox-migration-v1"
TOKEN = re.compile(r"[A-Za-z0-9-]{16,80}\Z")
BOOTSTRAP = "$('newCategory').disabled=true;$('uploadBtn').disabled=true;boot().finally(()=>{$('newCategory').disabled=false;$('uploadBtn').disabled=false});"
MARKER = "/* draftbox-native-migration-v1 */"


def export_filename(token: str) -> str:
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise ValueError("迁移标识格式不正确。")
    return f"draftbox-migration-{token}.zip"


def _transform(original_html: str, mode: str, token: str = "") -> str:
    if not isinstance(original_html, str) or MARKER in original_html:
        raise ValueError("旧 HTML 已包含迁移模式，不能重复注入。")
    # Fail closed when the legacy implementation changes; never append a script
    # outside its closure or silently use the ordinary disk-snapshot exporter.
    required = (BOOTSTRAP, "async function createZip(entries)",
                "function download(blob,name)", "let state=initial()",
                "indexedDB.open('local-draft-box-v1',1)")
    if any(original_html.count(anchor) != 1 for anchor in required):
        raise ValueError("旧 HTML 与已验证导出基线不匹配，未修改入口。")
    script = Path(__file__).with_name("legacy_export.js").read_text(encoding="utf-8")
    config = json.dumps({"mode": mode, "token": token}, ensure_ascii=True)
    injected = MARKER + "\nconst legacyMigrationConfig=" + config + ";\n" + script
    return original_html.replace(BOOTSTRAP, injected, 1)


def make_export_html(original_html: str, token: str) -> str:
    """Temporarily replace ONLY the installed HTML; caller must restore it."""
    export_filename(token)
    return _transform(original_html, "export", token)


def make_retired_html(original_html: str, token: str = "") -> str:
    """Keep the legacy data readable without IndexedDB or directory writes."""
    if token:
        export_filename(token)
    return _transform(original_html, "retired", token)


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(2 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_frozen_export(source: dict, legacy_html: Path, package_path: Path, package_sha256: str) -> dict:
    """Shared controller/installer gate. A stopped process alone is insufficient."""
    try:
        if not isinstance(source, dict) or source.get("frozen") is not True or source.get("export_succeeded") is not True:
            raise ValueError("旧入口缺少持续只读冻结凭据，未批准切换。")
        token = source.get("token")
        export_filename(token)
        receipt, backup = Path(source["freeze_path"]), Path(source["backup"])
        if not receipt.is_absolute() or not backup.is_absolute() or receipt.stat().st_size > 32768:
            raise ValueError("旧版冻结凭据路径或容量无效。")
        if _file_hash(receipt) != source.get("freeze_sha256"):
            raise ValueError("旧版冻结凭据哈希不匹配。")
        freeze = json.loads(receipt.read_text(encoding="utf-8"))
        if not isinstance(freeze, dict) or any(not Path(freeze[key]).is_absolute() for key in ("legacy_html", "package_path", "original_backup")):
            raise ValueError("旧版冻结凭据必须使用绝对路径。")
        if (freeze.get("schema") != "draftbox-legacy-freeze-v1" or freeze.get("token") != token
                or Path(freeze.get("legacy_html", "")).resolve() != legacy_html.resolve()
                or Path(freeze.get("package_path", "")).resolve() != package_path.resolve()
                or Path(freeze.get("original_backup", "")).resolve() != backup.resolve()
                or _file_hash(package_path) != package_sha256 or freeze.get("package_sha256") != package_sha256):
            raise ValueError("旧版冻结凭据与本次迁移包不匹配，未批准切换。")
        original_hash = _file_hash(backup)
        if original_hash != source.get("html_sha256") or original_hash != freeze.get("original_html_sha256"):
            raise ValueError("原文备份与冻结凭据不匹配，未批准切换。")
        # Preserve CRLF exactly as the controller did when creating the page.
        retired_hash = hashlib.sha256(make_retired_html(backup.read_bytes().decode("utf-8-sig"), token).encode("utf-8")).hexdigest()
        if (retired_hash != source.get("retired_html_sha256") or retired_hash != freeze.get("retired_html_sha256")
                or _file_hash(legacy_html) != retired_hash):
            raise ValueError("旧入口已离开本次只读冻结状态，必须重新完整导出。")
        with zipfile.ZipFile(package_path) as archive:
            manifests = [entry for entry in archive.infolist() if entry.filename == "manifest.json"]
            if len(manifests) != 1 or manifests[0].file_size > 64 * 1024 * 1024:
                raise ValueError("冻结包缺少唯一完整清单。")
            with archive.open(manifests[0]) as stream:
                metadata = json.load(stream)
            if not isinstance(metadata, dict) or metadata.get("format") != FORMAT or not isinstance(metadata.get("export"), dict) or metadata["export"].get("token") != token:
                raise ValueError("冻结包的本次唯一标识不匹配。")
        return freeze
    except (KeyError, TypeError, OSError, zipfile.BadZipFile, json.JSONDecodeError) as error:
        raise ValueError("旧版冻结凭据缺失或损坏，未批准切换。") from error
