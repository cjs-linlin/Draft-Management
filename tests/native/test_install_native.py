"""Real COM links and native storage, entirely under tests/native.

No Explorer, desktop, live registry, real clipboard or application is opened.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zipfile

PROJECT = Path(__file__).resolve().parents[2]
SOURCE = PROJECT / "src/native"
sys.path.insert(0, str(SOURCE))
import storage
import migration
import windows_integration as integration


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, PROJECT / "build" / filename)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


installer = module("test_native_installer", "install-native.py")
rollback_module = module("test_native_rollback", "rollback-native.py")


@unittest.skipUnless(os.name == "nt", "Windows COM integration")
class NativeInstallTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="install-fixture-", dir=Path(__file__).parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        shutil.copytree(SOURCE, self.source, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(PROJECT / "src/app.ico", self.source / "app.ico")
        self.html = self.root / "legacy/草稿箱.html"
        self.html.parent.mkdir()
        self.html.write_bytes((PROJECT / "src/index.html").read_bytes())
        self.original_html = self.html.read_bytes()
        self.protocol = self.root / "protocol.json"
        self.protocol.write_bytes(b'{"original":"protocol", "binary":123}')
        self.original_protocol = self.protocol.read_bytes()
        self.shortcuts_root = self.root / "shortcuts"
        self.original_links = {}
        for name, path in integration.shortcut_paths(self.shortcuts_root).items():
            integration.write_shortcut(path, Path(sys.executable).with_name("pythonw.exe"),
                                       self.root / "legacy.pyw", self.root / "old-data", self.source / "app.ico")
            # Add an unrelated property; exact bytes must survive rollback.
            import pythoncom
            from win32com.shell import shell
            from win32com.propsys import propsys, pscon
            link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None,
                                             pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
            persist = link.QueryInterface(pythoncom.IID_IPersistFile)
            persist.Load(str(path), 2)
            prop = link.QueryInterface(propsys.IID_IPropertyStore)
            prop.SetValue(pscon.PKEY_AppUserModel_ID,
                          propsys.PROPVARIANTType("DraftBox.Legacy", pythoncom.VT_LPWSTR))
            prop.Commit()
            persist.Save(str(path), 1)
            prop = persist = link = None
            self.original_links[name] = path.read_bytes()
        origin = storage.Storage(self.root / "origin")
        state = origin.state
        state["categories"][0]["pages"][0]["text"] = [{"id": "text-one", "text": "合成迁移正文", "created": 1000}]
        origin.save(state)
        self.package = self.root / "complete.zip"
        try:
            origin.export_backup(self.package)
        finally:
            origin.close()
        self.token = uuid.uuid4().hex
        with zipfile.ZipFile(self.package) as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}
        manifest = json.loads(entries["manifest.json"])
        # This suite represents the old HTML's v1 export, not the new native
        # history-inclusive backup. Keep the production freeze gate strict.
        self.assertFalse(manifest.pop('history', []))
        manifest.pop('version', None)
        manifest['format'] = 'draftbox-migration-v1'
        manifest["export"] = {"token": self.token}
        entries["manifest.json"] = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
        with zipfile.ZipFile(self.package, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in entries.items():
                archive.writestr(name, content)
        original_backup = self.root / "original-legacy.html"
        original_backup.write_bytes(self.original_html)
        self.html.write_bytes(migration.make_retired_html(self.original_html.decode("utf-8-sig"), self.token).encode("utf-8"))
        self.frozen_html = self.html.read_bytes()
        freeze = self.root / "legacy-freeze.json"
        installer.write_json(freeze, {"schema": "draftbox-legacy-freeze-v1", "token": self.token,
            "legacy_html": str(self.html), "original_backup": str(original_backup),
            "original_html_sha256": installer.digest(original_backup), "retired_html_sha256": installer.digest(self.html),
            "package_path": str(self.package), "package_sha256": installer.digest(self.package)})
        self.data = self.root / "data"
        target = storage.Storage(self.data)
        try:
            target.import_package(self.package)
            self.description = target.describe()
        finally:
            target.close()
        self.report = self.root / "migration-report.json"
        installer.write_json(self.report, {"schema": "draftbox-native-migration-report-v1", "status": "verified",
            "data_dir": str(self.data), "package_path": str(self.package),
            "package_sha256": installer.digest(self.package), "description": self.description, "cutover_ready": True,
            "source": {"token": self.token, "html_sha256": installer.digest(original_backup), "backup": str(original_backup),
                       "frozen": True, "export_succeeded": True, "retired_html_sha256": installer.digest(self.html),
                       "freeze_path": str(freeze), "freeze_sha256": installer.digest(freeze)}})
        self.args = installer.parser().parse_args(["--source-dir", str(self.source),
            "--install-dir", str(self.root / "program/native"), "--data-dir", str(self.data),
            "--migration-report", str(self.report), "--legacy-html", str(self.html),
            "--legacy-profile", str(self.root / "profile"), "--shortcuts-root", str(self.shortcuts_root),
            "--protocol-state-file", str(self.protocol), "--backup-dir", str(self.root / "backup"), "--no-launch"])

    def assert_original_entries(self):
        self.assertEqual(self.html.read_bytes(), self.frozen_html)
        self.assertEqual(self.protocol.read_bytes(), self.original_protocol)
        for name, path in integration.shortcut_paths(self.shortcuts_root).items():
            self.assertEqual(path.read_bytes(), self.original_links[name])

    def test_real_shortcut_identity_and_window_metadata(self):
        path = integration.shortcut_paths(self.shortcuts_root)["desktop"]
        result = integration.write_shortcut(path, self.args.pythonw, self.source / "app.pyw", self.data, self.source / "app.ico")
        self.assertEqual(result["app_id"], integration.APP_ID)
        self.assertEqual(result["relaunch_display_name"], "草稿箱")
        self.assertIn("--data-dir", result["relaunch_command"])
        self.assertGreaterEqual(len(result["properties"]), 4)
        self.assertEqual(Path(result["target"]), self.args.pythonw.resolve())
        integration.set_app_id()
        self.assertEqual(integration.current_app_id(), integration.APP_ID)

    def test_install_and_read_only_rollback_preserves_new_edit(self):
        result = installer.install(self.args)
        self.assertEqual(result["status"], "installed")
        self.assertTrue((self.args.install_dir / "legacy_export.js").is_file())
        self.assertIn('"mode": "retired"', self.html.read_text(encoding="utf-8"))
        for path in integration.shortcut_paths(self.shortcuts_root).values():
            shortcut = integration.read_shortcut(path)
            self.assertEqual(shortcut["app_id"], integration.APP_ID)
            self.assertEqual(Path(shortcut["target"]), self.args.pythonw.resolve())
            self.assertNotIn("cmd.exe", shortcut["arguments"])
        edited = storage.Storage(self.data)
        state = edited.state
        state["categories"][0]["pages"][0]["text"][0]["text"] = "原生新增编辑"
        edited.save(state)
        expected = edited.describe()
        edited.close()
        rolled_back = rollback_module.rollback(self.args.backup_dir)
        self.assertEqual(rolled_back["status"], "rolled_back_read_only")
        self.assertTrue(rolled_back["edited_since_install"])
        self.assertFalse(rolled_back["legacy_write_enabled"])
        reopened = storage.Storage(self.data)
        self.assertEqual(reopened.describe(), expected)
        reopened.close()
        self.assertTrue(Path(rolled_back["native_backup"]).is_file())
        self.assertEqual(Path(rolled_back["original_html_backup"]).read_bytes(), self.original_html)
        self.assertIn('"mode": "retired"', self.html.read_text(encoding="utf-8"))
        for name, path in integration.shortcut_paths(self.shortcuts_root).items():
            self.assertEqual(path.read_bytes(), self.original_links[name])
        self.assertEqual(self.protocol.read_bytes(), self.original_protocol)

    def test_failure_after_second_entry_restores_every_original_byte(self):
        self.args.install_dir.mkdir(parents=True)
        (self.args.install_dir / "previous.txt").write_text("保留已有程序", encoding="utf-8")
        reached = []
        def fail(index):
            reached.append(index)
            if index == 1:
                raise OSError("injected entry failure")
        with self.assertRaisesRegex(RuntimeError, "安装失败"):
            installer.install(self.args, after_entry=fail)
        self.assert_original_entries()
        self.assertEqual((self.args.install_dir / "previous.txt").read_text(encoding="utf-8"), "保留已有程序")
        report = json.loads((self.args.backup_dir / "install-report.json").read_text(encoding="utf-8"))
        self.assertEqual(reached, [0, 1])
        self.assertEqual(report["error"], "injected entry failure")
        self.assertTrue(report["automatic_recovery_complete"])

    def test_rollback_failure_restores_native_entries(self):
        installer.install(self.args)
        current_links = {name: path.read_bytes() for name, path in integration.shortcut_paths(self.shortcuts_root).items()}
        current_html = self.html.read_bytes()
        restore = installer.restore_registry
        calls = []
        def fail_once(snapshot):
            calls.append(snapshot)
            if len(calls) == 1:
                raise OSError("injected rollback failure")
            return restore(snapshot)
        with patch.object(rollback_module, "_installer", return_value=installer):
            with patch.object(installer, "restore_registry", side_effect=fail_once):
                with self.assertRaisesRegex(RuntimeError, "回滚未完成"):
                    rollback_module.rollback(self.args.backup_dir)
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.html.read_bytes(), current_html)
        for name, path in integration.shortcut_paths(self.shortcuts_root).items():
            self.assertEqual(path.read_bytes(), current_links[name])
        report = json.loads(next(self.args.backup_dir.glob("rollback-*.json")).read_text(encoding="utf-8"))
        self.assertTrue(report["automatic_recovery_complete"])
        self.assertTrue((self.args.install_dir / "app.pyw").exists())

    def test_running_native_data_user_prevents_switch(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                                  "--data-dir", str(self.data)],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            with self.assertRaisesRegex(RuntimeError, "仍在运行"):
                installer.install(self.args)
            self.assert_original_entries()
            self.assertFalse(self.args.install_dir.exists())
        finally:
            child.terminate()
            child.wait(timeout=5)

    def test_equals_data_argument_and_implicit_default_are_detected(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                                  "--data-dir=" + str(self.data)],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            with self.assertRaisesRegex(RuntimeError, "仍在运行"):
                installer.assert_not_running(self.args.install_dir, self.data, self.args.legacy_profile)
        finally:
            child.terminate()
            child.wait(timeout=5)
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "default-local")}):
            default = Path(os.environ["LOCALAPPDATA"]) / "DraftBoxDesktop/Native"
            default.mkdir(parents=True)
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                                      str(self.source / "app.pyw")], creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                with self.assertRaisesRegex(RuntimeError, "仍在运行"):
                    installer.assert_not_running(self.args.install_dir, default, self.args.legacy_profile)
            finally:
                child.terminate()
                child.wait(timeout=5)

    def test_qlock_file_excludes_install_and_rollback(self):
        with installer.native_data_lock(self.data):
            with self.assertRaisesRegex(RuntimeError, "仍在运行"):
                installer.install(self.args)
        installer.install(self.args)
        with installer.native_data_lock(self.data):
            with self.assertRaisesRegex(RuntimeError, "仍在运行"):
                rollback_module.rollback(self.args.backup_dir)
        self.assertEqual(integration.read_shortcut(integration.shortcut_paths(self.shortcuts_root)["desktop"])["app_id"], integration.APP_ID)

    def test_live_frozen_html_and_credentials_are_required(self):
        report = json.loads(self.report.read_text(encoding="utf-8"))
        report["cutover_ready"] = False
        installer.write_json(self.report, report)
        with self.assertRaisesRegex(RuntimeError, "冻结凭据"):
            installer.install(self.args)
        report["cutover_ready"] = True
        installer.write_json(self.report, report)
        self.html.write_bytes(self.original_html)
        with self.assertRaisesRegex(ValueError, "只读冻结"):
            installer.install(self.args)
        self.assertFalse(self.args.install_dir.exists())

    def test_svg_references_are_rejected_before_switch(self):
        (self.source / "icons/unsafe.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"><image href="https://invalid.example/image.png"/></svg>', encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "SVG"):
            installer.install(self.args)
        self.assert_original_entries()

    def test_atomic_replace_does_not_hide_permanent_windows_failure(self):
        failure = PermissionError("permanent denied fixture")
        failure.winerror = 5
        for owner in (integration, installer):
            with patch.object(owner.os, "replace", side_effect=failure) as replace:
                with patch.object(owner.time, "sleep"):
                    with self.assertRaises(PermissionError):
                        owner.replace_file(self.root / "no-source", self.root / "no-destination")
            self.assertEqual(replace.call_count, 8)

    def test_full_installed_ui_icons_and_entry_smoke(self):
        result = installer.install(self.args)
        destination = self.args.install_dir
        installed_report = json.loads(Path(result["report"]).read_text(encoding="utf-8"))
        icons = sorted((self.source / "icons").glob("*.svg"))
        self.assertGreater(len(icons), 0)
        for source_icon in icons:
            relative = source_icon.relative_to(self.source).as_posix()
            self.assertEqual(installer.digest(destination / relative), installer.digest(source_icon))
            self.assertEqual(installed_report["files"][relative], installer.digest(source_icon))
        environment = os.environ.copy()
        environment["QT_QPA_PLATFORM"] = "offscreen"
        local_temp = self.root / "temp"
        local_temp.mkdir()
        environment.update(TEMP=str(local_temp), TMP=str(local_temp))
        verify_output = self.root / "installed-check.json"
        verified = subprocess.run([str(self.args.pythonw), str(destination / "app.pyw"),
            "--verify-install", "--output", str(verify_output)], env=environment,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(verified.returncode, 0, verified.stderr.decode("utf-8", "replace"))
        self.assertEqual(json.loads(verify_output.read_text(encoding="utf-8"))["status"], "ok")
        evidence = Path(environment.get("DRAFTBOX_INSTALL_EVIDENCE_DIR", str(self.root)))
        evidence.mkdir(parents=True, exist_ok=True)
        script = '''import json,os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from PySide6 import QtCore,QtGui,QtWidgets
from storage import Storage
from ui import NativeWindow,icon
app=QtWidgets.QApplication([])
font=Path(os.environ['WINDIR'])/'Fonts/msyh.ttc'
if font.exists(): QtGui.QFontDatabase.addApplicationFont(str(font))
app.setFont(QtGui.QFont('Microsoft YaHei',10))
store=Storage(Path(sys.argv[2]))
window=NativeWindow(store,test_mode=True)
window.resize(1280,820)
window.show()
app.processEvents()
checks={}
for path in sorted((Path(sys.argv[1])/'icons').glob('*.svg')):
    pixmap=icon(path.stem).pixmap(24,24)
    assert not pixmap.isNull(),path.name
    image=pixmap.toImage()
    painted=sum(image.pixelColor(x,y).alpha()>0 for x in range(image.width()) for y in range(image.height()))
    assert painted>0,path.name
    checks[path.name]=painted
assert window.grab().save(str(Path(sys.argv[3])/'installed-ui.png'))
result={'status':'ok','icons':checks,'data':store.describe()}
(Path(sys.argv[3])/'installed-ui.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
window.close()
app.processEvents()
store.close()
'''
        rendered = subprocess.run([sys.executable, "-X", "utf8", "-c", script, str(destination), str(self.data), str(evidence)],
            env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(rendered.returncode, 0, rendered.stderr.decode("utf-8", "replace"))
        rendered_result = json.loads((evidence / "installed-ui.json").read_text(encoding="utf-8"))
        self.assertEqual(len(rendered_result["icons"]), len(icons))
        self.assertEqual(rollback_module.rollback(self.args.backup_dir)["status"], "rolled_back_read_only")

    def test_startup_exit_after_write_keeps_legacy_read_only(self):
        # This hidden pythonw fixture edits only its isolated native database,
        # then exits. An entry rollback must not reactivate old directory writes.
        (self.source / "app.pyw").write_text(
            "import sys\nfrom pathlib import Path\nfrom storage import Storage\n"
            "s=Storage(Path(sys.argv[sys.argv.index('--data-dir')+1]))\n"
            "state=s.state\nstate['categories'][0]['name']='启动后的新编辑'\n"
            "s.save(state)\ns.close()\n", encoding="utf-8")
        self.args.no_launch = False
        real_popen = subprocess.Popen
        def completed_child(*arguments, **keywords):
            child = real_popen(*arguments, **keywords)
            try:
                child.wait(timeout=30)
            except Exception:
                child.terminate()
                child.wait(timeout=5)
                raise
            return child
        # Wait for this known failing child's real exit rather than assuming
        # Windows can import storage and commit SQLite within one second.
        with patch.object(installer.subprocess, "Popen", side_effect=completed_child):
            with self.assertRaisesRegex(RuntimeError, "启动即退出"):
                installer.install(self.args)
        self.assertIn('"mode": "retired"', self.html.read_text(encoding="utf-8"))
        for name, path in integration.shortcut_paths(self.shortcuts_root).items():
            self.assertEqual(path.read_bytes(), self.original_links[name])
        reopened = storage.Storage(self.data)
        try:
            self.assertEqual(reopened.state["categories"][0]["name"], "启动后的新编辑")
        finally:
            reopened.close()
        report = json.loads((self.args.backup_dir / "install-report.json").read_text(encoding="utf-8"))
        self.assertFalse(report["legacy_write_enabled"])
        self.assertTrue((self.args.backup_dir / "failed-launch-native-data.zip").exists())

    def test_export_only_report_cannot_switch_entries(self):
        report = json.loads(self.report.read_text(encoding="utf-8"))
        report["status"] = "exported"
        installer.write_json(self.report, report)
        with self.assertRaisesRegex(RuntimeError, "迁移报告"):
            installer.install(self.args)
        self.assert_original_entries()
        self.assertFalse(self.args.install_dir.exists())

    def test_changed_native_database_cannot_switch_entries(self):
        store = storage.Storage(self.data)
        state = store.state
        state["categories"][0]["name"] = "迁移后变更"
        store.save(state)
        store.close()
        with self.assertRaisesRegex(RuntimeError, "不一致"):
            installer.install(self.args)
        self.assert_original_entries()

    def test_invalid_package_and_missing_dependency_do_not_switch_entries(self):
        self.package.write_bytes(b"corrupted-package")
        with self.assertRaisesRegex(RuntimeError, "哈希"):
            installer.install(self.args)
        self.assert_original_entries()
        with patch.object(installer, "verify_dependencies", side_effect=ImportError("dependency unavailable")):
            with self.assertRaises(ImportError):
                installer.install(self.args)
        self.assert_original_entries()

    def test_open_folder_uses_single_os_call(self):
        with patch.object(os, "startfile") as startfile:
            integration.open_folder(self.root / "中文 含空格")
            startfile.assert_called_once_with(str(self.root / "中文 含空格"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
