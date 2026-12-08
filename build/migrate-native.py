"""One-time DraftBox migration, without CDP, desktop input, or profile access.

Running this script is the explicit migration action. Development/tests must use
--package with synthetic data and separate --data-dir/--report-dir/--cache.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
from ctypes import wintypes
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from urllib.parse import unquote, urlsplit

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))
from native.migration import export_filename, make_export_html, make_retired_html, verify_frozen_export

APP_DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "DraftBoxDesktop"
INSTALLED_HTML = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "DraftBox" / "草稿箱.html"
ROOT_ID = re.compile(r"[A-Za-z0-9-]{8,80}\Z")
BINDING_PROOF = "draftbox-migration-binding-v1"


class MigrationError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(2 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, limit: int) -> dict:
    if path.stat().st_size > limit:
        raise MigrationError("本应用标识文件超过容量限制。")
    with path.open(encoding="utf-8-sig") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise MigrationError("本应用标识文件格式无效。")
    return value


def package_metadata(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        manifests = [entry for entry in entries if entry.filename == "manifest.json"]
        if len(manifests) != 1 or manifests[0].file_size > 64 * 1024 * 1024:
            raise MigrationError("迁移包缺少唯一的完整清单或清单过大。")
        with archive.open(manifests[0]) as stream:
            value = json.load(stream)
    if not isinstance(value, dict) or value.get("format") != "draftbox-migration-v1":
        raise MigrationError("不是完整迁移包，不能使用旧版目录快照。")
    return value


def resolve_binding(metadata: dict, cache: Path, requested: Path | None = None) -> dict | None:
    """Fresh selected-handle proof is mandatory; a name/rootId is insufficient."""
    binding = metadata.get("binding")
    if binding is None:
        if requested is not None:
            raise MigrationError("迁移包未绑定目录，不能猜测绑定位置。")
        return None
    if not isinstance(binding, dict) or not isinstance(binding.get("name"), str):
        raise MigrationError("迁移包目录绑定信息无效。")
    name, expected = binding["name"], binding.get("rootId")
    if not name:
        return None
    if expected is not None and (not isinstance(expected, str) or not ROOT_ID.fullmatch(expected)):
        raise MigrationError("迁移包目录标识无效。")
    token = metadata.get("export", {}).get("token")
    proof = binding.get("proof")
    if (not expected or binding.get("status") != "proven" or not isinstance(proof, dict)
            or proof.get("format") != BINDING_PROOF or proof.get("token") != token
            or not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9-]{16,80}", token)):
        return None
    try:
        stored = read_json(cache, 1024 * 1024)
    except (OSError, ValueError, MigrationError):
        return None
    if stored.get("format") != "draftbox-local-folders-v1" or not isinstance(stored.get("roots"), dict):
        return None
    candidates = []
    for identity, value in stored["roots"].items():
        if not isinstance(identity, str) or not ROOT_ID.fullmatch(identity) or not isinstance(value, str):
            continue
        if identity != expected:
            continue
        root = Path(value)
        if not root.is_absolute() or root.name != "草稿箱文件" or root.parent.name.casefold() != name.casefold():
            continue
        if requested is not None and root.parent.resolve() != requested.resolve():
            continue
        try:
            manifest = read_json(root / "草稿箱目录.json", 2 * 1024 * 1024)
            receipt = read_json(root / "草稿箱迁移凭据.json", 16384)
        except (OSError, ValueError, MigrationError):
            continue
        if (manifest.get("format") == "draftbox-files-v1" and manifest.get("rootId") == identity
                and receipt.get("format") == BINDING_PROOF and receipt.get("rootId") == identity
                and receipt.get("token") == token):
            candidates.append({"path": str(root.parent.resolve()), "rootId": identity})
    unique = {(value["path"].casefold(), value["rootId"]): value for value in candidates}
    if len(unique) != 1:
        return None
    return next(iter(unique.values()))


def system_downloads() -> Path:
    from PySide6.QtCore import QStandardPaths
    value = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    if not value or not Path(value).is_absolute():
        raise MigrationError("无法定位系统下载目录。")
    return Path(value)


def split_command_line(command: str) -> list[str]:
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    shell.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    count = ctypes.c_int()
    result = shell.CommandLineToArgvW(command, ctypes.byref(count))
    if not result:
        raise MigrationError("无法核对本应用 Chrome 启动参数。")
    try:
        return [result[index] for index in range(count.value)]
    finally:
        kernel.LocalFree(ctypes.cast(result, ctypes.c_void_p))


def argument(args: list[str], key: str) -> str | None:
    values = []
    for index, item in enumerate(args):
        if item.startswith(key + "="):
            values.append(item[len(key) + 1:])
        elif item == key and index + 1 < len(args):
            values.append(args[index + 1])
    if len(values) > 1:
        raise MigrationError("Chrome 启动参数有歧义。")
    return values[0] if values else None


def same_app_url(value: str | None, html: Path) -> bool:
    if value is None:
        return False
    url = urlsplit(value)
    if url.scheme.casefold() != "file" or url.netloc or url.query or url.fragment:
        return False
    decoded = unquote(url.path)
    if re.match(r"^/[A-Za-z]:/", decoded):
        decoded = decoded[1:]
    return Path(decoded).resolve() == html.resolve()


def profile_processes(profile: Path, html: Path) -> list[dict]:
    if os.name != "nt":
        raise MigrationError("旧版窗口迁移只支持当前 Windows 主机。")
    powershell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    # Static command only; never interpolate paths, tokens or draft content.
    command = "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); @(Get-CimInstance Win32_Process -Filter \"name='chrome.exe'\" | Select-Object ProcessId,ExecutablePath,CommandLine) | ConvertTo-Json -Compress"
    completed = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", command],
                               capture_output=True, encoding="utf-8-sig", check=True,
                               timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
    values = json.loads(completed.stdout or "[]")
    if isinstance(values, dict):
        values = [values]
    matches = []
    for value in values or []:
        if not value.get("CommandLine"):
            continue
        args = split_command_line(value["CommandLine"])
        if argument(args, "--type") is not None:
            continue
        user_dir = argument(args, "--user-data-dir")
        if user_dir is None or Path(user_dir).resolve() != profile.resolve():
            continue
        if not same_app_url(argument(args, "--app"), html):
            raise MigrationError("本应用 ChromeProfile 有非预期入口，未请求关闭。")
        matches.append({"pid": int(value["ProcessId"]), "executable": value.get("ExecutablePath")})
    if len(matches) > 1:
        raise MigrationError("发现多个旧应用主进程，未请求关闭。")
    return matches


def process_windows(pid: int) -> list[tuple[int, str]]:
    user = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    found = []

    @callback_type
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(hwnd):
            size = user.GetWindowTextLengthW(hwnd)
            text = ctypes.create_unicode_buffer(size + 1)
            user.GetWindowTextW(hwnd, text, len(text))
            found.append((int(hwnd), text.value))
        return True

    user.EnumWindows(visit, 0)
    return found


def close_legacy(profile: Path, html: Path, timeout: float = 10) -> bool:
    matches = profile_processes(profile, html)
    if not matches:
        return False
    pid = matches[0]["pid"]
    windows = process_windows(pid)
    if any(title != "草稿箱" for _, title in windows) or len(windows) > 1:
        raise MigrationError("旧应用窗口状态不明确，未请求关闭。")
    if not windows:
        return False  # A background Chrome process has no draft window to close.
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    if not user.PostMessageW(windows[0][0], 0x0010, 0, 0):
        raise MigrationError("旧应用未接受正常关闭请求，未强制结束。")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not process_windows(pid):
            return True
        time.sleep(.2)
    raise MigrationError("旧应用尚未正常关闭，未强制结束。")


def chrome_executable(explicit: Path | None, matches: list[dict]) -> Path:
    if explicit is not None:
        choices = [explicit]
    else:
        choices = [Path(item["executable"]) for item in matches if item.get("executable")]
        for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            if os.environ.get(variable):
                choices.append(Path(os.environ[variable]) / "Google/Chrome/Application/chrome.exe")
    for value in choices:
        if value.is_file() and value.name.casefold() == "chrome.exe":
            return value.resolve()
    raise MigrationError("未找到旧应用使用的 Chrome，未改动入口。")


def launch_legacy(executable: Path, profile: Path, html: Path) -> None:
    subprocess.Popen([str(executable), "--user-data-dir=" + str(profile.resolve()),
                      "--app=" + html.resolve().as_uri()], close_fds=True)


@contextlib.contextmanager
def temporary_export_html(path: Path, output: Path, token: str):
    """Restore failed exports; keep successful exports persistently retired."""
    lock_path = path.with_name(path.name + ".migration.lock")
    try:
        lock = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise MigrationError("已有迁移操作或未完成恢复的迁移锁，未修改旧入口。") from None
    try:
        with os.fdopen(lock, "w", encoding="ascii") as stream:
            stream.write(str(os.getpid()))
        with _replace_export_html(path, output, token) as source:
            yield source
    finally:
        backup = output / "legacy-original.html"
        # If restoration itself failed, keep the lock and the durable original
        # for recovery instead of permitting another transformation of the page.
        freeze_path = output / "legacy-freeze.json"
        safe = not backup.exists() or (path.is_file() and sha256_file(path) == sha256_file(backup))
        if not safe and freeze_path.exists():
            try:
                safe = sha256_file(path) == read_json(freeze_path, 32768)["retired_html_sha256"]
            except (OSError, ValueError, KeyError, MigrationError):
                pass
        if safe:
            lock_path.unlink()


@contextlib.contextmanager
def _replace_export_html(path: Path, output: Path, token: str):
    original = path.read_bytes()
    metadata = path.stat()
    text = original.decode("utf-8-sig")
    replacement = make_export_html(text, token).encode("utf-8")
    backup = output / "legacy-original.html"
    with backup.open("xb") as stream:
        stream.write(original)
        stream.flush()
        os.fsync(stream.fileno())

    def replace(payload):
        temporary = path.with_name(path.name + ".migration-" + token + ".tmp")
        try:
            with temporary.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            # Windows file indexers/scanners can briefly hold a no-delete share.
            # Retry the same atomic operation briefly; persistent denial stops
            # migration and retains the durable backup/lock. No in-place fallback.
            for attempt in range(8):
                try:
                    os.replace(temporary, path)
                    break
                except PermissionError as error:
                    if getattr(error, "winerror", None) not in (5, 32, 33) or attempt == 7:
                        raise
                    time.sleep(.05 * (attempt + 1))
        finally:
            if temporary.exists():
                temporary.unlink()

    changed = False
    source = {"token": token, "html_sha256": hashlib.sha256(original).hexdigest(),
              "backup": str(backup.resolve()), "export_succeeded": False, "frozen": False}
    try:
        replace(replacement)
        changed = True
        yield source
    finally:
        try:
            if changed:
                if source["export_succeeded"]:
                    retired = make_retired_html(text, token).encode("utf-8")
                    replace(retired)
                    os.chmod(path, stat.S_IREAD)
                    freeze = {"schema": "draftbox-legacy-freeze-v1", "token": token,
                        "legacy_html": str(path.resolve()), "original_html_sha256": source["html_sha256"],
                        "original_backup": str(backup.resolve()), "retired_html_sha256": hashlib.sha256(retired).hexdigest(),
                        "package_path": source["package_path"], "package_sha256": source["package_sha256"],
                        "created_at": dt.datetime.now(dt.timezone.utc).isoformat()}
                    freeze_path = output / "legacy-freeze.json"
                    write_report(freeze_path, freeze)
                    source.update(frozen=True, retired_html_sha256=freeze["retired_html_sha256"],
                                  freeze_path=str(freeze_path.resolve()), freeze_sha256=sha256_file(freeze_path))
                else:
                    replace(original)
        finally:
            if not source["export_succeeded"]:
                os.chmod(path, stat.S_IMODE(metadata.st_mode))
                os.utime(path, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))


def verify_freeze_receipt(receipt: Path, html: Path, package: Path, token: str) -> dict:
    freeze = read_json(receipt, 32768)
    if (freeze.get("schema") != "draftbox-legacy-freeze-v1" or freeze.get("token") != token
            or Path(freeze.get("legacy_html", "")).resolve() != html.resolve()
            or Path(freeze.get("package_path", "")).resolve() != package.resolve()
            or sha256_file(package) != freeze.get("package_sha256")):
        raise MigrationError("旧版冻结凭据与本次迁移包不匹配，未批准切换。")
    source = {"token": token, "html_sha256": freeze.get("original_html_sha256"), "backup": freeze.get("original_backup"),
              "export_succeeded": True, "frozen": True, "retired_html_sha256": freeze.get("retired_html_sha256"),
              "freeze_path": str(receipt.resolve()), "freeze_sha256": sha256_file(receipt)}
    try:
        verify_frozen_export(source, html, package, freeze["package_sha256"])
    except ValueError as error:
        raise MigrationError(str(error)) from error
    return source


def wait_for_package(downloads: Path, token: str, timeout: float) -> Path:
    path = downloads / export_filename(token)
    partial = path.with_name(path.name + ".crdownload")
    deadline = time.monotonic() + timeout
    previous = None
    stable = 0
    while time.monotonic() < deadline:
        if path.is_file() and not partial.exists():
            current = (path.stat().st_size, path.stat().st_mtime_ns)
            stable = stable + 1 if current == previous else 0
            previous = current
            if stable >= 2 and current[0] > 0:
                return path
        time.sleep(.5)
    raise MigrationError("未收到完整下载文件。请检查浏览器保存对话框或安全下载提示；未绕过保护，旧入口已恢复。")


def compare_description(metadata: dict, description: dict) -> dict:
    expected = {entry["id"]: (entry["size"], entry["sha256"]) for entry in metadata["media"]}
    actual = {entry["id"]: (entry["size"], entry["sha256"]) for entry in description["media"]}
    if actual != expected or len(description["media"]) != len(metadata["media"]):
        raise MigrationError("导入后的素材数量、大小或 SHA-256 核对失败。")
    # JSON canonicalization must agree with Storage.describe's public contract.
    serialized = json.dumps(metadata["state"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    expected_state = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    if description.get("state_sha256") != expected_state:
        raise MigrationError("导入后的完整状态哈希核对失败。")
    state = metadata["state"]
    return {"categories": len(state["categories"]),
            "pages": sum(len(category["pages"]) for category in state["categories"]),
            "text": sum(len(page["text"]) for category in state["categories"] for page in category["pages"]),
            "media": len(expected), "media_bytes": sum(size for size, _ in expected.values())}


def write_report(path: Path, report: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


@contextlib.contextmanager
def native_data_lock(data_dir: Path):
    """The exact app.pyw/install-native.py lock, held for the whole migration."""
    from PySide6 import QtCore
    resolved = data_dir.resolve()
    created = not resolved.exists()
    resolved.mkdir(parents=True, exist_ok=True)
    lock = QtCore.QLockFile(str(resolved / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        raise MigrationError("草稿箱仍在运行或原生数据正被使用，请正常关闭后重试。")
    try:
        yield lock
    finally:
        if lock.isLocked():
            lock.unlock()
        if created:
            # An export-only check must not leave an unused native data folder.
            # Never recursively remove anything; retain all committed content.
            try:
                resolved.rmdir()
            except OSError:
                pass


def migrate(args) -> dict:
    args.data_dir = args.data_dir.resolve()
    token = args.token or str(uuid.uuid4())
    export_filename(token)
    output = args.report_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / "report.json"
    if report_path.exists():
        raise MigrationError("报告目录已包含迁移结果，请选择新的报告目录。")
    report = {"schema": "draftbox-native-migration-report-v1", "status": "failed",
              "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "source": {"token": token, "frozen": False}, "data_dir": str(args.data_dir.resolve()),
              "package_path": None, "package_sha256": None, "binding": None,
              "binding_restored": False, "cutover_ready": False}
    locks = contextlib.ExitStack()
    try:
        # Acquire before any Storage instance, legacy HTML change, or browser
        # action. PID scans cannot close the check/use race with another app.
        locks.enter_context(native_data_lock(args.data_dir))
        from native.storage import Storage
        if args.package:
            package = args.package.resolve()
            metadata = package_metadata(package)
            recorded_token = metadata.get("export", {}).get("token")
            if args.token is not None and recorded_token != token:
                raise MigrationError("迁移包的唯一标识与本次请求不符。")
            report["source"]["token"] = recorded_token
            if args.freeze_receipt:
                report["source"] = verify_freeze_receipt(args.freeze_receipt, args.installed_html, package, recorded_token)
        else:
            downloads = args.downloads_dir or system_downloads()
            expected = downloads / export_filename(token)
            if expected.exists() or expected.with_name(expected.name + ".crdownload").exists():
                raise MigrationError("本次唯一下载文件已存在，未覆盖或复用。")
            matches = profile_processes(args.chrome_profile, args.installed_html)
            chrome = chrome_executable(args.chrome_exe, matches)
            with temporary_export_html(args.installed_html, output, token) as source:
                report["source"] = source
                try:
                    # Swap the entry to non-editable export mode BEFORE closing
                    # the old loaded window; reopened entries are already frozen.
                    close_legacy(args.chrome_profile, args.installed_html)
                    launch_legacy(chrome, args.chrome_profile, args.installed_html)
                    package = wait_for_package(downloads, token, args.timeout).resolve()
                    metadata = package_metadata(package)
                    if metadata.get("export", {}).get("token") != token:
                        raise MigrationError("下载文件的唯一标识不匹配。")
                    source.update(export_succeeded=True, package_path=str(package), package_sha256=sha256_file(package))
                except BaseException:
                    try:
                        close_legacy(args.chrome_profile, args.installed_html)
                    except MigrationError:
                        report["source"]["legacy_window_remaining"] = True
                    raise
                else:
                    close_legacy(args.chrome_profile, args.installed_html)
            report["source"] = verify_freeze_receipt(Path(source["freeze_path"]), args.installed_html, package, token)
        report.update(package_path=str(package), package_sha256=sha256_file(package))
        binding = resolve_binding(metadata, args.cache, args.binding_path)
        report["binding"] = binding
        report["binding_restored"] = binding is not None
        declared_binding = metadata.get("binding") or {}
        reason = declared_binding.get("reason")
        if binding:
            report.update(binding_status="restored", binding_reason=None)
        elif not declared_binding.get("name"):
            report.update(binding_status="not-bound", binding_reason="not-bound")
        else:
            if reason not in ("permission-not-granted", "identity-not-proven"):
                reason = "selected-handle-proof-not-located" if declared_binding.get("proof") else "selected-handle-proof-missing"
            report.update(binding_status="identity-not-proven", binding_reason=reason)
        if args.export_only:
            with tempfile.TemporaryDirectory(prefix="draftbox-export-check-", dir=output) as directory:
                storage = Storage(Path(directory))
                try:
                    storage.import_package(package)
                    description = storage.describe()
                    report["statistics"] = compare_description(metadata, description)
                finally:
                    storage.close()
            report.update(status="exported", description=description)
        else:
            storage = Storage(args.data_dir)
            try:
                result = storage.import_package(package,
                    binding_path=Path(binding["path"]) if binding else None,
                    expected_root_id=binding["rootId"] if binding else None)
                description = storage.describe()
                report["statistics"] = compare_description(metadata, description)
                if description.get("binding") != binding:
                    raise MigrationError("导入后的绑定身份核对失败。")
                report.update(status="verified", import_result=result, description=description)
            finally:
                storage.close()
        if sha256_file(package) != report["package_sha256"]:
            raise MigrationError("迁移期间源 ZIP 发生变化，未批准切换。")
        if report["source"].get("frozen"):
            report["source"] = verify_freeze_receipt(Path(report["source"]["freeze_path"]), args.installed_html, package,
                                                     report["source"]["token"])
            report["cutover_ready"] = report["status"] == "verified"
    except (Exception, KeyboardInterrupt) as error:
        report["status"] = "failed"
        report["error_type"] = type(error).__name__
        # Exceptions are metadata errors. Never serialize the manifest/state.
        report["error"] = str(error)[:500] if isinstance(error, MigrationError) else "迁移校验或导入失败；未批准入口切换。"
    finally:
        try:
            write_report(report_path, report)
        finally:
            locks.close()
    return report


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="由旧草稿箱完整导出并验证导入；不读取 ChromeProfile。")
    result.add_argument("--package", type=Path, help="使用已有完整包，不启动或关闭旧应用")
    result.add_argument("--freeze-receipt", type=Path, help="复用完整包切换前必须核验原导出留下的持续只读凭据")
    result.add_argument("--export-only", action="store_true", help="只导出与隔离核验，不写正式原生库")
    result.add_argument("--token")
    result.add_argument("--installed-html", type=Path, default=INSTALLED_HTML)
    result.add_argument("--chrome-profile", type=Path, default=APP_DATA / "ChromeProfile")
    result.add_argument("--chrome-exe", type=Path)
    result.add_argument("--downloads-dir", type=Path)
    result.add_argument("--cache", type=Path, default=APP_DATA / "folder-roots.json")
    result.add_argument("--binding-path", type=Path, help="可选原绑定总目录；仍须核对应用缓存与 rootId")
    result.add_argument("--data-dir", type=Path, default=APP_DATA / "Native")
    result.add_argument("--report-dir", type=Path, default=APP_DATA / "NativeMigration" / (dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]))
    result.add_argument("--timeout", type=float, default=180)
    return result


def main() -> int:
    args = parser().parse_args()
    if not 1 <= args.timeout <= 3600:
        raise MigrationError("等待下载时间必须在 1 至 3600 秒之间。")
    report = migrate(args)
    print(json.dumps({"status": report["status"], "report_path": str((args.report_dir / "report.json").resolve()),
                      "package_path": report["package_path"], "statistics": report.get("statistics"),
                      "error": report.get("error")}, ensure_ascii=False))
    return 0 if report["status"] in ("verified", "exported") else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except MigrationError as error:
        print(json.dumps({"status": "failed", "error": str(error)}, ensure_ascii=False))
        raise SystemExit(1)
