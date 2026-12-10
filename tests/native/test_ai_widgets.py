"""Offscreen clicks, focus and MIME routing; no OS clipboard or cloud requests."""
from copy import deepcopy
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / 'src/native'))
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
from ui import STYLE, button

# Only this worktree lacks the parallel config/network implementation. The
# temporary import substitutes never become product files or persist in sys.modules.
substitutes = {}
if importlib.util.find_spec('app_settings') is None:
    module = types.ModuleType('app_settings')
    module.STYLE_PRESETS = [(key, label, '模板' + key) for key, label in [
        ('enhance', '高清增强'), ('minimal', '极简高级'), ('soft_light', '柔和光影'),
        ('commercial', '商业质感'), ('illustration', '插画风'), ('none', '无')]]
    module.RATIO_CHOICES = [(value, '跟随原图' if value == 'original' else value)
                            for value in ['original', '1:1', '4:3', '3:4', '16:9', '9:16']]
    substitutes['app_settings'] = module
if importlib.util.find_spec('volcengine_images') is None:
    module = types.ModuleType('volcengine_images')
    module.build_prompt = lambda mode, user_prompt, style_prompt: '\n'.join([mode, user_prompt, style_prompt])
    substitutes['volcengine_images'] = module
if substitutes:
    # patch.dict restores the complete original module map, also removing the
    # newly imported ai_widgets so another test imports real integrated modules.
    with patch.dict(sys.modules, substitutes):
        from ai_widgets import AIImageDialog, MAX_EXTRA_REFERENCES
else:
    from ai_widgets import AIImageDialog, MAX_EXTRA_REFERENCES

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc')
APP.setFont(QtGui.QFont('Microsoft YaHei', 10))
EVIDENCE = Path(__file__).parent / 'evidence'


def settle(predicate=lambda: True, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        APP.processEvents()
        if predicate():
            return
        time.sleep(.005)
    raise AssertionError('offscreen UI did not settle')


def image_bytes(color='#8faac7', width=640, height=400):
    image = QtGui.QImage(width, height, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor(color))
    painter = QtGui.QPainter(image)
    painter.fillRect(40, 40, width // 3, height // 3, QtGui.QColor('#f4f7fc'))
    painter.end()
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, 'PNG')
    return bytes(buffer.data())


def image_mime(data):
    mime = QtCore.QMimeData()
    mime.setImageData(QtGui.QImage.fromData(data))
    return mime


class FakeSettings:
    def __init__(self):
        self.key_present = True
        self.values = {'api_endpoint': 'https://example.invalid/images/generations',
                       'generation_model': 'doubao-seedream-4-0-20260415',
                       'refinement_model': '', 'default_ratio': 'original',
                       'default_beautify_save': 'new',
                       'style_prompts': {'enhance': '保留主体，增强细节', 'minimal': '极简构图', 'none': ''}}

    def snapshot(self):
        return deepcopy(self.values)

    def has_api_key(self,provider=None):
        return self.key_present

    def get_api_key(self,provider=None):
        return 'synthetic-not-a-credential'

    def update(self,changes):
        from image_platforms import default_profiles
        profiles=self.values.setdefault('profiles',default_profiles())
        old=self.values.get('selected_provider','volcengine')
        profiles[old].update({key:self.values[key] for key in ('api_endpoint','generation_model','refinement_model')})
        self.values.update(deepcopy(changes))
        self.values.update(profiles[self.values.get('selected_provider','volcengine')])
        return self.snapshot()


class FakeOperation(QtCore.QObject):
    succeeded = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    finished = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def complete(self, data):
        image = types.SimpleNamespace(data=data, mime_type='image/png', extension='png', width=640, height=400)
        self.succeeded.emit(image)
        self.finished.emit()
        return image


class FakeClient:
    def __init__(self):
        self.requests = []
        self.operations = []

    def generate(self, **kwargs):
        self.requests.append(deepcopy(kwargs))
        operation = FakeOperation()
        self.operations.append(operation)
        return operation


class ImageWidgetsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A real, poorly compressible permitted-size fixture. This preparation is
        # outside UI timing; both product paths must process these actual pixels.
        raw = os.urandom(3072 * 3072 * 3)
        cls.noise_image = QtGui.QImage(raw, 3072, 3072, 3072 * 3, QtGui.QImage.Format.Format_RGB888).copy()
        buffer = QtCore.QBuffer()
        buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        cls.noise_image.save(buffer, 'PNG')
        cls.noise_png = bytes(buffer.data())
        assert 27 * 1024 * 1024 < len(cls.noise_png) < 30 * 1024 * 1024

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='draftbox-ai-widgets-')
        self.owner = QtWidgets.QWidget()
        self.owner.resize(1280, 820)
        self.owner.setStyleSheet(STYLE)
        self.owner.show()
        self.settings = FakeSettings()
        self.client = FakeClient()
        self.original = image_bytes()
        self.generated = image_bytes('#b5cabf')
        self.target = {'category_id': 'cat', 'page_id': 'page', 'media_id': 'image',
                       'source_sha256': 'a' * 64, 'storage_epoch': 0}
        self.dialog = AIImageDialog(self.owner, self.target, self.original, self.settings, self.client)
        self.mime = QtCore.QMimeData()
        self.dialog._clipboard_mime_data = lambda: self.mime
        self.dialog.footer.insertWidget(0, button('删除'))
        self.dialog.footer.addWidget(button('替换文件'))
        self.dialog.footer.addWidget(button('打开原文件'))
        self.dialog.open()
        settle()

    def tearDown(self):
        self.dialog.reject()
        self.owner.close()
        settle()
        self.dialog.deleteLater()
        self.owner.deleteLater()
        APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.temp.cleanup()

    def click(self, control):
        if self.dialog.tools.isAncestorOf(control):
            self.assertTrue(control.isVisible())
            self.assertTrue(self.dialog.tools.rect().contains(QtCore.QRect(control.mapTo(self.dialog.tools,QtCore.QPoint()),control.size())))
        QtTest.QTest.mouseClick(control, QtCore.Qt.MouseButton.LeftButton)
        settle()

    def complete(self):
        self.click(self.dialog.generate_button)
        self.assertTrue(self.dialog.busy)
        result = self.client.operations[-1].complete(self.generated)
        settle()
        self.assertFalse(self.dialog.busy)
        return result

    def wait_references(self):
        settle(lambda: not self.dialog._reference_jobs, timeout=10)

    def test_modes_styles_defaults_and_frozen_request(self):
        self.assertEqual(len(self.dialog.style_buttons), 6)
        self.assertEqual(self.dialog.ratio.currentData(), 'original')
        self.assertEqual(self.dialog.tools_scroll.width(), 340)
        self.click(self.dialog.style_buttons['minimal'])
        self.dialog.prompt.setFocus()
        QtTest.QTest.keyClicks(self.dialog.prompt, 'specific composition')
        self.mime = image_mime(image_bytes('#bcb3cc'))
        self.dialog.prompt.insertFromMimeData(self.mime)
        self.wait_references()
        self.click(self.dialog.generate_button)
        request = self.client.requests[-1]
        self.assertEqual(request['images'][0], self.original)
        self.assertEqual(len(request['images']), 2)
        self.assertIn('specific composition', request['prompt'])
        self.assertIn('极简构图', request['prompt'])
        self.assertEqual(self.dialog.prompt.toPlainText(), 'specific composition')
        self.settings.values['style_prompts']['minimal'] = '不应进入已发请求'
        self.target['page_id'] = 'other-page'
        self.assertNotIn('不应进入已发请求', request['prompt'])
        self.client.operations[-1].complete(self.generated)
        self.click(self.dialog.mode_buttons['reference'])
        self.assertEqual(self.dialog.reference_label.text(), '主参考图')
        self.assertTrue(self.dialog.new_button.isVisible())  # Candidate retains its generating mode.

    def test_result_compare_save_retry_and_duplicate_commit(self):
        result = self.complete()
        self.assertEqual(self.dialog.preview_label.text(), '生成结果')
        self.click(self.dialog.compare_button)
        self.assertEqual(self.dialog.preview_label.text(), '原图')
        self.click(self.dialog.compare_button)
        self.assertEqual(self.dialog.preview_label.text(), '生成结果')
        QtTest.QTest.mousePress(self.dialog.compare_button, QtCore.Qt.MouseButton.LeftButton)
        self.assertEqual(self.dialog.preview_label.text(), '原图')
        time.sleep(.27)
        QtTest.QTest.mouseRelease(self.dialog.compare_button, QtCore.Qt.MouseButton.LeftButton)
        self.assertEqual(self.dialog.preview_label.text(), '生成结果')
        saves = []
        self.dialog.save_requested.connect(lambda *args: saves.append(args))
        self.click(self.dialog.new_button)
        self.click(self.dialog.new_button)
        self.assertEqual(len(saves), 1)
        self.assertEqual(saves[0][0], 'new')
        self.assertIs(saves[0][1], result)
        self.assertEqual(saves[0][2], self.target)
        self.dialog.save_failed('写入失败')
        self.assertTrue(self.dialog.new_button.isEnabled())
        self.assertIs(self.dialog._candidate, result)
        self.click(self.dialog.overwrite_button)
        self.assertEqual(saves[-1][0], 'overwrite')
        self.dialog.commit_succeeded()
        self.assertFalse(self.dialog.new_button.isEnabled())
        self.assertFalse(self.dialog.overwrite_button.isEnabled())
        self.dialog._request_save('new')
        self.assertEqual(len(saves), 2)

    def test_both_modes_offer_overwrite_and_add_without_automatic_save(self):
        self.settings.values.update(default_beautify_save='overwrite', refinement_model='custom-refine')
        self.dialog.reload_settings()
        self.assertEqual(self.dialog.model.currentText(), 'custom-refine')
        saves = []
        self.dialog.save_requested.connect(lambda *args: saves.append(args))
        self.complete()
        self.assertNotEqual(self.dialog.overwrite_button.objectName(), 'primary')
        self.assertEqual(self.dialog.add_button.objectName(), 'primary')
        self.assertEqual(saves, [])
        self.click(self.dialog.mode_buttons['reference'])
        self.assertEqual(self.dialog.model.currentText(), self.settings.values['generation_model'])
        self.complete()
        self.assertTrue(self.dialog.add_button.isVisible())
        self.assertTrue(self.dialog.overwrite_button.isVisible())
        self.click(self.dialog.overwrite_button)
        self.assertEqual(saves[0][0], 'overwrite')
        self.dialog.save_failed('合成失败，可另存')
        self.click(self.dialog.add_button)
        self.assertEqual(saves[1][0], 'new')

    def test_missing_key_and_failed_generation_preserve_input_and_original(self):
        requested = []
        self.dialog.settings_requested.connect(requested.append)
        self.settings.key_present = False
        self.dialog.prompt.setPlainText('保留这段文字')
        self.click(self.dialog.generate_button)
        self.assertEqual(requested, ['ai'])
        self.assertEqual(self.client.requests, [])
        self.settings.key_present = True
        self.dialog.reload_settings()
        self.assertEqual(self.client.requests, [])
        self.click(self.dialog.generate_button)
        operation = self.client.operations[-1]
        operation.failed.emit('鉴权失败')
        operation.finished.emit()
        self.assertFalse(self.dialog.busy)
        self.assertEqual(self.dialog.prompt.toPlainText(), '保留这段文字')
        self.assertEqual(self.dialog.preview_label.text(), '原图')
        self.assertEqual(self.dialog.status.text(), '鉴权失败')
        self.assertEqual(len(self.client.requests), 1)

    def test_ctrl_v_shortcut_override_shift_insert_and_focus_isolation(self):
        underlying = []
        shortcut = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.Paste, self.owner)
        shortcut.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        shortcut.activated.connect(lambda: underlying.append(True))
        controls = [self.dialog.prompt, self.dialog.model, self.dialog.preview,
                    self.dialog.style_buttons['none']]
        for index, control in enumerate(controls):
            self.mime = image_mime(image_bytes(['#abcdff', '#abcdef', '#aabbcc', '#ccabef'][index]))
            control.setFocus()
            override = QtGui.QKeyEvent(QtCore.QEvent.Type.ShortcutOverride, QtCore.Qt.Key.Key_V,
                                      QtCore.Qt.KeyboardModifier.ControlModifier)
            APP.sendEvent(control, override)
            self.assertTrue(override.isAccepted())
            QtTest.QTest.keyClick(control, QtCore.Qt.Key.Key_V, QtCore.Qt.KeyboardModifier.ControlModifier)
        self.wait_references()
        self.assertEqual(len(self.dialog.references), 4)
        self.mime = image_mime(image_bytes('#facade'))
        QtTest.QTest.keyClick(self.dialog.prompt, QtCore.Qt.Key.Key_Insert, QtCore.Qt.KeyboardModifier.ShiftModifier)
        self.wait_references()
        self.assertEqual(len(self.dialog.references), 5)
        self.assertEqual(underlying, [])
        self.assertEqual(self.dialog.prompt.toPlainText(), '')

    def test_plain_text_and_right_click_paste_and_collapsed_expand(self):
        text = QtCore.QMimeData()
        text.setText('普通文字\n第二行')
        self.dialog.prompt.insertFromMimeData(text)
        self.assertEqual(self.dialog.prompt.toPlainText(), text.text())
        self.mime = image_mime(image_bytes('#dbbaca'))
        self.click(self.dialog.ai_toggle)
        self.assertFalse(self.dialog.tools_scroll.isVisible())
        menu = self.dialog._paste_menu(self.dialog.prompt, self.dialog.prompt.mapToGlobal(QtCore.QPoint()))
        paste = next(action for action in menu.actions() if action.text() == '粘贴')
        # Triggering the actual menu QAction exercises the right-click path.
        paste.trigger()
        menu.close()
        self.wait_references()
        self.assertEqual(len(self.dialog.references), 1)
        self.assertTrue(self.dialog.tools_scroll.isVisible())
        self.assertEqual(self.dialog.prompt.toPlainText(), text.text())
        self.mime = text
        model = self.dialog.model.currentText()
        self.dialog._paste(None)
        self.assertEqual(self.dialog.model.currentText(), model)

    def test_context_menu_viewport_pastes_text_and_model_menu_routes_images(self):
        self.mime.setText('普通粘贴')
        viewport = self.dialog.prompt.viewport()
        event = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Reason.Mouse, QtCore.QPoint(8, 8),
                                       viewport.mapToGlobal(QtCore.QPoint(8, 8)))
        APP.sendEvent(viewport, event)
        settle()
        menu = APP.activePopupWidget()
        self.assertIsInstance(menu, QtWidgets.QMenu)
        next(action for action in menu.actions() if action.text() == '粘贴').trigger()
        menu.close()
        self.wait_references()
        self.assertEqual(self.dialog.prompt.toPlainText(), '普通粘贴')
        self.mime = image_mime(self.generated)
        edit = self.dialog.model
        event = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Reason.Mouse, QtCore.QPoint(8, 8),
                                       edit.mapToGlobal(QtCore.QPoint(8, 8)))
        APP.sendEvent(edit, event)
        settle()
        menu = APP.activePopupWidget()
        next(action for action in menu.actions() if action.text() == '粘贴').trigger()
        menu.close()
        self.wait_references()
        self.assertEqual(len(self.dialog.references), 1)

    def test_request_target_freezes_and_narrow_save_error_remains_visible(self):
        captured = deepcopy(self.target)
        self.complete()
        self.target['page_id'] = 'later-selected-page'
        saves = []
        self.dialog.save_requested.connect(lambda *args: saves.append(args))
        self.dialog.resize(540, 460)
        self.dialog.ai_toggle.setChecked(False)
        settle()
        self.click(self.dialog.new_button)
        self.assertEqual(saves[0][2], captured)
        self.dialog.save_failed('源图片已改变')
        settle()
        self.assertTrue(self.dialog.stage_status.isVisible())
        self.assertEqual(self.dialog.stage_status.text(), '源图片已改变')
        self.assertTrue(self.dialog.new_button.isEnabled())

    def test_drop_choose_remove_and_invalid_mime_are_consumed(self):
        path = Path(self.temp.name) / '参考图.png'
        path.write_bytes(image_bytes('#abcbdf'))
        with patch.object(QtWidgets.QFileDialog, 'getOpenFileNames', return_value=([str(path)], '')):
            self.click(self.dialog.choose_references_button)
        settle(lambda: not self.dialog._reference_jobs)
        self.assertEqual(len(self.dialog.references), 1)
        remove = next(control for control in self.dialog.refs_canvas.findChildren(QtWidgets.QPushButton)
                      if control.accessibleName() == '移除参考图')
        APP.sendEvent(remove.parentWidget(), QtCore.QEvent(QtCore.QEvent.Type.Enter))
        settle()
        self.click(remove)
        self.assertEqual(self.dialog.references, [])
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(str(path))])
        enter = QtGui.QDragEnterEvent(QtCore.QPoint(10, 10), QtCore.Qt.DropAction.CopyAction, mime,
                                     QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
        drop = QtGui.QDropEvent(QtCore.QPointF(10, 10), QtCore.Qt.DropAction.CopyAction, mime,
                               QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
        APP.sendEvent(self.dialog.preview, enter)
        APP.sendEvent(self.dialog.preview, drop)
        settle(lambda: not self.dialog._reference_jobs)
        self.assertTrue(enter.isAccepted())
        self.assertTrue(drop.isAccepted())
        self.assertEqual(len(self.dialog.references), 1)
        invalid = QtCore.QMimeData()
        invalid.setData('image/png', b'not-an-image')
        self.assertTrue(self.dialog.add_reference_mime(invalid))
        self.wait_references()
        self.assertEqual(len(self.dialog.references), 1)
        self.assertIn('无效', self.dialog.status.text())

    def test_close_cancels_disconnects_and_ignores_late_results(self):
        self.click(self.dialog.generate_button)
        operation = self.client.operations[-1]
        self.dialog.reject()
        self.assertFalse(self.dialog.session_active)
        self.assertFalse(self.dialog.busy)
        self.assertTrue(operation.cancelled)
        self.assertFalse(self.dialog._filter_installed)
        self.dialog.preview.deleteLater()
        APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        operation.complete(self.generated)
        self.dialog.commit_succeeded()
        self.dialog.save_failed('晚到错误')
        self.dialog.reload_settings()
        settle()
        self.assertIsNone(self.dialog._candidate)

    def test_reference_limits_and_worker_close(self):
        for index in range(MAX_EXTRA_REFERENCES):
            self.dialog.add_reference_mime(image_mime(image_bytes('#%06x' % (index + 1))))
        self.wait_references()
        self.assertEqual(len(self.dialog.references), 13)
        self.dialog.add_reference_mime(image_mime(image_bytes('#ffffff')))
        self.assertEqual(len(self.dialog.references), 13)
        self.assertIn('13', self.dialog.status.text())
        self.dialog.references.clear()
        path = Path(self.temp.name) / '参考图.png'
        path.write_bytes(self.generated)
        self.dialog.add_reference_paths([path])
        self.dialog.reject()
        settle()
        self.assertFalse(self.dialog.session_active)
        self.assertEqual(self.dialog.references, [])
        self.assertFalse(self.dialog._reference_jobs)

    def test_url_text_keyboard_context_and_insert_mime_stay_in_editors(self):
        url = 'https://example.invalid/reference-description'
        self.mime.setUrls([QtCore.QUrl(url)])
        self.mime.setText(url)
        underlying = []
        shortcut = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.Paste, self.owner)
        shortcut.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        shortcut.activated.connect(lambda: underlying.append(True))
        self.assertFalse(self.dialog._has_media(self.mime))
        for editor in (self.dialog.prompt,):
            for key, modifiers in [(QtCore.Qt.Key.Key_V, QtCore.Qt.KeyboardModifier.ControlModifier),
                                   (QtCore.Qt.Key.Key_Insert, QtCore.Qt.KeyboardModifier.ShiftModifier)]:
                editor.clear()
                editor.setFocus()
                QtTest.QTest.keyClick(editor, key, modifiers)
                settle()
                actual = editor.toPlainText() if isinstance(editor, QtWidgets.QTextEdit) else editor.text()
                self.assertEqual(actual, url)
            editor.clear()
            menu = self.dialog._paste_menu(editor, editor.mapToGlobal(QtCore.QPoint()))
            next(action for action in menu.actions() if action.text() == '粘贴').trigger()
            menu.close()
            settle()
            actual = editor.toPlainText() if isinstance(editor, QtWidgets.QTextEdit) else editor.text()
            self.assertEqual(actual, url)
        self.dialog.prompt.clear()
        self.dialog.prompt.insertFromMimeData(self.mime)
        self.assertEqual(self.dialog.prompt.toPlainText(), url)
        self.assertEqual(self.dialog.references, [])
        self.assertEqual(self.dialog._reference_jobs, {})
        self.assertEqual(underlying, [])

    def test_large_qimage_snapshot_encodes_offscreen_without_blocking_heartbeat(self):
        image = QtGui.QImage(self.noise_image)
        expected = image.pixelColor(1500, 1500)
        self.mime.setImageData(image)
        beats = [time.perf_counter()]
        timer = QtCore.QTimer()
        timer.setInterval(10)
        timer.timeout.connect(lambda: beats.append(time.perf_counter()))
        timer.start()
        start = time.perf_counter()
        self.assertTrue(self.dialog.add_reference_mime(self.mime))
        dispatch = time.perf_counter() - start
        self.assertLess(dispatch, .3, f'GUI snapshot took {dispatch:.3f}s')
        # Changes to the MIME/source cannot alter the detached worker snapshot.
        image.fill(QtGui.QColor('red'))
        self.mime.clear()
        self.wait_references()
        timer.stop()
        self.assertGreater(len(beats), 5)
        self.assertLess(max(b - a for a, b in zip(beats, beats[1:])), .3)
        self.assertEqual(len(self.dialog.references), 1)
        result = self.dialog.references[0]
        self.assertLess(len(result.data), 30 * 1024 * 1024)
        self.assertEqual(QtGui.QImage.fromData(result.data).pixelColor(1500, 1500), expected)
        self.assertLessEqual(result.thumbnail.width(), 128)
        # Duplicate detection still works after both asynchronously encoded results.
        self.mime.setImageData(self.noise_image)
        self.dialog.add_reference_mime(self.mime)
        self.wait_references()
        self.assertEqual(len(self.dialog.references), 1)

    def test_large_qimage_close_timer_and_destroy_while_real_encoding_runs(self):
        self.mime.setImageData(self.noise_image)
        self.dialog.add_reference_mime(self.mime)
        worker = next(iter(self.dialog._reference_jobs.values()))
        settle(lambda: worker.started.is_set())
        self.assertFalse(worker.finished.is_set(), 'must close during real PNG encoding')
        started = time.perf_counter()
        closed = []
        def close():
            self.dialog.reject()
            closed.append(time.perf_counter() - started)
        QtCore.QTimer.singleShot(0, close)
        settle(lambda: bool(closed))
        self.assertLess(closed[0], .3, f'0ms close timer delayed {closed[0]:.3f}s')
        self.assertTrue(worker.cancelled.is_set())
        self.dialog.preview.deleteLater()
        self.dialog.tools.deleteLater()
        APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        settle(lambda: worker.finished.is_set(), timeout=10)
        APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.assertEqual(self.dialog.references, [])
        self.assertFalse(self.dialog._reference_jobs)

    def test_large_encoded_mime_decodes_off_thread_and_cancels_without_late_append(self):
        self.mime.setData('image/png', self.noise_png)
        start = time.perf_counter()
        self.dialog.add_reference_mime(self.mime)
        self.assertLess(time.perf_counter() - start, .3)
        worker = next(iter(self.dialog._reference_jobs.values()))
        settle(lambda: worker.started.is_set())
        self.assertFalse(worker.finished.is_set(), 'must cancel during actual image decoding')
        self.dialog.reject()
        self.dialog.preview.deleteLater()
        APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        settle(lambda: worker.finished.is_set(), timeout=10)
        APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.assertEqual(self.dialog.references, [])

    def test_desktop_and_narrow_screenshots_and_control_bounds(self):
        EVIDENCE.mkdir(exist_ok=True)
        self.complete()
        self.assertFalse(self.dialog.tools.findChildren(QtWidgets.QScrollArea))
        self.assertTrue(self.dialog.grab().save(str(EVIDENCE / 'ai-image-desktop.png')))
        for width, height in [(1000, 720), (700, 540), (540, 460)]:
            self.dialog.resize(width, height)
            settle()
            self.dialog.ai_toggle.setChecked(True)
            settle()
            self.assertLessEqual(self.dialog.panel.width(), width)
            self.assertLessEqual(self.dialog.panel.height(), height)
            for control in [self.dialog.ai_toggle, self.dialog.generate_button, self.dialog.model, self.dialog.ratio]:
                self.assertTrue(control.isVisible())
                self.assertTrue(self.dialog.rect().contains(QtCore.QRect(control.mapTo(self.dialog,QtCore.QPoint()),control.size())))
                rect = control.rect()
                right = control.mapTo(self.dialog, rect.bottomRight()).x()
                self.assertLess(right, width)
            self.assertFalse(self.dialog.tools.findChildren(QtWidgets.QScrollArea))
            self.assertTrue(self.dialog.grab().save(str(EVIDENCE / f'ai-image-tools-{width}.png')))

            self.assertTrue(self.dialog.grab().save(str(EVIDENCE / f'ai-image-tools-top-{width}.png')))
            self.dialog.ai_toggle.setChecked(False)
            settle()
            self.assertTrue(self.dialog.stage_panel.isVisible())
            self.assertTrue(self.dialog.new_button.isVisible())
            self.assertTrue(self.dialog.grab().save(str(EVIDENCE / f'ai-image-result-{width}.png')))

    def test_four_equal_reference_tiles_and_full_page_add_hover_delete(self):
        def check_tiles():
            settle()
            tiles=self.dialog.reference_tiles
            self.assertLessEqual(len(tiles),4)
            self.assertLessEqual(max(w.width() for w in tiles)-min(w.width() for w in tiles),1)
            self.assertEqual(len({w.height() for w in tiles}),1)
            self.assertEqual([w.text() for w in tiles[0].findChildren(QtWidgets.QLabel)],['主'])
            for widget in tiles:
                self.assertTrue(self.dialog.refs_canvas.rect().contains(widget.geometry()))
        check_tiles()
        self.assertEqual(len(self.dialog.reference_tiles),2)
        for count in range(1,4):
            self.dialog.add_reference_mime(image_mime(image_bytes('#%06x'%(count*130))))
            self.wait_references();check_tiles()
            self.assertEqual(len(self.dialog.reference_tiles),min(count+2,4))
            self.assertEqual(self.dialog.choose_references_button.isVisible(),count<3)
        next_page=self.dialog.reference_tiles[0].page_controls[1]
        self.click(next_page)
        check_tiles()
        self.assertTrue(self.dialog.choose_references_button.isVisible())
        path=Path(self.temp.name)/'fourth-reference.png';path.write_bytes(image_bytes('#ccbbaa'))
        with patch.object(QtWidgets.QFileDialog,'getOpenFileNames',return_value=([str(path)],'')):
            self.click(self.dialog.choose_references_button)
        self.wait_references();check_tiles()
        self.assertEqual(len(self.dialog.references),4)
        cell=self.dialog.reference_tiles[1]
        self.assertIs(cell.reference,self.dialog.references[3])
        APP.sendEvent(cell,QtCore.QEvent(QtCore.QEvent.Type.Enter));settle()
        self.assertTrue(cell.remove_button.isVisible())
        self.click(cell.remove_button);check_tiles()
        self.assertEqual(len(self.dialog.references),3)
        self.assertTrue(self.dialog.choose_references_button.isVisible())

    def test_model_idle_elides_right_and_tooltip_request_keep_complete_id(self):
        full='doubao-seedream-5-0-flash-260915-custom-model-for-layout-verification'
        self.settings.values['generation_model']=full
        self.dialog.reload_settings()
        self.dialog.prompt.setFocus();settle()
        self.assertFalse(self.dialog.model.isEditable())
        self.assertEqual(self.dialog.model.currentText(),full)
        self.assertEqual(self.dialog.model.toolTip(),full)
        for width,height in [(1280,752),(1000,640),(540,460)]:
            self.dialog.resize(width,height);settle()
            option=QtWidgets.QStyleOptionComboBox();self.dialog.model.initStyleOption(option)
            field=self.dialog.model.style().subControlRect(QtWidgets.QStyle.ComplexControl.CC_ComboBox,option,
                QtWidgets.QStyle.SubControl.SC_ComboBoxEditField,self.dialog.model)
            displayed=self.dialog.model.fontMetrics().elidedText(full,QtCore.Qt.TextElideMode.ElideRight,field.width()-2)
            self.assertTrue(displayed.startswith('doubao-'),displayed)
            self.assertTrue(displayed.endswith(('…','...')),displayed)
            self.assertLess(len(displayed),len(full))
            self.assertEqual(self.dialog.model.currentText(),full)
            self.assertTrue(self.dialog.grab().save(str(EVIDENCE/f'ai-polish-model-{width}.png')))
        self.click(self.dialog.generate_button)
        self.assertEqual(self.client.requests[-1]['model'],full)

    def test_reference_paging_releases_hidden_add_widgets(self):
        for index in range(3):
            self.dialog.add_reference_mime(image_mime(image_bytes('#%06x'%((index+1)*111))))
        self.wait_references()
        for index in range(16):
            self.click(self.dialog.reference_tiles[0].page_controls[1 if index%2==0 else 0])
            APP.sendPostedEvents(None,QtCore.QEvent.Type.DeferredDelete);settle()
            pickers=[widget for widget in self.dialog.refs_canvas.findChildren(QtWidgets.QPushButton)
                     if widget.objectName()=='referencePicker']
            self.assertEqual(pickers,[self.dialog.choose_references_button])


if __name__ == '__main__':
    unittest.main()
