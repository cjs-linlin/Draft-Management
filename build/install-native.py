"""Transactional, per-user DraftBox native installation (no shell launcher).

Real entry switching requires a verified application-level migration report.
--shortcuts-root and --protocol-state-file redirect all shell/registry writes
for isolated exercises. This script never opens Explorer or modifies a profile.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET

PROJECT = Path(__file__).resolve().parents[1]
NATIVE_SOURCE = PROJECT / "src/native"
REQUIRED = ("app.pyw", "ui.py", "storage.py", "migration.py", "legacy_export.js", "windows_integration.py",
            "app_settings.py", "ai_config.py", "image_platforms.py", "ui_controls.py", "volcengine_images.py", "ai_widgets.py", "settings_dialog.py",
            "theme.py", "window_chrome.py", "ui_baseline.py", "interaction_feedback.py", "openai_text.py", "thumbnails.py")
UI_KIT_FILES = frozenset((
    "ui-kit/tokens.css", "ui-kit/components.css", "ui-kit/loaders.css",
    "ui-kit/README.md", "ui-kit/assets/fonts/Inter-latin-1.woff2", "ui-kit/assets/fonts/OFL.txt",
    "ui-kit.css", "theme-override.css", "theme-spec.json",
))
PROTOCOL_KEY = r"Software\Classes\draftbox-folder"


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def replace_file(source: Path, destination: Path) -> None:
    """Bound transient Windows file-access failures without changing ACLs."""
    for attempt in range(8):
        try:
            os.replace(source, destination)
            return
        except OSError as error:
            if getattr(error, "winerror", None) not in {5, 32, 33} or attempt == 7:
                raise
            time.sleep(min(0.05 * (attempt + 1), 0.2))


def atomic_bytes(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}-{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            path.chmod(path.stat().st_mode | stat.S_IWRITE)
        replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def file_snapshot(path: Path, backup: Path, shortcut: bool = False, integration=None) -> dict:
    record = {"path": str(path.resolve()), "exists": path.is_file()}
    if record["exists"]:
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup)
        record.update(backup=str(backup.resolve()), sha256=digest(path),
                      attributes=getattr(path.stat(), "st_file_attributes", None))
        if shortcut:
            record["shortcut"] = integration.read_shortcut(path)
    return record


def restore_file(record: dict, backup_root: Path) -> None:
    path = Path(record["path"])
    if record["exists"]:
        backup = Path(record["backup"]).resolve()
        if not backup.is_relative_to(backup_root.resolve()) or digest(backup) != record["sha256"]:
            raise RuntimeError("入口备份路径或哈希无效")
        atomic_bytes(path, backup.read_bytes())
        shutil.copystat(backup, path)
        if os.name == "nt" and record.get("attributes") is not None:
            import ctypes
            if not ctypes.windll.kernel32.SetFileAttributesW(str(path), record["attributes"]):
                raise ctypes.WinError()
    elif path.exists():
        path.chmod(path.stat().st_mode | stat.S_IWRITE)
        path.unlink()


def registry_snapshot(state_file: Path | None = None) -> dict:
    if state_file is not None:
        return {"kind": "file", "path": str(state_file.resolve()),
                "exists": state_file.exists(),
                "content": base64.b64encode(state_file.read_bytes()).decode("ascii") if state_file.exists() else None}
    import winreg
    def read(key_path):
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ)
        except FileNotFoundError:
            return None
        with key:
            values, children = [], {}
            for index in range(winreg.QueryInfoKey(key)[1]):
                name, value, kind = winreg.EnumValue(key, index)
                values.append({"name": name, "type": kind,
                               "value": base64.b64encode(value).decode("ascii") if isinstance(value, bytes) else value,
                               "binary": isinstance(value, bytes)})
            for index in range(winreg.QueryInfoKey(key)[0]):
                child = winreg.EnumKey(key, index)
                children[child] = read(key_path + "\\" + child)
            return {"values": values, "children": children}
    return {"kind": "registry", "key": PROTOCOL_KEY, "tree": read(PROTOCOL_KEY)}


def restore_registry(snapshot: dict) -> None:
    if snapshot["kind"] == "file":
        path = Path(snapshot["path"])
        if snapshot["exists"]:
            atomic_bytes(path, base64.b64decode(snapshot["content"], validate=True))
        else:
            path.unlink(missing_ok=True)
        return
    if snapshot["kind"] != "registry" or snapshot["key"] != PROTOCOL_KEY:
        raise ValueError("非本应用协议快照")
    import winreg
    def remove(path):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
                children = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
            for child in children:
                remove(path + "\\" + child)
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            pass
    def write(path, tree):
        if tree is None:
            return
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE) as key:
            for item in tree["values"]:
                value = base64.b64decode(item["value"], validate=True) if item["binary"] else item["value"]
                winreg.SetValueEx(key, item["name"], 0, item["type"], value)
        for name, child in tree["children"].items():
            write(path + "\\" + name, child)
    remove(PROTOCOL_KEY)
    write(PROTOCOL_KEY, snapshot["tree"])


def load_native(source: Path):
    # Bind modules to the explicit source path, including migration.py's
    # adjacent JavaScript. Never reuse a module from another installation.
    modules = []
    for name in ("windows_integration", "storage", "migration"):
        alias = "_draftbox_install_" + uuid.uuid4().hex + "_" + name
        spec = importlib.util.spec_from_file_location(alias, source.resolve() / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[alias] = module
        spec.loader.exec_module(module)
        modules.append(module)
    return tuple(modules)


def verify_pythonw(path: Path) -> None:
    if path.name.lower() != "pythonw.exe" or not path.is_file():
        raise RuntimeError("找不到明确的 pythonw.exe")
    if path.resolve().parent != Path(sys.executable).resolve().parent:
        raise RuntimeError("pythonw 必须属于已通过依赖自检的当前 Python 运行环境")
    with path.open("rb") as stream:
        if stream.read(2) != b"MZ":
            raise RuntimeError("pythonw 不是有效 Windows 程序")
        stream.seek(0x3C)
        offset = struct.unpack("<I", stream.read(4))[0]
        stream.seek(offset)
        if stream.read(4) != b"PE\0\0":
            raise RuntimeError("pythonw PE 标记无效")
        stream.seek(offset + 24 + 68)
        if struct.unpack("<H", stream.read(2))[0] != 2:
            raise RuntimeError("pythonw 不是无控制台 GUI 程序")


def verify_dependencies() -> dict:
    import PySide6
    from PySide6 import QtCore, QtWidgets, QtMultimedia
    from PySide6 import QtNetwork
    import win32crypt
    import pythoncom
    from win32com.propsys import propsys
    import psutil
    return {"python": sys.version.split()[0], "PySide6": PySide6.__version__, "Qt": QtCore.qVersion(),
            "QtNetwork": True, "DPAPI": True}


@contextmanager
def native_data_lock(data_dir: Path):
    """Use exactly the QLockFile used by app.pyw; hold across entry changes."""
    from PySide6 import QtCore
    if not data_dir.is_dir():
        raise RuntimeError("原生数据目录不存在")
    lock = QtCore.QLockFile(str(data_dir.resolve() / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        raise RuntimeError("草稿箱仍在运行或原生数据正被使用，请正常关闭后重试")
    try:
        yield lock
    finally:
        if lock.isLocked():
            lock.unlock()


def _option_values(args: list[str], option: str) -> list[str]:
    values = []
    for index, argument in enumerate(args):
        if argument == option and index + 1 < len(args):
            values.append(args[index + 1])
        elif argument.startswith(option + "="):
            values.append(argument[len(option) + 1:])
    return values


def _same_path(value: str, expected: Path, cwd: str | None = None) -> bool:
    candidate = Path(value)
    if not candidate.is_absolute():
        if cwd is None:
            return False
        candidate = Path(cwd) / candidate
    return os.path.normcase(str(candidate.resolve())) == os.path.normcase(str(expected.resolve()))


def assert_not_running(install_dir: Path, data_dir: Path, legacy_profile: Path | None,
                       *, check_lock: bool = True) -> None:
    import psutil
    installed_app = install_dir / "app.pyw"
    default_data = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "DraftBoxDesktop/Native"
    for process in psutil.process_iter(["pid", "name"]):
        if process.pid == os.getpid():
            continue
        if (process.info.get("name") or "").lower() not in {"python.exe", "pythonw.exe", "chrome.exe", "msedge.exe"}:
            continue
        try:
            args = process.cmdline() or []
            try:
                cwd = process.cwd()
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                cwd = None
            script_args = [arg for arg in args[1:] if Path(arg).name.casefold() == "app.pyw"]
            is_native = any(_same_path(arg, installed_app, cwd) for arg in script_args)
            values = _option_values(args, "--data-dir")
            is_native |= any(_same_path(value, data_dir, cwd) for value in values)
            if script_args and not values and _same_path(str(default_data), data_dir):
                # app.pyw's documented no-argument data directory, including
                # a source-tree instance rather than the installed script.
                is_native = True
            is_legacy = legacy_profile is not None and any(
                _same_path(value, legacy_profile, cwd) for value in _option_values(args, "--user-data-dir"))
            if is_native or is_legacy:
                raise RuntimeError(f"草稿箱仍在运行（PID {process.pid}），请正常关闭后重试")
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue
    if check_lock:
        with native_data_lock(data_dir):
            pass


def verify_cutover(report: dict, migration_module, legacy_html: Path) -> dict:
    if report.get("cutover_ready") is not True:
        raise RuntimeError("完整包尚无持续只读冻结凭据，停止入口切换")
    return migration_module.verify_frozen_export(report.get("source"), legacy_html,
        Path(report["package_path"]), report["package_sha256"])


def verify_migration(report_path: Path, data_dir: Path, storage_module,
                     migration_module, legacy_html: Path) -> dict:
    report = json.loads(report_path.read_text(encoding="utf-8-sig"))
    if report.get("schema") != "draftbox-native-migration-report-v1" or report.get("status") != "verified":
        raise RuntimeError("迁移报告尚未完成完整导入核验")
    if not Path(report.get("data_dir", "")).is_absolute() or Path(report["data_dir"]).resolve() != data_dir.resolve():
        raise RuntimeError("迁移报告不属于当前原生数据目录")
    package = Path(report.get("package_path", ""))
    if not package.is_absolute() or not package.is_file() or digest(package) != report.get("package_sha256"):
        raise RuntimeError("完整迁移包缺失或哈希不符")
    if not (data_dir / "draftbox.sqlite3").is_file():
        raise RuntimeError("原生数据目录不存在或为空")
    store = storage_module.Storage(data_dir)
    try:
        description = store.describe()  # Includes verification of every asset.
        if description != report.get("description"):
            raise RuntimeError("原生库与迁移报告不一致，停止入口切换")
    finally:
        store.close()
    verify_cutover(report, migration_module, legacy_html)
    return report


def validate_svg(path: Path, source: Path) -> None:
    relative = path.relative_to(source)
    if relative.parent != Path("icons") or not re.fullmatch(r"[a-z0-9-]+\.svg", path.name):
        raise RuntimeError("SVG 只能位于受控 icons 目录")
    content = path.read_bytes()
    if len(content) > 256 * 1024 or b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
        raise RuntimeError("SVG 容量或声明不受支持")
    root = ET.fromstring(content)
    allowed = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "title", "desc"}
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise RuntimeError("SVG 根节点无效")
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] not in allowed:
            raise RuntimeError("SVG 含不受支持的元素")
        for attribute, value in element.attrib.items():
            name = attribute.rsplit("}", 1)[-1].casefold()
            if name.startswith("on") or name in {"href", "style"} or "url(" in value.casefold():
                raise RuntimeError("SVG 不接受脚本或外部资源引用")
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtCore import QByteArray
    if not QSvgRenderer(QByteArray(content)).isValid():
        raise RuntimeError("SVG 无法由 Qt 渲染")


def validate_source(source: Path) -> list[Path]:
    for name in (*REQUIRED, *UI_KIT_FILES):
        if not (source / name).is_file():
            raise RuntimeError(f"原生程序不完整：缺少 {name}")
    files = []
    for path in source.rglob("*"):
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise RuntimeError("程序源目录不接受符号链接")
        if path.is_file() and "__pycache__" not in path.parts and (path.suffix.lower() in {".py", ".pyw", ".ico", ".js", ".svg"} or path.relative_to(source).as_posix() in UI_KIT_FILES):
            if path.suffix.lower() in {".py", ".pyw"}:
                compile(path.read_text(encoding="utf-8-sig"), str(path), "exec")
            if path.suffix.lower() == ".svg":
                validate_svg(path, source)
            files.append(path)
    spec = json.loads((source / 'theme-spec.json').read_text(encoding='utf-8'))
    manifest = spec.get('baseline', spec)['files']
    listed = {item['path'] for item in manifest}
    if not UI_KIT_FILES - {'theme-spec.json', 'theme-override.css'} <= listed <= UI_KIT_FILES - {'theme-spec.json'}:
        raise RuntimeError('界面基线清单不完整或包含未受管文件')
    for item in manifest:
        if digest(source / item['path']) != item['sha256']:
            raise RuntimeError('界面基线摘要不一致：' + item['path'])
    ui_source = '\n'.join(path.read_text(encoding='utf-8-sig') for path in files if path.suffix.lower() in {'.py','.pyw'})
    required_icons = set(re.findall(r"glyph\s*=\s*['\"]([a-z0-9-]+)['\"]", ui_source))
    required_icons.update(re.findall(r"icon\(['\"]([a-z0-9-]+)['\"]\)", ui_source))
    if any(not (source / "icons" / f"{name}.svg").is_file() for name in required_icons):
        raise RuntimeError("UI 图标资源不完整")
    return files


def install(args, *, after_entry=None) -> dict:
    if getattr(args,"update",False):
        return update_native(args,after_switch=after_entry)
    if not args.migration_report:
        raise RuntimeError("首次安装必须提供已核验的完整迁移报告")
    with native_data_lock(args.data_dir.resolve()) as lock:
        return _install(args, after_entry=after_entry, data_lock=lock)


def data_fingerprints(data: Path) -> dict:
    """Read bytes only: an updater never opens or migrates the user's SQLite."""
    result={}
    def visit(folder):
        for path in folder.iterdir():
            if (path.is_symlink() or (hasattr(path,'is_junction') and path.is_junction()) or
                    path.lstat().st_file_attributes & 0x400):
                raise RuntimeError('数据目录包含链接，停止程序更新')
            if path.is_dir():
                visit(path)
            elif path.is_file() and path.name!='instance.lock':
                result[path.relative_to(data).as_posix()]=digest(path)
    visit(data)
    return result


def update_native(args, *, after_switch=None) -> dict:
    source,destination,data=args.source_dir.resolve(),args.install_dir.resolve(),args.data_dir.resolve()
    if not destination.is_dir() or not (destination/'app.pyw').is_file():
        raise RuntimeError('没有可更新的原生安装')
    if not (data/'draftbox.sqlite3').is_file():
        raise RuntimeError('原生主数据库不存在')
    for first,second in ((source,destination),(data,destination)):
        if first==second or first.is_relative_to(second) or second.is_relative_to(first):
            raise RuntimeError('程序源、安装和数据目录必须分离')
    for path in (source,destination,data):
        if path.is_symlink() or (hasattr(path,'is_junction') and path.is_junction()):
            raise RuntimeError('更新目录不接受链接')
    files=validate_source(source)
    dependencies=verify_dependencies()
    verify_pythonw(args.pythonw)
    token=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-update-')+uuid.uuid4().hex[:8]
    backup=(args.backup_dir or destination.parent/'native-backups'/token).resolve()
    if backup.exists() or backup==destination or backup.is_relative_to(destination) or destination.is_relative_to(backup):
        raise RuntimeError('更新备份目录已存在或与程序重叠')
    if backup==data or backup.is_relative_to(data) or data.is_relative_to(backup):
        raise RuntimeError('程序备份不能包含主数据目录')
    if backup==source or backup.is_relative_to(source) or source.is_relative_to(backup):
        raise RuntimeError('更新备份不能与源程序重叠')
    stage=destination.with_name('.'+destination.name+'-update-'+token)
    moved=switched=False
    with native_data_lock(data):
        assert_not_running(destination,data,legacy_profile=None,check_lock=False)
        before=data_fingerprints(data)
        backup.mkdir(parents=True)
        report={'schema':'draftbox-native-update-v1','status':'preparing','install_dir':str(destination),
                'data_dir':str(data),'source_dir':str(source),'backup_dir':str(backup),
                'dependencies':dependencies,'files':{},'data_before':before,'shortcuts_modified':False}
        try:
            stage.mkdir()
            for path in files:
                relative=path.relative_to(source)
                target=stage/relative
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(path,target)
                if digest(path)!=digest(target):
                    raise RuntimeError('更新程序复制哈希不符')
                report['files'][relative.as_posix()]=digest(target)
            verification=backup/'runtime-check.json'
            checked=subprocess.run([str(args.pythonw.resolve()),str(stage/'app.pyw'),'--verify-install','--output',str(verification)],
                cwd=stage,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
                timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
            if checked.returncode!=0 or not verification.is_file() or json.loads(verification.read_text(encoding='utf-8')).get('status')!='ok':
                raise RuntimeError('更新程序隔离启动检查失败')
            # A second process must not have appeared between staging and swap.
            assert_not_running(destination,data,legacy_profile=None,check_lock=False)
            if data_fingerprints(data)!=before:
                raise RuntimeError('准备期间数据发生变化，停止更新')
            write_json(backup/'update-report.json',report)
            os.replace(destination,backup/'previous-native')
            moved=True
            os.replace(stage,destination)
            switched=True
            if after_switch:
                after_switch(0)
            for relative,expected in report['files'].items():
                if digest(destination/relative)!=expected:
                    raise RuntimeError('切换后的程序哈希不符')
            if data_fingerprints(data)!=before:
                raise RuntimeError('数据发生变化，保留数据并回退程序')
            report.update(status='updated',data_unchanged=True)
            write_json(backup/'update-report.json',report)
            return {'status':'updated','install_dir':str(destination),'report':str(backup/'update-report.json'),
                    'data_unchanged':True,'launch':None}
        except Exception as error:
            recovery_error=None
            try:
                if switched and destination.exists():
                    os.replace(destination,backup/'failed-native')
                if moved and (backup/'previous-native').exists():
                    os.replace(backup/'previous-native',destination)
            except Exception as rollback_error:
                recovery_error=type(rollback_error).__name__
            report.update(status='failed',error_type=type(error).__name__,program_recovered=recovery_error is None,
                          recovery_error=recovery_error)
            write_json(backup/'update-report.json',report)
            raise RuntimeError('原生更新失败，主数据保留；报告：'+str(backup/'update-report.json')) from error


def _install(args, *, after_entry=None, data_lock=None) -> dict:
    source, destination, data = args.source_dir.resolve(), args.install_dir.resolve(), args.data_dir.resolve()
    if destination == source or source.is_relative_to(destination) or destination.is_relative_to(source):
        raise RuntimeError("安装目录必须与源目录隔离")
    if data == destination or data.is_relative_to(destination) or destination.is_relative_to(data):
        raise RuntimeError("程序与数据目录必须分离")
    files = validate_source(source)
    dependencies = verify_dependencies()
    verify_pythonw(args.pythonw)
    integration, storage, migration = load_native(source)
    shortcuts = integration.shortcut_paths(args.shortcuts_root)
    if args.shortcuts_root is None and any(not path.is_file() for path in shortcuts.values()):
        raise RuntimeError("无法定位原有三个草稿箱快捷方式，停止真实入口切换")
    assert_not_running(destination, data, args.legacy_profile, check_lock=False)
    verified = verify_migration(args.migration_report, data, storage, migration, args.legacy_html)
    if not args.legacy_html.is_file():
        raise RuntimeError("旧安装 HTML 不存在，停止切换")
    icon_source = source / "app.ico"
    if not icon_source.exists():
        icon_source = source.parent / "app.ico"
    if not icon_source.is_file():
        raise RuntimeError("缺少草稿箱图标")
    token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8]
    backup = (args.backup_dir or destination.parent / "native-backups" / token).resolve()
    if backup.exists():
        raise RuntimeError("备份目录已存在，不能覆盖")
    if backup == destination or backup.is_relative_to(destination) or destination.is_relative_to(backup):
        raise RuntimeError("备份目录不能与安装目录重叠")
    backup.mkdir(parents=True)
    manifest = {"schema": "draftbox-native-install-v1", "status": "preparing", "token": token,
                "install_dir": str(destination), "data_dir": str(data), "source_dir": str(source),
                "pythonw": str(args.pythonw.resolve()), "app_id": integration.APP_ID,
                "dependencies": dependencies, "migration_report": str(args.migration_report.resolve()),
                "migration_package_sha256": verified["package_sha256"], "description": verified["description"],
                "frozen_source": verified["source"],
                "legacy_profile": str(args.legacy_profile.resolve()) if args.legacy_profile else None,
                "shortcuts": [], "protocol": registry_snapshot(args.protocol_state_file),
                "legacy_html": file_snapshot(args.legacy_html, backup / "legacy/草稿箱.html"),
                "legacy_original": file_snapshot(Path(verified["source"]["backup"]), backup / "legacy/original.html"),
                "previous_install": None, "files": {}, "launch": None,
                "validation_limits": ["未执行任务栏点击、分组视觉验收或中文输入法验收"]}
    for name, path in shortcuts.items():
        manifest["shortcuts"].append(file_snapshot(path, backup / f"shortcuts/{name}.lnk", True, integration))
    write_json(backup / "install-report.json", manifest)
    stage = destination.with_name(f".{destination.name}-stage-{token}")
    previous = destination.with_name(f".{destination.name}-previous-{token}")
    moved_old = installed = False
    launch = None
    try:
        stage.mkdir(parents=True)
        for path in files:
            relative = path.relative_to(source)
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            if digest(path) != digest(target):
                raise RuntimeError("原生文件复制哈希不符")
            manifest["files"][relative.as_posix()] = digest(target)
        shutil.copy2(icon_source, stage / "app.ico")
        manifest["files"]["app.ico"] = digest(stage / "app.ico")
        if destination.exists():
            os.replace(destination, previous)
            moved_old = True
            manifest["previous_install"] = str(previous)
        os.replace(stage, destination)
        installed = True
        assert_not_running(destination, data, args.legacy_profile, check_lock=False)
        verify_cutover(verified, migration, args.legacy_html)
        manifest["retired_html_sha256"] = digest(args.legacy_html)
        # A legacy process could have been opened during copying. Never launch
        # a second writer merely because the initial preflight was clear.
        assert_not_running(destination, data, args.legacy_profile, check_lock=False)
        manifest["entry_checks"] = {}
        for index, (name, path) in enumerate(shortcuts.items()):
            manifest["entry_checks"][name] = integration.write_shortcut(
                path, args.pythonw, destination / "app.pyw", data, destination / "app.ico")
            if after_entry is not None:
                after_entry(index)
        verify_cutover(verified, migration, args.legacy_html)
        manifest["status"] = "installed"
        write_json(backup / "install-report.json", manifest)
        if not args.no_launch:
            data_lock.unlock()  # app.pyw must acquire its own instance.lock.
            launch = subprocess.Popen([str(args.pythonw.resolve()), str(destination / "app.pyw"),
                                       "--data-dir", str(data)], cwd=destination,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
            time.sleep(1)
            if launch.poll() is not None:
                raise RuntimeError("原生程序启动即退出")
            manifest["launch"] = {"pid": launch.pid, "alive_after_seconds": 1,
                                  "window_or_taskbar_verified": False}
        write_json(backup / "install-report.json", manifest)
        return {"status": "installed", "backup_dir": str(backup), "report": str(backup / "install-report.json"),
                "install_dir": str(destination), "launch": manifest["launch"]}
    except Exception as error:
        # Once an application is alive it can already have committed edits.
        # Keep its committed installation and read-only legacy HTML intact;
        # a normal close followed by rollback is the safe recovery path.
        if launch is not None and launch.poll() is None:
            manifest.update(status="installed", post_launch_error=str(error),
                            launch={"pid": launch.pid, "window_or_taskbar_verified": False})
            try:
                write_json(backup / "install-report.json", manifest)
            except OSError:
                pass  # The pre-launch committed installation record exists.
            raise RuntimeError(f"原生程序已运行，保留当前安装与数据；正常关闭后可回滚；报告：{backup / 'install-report.json'}") from error
        recovery_errors = []
        keep_read_only = True  # Latest export stays frozen even if installation fails.
        if launch is not None:
            try:
                store = storage.Storage(data)
                try:
                    changed_since_export = store.describe() != verified["description"]
                    if changed_since_export:
                        store.export_backup(backup / "failed-launch-native-data.zip")
                finally:
                    store.close()
            except Exception as check_error:
                keep_read_only = True
                recovery_errors.append(f"启动后数据检查失败，旧版保持只读：{check_error}")
        records = [*manifest["shortcuts"], manifest["legacy_html"]]
        for record in records:
            try:
                restore_file(record, backup)
            except Exception as restore_error:
                recovery_errors.append(str(restore_error))
        try:
            restore_registry(manifest["protocol"])
        except Exception as restore_error:
            recovery_errors.append(str(restore_error))
        try:
            if installed and destination.exists():
                os.replace(destination, destination.with_name(f".{destination.name}-failed-{token}"))
            if moved_old and previous.exists():
                os.replace(previous, destination)
        except Exception as restore_error:
            recovery_errors.append(str(restore_error))
        manifest.update(status="failed", error=str(error), recovery_errors=recovery_errors,
                        automatic_recovery_complete=not recovery_errors,
                        legacy_write_enabled=not keep_read_only)
        write_json(backup / "install-report.json", manifest)
        raise RuntimeError(f"安装失败：{error}；恢复报告：{backup / 'install-report.json'}") from error


def parser() -> argparse.ArgumentParser:
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--source-dir", type=Path, default=NATIVE_SOURCE)
    result.add_argument("--install-dir", type=Path, default=local / "Programs/DraftBox/native")
    result.add_argument("--data-dir", type=Path, default=local / "DraftBoxDesktop/Native")
    result.add_argument("--migration-report", type=Path)
    result.add_argument("--update", action="store_true", help="只更新已有原生程序，不迁移数据或改写入口")
    result.add_argument("--legacy-html", type=Path, default=local / "Programs/DraftBox/草稿箱.html")
    result.add_argument("--legacy-profile", type=Path, default=local / "DraftBoxDesktop/ChromeProfile")
    result.add_argument("--shortcuts-root", type=Path)
    result.add_argument("--protocol-state-file", "--protocol-backup-file", type=Path, dest="protocol_state_file")
    result.add_argument("--backup-dir", type=Path)
    result.add_argument("--pythonw", type=Path, default=Path(sys.executable).with_name("pythonw.exe"))
    result.add_argument("--no-launch", action="store_true")
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(install(parser().parse_args()), ensure_ascii=False, indent=2))
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
