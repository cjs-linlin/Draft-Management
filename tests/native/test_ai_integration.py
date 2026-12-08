"""Native integration with real storage and scoped, synthetic generation results."""
from copy import deepcopy
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM']='offscreen'
PROJECT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(PROJECT/'src/native'))
from PySide6 import QtCore,QtGui,QtWidgets,QtTest
from storage import Storage
from ui import NativeWindow
from volcengine_images import GeneratedImage

APP=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
APP.setQuitOnLastWindowClosed(False)
QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc')
APP.setFont(QtGui.QFont('Microsoft YaHei',10))
EVIDENCE=Path(__file__).parent/'evidence'
EVIDENCE.mkdir(exist_ok=True)


def settle(predicate=lambda:True,timeout=20):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        APP.processEvents()
        APP.sendPostedEvents(None,QtCore.QEvent.Type.DeferredDelete)
        if predicate():return
        time.sleep(.005)
    raise AssertionError('Native integration did not settle')


def png(color):
    image=QtGui.QImage(480,320,QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor(color))
    raw=QtCore.QByteArray();stream=QtCore.QBuffer(raw)
    stream.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(stream,'PNG')
    return bytes(raw)


class FakeOperation(QtCore.QObject):
    succeeded=QtCore.Signal(object)
    failed=QtCore.Signal(str)
    finished=QtCore.Signal()
    def cancel(self):self.finished.emit()


class FakeClient(QtCore.QObject):
    def __init__(self,parent):
        super().__init__(parent)
        self.operations=[]
    def generate(self,**_):
        operation=FakeOperation(self);self.operations.append(operation)
        return operation
    def probe(self,**_):
        operation=FakeOperation(self);self.operations.append(operation)
        return operation
    def shutdown(self):
        for operation in self.operations:operation.cancel()


class AIIntegration(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='ai-integration-')
        self.root=Path(self.temp.name)
        self.store=Storage(self.root/'data')
        self.window=NativeWindow(self.store,test_mode=True)
        self.window._image_client=FakeClient(self.window)
        self.window.show();settle()
        self.original=png('#a6c5c0')
        self.generated=GeneratedImage(data=png('#b7a7c8'),mime_type='image/png',extension='png',width=480,height=320)

    def tearDown(self):
        for dialog in list(self.window._dialogs):dialog.reject()
        self.window.close()
        settle(lambda:self.window._job is None and not self.window.isVisible())
        self.store.close()
        self.temp.cleanup()

    def image_dialog(self):
        self.window.add_blob(self.original,'fixture.png','image/png')
        self.window.settings_store.update({},api_key='synthetic-ui-only-key')
        page=self.window.current_page();source=page['media'][0]
        dialog=self.window.preview_media(page,source)
        settle()
        return dialog

    def generate(self,dialog):
        QtTest.QTest.mouseClick(dialog.generate_button,QtCore.Qt.MouseButton.LeftButton)
        operation=self.window._image_client.operations[-1]
        operation.succeeded.emit(self.generated);operation.finished.emit();settle()

    def test_unified_settings_and_three_toolbar_actions(self):
        self.assertFalse(hasattr(self.window,'folder_button'))
        self.assertEqual(self.window.actions_layout.count(),3)
        for width,height in ((1280,752),(540,460)):
            self.window.resize(width,height);settle()
            dialog=self.window.show_settings()
            for section in ('storage','ai','styles','general'):
                dialog.select_section(tuple(dialog.navigation).index(section));settle()
                rect=dialog.panel.geometry()
                self.assertGreaterEqual(rect.left(),0)
                self.assertLessEqual(rect.bottom(),dialog.height())
                self.assertLessEqual(rect.right(),dialog.width())
                self.assertFalse(dialog.stack.findChildren(QtWidgets.QScrollArea))
                for control in dialog.stack.currentWidget().findChildren(QtWidgets.QWidget):
                    if control.isVisible() and not control.isWindow():
                        self.assertTrue(dialog.stack.currentWidget().rect().contains(QtCore.QRect(control.mapTo(dialog.stack.currentWidget(),QtCore.QPoint()),control.size())),f'{section}: {type(control).__name__} {control.geometry()}')
                self.assertTrue(dialog.grab().save(str(EVIDENCE/f'settings-final-{section}-{width}.png')))
            dialog.model.setText('not-saved')
            dialog.reject();settle()
            self.assertEqual(self.window.settings_store.snapshot()['generation_model'],'doubao-seedream-4-0-20260415')
        self.assertFalse(self.window.settings_store.path.exists())

    def test_save_settings_naming_and_restart(self):
        dialog=self.window.show_settings('general')
        dialog.naming.setCurrentIndex(dialog.naming.findData('timestamp'))
        dialog.always_on_top.setChecked(True)
        dialog.save();settle()
        mime=QtCore.QMimeData();mime.setImageData(QtGui.QImage.fromData(self.original))
        self.window.paste_media(mime)
        self.assertRegex(self.window.current_page()['media'][0]['name'],r'^图片-\d{8}-\d{6}-\d{3}\.png$')
        self.assertTrue(self.window.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint)
        from app_settings import AppSettings
        reopened=AppSettings(self.store.data_dir)
        self.assertEqual(reopened.snapshot()['paste_image_naming'],'timestamp')
        self.assertTrue(reopened.snapshot()['always_on_top'])

    def test_preview_paste_does_not_mutate_board_and_new_save_deduplicates(self):
        dialog=self.image_dialog()
        before=self.store.describe();count=len(self.window.current_page()['media'])
        mime=QtCore.QMimeData();mime.setImageData(QtGui.QImage.fromData(self.generated.data))
        self.window.paste_media(mime)
        settle(lambda:len(dialog.references)==1)
        self.assertEqual(self.store.describe(),before)
        self.assertEqual(len(self.window.current_page()['media']),count)
        self.generate(dialog)
        self.assertEqual(self.store.describe(),before)
        QtTest.QTest.mouseClick(dialog.new_button,QtCore.Qt.MouseButton.LeftButton);settle()
        self.assertEqual(len(self.window.current_page()['media']),count+1)
        self.assertEqual(self.store.asset_path(self.window.current_page()['media'][-1]['id']).read_bytes(),self.generated.data)
        revision=self.store.revision
        QtTest.QTest.mouseClick(dialog.new_button,QtCore.Qt.MouseButton.LeftButton);settle()
        self.assertEqual(self.store.revision,revision)

    def test_overwrite_is_transactional_and_refreshes_sidebar_edit_targets(self):
        dialog=self.image_dialog();source_id=self.window.current_page()['media'][0]['id']
        self.generate(dialog)
        QtTest.QTest.mouseClick(dialog.overwrite_button,QtCore.Qt.MouseButton.LeftButton);settle()
        self.assertEqual(self.store.asset_path(source_id).read_bytes(),self.generated.data)
        category=self.window.current_category()
        row=self.window.categories_layout.itemAt(0).widget()
        self.window.edit_category(category,row)
        field=row.findChild(QtWidgets.QLineEdit)
        field.setText('覆盖后仍可编辑分类');field.returnPressed.emit();settle()
        self.assertEqual(self.store.state['categories'][0]['name'],'覆盖后仍可编辑分类')

    def test_reference_overwrite_preserves_backup_and_rolls_back_then_retries(self):
        dialog=self.image_dialog()
        source=deepcopy(self.window.current_page()['media'][0]);source_id=source['id']
        original_path=self.store.asset_path(source_id)
        QtTest.QTest.mouseClick(dialog.mode_buttons['reference'],QtCore.Qt.MouseButton.LeftButton);settle()
        self.generate(dialog)
        self.assertTrue(dialog.overwrite_button.isVisible())
        self.assertTrue(dialog.add_button.isVisible())
        self.assertLess(dialog.overwrite_button.geometry().right(),dialog.add_button.geometry().left())
        self.assertEqual(dialog.add_button.objectName(),'primary')
        before=self.store.describe()
        self.store._db.execute("CREATE TRIGGER fail_reference_history BEFORE INSERT ON asset_history BEGIN SELECT RAISE(ABORT, 'synthetic reference failure'); END")
        self.store._db.commit()
        QtTest.QTest.mouseClick(dialog.overwrite_button,QtCore.Qt.MouseButton.LeftButton);settle()
        self.assertEqual(self.store.describe(),before)
        self.assertEqual(self.store.asset_path(source_id).read_bytes(),self.original)
        self.assertEqual(self.store._history(),[])
        self.assertTrue(dialog.overwrite_button.isEnabled())
        self.store._db.execute('DROP TRIGGER fail_reference_history');self.store._db.commit()
        QtTest.QTest.mouseClick(dialog.overwrite_button,QtCore.Qt.MouseButton.LeftButton);settle()
        self.assertEqual(self.store.asset_path(source_id).read_bytes(),self.generated.data)
        self.assertEqual(original_path.read_bytes(),self.original)
        self.assertEqual(len(self.window.current_page()['media']),1)
        history=self.store._history()
        self.assertEqual(len(history),1)
        self.assertEqual(history[0]['card'],source)
        self.assertEqual(history[0]['sha256'],hashlib.sha256(self.original).hexdigest())
        revision=self.store.revision
        QtTest.QTest.mouseClick(dialog.overwrite_button,QtCore.Qt.MouseButton.LeftButton);settle()
        self.assertEqual(self.store.revision,revision)
        reopened=Storage(self.store.data_dir)
        try:self.assertEqual(reopened._history(),history)
        finally:reopened.close()

    def test_restore_nonempty_ui_preserves_settings_and_closes_stale_preview(self):
        dialog=self.image_dialog()
        config_bytes=self.window.settings_store.path.read_bytes()
        alternative=Storage(self.root/'alternative')
        state=alternative.state;state['categories'][0]['name']='恢复后的分类'
        alternative.save(state);package=self.root/'restore.zip';alternative.export_backup(package);alternative.close()
        with patch.object(QtWidgets.QFileDialog,'getOpenFileName',return_value=(str(package),'')):
            confirmation=self.window.restore_backup()
        confirmation.accept()
        settle(lambda:self.window._job is None and not self.window._maintenance_pending)
        self.assertEqual(self.window.current_category()['name'],'恢复后的分类')
        self.assertFalse(dialog.session_active)
        self.assertEqual(self.window.settings_store.path.read_bytes(),config_bytes)
        self.assertTrue(self.window.centralWidget().isEnabled())

    def test_description_copy_and_export_are_same_format(self):
        self.window.add_blob(self.original,'fixture.png','image/png')
        self.window.settings_store.update({'description_include_absolute_paths':False,'description_grouped':False})
        self.window.copy_index()
        settle(lambda:self.window._job is None)
        # The clipboard belongs to the offscreen Qt platform, never the OS desktop.
        copied=APP.clipboard().text()
        self.assertIn('# 草稿箱说明',copied)
        self.assertIn('小标题 1 / 第1页',copied)
        self.assertNotIn('绝对路径',copied)
        target=self.root/'说明.md'
        with patch.object(QtWidgets.QFileDialog,'getSaveFileName',return_value=(str(target),'')):
            self.window.export_index()
        settle(lambda:self.window._job is None)
        self.assertEqual(target.read_text(encoding='utf-8'),copied)

    def test_integrated_image_preview_small_window_footer_and_result(self):
        self.window.resize(540,460);settle()
        dialog=self.image_dialog();self.generate(dialog)
        # The production owner appends the three pre-existing media actions.
        for index in range(dialog.footer.count()):
            control=dialog.footer.itemAt(index).widget()
            if control is not None and control.isVisible():
                point=control.mapTo(dialog.panel,control.rect().bottomRight())
                self.assertLessEqual(point.x(),dialog.panel.width())
                self.assertLessEqual(point.y(),dialog.panel.height())
        rect=dialog.panel.geometry()
        self.assertGreaterEqual(rect.left(),0)
        self.assertLessEqual(rect.bottom(),dialog.height())
        self.assertTrue(dialog.grab().save(str(EVIDENCE/'ai-integrated-540.png')))

    def test_bound_description_waits_for_sync_job_finish_and_preserves_outputs_on_failure(self):
        self.window.add_blob(self.original,'fixture.png','image/png')
        bound=self.root/'bound';bound.mkdir();self.store.bind(bound)
        APP.clipboard().setText('unchanged-clipboard')
        self.window.copy_index()
        settle(lambda:self.window._job is None and self.window.copy_button.isEnabled() and APP.clipboard().text()!='unchanged-clipboard')
        self.assertIn(str(bound),APP.clipboard().text())
        output=self.root/'bound-description.md'
        with patch.object(QtWidgets.QFileDialog,'getSaveFileName',return_value=(str(output),'')):
            self.window.export_index()
        settle(lambda:self.window._job is None and output.exists())
        previous=output.read_bytes()
        bound.rename(self.root/'offline')
        APP.clipboard().setText('preserve-offline')
        self.window.copy_index()
        settle(lambda:self.window._job is None and self.window.copy_button.isEnabled())
        self.assertEqual(APP.clipboard().text(),'preserve-offline')
        with patch.object(QtWidgets.QFileDialog,'getSaveFileName',return_value=(str(output),'')):
            self.window.export_index()
        settle(lambda:self.window._job is None)
        self.assertEqual(output.read_bytes(),previous)

    def test_description_revision_race_never_replaces_existing_export(self):
        self.window.add_blob(self.original,'fixture.png','image/png')
        output=self.root/'preserve-description.md';output.write_text('keep original export',encoding='utf-8')
        rendered=threading.Event();release=threading.Event()
        original=self.store.description_text
        def paused(*args,**kwargs):
            text=original(*args,**kwargs)
            rendered.set()
            self.assertTrue(release.wait(10))
            return text
        with patch.object(self.store,'description_text',side_effect=paused):
            with patch.object(QtWidgets.QFileDialog,'getSaveFileName',return_value=(str(output),'')):
                self.window.export_index()
            settle(rendered.is_set)
            self.window.current_category()['name']='render之后的修改'
            self.assertTrue(self.window.save_now())
            release.set()
            settle(lambda:self.window._job is None)
        self.assertEqual(output.read_text(encoding='utf-8'),'keep original export')
        self.assertTrue(self.window.copy_button.isEnabled())


if __name__=='__main__':unittest.main()
