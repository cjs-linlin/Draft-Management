"""Independent desktop-ai-001 acceptance; synthetic files and offscreen Qt only.

Run by group to keep failures isolated. No real credentials, clipboard, user data,
desktop interaction, cloud network, or installed application are accessed.
"""
from __future__ import annotations

import argparse
import base64
from copy import deepcopy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import time
import traceback
from unittest.mock import patch
import zipfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "native"))
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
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
RUN = EVIDENCE / time.strftime("%Y%m%d-%H%M%S")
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
    assert d.result() == QtWidgets.QDialog.DialogCode.Accepted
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
        for control, modifiers, key in (
            (d.preview, QtCore.Qt.KeyboardModifier.ControlModifier, QtCore.Qt.Key.Key_V),
            (d.prompt, QtCore.Qt.KeyboardModifier.ControlModifier, QtCore.Qt.Key.Key_V),
            (d.model.lineEdit(), QtCore.Qt.KeyboardModifier.ShiftModifier, QtCore.Qt.Key.Key_Insert)):
            before = len(d.references)
            QtTest.QTest.keyClick(control, key, modifiers)
            pump()
            assert len(d.references) == before + 1, (control, len(d.references))
            assert store.revision == revision and len(w.current_page()["media"]) == 1
        before = len(d.references)
        d.prompt.insertFromMimeData(mime)
        assert len(d.references) == before + 1
        text = QtCore.QMimeData()
        text.setText("可粘贴纯文本")
        d.prompt.insertFromMimeData(text)
        assert "可粘贴纯文本" in d.prompt.toPlainText()
        assert len(d.references) == before + 1
        menu = d._paste_menu(d.prompt, QtCore.QPoint(0, 0))
        paste = next(a for a in menu.actions() if a.text() == "粘贴")
        paste.trigger()
        menu.close()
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
        d.generate()
        pump(lambda: any(r["method"] == "POST" for r in server.requests[-1:]), 0.06)
        before = store.revision
        start = time.monotonic()
        d.reject()
        assert time.monotonic() - start < 0.2
        pump(seconds=0.5)
        assert not d.session_active and not w._ai_previews and store.revision == before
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
