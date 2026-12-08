"""Independent desktop-ai-001 acceptance; synthetic files and offscreen Qt only.

Run by group to keep failures isolated. No real credentials, clipboard, user data,
desktop interaction, cloud network, or installed application are accessed.
"""
from __future__ import annotations

import argparse
import base64
from copy import deepcopy
import hashlib
import importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import re
import runpy
import shutil
import subprocess
import threading
import time
import traceback
from unittest.mock import patch
import zipfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["PYTHONUTF8"] = "1"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "native"))
from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets, QtTest
import app_settings
import volcengine_images
from app_settings import AppSettings, SettingsError
from storage import Storage, StorageError, ValidationError
from ui import NativeWindow
from volcengine_images import ImageClient

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "msyh.ttc"
if font_path.exists():
    QtGui.QFontDatabase.addApplicationFont(str(font_path))
APP.setFont(QtGui.QFont("Microsoft YaHei", 10))
EVIDENCE = Path(__file__).parent / "ai-independent-evidence"
EVIDENCE.mkdir(exist_ok=True)
RUN = EVIDENCE / (time.strftime("%Y%m%d-%H%M%S") + "-" + str(os.getpid()))
RUN.mkdir(exist_ok=True)
RESULTS = []


def png(color="steelblue", width=36, height=24):
    image = QtGui.QImage(width, height, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor(color))
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buf, "PNG")
    return bytes(buf.data())


def seed(store):
    data = png()
    state = {"version": 1, "activeCategory": "c1", "categories": [
        {"id": "c1", "name": "验收分类", "activePage": "p1", "pages": [
            {"id": "p1", "text": [{"id": "t1", "text": "独立文字\n\n保留空行", "created": 1}],
             "media": [{"id": "m1", "kind": "image", "name": "原图.png", "title": "原图", "ext": "png",
                        "type": "image/png", "size": len(data), "created": 2}]},
            {"id": "p2", "text": [], "media": []}]},
        {"id": "c2", "name": "第二分类", "activePage": "p3", "pages": [
            {"id": "p3", "text": [], "media": []}]}]}
    store.save(state, {"m1": data})
    return state, data


def pump(until=lambda: False, seconds=0.15):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        APP.processEvents()
        APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        if until():
            return True
        time.sleep(0.005)
    return until()


def run_case(name, fn):
    start = time.monotonic()
    try:
        detail = fn() or {}
        result = {"case": name, "status": "PASS", "detail": detail}
    except BaseException as exc:
        result = {"case": name, "status": "FAIL", "error": str(exc), "traceback": traceback.format_exc()}
    result["seconds"] = round(time.monotonic() - start, 3)
    RESULTS.append(result)
    (RUN / "results.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False), flush=True)


def isolated_store(name):
    store = Storage(RUN / name / "data")
    state, data = seed(store)
    return store, state, data


def finish_window(window, store):
    for dialog in list(window._dialogs):
        dialog.reject()
    window.save_timer.stop()
    window.sync_timer.stop()
    assert pump(lambda: window._job is None, 10), "file job failed to finish"
    window.close()
    pump(seconds=0.05)
    store.close()


def settings_layout():
    store, _, _ = isolated_store("settings-layout")
    w = NativeWindow(store, test_mode=True)
    w.resize(540, 460)
    w.show()
    pump()
    labels = [b.text() for b in w.actions.findChildren(QtWidgets.QPushButton)]
    assert labels == ["打开文件夹", "复制文件夹路径", "复制说明文档"], labels
    w.settings_button.click()
    pump()
    d = w._settings_dialog
    assert d is not None and d.isVisible()
    assert list(d.navigation) == ["storage", "ai", "general"]
    geometries = {}
    for i, key in enumerate(d.navigation):
        d.navigation[key].click()
        pump()
        assert d.stack.currentIndex() == i
        assert d.navigation[key].isChecked()
        panel = d.panel.geometry()
        assert panel.left() >= 0 and panel.right() < d.width(), (key, panel.getRect(), d.size().toTuple())
        assert panel.top() >= 0 and panel.bottom() < d.height(), (key, panel.getRect(), d.size().toTuple())
        for control in (d.save_button, *d.navigation.values()):
            box = QtCore.QRect(control.mapTo(d, QtCore.QPoint()), control.size())
            assert d.rect().contains(box), (key, control.text(), box.getRect())
        scroll = d.stack.currentWidget()
        assert scroll.horizontalScrollBar().maximum() == 0, (key, "horizontal overflow")
        d.grab().save(str(RUN / f"settings-540-{key}-top.png"))
        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        pump()
        d.grab().save(str(RUN / f"settings-540-{key}.png"))
        geometries[key] = {"panel": panel.getRect(), "overlay": d.size().toTuple(),
                           "scroll_max": scroll.verticalScrollBar().maximum()}
    # Cancel must preserve both independent settings and draft storage.
    original = w.settings_store.snapshot()
    revision = store.revision
    d.always_on_top.setChecked(True)
    d.model.setText("cancelled-model")
    d.reject()
    pump()
    assert w.settings_store.snapshot() == original
    assert store.revision == revision
    finish_window(w, store)
    return {"top_actions": labels, "geometry": geometries}


def settings_persistence():
    store, state, _ = isolated_store("settings-persistence")
    w = NativeWindow(store, test_mode=True)
    w.show()
    d = w.show_settings("ai")
    pump()
    key = "independent-synthetic-key-no-account"
    d.api_key.setText(key)
    d.always_on_top.setChecked(True)
    d.naming.setCurrentIndex(d.naming.findData("timestamp"))
    d.absolute_paths.setChecked(False)
    d.grouped.setChecked(False)
    d.export_path.setText(str(RUN / "exports"))
    d.ratio.setCurrentIndex(d.ratio.findData("4:3"))
    d.beautify_save.setCurrentIndex(d.beautify_save.findData("overwrite"))
    d.style_editor.setPlainText("独立验收模板")
    d.save_button.click()
    pump()
    assert w._settings_dialog is None
    flags = bool(w.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint)
    assert flags
    loaded = AppSettings(store.data_dir)
    settings = loaded.snapshot()
    assert settings["paste_image_naming"] == "timestamp"
    assert settings["default_ratio"] == "4:3"
    assert settings["default_beautify_save"] == "overwrite"
    assert settings["style_prompts"]["enhance"] == "独立验收模板"
    assert loaded.get_api_key() == key
    assert key.encode() not in loaded.path.read_bytes()
    assert "protected_api_key" not in settings
    assert key not in repr(settings) and key not in repr(store.state)
    backup = RUN / "settings-safe-backup.zip"
    store.export_backup(backup)
    with zipfile.ZipFile(backup) as archive:
        names = archive.namelist()
        assert all(n == "manifest.json" or n.startswith("assets/") for n in names)
        assert all(key.encode() not in archive.read(n) for n in names)
        assert "app-settings.json" not in names
    # Key retained by untouched blank field; explicit clear persists.
    d = w.show_settings("ai")
    assert d.api_key.text() == "" and d.api_key.placeholderText() == "已保存"
    d.save()
    assert AppSettings(store.data_dir).get_api_key() == key
    d = w.show_settings("ai")
    d.clear_api_key()
    d.save()
    assert not AppSettings(store.data_dir).has_api_key()
    assert store.state == state
    data_dir = store.data_dir
    finish_window(w, store)
    reopened = Storage(data_dir)
    w2 = NativeWindow(reopened, test_mode=True)
    assert bool(w2.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint)
    assert w2.settings_store.snapshot()["paste_image_naming"] == "timestamp"
    finish_window(w2, reopened)
    return {"current_user_dpapi": True, "backup_entries": len(names), "restart": True}


def description_and_legacy():
    store, state, original = isolated_store("description")
    outputs = {}
    for group in (False, True):
        for absolute in (False, True):
            text = store.description_text(absolute, group)
            assert "独立文字\n\n保留空行" in text
            assert "验收分类" in text and "第1页" in text
            assert "绝对路径：" not in text
            outputs[f"unbound-{group}-{absolute}"] = text
    mirror = RUN / "description-mirror"
    mirror.mkdir()
    store.bind(mirror)
    store.sync()
    for group in (False, True):
        for absolute in (False, True):
            text = store.description_text(absolute, group)
            assert ("绝对路径：" in text) == absolute
            outputs[f"bound-{group}-{absolute}"] = text
    markdown = RUN / "description.md"
    store.export_description(markdown, True, True)
    before = markdown.read_bytes()
    legacy = RUN / "legacy-index.json"
    store.export_index(legacy)
    assert json.loads(legacy.read_bytes())["format"] == "draftbox-ai-index"
    assert store.asset_path("m1").read_bytes() == original
    changed = deepcopy(state)
    changed["categories"][0]["pages"][0]["text"][0]["text"] = "镜像尚未更新"
    store.save(changed)
    try:
        store.export_description(markdown, True, True)
        raise AssertionError("unsynced bound description incorrectly published")
    except StorageError:
        pass
    assert markdown.read_bytes() == before
    (RUN / "description-variants.json").write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")
    store.close()
    return {"variants": len(outputs), "legacy_json_preserved": True, "failed_export_preserved": True}


def storage_transactions():
    store, state, original = isolated_store("transactions")
    target = store.capture_target("c1", "p1", "m1")
    red = png("red")
    metadata = {"mime_type": "image/png", "extension": "png", "width": 36, "height": 24}
    old_path = store.asset_path("m1")
    before = store.describe()
    # Fault the real SQLite transaction; do not replace the storage operation.
    store._db.execute("CREATE TRIGGER independent_fail BEFORE INSERT ON asset_history BEGIN SELECT RAISE(ABORT, 'independent'); END")
    store._db.commit()
    try:
        store.apply_generated(target, red, metadata, "overwrite")
        raise AssertionError("history transaction failure accepted")
    except Exception as exc:
        assert not isinstance(exc, AssertionError)
    assert store.describe() == before
    assert store.asset_path("m1").read_bytes() == original
    store._db.execute("DROP TRIGGER independent_fail")
    store._db.commit()
    overwrite = store.apply_generated(target, red, metadata, "overwrite")
    current = overwrite["state"]["categories"][0]["pages"][0]["media"][0]
    old = state["categories"][0]["pages"][0]["media"][0]
    assert all(current[k] == old[k] for k in ("id", "title", "created"))
    assert len(store._history()) == 1
    assert old_path.read_bytes() == original
    backup = RUN / "transaction-backup.zip"
    store.export_backup(backup)
    t2 = store.capture_target("c1", "p1", "m1")
    switched = store.state
    switched["activeCategory"] = "c2"
    store.save(switched)
    added = store.apply_generated(t2, png("green"), metadata, "new")
    assert added["state"]["activeCategory"] == "c2"
    assert len(added["state"]["categories"][0]["pages"][0]["media"]) == 2
    assert not added["state"]["categories"][1]["pages"][0]["media"]
    deleted = store.state
    deleted["categories"][0]["pages"][0]["media"] = []
    store.save(deleted)
    try:
        store.apply_generated(t2, red, metadata, "new")
        raise AssertionError("deleted original accepted late save")
    except StorageError:
        pass
    pre_restore = store.describe()
    token = threading.Event()
    token.set()
    try:
        store.restore_backup(backup, store.revision, token)
        raise AssertionError("cancelled restore committed")
    except StorageError:
        pass
    assert store.describe() == pre_restore
    corrupt = RUN / "corrupt.zip"
    corrupt.write_bytes(b"independent damaged package")
    try:
        store.restore_backup(corrupt, store.revision)
        raise AssertionError("corrupt restore committed")
    except ValidationError:
        pass
    assert store.describe() == pre_restore
    with patch.object(store, "_put", wraps=store._put) as write:
        real_put = write._mock_wraps
        def fail_revision(key, value):
            if key == "revision":
                raise OSError("independent-commit-fault")
            return real_put(key, value)
        write.side_effect = fail_revision
        try:
            store.restore_backup(backup, store.revision)
            raise AssertionError("faulted restore committed")
        except OSError:
            pass
    assert store.describe() == pre_restore
    epoch = store.storage_epoch
    restored = store.restore_backup(backup, store.revision)
    assert store.storage_epoch == epoch + 1
    assert store.asset_path("m1").read_bytes() == red
    recovery = Storage(RUN / "restored-previous")
    recovery.import_package(Path(restored["backup_path"]))
    assert recovery.state == pre_restore["state"] if "state" in pre_restore else recovery.state == deleted
    recovery.close()
    data_dir = store.data_dir
    store.close()
    store = Storage(data_dir)
    store.cleanup_orphans(store.revision)
    assert len(store._history()) == 1 and old_path.read_bytes() == original
    store.close()
    return {"history_after_restart_cleanup": True, "target_switch_delete": True,
            "restore_cancel_corrupt_commit_rollback": True, "private_recovery_reimported": True}


def cleanup_protection():
    store, _, original = isolated_store("cleanup")
    lease = store.pin_asset("m1")
    pinned = lease.path
    state = store.state
    state["categories"][0]["pages"][0]["media"].clear()
    store.save(state)
    orphan = store._ingest(b"independent orphan", 18)
    orphan_path = store._asset(orphan["sha256"])
    unknown = orphan_path.parent / "do-not-delete.txt"
    unknown.write_bytes(b"unknown-owned-by-user")
    staging = store._staging_dir / "independent-active.asset"
    staging.write_bytes(b"active")
    hard = store._ingest(b"independent hard", 16)
    hard_path = store._asset(hard["sha256"])
    os.link(hard_path, RUN / "external-hardlink.bin")
    plan = store.cleanup_preview()
    assert orphan_path.exists(), "preview deleted files"
    result = store.cleanup_orphans(plan["revision"])
    assert not orphan_path.exists()
    assert all(p.exists() for p in (pinned, unknown, staging, hard_path))
    assert pinned.read_bytes() == original
    lease.release()
    lease.release()
    store.cleanup_orphans(store.revision)
    assert not pinned.exists()
    try:
        store.cleanup_orphans(store.revision - 1)
        raise AssertionError("stale cleanup accepted")
    except StorageError:
        pass
    store.close()
    return {"removed": result["count"], "pin_unknown_staging_hardlink_preserved": True}


class Loopback:
    """A real HTTP server reached only by QtNetwork; never calls an external host."""
    def __init__(self):
        owner = self
        self.requests = []
        self.mode = "ok"
        self.image = png("tomato")
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_GET(self):
                self.respond("GET")
            def do_POST(self):
                self.respond("POST")
            def respond(self, method):
                payload = None
                if method == "POST":
                    payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                owner.requests.append({"method": method, "path": self.path, "payload": payload,
                                       "bearer": self.headers.get("Authorization", "").startswith("Bearer ")})
                mode = owner.mode
                if mode == "delay":
                    time.sleep(0.35)
                status = {"401": 401, "403": 403, "404": 404, "405": 405, "429": 429,
                          "redirect": 302}.get(mode, 200)
                self.send_response(status)
                if mode == "redirect":
                    self.send_header("Location", "/leak-target")
                if mode == "oversize":
                    self.send_header("Content-Length", str(50 * 1024 * 1024))
                    data = b"{}"
                elif mode == "bad-json":
                    data = b"{bad"
                elif mode == "bad-base64":
                    data = b'{"data":[{"b64_json":"!!bad!!"}]}'
                elif status != 200:
                    data = b'{"error":"independent-synthetic-key-no-account raw-secret-error-body"}'
                elif method == "GET":
                    data = json.dumps({"data": [{"id": "independent-local-model"}]}).encode()
                else:
                    data = json.dumps({"data": [{"b64_json": base64.b64encode(owner.image).decode()}]}).encode()
                if mode != "oversize":
                    self.send_header("Content-Length", str(len(data)))
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.endpoint = f"http://127.0.0.1:{self.server.server_address[1]}/api/v3/images/generations"
    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class LocalImageClient(ImageClient):
    """Only adapt the endpoint; all payload/HTTP/decoding are production code."""
    def __init__(self, server, parent=None):
        super().__init__(parent, allow_loopback_http=True)
        self.local_endpoint = server.endpoint
    def generate(self, **kwargs):
        kwargs["endpoint"] = self.local_endpoint
        return super().generate(**kwargs)
    def probe(self, **kwargs):
        kwargs["endpoint"] = self.local_endpoint
        return super().probe(**kwargs)


def terminal(operation, cancel=False):
    events = {"success": [], "failure": [], "finished": 0}
    operation.succeeded.connect(events["success"].append)
    operation.failed.connect(events["failure"].append)
    def done():
        events["finished"] += 1
    operation.finished.connect(done)
    if cancel:
        QtCore.QTimer.singleShot(40, operation.cancel)
    assert pump(lambda: bool(events["finished"]), 5), "operation did not terminate"
    pump(seconds=0.45 if cancel else 0.08)
    assert events["finished"] == 1
    assert len(events["success"]) + len(events["failure"]) == 1
    return events


def network_real_qt():
    server = Loopback()
    client = ImageClient(allow_loopback_http=True)
    key = "independent-synthetic-key-no-account"
    evidence = {}
    try:
        def probe():
            return client.probe(endpoint=server.endpoint, api_key=key)
        reached = terminal(probe())
        assert reached["success"][0]["authenticated"]
        assert [r["method"] for r in server.requests] == ["GET"]
        assert server.requests[0]["path"] == "/api/v3/models"
        evidence["probe_post_count"] = 0
        for mode in ("401", "403", "404", "405", "429", "redirect", "bad-json", "oversize"):
            server.mode = mode
            before = len(server.requests)
            result = terminal(probe())
            assert result["failure"], (mode, result)
            assert key not in result["failure"][0] and "raw-secret-error-body" not in result["failure"][0]
            assert len(server.requests) == before + 1, (mode, "retry/redirect")
            evidence[mode] = result["failure"][0]
        server.mode = "ok"
        result = terminal(client.generate(endpoint=server.endpoint, api_key=key,
            model=app_settings.DEFAULT_MODEL, prompt="独立测试", images=[png()], ratio="original"))
        assert result["success"][0].data == server.image
        payload = server.requests[-1]["payload"]
        assert isinstance(payload["image"], str)
        assert payload["sequential_image_generation"] == "disabled"
        assert "x" in payload["size"] and payload["response_format"] == "b64_json"
        server.mode = "bad-base64"
        before = len(server.requests)
        bad = terminal(client.generate(endpoint=server.endpoint, api_key=key,
            model=app_settings.DEFAULT_MODEL, prompt="独立测试", images=[png()]))
        assert bad["failure"] and len(server.requests) == before + 1
        evidence["bad-base64"] = bad["failure"][0]
        reflected = QtGui.QImage(36, 24, QtGui.QImage.Format.Format_RGB32)
        reflected.fill(QtGui.QColor("green"))
        reflected.setText("Description", key)
        buffer = QtCore.QBuffer()
        buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        assert reflected.save(buffer, "PNG")
        server.image = bytes(buffer.data())
        assert key.encode() in server.image
        server.mode = "ok"
        rejected = terminal(client.generate(endpoint=server.endpoint, api_key=key,
            model=app_settings.DEFAULT_MODEL, prompt="独立测试", images=[png()]))
        assert rejected["failure"] and not rejected["success"]
        assert key not in rejected["failure"][0]
        evidence["png-key-reflection"] = rejected["failure"][0]
        server.mode = "delay"
        cancelled = terminal(probe(), cancel=True)
        assert cancelled["failure"] == ["已取消。"]
        with patch.object(volcengine_images, "PROBE_TIMEOUT_MS", 60):
            timed = terminal(probe())
        assert timed["failure"] and "超时" in timed["failure"][0]
        evidence["timeout"] = timed["failure"][0]
        assert all(r["path"] != "/leak-target" for r in server.requests)
        (RUN / "network-requests.json").write_text(json.dumps(server.requests, ensure_ascii=False, indent=2), encoding="utf-8")
        evidence["request_count"] = len(server.requests)
        evidence["generation_posts"] = sum(r["method"] == "POST" for r in server.requests)
        return evidence
    finally:
        client.shutdown()
        pump()
        server.close()


def wait_file_job(w, seconds=10):
    assert pump(lambda: w._job is None and not w._maintenance_pending and not w._importing, seconds), "local file task did not settle"


def settings_form_actions():
    store, original_state, original_bytes = isolated_store("settings-actions")
    server = Loopback()
    w = NativeWindow(store, test_mode=True)
    w._image_client = LocalImageClient(server, w)
    w.show()
    pump()
    try:
        d = w.show_settings("storage")
        mirror = RUN / "settings-mirror"
        mirror.mkdir()
        with patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(mirror)):
            d.change_root_button.click()
        wait_file_job(w)
        assert store.binding and Path(store.binding["path"]) == mirror.resolve()
        assert d.root_path.text() == str(mirror.resolve())
        assert (mirror / "草稿箱文件" / "草稿箱目录.json").is_file()
        exports = RUN / "settings-exports"
        exports.mkdir()
        with patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(exports)):
            d.choose_export_directory()
        d.absolute_paths.setChecked(False)
        d.grouped.setChecked(False)
        d.naming.setCurrentIndex(d.naming.findData("timestamp"))
        d.always_on_top.setChecked(True)
        d.api_key.setText("independent-synthetic-key-no-account")
        d.save()
        pump()
        d = w.show_settings("ai")
        d.probe_button.click()
        assert pump(lambda: d._probe is None, 5)
        assert "鉴权通过" in d.probe_status.text()
        assert all(r["method"] == "GET" for r in server.requests)
        d.select_section(0)
        backup = exports / "ui-backup.zip"
        chosen_initial = []
        def choose_backup(*args):
            chosen_initial.append(args[2])
            return str(backup), ""
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", side_effect=choose_backup):
            d.export_backup_button.click()
        wait_file_job(w)
        assert backup.is_file() and Path(chosen_initial[0]).parent == exports
        captured = []
        class ClipboardSink:
            def setText(self, text):
                captured.append(text)
        with patch.object(QtWidgets.QApplication, "clipboard", return_value=ClipboardSink()):
            w.copy_index()
            assert pump(lambda: bool(captured), 10), "copy callback never published bound description"
            wait_file_job(w)
        assert len(captured) == 1 and "独立文字\n\n保留空行" in captured[0]
        assert "验收分类 / 第1页" in captured[0] and "绝对路径：" not in captured[0]
        description = exports / "ui-description.md"
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(description), "")):
            next(b for b in d.findChildren(QtWidgets.QPushButton) if b.text() == "导出说明文档").click()
        assert pump(description.is_file, 10), "bound description file was not published"
        wait_file_job(w)
        assert description.read_text(encoding="utf-8") == captured[0]
        # Cleanup preview and Cancel are read-only. Confirm invokes real cleanup.
        orphan = store._ingest(b"orphan-from-settings-ui", 23)
        orphan_path = store._asset(orphan["sha256"])
        d.select_section(2)
        d.cleanup_button.click()
        wait_file_job(w)
        confirmation = w._dialogs[-1]
        assert confirmation is not d and orphan_path.exists()
        confirmation.reject()
        pump()
        assert orphan_path.exists() and store.asset_path("m1").read_bytes() == original_bytes
        d.cleanup_button.click()
        wait_file_job(w)
        confirmation = w._dialogs[-1]
        confirmation.accept()
        wait_file_job(w)
        assert not orphan_path.exists() and store.asset_path("m1").read_bytes() == original_bytes
        # Restore Cancel keeps the current library; Confirm changes epoch and closes old preview.
        alternative = Storage(RUN / "settings-alternative")
        state = alternative.state
        state["categories"][0]["name"] = "设置界面恢复成功"
        alternative.save(state)
        package = RUN / "settings-restore.zip"
        alternative.export_backup(package)
        alternative.close()
        before = store.describe()
        settings_bytes = w.settings_store.path.read_bytes()
        d.select_section(0)
        with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(package), "")):
            d.restore_button.click()
        confirmation = w._dialogs[-1]
        assert confirmation is not d
        confirmation.reject()
        pump()
        assert store.describe() == before
        d.reject()
        pump()
        preview = w.preview_image(w.current_page(), w.current_page()["media"][0])
        pump()
        ended = []
        preview.finished.connect(lambda _: ended.append(True))
        d = w.show_settings("storage")
        with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(package), "")):
            d.restore_button.click()
        confirmation = w._dialogs[-1]
        confirmation.accept()
        wait_file_job(w)
        assert w.current_category()["name"] == "设置界面恢复成功"
        assert ended == [True] and not w._ai_previews
        assert store.binding and Path(store.binding["path"]) == mirror.resolve()
        assert w.settings_store.path.read_bytes() == settings_bytes
        assert w.centralWidget().isEnabled()
        # UI paste uses synthetic MIME, preserving native timestamp naming.
        d.reject()
        pump()
        mime = QtCore.QMimeData()
        mime.setImageData(QtGui.QImage.fromData(png("lime")))
        w.paste_media(mime)
        assert re.fullmatch(r"图片-\d{8}-\d{6}-\d{3}\.png", w.current_page()["media"][-1]["name"])
        w.sync_timer.stop()
        if w._job:
            wait_file_job(w)
        d = w.show_settings("storage")
        d.unlink_button.click()
        assert not store.binding and mirror.exists()
        d.reject()
        pump()
        return {"directory_bind_unbind": True, "default_export_initial_path": True,
                "probe_post_count": 0, "copy_export_same_markdown": True,
                "cleanup_cancel_confirm": True, "restore_cancel_confirm_epoch": True,
                "timestamp_paste": True, "system_clipboard": "never accessed; injected sink"}
    finally:
        finish_window(w, store)
        server.close()


def integrated_layout_and_paste_responsiveness():
    store, _, _ = isolated_store("integrated-layout")
    server = Loopback()
    w = NativeWindow(store, test_mode=True)
    w._image_client = LocalImageClient(server, w)
    w.settings_store.update({}, api_key="independent-synthetic-key-no-account")
    w.show()
    pump()
    geometry = {}
    try:
        for width, height in ((1280, 820), (540, 460)):
            w.resize(width, height)
            pump()
            d = w.preview_image(w.current_page(), w.current_page()["media"][0])
            pump()
            assert d.panel.geometry().left() >= 0
            assert d.panel.geometry().right() < d.width()
            assert d.panel.geometry().bottom() < d.height()
            assert not d.tools_scroll.horizontalScrollBar().maximum()
            footer_labels = []
            for i in range(d.footer.count()):
                button = d.footer.itemAt(i).widget()
                if button is not None and button.isVisible():
                    box = QtCore.QRect(button.mapTo(d.panel, QtCore.QPoint()), button.size())
                    assert d.panel.rect().contains(box), (width, button.text(), box.getRect())
                    footer_labels.append(button.text())
            assert all(label in footer_labels for label in ("删除", "替换文件", "打开原文件"))
            d.grab().save(str(RUN / f"ai-integrated-{width}-tools.png"))
            d.generate()
            assert pump(lambda: not d.busy and d._candidate is not None, 5)
            d.grab().save(str(RUN / f"ai-integrated-{width}-result.png"))
            if width == 540:
                assert d.stage_panel.isVisible() and not d.tools_scroll.isVisible()
                assert d.new_button.isVisible() and d.overwrite_button.isVisible()
                d.ai_toggle.click()
                assert d.tools_scroll.isVisible() and not d.stage_panel.isVisible()
                d.tools_scroll.verticalScrollBar().setValue(d.tools_scroll.verticalScrollBar().maximum())
                pump()
                generate_box = QtCore.QRect(d.generate_button.mapTo(d.tools_scroll.viewport(), QtCore.QPoint()), d.generate_button.size())
                assert d.tools_scroll.viewport().rect().intersects(generate_box)
            geometry[str(width)] = {"panel": d.panel.geometry().getRect(), "footer": footer_labels}
            d.reject()
            pump()
        d = w.preview_image(w.current_page(), w.current_page()["media"][0])
        pump()
        # A real 9MP high-entropy image exercises expensive PNG encoding on worker.
        pixels = os.urandom(3000 * 3000 * 4)
        image = QtGui.QImage(pixels, 3000, 3000, 3000 * 4, QtGui.QImage.Format.Format_RGB32)
        mime = QtCore.QMimeData()
        mime.setImageData(image)
        revision = store.revision
        started = time.monotonic()
        assert d.add_reference_mime(mime)
        paste_seconds = time.monotonic() - started
        assert paste_seconds < 0.5, paste_seconds
        assert d._reference_jobs
        started = time.monotonic()
        d.reject()
        close_seconds = time.monotonic() - started
        assert close_seconds < 0.2, close_seconds
        assert pump(lambda: QtCore.QThreadPool.globalInstance().activeThreadCount() == 0, 12)
        assert store.revision == revision and not w._ai_previews
        return {"geometry": geometry, "real_9mp_paste_return_seconds": round(paste_seconds, 4),
                "close_seconds": round(close_seconds, 4), "no_late_board_write": True}
    finally:
        finish_window(w, store)
        server.close()


def file_fingerprints(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and p.name != "instance.lock"}


def description_publication_race():
    store, _, _ = isolated_store("description-publication-race")
    mirror = RUN / "description-race-mirror"
    mirror.mkdir()
    store.bind(mirror)
    store.sync()
    destination = RUN / "must-remain-old.md"
    destination.write_bytes(b"independent existing output")
    before = destination.read_bytes()
    rendered, release = threading.Event(), threading.Event()
    real_description = store.description_text
    errors = []
    def paused_renderer(*args, **kwargs):
        text = real_description(*args, **kwargs)
        rendered.set()
        assert release.wait(6), "test release not signalled"
        return text
    def export():
        try:
            store.export_description(destination, True, True,
                expected_revision=expected_revision, expected_epoch=expected_epoch)
        except BaseException as exc:
            errors.append(exc)
    expected_revision, expected_epoch = store.revision, store.storage_epoch
    worker = threading.Thread(target=export, daemon=True)
    try:
        with patch.object(store, "description_text", side_effect=paused_renderer):
            worker.start()
            assert rendered.wait(5), "renderer did not reach publish boundary"
            changed = store.state
            changed["categories"][0]["pages"][0]["text"][0]["text"] = "正文完成后发生的保存"
            store.save(changed)
            release.set()
            worker.join(6)
        assert not worker.is_alive()
        assert len(errors) == 1 and isinstance(errors[0], StorageError), [str(e) for e in errors]
        assert destination.read_bytes() == before
        assert store.state == changed
        return {"renderer_was_real": True, "concurrent_save_before_publication": True,
                "stale_export_refused": str(errors[0]), "existing_output_bytes_unchanged": True}
    finally:
        release.set()
        worker.join(6)
        store.close()


def description_ui_edit_after_commit():
    store, _, _ = isolated_store("description-postcommit-edit")
    w = NativeWindow(store, test_mode=True)
    w.show()
    pump()
    destination = RUN / "committed-description.md"
    committed, release = threading.Event(), threading.Event()
    real_export = store.export_description
    messages = []
    real_notify = w.notify
    def notify(text, *args, **kwargs):
        messages.append(text)
        return real_notify(text, *args, **kwargs)
    def paused_after_commit(*args, **kwargs):
        result = real_export(*args, **kwargs)
        committed.set()
        assert release.wait(6), "test release not signalled"
        return result
    try:
        with patch.object(store, "export_description", side_effect=paused_after_commit), patch.object(w, "notify", side_effect=notify):
            with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(destination), "")):
                w.export_index()
            assert pump(committed.is_set, 5), "real export did not commit"
            assert destination.is_file()
            output = destination.read_bytes()
            w.state["categories"][0]["pages"][0]["text"][0]["text"] = "发布完成后的新编辑"
            assert w.save_now()
            release.set()
            wait_file_job(w)
        assert destination.read_bytes() == output
        assert "独立文字" in output.decode("utf-8") and "发布完成后的新编辑" not in output.decode("utf-8")
        assert store.state["categories"][0]["pages"][0]["text"][0]["text"] == "发布完成后的新编辑"
        assert not any("草稿已变化" in message for message in messages), messages
        assert any("已导出说明" in message for message in messages), messages
        return {"real_export_committed_before_edit": True, "later_edit_saved": True,
                "successful_export_not_misreported": True, "messages": messages}
    finally:
        release.set()
        finish_window(w, store)


def synthetic_update():
    work = RUN / "update"
    source, destination, data = work / "source", work / "installed", work / "data"
    shutil.copytree(ROOT / "src/native", source, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "src/native", destination, ignore=shutil.ignore_patterns("__pycache__"))
    store = Storage(data)
    seed(store)
    store.close()
    settings = AppSettings(data)
    settings.update({"paste_image_naming": "timestamp"}, api_key="independent-updater-synthetic")
    (data / "unmanaged-user-file.txt").write_bytes(b"independent-preserve-unknown-file")
    (data / "window.ini").write_bytes(b"[synthetic]\ngeometry=preserve\n")
    (source / "ui.py").write_bytes((source / "ui.py").read_bytes() + b"\n# independent new program marker\n")
    old_program = (destination / "ui.py").read_bytes()
    before = file_fingerprints(data)
    backup = work / "success-backup"
    command = [sys.executable, str(ROOT / "build/install-native.py"), "--update", "--source-dir", str(source),
               "--install-dir", str(destination), "--data-dir", str(data), "--backup-dir", str(backup), "--no-launch"]
    completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=50,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert file_fingerprints(data) == before
    assert (destination / "ui.py").read_bytes() == (source / "ui.py").read_bytes()
    assert (backup / "previous-native/ui.py").read_bytes() == old_program
    assert json.loads((backup / "runtime-check.json").read_text(encoding="utf-8"))["status"] == "ok"
    spec = importlib.util.spec_from_file_location("independent_native_updater", ROOT / "build/install-native.py")
    updater = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(updater)
    from argparse import Namespace
    args = Namespace(source_dir=source, install_dir=destination, data_dir=data,
                     pythonw=Path(sys.executable).with_name("pythonw.exe"), update=True,
                     no_launch=True, backup_dir=work / "locked-backup")
    current_program = (destination / "ui.py").read_bytes()
    lock = QtCore.QLockFile(str(data / "instance.lock"))
    lock.setStaleLockTime(0)
    assert lock.tryLock(0)
    try:
        try:
            updater.install(args)
            raise AssertionError("locked data update accepted")
        except RuntimeError as exc:
            assert "正在使用" in str(exc) or "仍在运行" in str(exc)
    finally:
        lock.unlock()
    assert not args.backup_dir.exists()
    args.backup_dir = work / "missing-module-backup"
    removed = (source / "ai_widgets.py").read_bytes()
    (source / "ai_widgets.py").unlink()
    try:
        try:
            updater.install(args)
            raise AssertionError("missing module update accepted")
        except RuntimeError as exc:
            assert "不完整" in str(exc)
    finally:
        (source / "ai_widgets.py").write_bytes(removed)
    assert not args.backup_dir.exists()
    args.backup_dir = work / "hash-failure-backup"
    real_copy = updater.shutil.copy2
    def corrupt_copy(src, dst):
        result = real_copy(src, dst)
        if Path(src).name == "ui.py":
            Path(dst).write_bytes(b"independent hash corruption")
        return result
    with patch.object(updater.shutil, "copy2", side_effect=corrupt_copy):
        try:
            updater.install(args)
            raise AssertionError("corrupted staging update accepted")
        except RuntimeError as exc:
            assert "更新失败" in str(exc)
    assert (destination / "ui.py").read_bytes() == current_program
    assert file_fingerprints(data) == before
    args.backup_dir = work / "rollback-backup"
    (source / "ui.py").write_bytes((source / "ui.py").read_bytes() + b"\n# independent next marker\n")
    def fail_after_switch(_):
        raise OSError("independent switch verification fault")
    try:
        updater.update_native(args, after_switch=fail_after_switch)
        raise AssertionError("injected switch fault accepted")
    except RuntimeError as exc:
        assert "更新失败" in str(exc)
    assert (destination / "ui.py").read_bytes() == current_program
    assert file_fingerprints(data) == before
    rollback_report = json.loads((args.backup_dir / "update-report.json").read_text(encoding="utf-8"))
    assert rollback_report["program_recovered"]
    (RUN / "update-cli-result.txt").write_text(completed.stdout + completed.stderr, encoding="utf-8")
    return {"cli_program_only_success": True, "runtime_verify_actual": True, "data_files_unchanged": len(before),
            "lock_rejected": True, "missing_module_rejected": True, "copy_hash_rejected": True,
            "switch_failure_program_rollback": True}


def preview_launcher_and_single_instance():
    project = RUN / "preview-project"
    source = project / "src/native"
    shutil.copytree(ROOT / "src/native", source, ignore=shutil.ignore_patterns("__pycache__"))
    (project / "build").mkdir()
    launcher = project / "build/run-ai-preview.pyw"
    shutil.copy2(ROOT / "build/run-ai-preview.pyw", launcher)
    data = project / "output/ai-settings-preview/data"
    # Suppress only OS window registration. All application/data/single-instance
    # code and the preview launcher execute unchanged with offscreen Qt.
    bootstrap = ("import sys,runpy;from pathlib import Path;"
                 "sys.path.insert(0,str(Path(sys.argv[1]).parent));"
                 "import windows_integration as w;w.configure_window=lambda *a,**k:None;"
                 "sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')")
    process = None
    launched = []
    original_popen = subprocess.Popen
    def offscreen_launch(command, **_):
        nonlocal process
        launched.append(command)
        process = original_popen([sys.executable, "-c", bootstrap, *command[1:]],
            cwd=source, env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        return process
    try:
        with patch.object(subprocess, "Popen", side_effect=offscreen_launch):
            runpy.run_path(str(launcher), run_name="__main__")
        assert process is not None and len(launched) == 1
        assert "--preview" in launched[0] and str(data) in launched[0]
        server_name = "DraftBoxNative-" + hashlib.sha256(str(data.resolve()).casefold().encode()).hexdigest()[:20]
        def reachable():
            if process.poll() is not None:
                out, err = process.communicate()
                raise AssertionError((out + err).decode(errors="replace"))
            socket = QtNetwork.QLocalSocket()
            socket.connectToServer(server_name)
            ok = socket.waitForConnected(70)
            socket.disconnectFromServer()
            return ok
        assert pump(reachable, 12), "preview local socket did not listen"
        second = subprocess.run([sys.executable, "-c", bootstrap, str(source / "app.pyw"),
            "--data-dir", str(data), "--preview"], capture_output=True, timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW)
        assert second.returncode == 0, second.stderr.decode(errors="replace")
        assert process.poll() is None, "second launch replaced first instance"
        quit_result = subprocess.run([sys.executable, "-c", bootstrap, str(source / "app.pyw"),
            "--data-dir", str(data), "--preview", "--quit"], capture_output=True, timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW)
        assert quit_result.returncode == 0
        out, err = process.communicate(timeout=12)
        assert process.returncode == 0, err.decode(errors="replace")
        (RUN / "preview-offscreen-process.txt").write_bytes(out + err)
        store = Storage(data)
        assert store.revision == 1
        state = store.state
        assert state["categories"][0]["name"] == "图片试验"
        assert len(state["categories"][0]["pages"][0]["media"]) == 2
        assert len(state["categories"][0]["pages"][0]["text"]) == 2
        assert not AppSettings(data).has_api_key()
        store.close()
        # Production-path refusal is checked with a synthetic LOCALAPPDATA root.
        fake_local = RUN / "fake-local-appdata"
        prohibited = fake_local / "DraftBoxDesktop/Native"
        refused = subprocess.run([sys.executable, str(source / "app.pyw"), "--preview", "--data-dir", str(prohibited)],
            capture_output=True, env=dict(os.environ, LOCALAPPDATA=str(fake_local), QT_QPA_PLATFORM="offscreen"),
            timeout=12, creationflags=subprocess.CREATE_NO_WINDOW)
        assert refused.returncode != 0 and not prohibited.exists()
        assert "功能预览必须使用独立数据目录" in refused.stderr.decode("utf-8", errors="replace")
        output = RUN / "preview-smoke.json"
        smoke = subprocess.run([sys.executable, str(source / "app.pyw"), "--preview", "--smoke-test",
            "--data-dir", str(RUN / "preview-smoke-data"), "--output", str(output)],
            capture_output=True, timeout=12, creationflags=subprocess.CREATE_NO_WINDOW)
        assert smoke.returncode == 0, smoke.stderr.decode(errors="replace")
        report = json.loads(output.read_text(encoding="utf-8"))
        assert report["app_id"] == "DraftBox.Native.Preview"
        assert report["window_title"] == "草稿箱 · 功能预览" and not report["browser_modules"]
        return {"launcher_actual_synthetic_seed": "2 text / 2 images, revision 1", "empty_key": True,
                "second_launch_exit": second.returncode, "first_process_normal_close": process.returncode,
                "preview_app_id": report["app_id"], "production_path_refused": True,
                "boundary": "offscreen; only native window property registration suppressed"}
    finally:
        if process is not None and process.poll() is None:
            subprocess.run([sys.executable, "-c", bootstrap, str(source / "app.pyw"),
                "--data-dir", str(data), "--preview", "--quit"], capture_output=True, timeout=12,
                creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                process.communicate(timeout=8)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.communicate(timeout=5)


def ui_loopback_and_storage():
    store, _, original = isolated_store("ui-chain")
    server = Loopback()
    w = NativeWindow(store, test_mode=True)
    w._image_client = LocalImageClient(server, w)
    w.settings_store.update({}, api_key="independent-synthetic-key-no-account")
    w.show()
    pump()
    try:
        revision = store.revision
        page = w.current_page()
        d = w.preview_image(page, page["media"][0])
        pump()
        assert d.session_active and len(d.style_buttons) == 6
        assert d.tools_scroll.width() == 340
        # Synthetic MIME is injected into the scope; system clipboard is never read.
        mime = QtCore.QMimeData()
        mime.setImageData(QtGui.QImage.fromData(png("gold")))
        d._clipboard_mime_data = lambda: mime
        for index, (control, modifiers, key) in enumerate((
            (d.preview, QtCore.Qt.KeyboardModifier.ControlModifier, QtCore.Qt.Key.Key_V),
            (d.prompt, QtCore.Qt.KeyboardModifier.ControlModifier, QtCore.Qt.Key.Key_V),
            (d.model.lineEdit(), QtCore.Qt.KeyboardModifier.ShiftModifier, QtCore.Qt.Key.Key_Insert))):
            mime.setImageData(QtGui.QImage.fromData(png(("gold", "violet", "cyan")[index])))
            before = len(d.references)
            QtTest.QTest.keyClick(control, key, modifiers)
            assert pump(lambda: not d._reference_jobs, 5)
            assert len(d.references) == before + 1, (type(control).__name__, len(d.references))
            assert store.revision == revision and len(w.current_page()["media"]) == 1
        before = len(d.references)
        mime.setImageData(QtGui.QImage.fromData(png("salmon")))
        d.prompt.insertFromMimeData(mime)
        assert pump(lambda: not d._reference_jobs, 5)
        assert len(d.references) == before + 1
        text = QtCore.QMimeData()
        text.setText("可粘贴纯文本")
        d.prompt.insertFromMimeData(text)
        assert "可粘贴纯文本" in d.prompt.toPlainText()
        assert len(d.references) == before + 1
        mime.setImageData(QtGui.QImage.fromData(png("navy")))
        menu = d._paste_menu(d.prompt, QtCore.QPoint(0, 0))
        paste = next(a for a in menu.actions() if a.text() == "粘贴")
        paste.trigger()
        menu.close()
        assert pump(lambda: not d._reference_jobs, 5)
        assert len(d.references) == before + 2
        d.generate_button.click()
        assert pump(lambda: not d.busy and d._candidate is not None, 5), d.status.text()
        assert store.revision == revision, "generation auto-saved"
        assert store.asset_path("m1").read_bytes() == original
        sent = server.requests[-1]["payload"]
        assert isinstance(sent["image"], list) and len(sent["image"]) == len(d.references) + 1
        assert base64.b64decode(sent["image"][0].split(",", 1)[1]) == original
        d.compare_button.click()
        assert d.preview_label.text() == "原图"
        d.compare_button.click()
        assert d.preview_label.text() == "生成结果"
        d.grab().save(str(RUN / "ai-result-wide.png"))
        w.select_category("c2")
        d.new_button.click()
        assert d._candidate_saved
        assert len(store.state["categories"][0]["pages"][0]["media"]) == 2
        assert not store.state["categories"][1]["pages"][0]["media"]
        after = store.revision
        d.new_button.click()
        assert store.revision == after, "candidate saved twice"
        d.reject()
        pump()
        w.select_category("c1")
        page = w.current_page()
        d = w.preview_image(page, page["media"][0])
        pump()
        d.mode_buttons["reference"].click()
        d.prompt.setPlainText("新参考图")
        d.generate()
        assert pump(lambda: not d.busy and d._candidate is not None, 5), d.status.text()
        assert d.add_button.isVisible() and not d.overwrite_button.isVisible()
        before = store.revision
        d.add_button.click()
        assert store.revision == before + 1 and d._candidate_saved
        d.reject()
        pump()
        # Closing during a real late local response must never write or hang.
        server.mode = "delay"
        d = w.preview_image(w.current_page(), w.current_page()["media"][0])
        pump()
        d.prompt.setPlainText("关闭取消")
        request_count = len(server.requests)
        d.generate()
        assert pump(lambda: len(server.requests) > request_count, 5)
        before = store.revision
        # Capture only immutable scalar state across DeferredDelete processing.
        session = []
        d.finished.connect(lambda _: session.append(False))
        start = time.monotonic()
        d.reject()
        assert time.monotonic() - start < 0.2
        pump(seconds=0.5)
        assert session == [False] and not w._ai_previews and store.revision == before
        return {"clipboard": "synthetic MIME only", "real_qtnetwork_posts": sum(r["method"] == "POST" for r in server.requests),
                "saved_to_captured_page": True, "reference_add": True, "close_late_result": True}
    finally:
        finish_window(w, store)
        server.close()


GROUPS = {
    "settings": [("settings_540_layout_and_cancel", settings_layout), ("settings_dpapi_save_restart", settings_persistence)],
    "storage": [("description_four_formats_and_legacy", description_and_legacy),
                ("overwrite_restore_transaction_history", storage_transactions),
                ("cleanup_protects_pin_unknown_staging_hardlink", cleanup_protection)],
    "network": [("real_qtnetwork_local_http_errors_generation_cancel", network_real_qt)],
    "ui": [("ai_ui_real_qtnetwork_real_storage", ui_loopback_and_storage)],
    "forms": [("settings_directory_export_probe_cleanup_restore", settings_form_actions)],
    "layout": [("integrated_540_footer_and_9mp_async_close", integrated_layout_and_paste_responsiveness)],
    "delivery": [("synthetic_program_update_integrity_failure_rollback", synthetic_update),
                 ("preview_launcher_and_single_instance", preview_launcher_and_single_instance)],
    "description-race": [("description_publish_guard_concurrent_save", description_publication_race),
                         ("description_postcommit_edit_ui_success", description_ui_edit_after_commit)],
}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", choices=GROUPS, required=True)
    args = parser.parse_args()
    print("EVIDENCE=" + str(RUN), flush=True)
    for name, fn in GROUPS[args.group]:
        run_case(name, fn)
    print("SUMMARY=" + json.dumps({"passed": sum(r["status"] == "PASS" for r in RESULTS),
                                     "failed": sum(r["status"] == "FAIL" for r in RESULTS)}), flush=True)
    sys.exit(any(r["status"] != "PASS" for r in RESULTS))
