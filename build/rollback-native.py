"""Restore the pre-native entries while retaining all native data.

The old HTML remains read-only: reverting links does not reverse-migrate new
edits into IndexedDB. The exact original HTML and native backup remain available.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import os
import sys
import uuid


def _installer():
    path = Path(__file__).with_name("install-native.py")
    spec = importlib.util.spec_from_file_location("draftbox_native_installer", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rollback(backup_dir: Path) -> dict:
    installer = _installer()
    manifest = json.loads((backup_dir.resolve() / "install-report.json").read_text(encoding="utf-8-sig"))
    with installer.native_data_lock(Path(manifest["data_dir"])):
        return _rollback(backup_dir, installer)


def _rollback(backup_dir: Path, installer) -> dict:
    backup = backup_dir.resolve()
    report_path = backup / "install-report.json"
    manifest = json.loads(report_path.read_text(encoding="utf-8-sig"))
    if manifest.get("schema") != "draftbox-native-install-v1" or manifest.get("status") != "installed":
        raise RuntimeError("安装记录不是可回滚的已安装状态")
    if (len(manifest.get("shortcuts", [])) != 3 or
            len({record["path"] for record in manifest["shortcuts"]}) != 3 or
            any(Path(record["path"]).suffix.lower() != ".lnk" for record in manifest["shortcuts"])):
        raise RuntimeError("三个入口的安装记录无效")
    destination, data = Path(manifest["install_dir"]), Path(manifest["data_dir"])
    installer.assert_not_running(destination, data, Path(manifest["legacy_profile"]) if manifest.get("legacy_profile") else None,
                                 check_lock=False)
    integration, storage, migration = installer.load_native(destination)
    token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8]
    result = {"schema": "draftbox-native-rollback-v1", "status": "preparing", "data_dir": str(data),
              "native_data_retained": True, "legacy_write_enabled": False, "restored": [],
              "original_html_backup": manifest.get("legacy_original", manifest["legacy_html"])["backup"],
              "warning": "新版编辑未写回旧 IndexedDB；旧入口保留只读，不能自动覆盖新版目录。"}
    output = backup / f"rollback-{token}.json"
    store = storage.Storage(data)
    try:
        result["description"] = store.describe()
        native_backup = backup / f"native-data-{token}.zip"
        store.export_backup(native_backup)
        result["native_backup"] = str(native_backup)
        result["native_backup_sha256"] = installer.digest(native_backup)
        result["edited_since_install"] = result["description"] != manifest["description"]
    finally:
        store.close()
    # Verify every original artifact before making the first entry change.
    originals = [*manifest["shortcuts"], manifest["legacy_html"]]
    if manifest.get("legacy_original"):
        originals.append(manifest["legacy_original"])
    for record in originals:
        if record["exists"]:
            original = Path(record["backup"]).resolve()
            if not original.is_relative_to(backup) or installer.digest(original) != record["sha256"]:
                raise RuntimeError("原入口备份损坏，停止回滚")
    preserved_html = Path(manifest["legacy_html"]["backup"])
    retired_html = (preserved_html.read_bytes() if manifest.get("frozen_source") else
        migration.make_retired_html(preserved_html.read_text(encoding="utf-8-sig")).encode("utf-8"))
    # Preserve the installed entry bytes too, so partial rollback is reviewable.
    result["native_entries"] = [installer.file_snapshot(Path(record["path"]),
        backup / f"rollback-{token}-entries/{index}.lnk") for index, record in enumerate(manifest["shortcuts"])]
    result["native_html"] = installer.file_snapshot(Path(manifest["legacy_html"]["path"]),
                                                    backup / f"rollback-{token}-entries/retired.html")
    protocol = manifest["protocol"]
    result["native_protocol"] = installer.registry_snapshot(
        Path(protocol["path"]) if protocol["kind"] == "file" else None)
    installer.write_json(output, result)
    moved_current = restored_previous = False
    retained = destination.with_name(f".{destination.name}-rolledback-{token}")
    previous = Path(manifest["previous_install"]) if manifest.get("previous_install") else None
    if previous is not None and previous != destination.with_name(f".{destination.name}-previous-{manifest['token']}"):
        raise RuntimeError("旧原生程序备份位置不符")
    try:
        legacy_path = Path(manifest["legacy_html"]["path"])
        if not legacy_path.is_file() or installer.digest(legacy_path) != manifest["legacy_html"]["sha256"]:
            installer.atomic_bytes(legacy_path, retired_html)
        for record in manifest["shortcuts"]:
            installer.restore_file(record, backup)
            result["restored"].append(record["path"])
        installer.restore_registry(manifest["protocol"])
        result["protocol_restored"] = True
        if destination.exists():
            os.replace(destination, retained)
            moved_current = True
            result["retained_native_program"] = str(retained)
        if previous is not None and previous.exists():
            os.replace(previous, destination)
            restored_previous = True
            result["previous_native_program_restored"] = str(destination)
        result["status"] = "rolled_back_read_only"
        manifest["status"] = "rolled_back_read_only"
        manifest["rollback_report"] = str(output)
        installer.write_json(report_path, manifest)
        installer.write_json(output, result)
        return {**result, "report": str(output)}
    except Exception as error:
        recovery_errors = []
        try:
            if restored_previous:
                os.replace(destination, previous)
            if moved_current:
                os.replace(retained, destination)
        except Exception as restore_error:
            recovery_errors.append(str(restore_error))
        for record in [*result["native_entries"], result["native_html"]]:
            try:
                installer.restore_file(record, backup)
            except Exception as restore_error:
                recovery_errors.append(str(restore_error))
        try:
            installer.restore_registry(result["native_protocol"])
        except Exception as restore_error:
            recovery_errors.append(str(restore_error))
        result.update(status="failed", error=str(error), recovery_errors=recovery_errors,
                      automatic_recovery_complete=not recovery_errors)
        installer.write_json(output, result)
        raise RuntimeError(f"回滚未完成；原生数据保留；报告：{output}") from error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup-dir", type=Path, required=True)
    try:
        print(json.dumps(rollback(parser.parse_args().backup_dir), ensure_ascii=False, indent=2))
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
