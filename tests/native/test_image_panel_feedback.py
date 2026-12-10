"""Screenshot-reported regressions, exercised with synthetic native data."""
from pathlib import Path
import unittest
from PySide6 import QtCore, QtGui, QtTest
import test_ai_integration as f
from ai_config import style_entries

EVIDENCE = Path(__file__).resolve().parents[2] / 'output/image-panel-feedback'
EVIDENCE.mkdir(parents=True, exist_ok=True)


class ImagePanelFeedback(unittest.TestCase):
    setUp = f.AIIntegration.setUp
    tearDown = f.AIIntegration.tearDown
    image_dialog = f.AIIntegration.image_dialog

    def test_style_labels_survive_tooltip_clear_resize_paging_and_reload(self):
        dialog = self.image_dialog()
        for size in ((1440, 900), (1000, 640), (540, 460), (1440, 900)):
            self.window.resize(*size)
            f.settle()
            for _ in range(2):
                for entry in style_entries(dialog._settings):
                    control = dialog.style_buttons[entry['id']]
                    if control.isVisible():
                        self.assertTrue(control.text().strip(), entry['id'])
                        self.assertEqual(control.accessibleName(), entry['name'])
                        self.assertEqual(control.property('styleName'), entry['name'])
                dialog._page_styles(1)
                f.settle()
            dialog.reload_settings(preserve_session=True)
            f.settle()
        self.assertEqual(dialog.style_buttons['enhance'].text(), '高清增强')
        self.assertEqual(dialog.style_buttons['enhance'].toolTip(), '')
        self.assertEqual(dialog.style_buttons['none'].text(), '无')
        self.assertTrue(self.window.grab().save(str(EVIDENCE / 'image-panel.png')))

    def test_model_body_opens_dropdown_configured_ids_submit_unchanged(self):
        first = 'custom/model-with-a-long-complete-user-id-20261210'
        second = 'custom/other-model'
        self.window.settings_store.update({'generation_model': first, 'refinement_model': second})
        dialog = self.image_dialog()
        self.assertFalse(dialog.model.isEditable())
        self.assertIsNone(dialog.model.lineEdit())
        before = dialog.model.currentText()
        QtTest.QTest.mouseClick(dialog.model, QtCore.Qt.MouseButton.LeftButton,
                               pos=QtCore.QPoint(15, dialog.model.height() // 2))
        f.settle()
        self.assertTrue(dialog.model.view().isVisible())
        self.assertTrue(self.window.grab().save(str(EVIDENCE / 'model-dropdown-window.png')))
        self.assertTrue(dialog.model.view().window().grab().save(str(EVIDENCE / 'model-dropdown.png')))
        index = dialog.model.model().index(dialog.model.findText(first), 0)
        QtTest.QTest.mouseMove(dialog.model.view().viewport(), dialog.model.view().visualRect(index).center())
        QtTest.QTest.qWait(30)
        QtTest.QTest.mouseClick(dialog.model.view().viewport(), QtCore.Qt.MouseButton.LeftButton,
                               pos=dialog.model.view().visualRect(index).center())
        f.settle()
        self.assertEqual(dialog.model.currentText(), first)
        QtTest.QTest.keyClicks(dialog.model, 'random-text')
        self.assertIn(dialog.model.currentText(), (first, second))
        self.assertNotIn('random-text', dialog.model.currentText())
        requests = []
        original = self.window._image_client.generate
        def capture(**parameters):
            requests.append(parameters)
            return original(**parameters)
        self.window._image_client.generate = capture
        dialog.model.setCurrentIndex(dialog.model.findText(first))
        dialog.generate_button.click()
        self.assertEqual(requests[-1]['model'], first)
        self.assertTrue(before)

    def test_settings_full_width_flat_hover_and_far_edge_click(self):
        self.window.resize(1280, 820)
        f.settle()
        control = self.window.settings_button
        margins = self.window.sidebar.layout().contentsMargins()
        self.assertEqual(control.width(), self.window.sidebar.width() - margins.left() - margins.right())
        self.assertTrue(control.isFlat())
        self.assertIsNone(control.graphicsEffect())
        QtTest.QTest.mouseMove(self.window, QtCore.QPoint(1, 1))
        QtTest.QTest.qWait(180)
        rest = control.grab().toImage()
        QtTest.QTest.mouseMove(control, QtCore.QPoint(control.width() - 8, control.height() // 2))
        QtTest.QTest.qWait(180)
        self.assertNotEqual(rest, control.grab().toImage())
        self.assertTrue(self.window.grab().save(str(EVIDENCE / 'settings-row-hover.png')))
        QtTest.QTest.mouseClick(control, QtCore.Qt.MouseButton.LeftButton,
                               pos=QtCore.QPoint(control.width() - 8, control.height() // 2))
        f.settle()
        self.assertIs(self.window.page_stack.currentWidget(), self.window._settings_dialog)

    def test_windows_icon_has_small_and_large_sizes(self):
        icon = QtGui.QIcon(str(f.PROJECT / 'src/native/app.ico'))
        self.assertFalse(icon.isNull())
        sizes = {size.width() for size in icon.availableSizes()}
        self.assertTrue({16, 20, 24, 32, 48, 64, 128, 256}.issubset(sizes), sizes)
        self.assertTrue(icon.pixmap(256, 256).save(str(EVIDENCE / 'app-icon.png')))

    def test_sidebar_rebuild_never_shows_a_detached_button_window(self):
        from ui import CategoryButton
        from PySide6 import QtWidgets
        detached = []
        class Watch(QtCore.QObject):
            def eventFilter(self, widget, event):
                if (event.type() == QtCore.QEvent.Type.Show
                        and isinstance(widget, QtWidgets.QAbstractButton) and widget.isWindow()):
                    detached.append((widget.objectName(), widget.geometry().getRect()))
                return False
        watch = Watch()
        f.APP.installEventFilter(watch)
        try:
            for index in range(12):
                controls = self.window.category_canvas.findChildren(CategoryButton)
                controls[index % len(controls)].click()
                f.settle()
            self.assertEqual(detached, [], '侧栏重建不应显示独立按钮窗口')
            self.assertTrue(self.window.grab().save(str(EVIDENCE / 'sidebar-no-floating-window.png')))
        finally:
            f.APP.removeEventFilter(watch)

    def test_selected_category_feedback_is_one_full_row(self):
        from ui import CategoryButton
        control = next(button for button in self.window.category_canvas.findChildren(CategoryButton)
                       if button.parentWidget().objectName() == 'categoryActive')
        row = control.parentWidget()
        QtTest.QTest.mouseMove(control, control.rect().center())
        QtTest.QTest.qWait(180)
        image = row.grab().toImage()
        self.assertEqual(image.pixelColor(6, row.height() // 2),
                         image.pixelColor(row.width() - 6, row.height() // 2))
        QtTest.QTest.mousePress(control, QtCore.Qt.MouseButton.LeftButton)
        QtTest.QTest.qWait(180)
        image = row.grab().toImage()
        self.assertEqual(image.pixelColor(6, row.height() // 2),
                         image.pixelColor(row.width() - 6, row.height() // 2))
        self.assertTrue(row.grab().save(str(EVIDENCE / 'category-whole-row-pressed.png')))
        QtTest.QTest.mouseRelease(control, QtCore.Qt.MouseButton.LeftButton)
        f.settle()

    def test_rebuild_disposes_motion_and_late_tick_safely(self):
        from ui import CategoryButton
        import sys
        errors = []
        previous_hook = sys.excepthook
        sys.excepthook = lambda *error: errors.append(str(error[1]))
        try:
            for index in range(8):
                controls = self.window.category_canvas.findChildren(CategoryButton)
                control = controls[index % len(controls)]
                motion = control.feedback
                motion.target(1)
                QtTest.QTest.qWait(30)
                control.click()
                f.settle()
                QtTest.QTest.qWait(180)
                # Simulate a queued tick after the owner has been deleted.
                motion._changed(.5)
                motion.press(False)
            self.assertEqual(errors, [])
            self.assertFalse(self.window.toast.isVisible())
        finally:
            sys.excepthook = previous_hook

    def test_native_window_cyclic_gc_reports_no_qt_callback_errors(self):
        import json, os, subprocess, sys
        code = '''
import gc, io, json, sys, unittest
import test_ai_integration as f
errors=[]
sys.excepthook=lambda *error: errors.append(str(error[1]))
def collect():
    gc.collect()
    f.APP.processEvents()
    f.APP.sendPostedEvents(None,f.QtCore.QEvent.Type.DeferredDelete)
    gc.collect()
class Result(unittest.TextTestResult):
    def stopTest(self,test):
        super().stopTest(test)
        collect()
suite=unittest.defaultTestLoader.loadTestsFromTestCase(f.AIIntegration)
result=unittest.TextTestRunner(stream=io.StringIO(),resultclass=Result).run(suite)
collect()
print(json.dumps({'ok':result.wasSuccessful(),'count':result.testsRun,'errors':errors}))
'''
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).parent), QT_QPA_PLATFORM='offscreen')
        result = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], env=env,
                                capture_output=True, text=True, encoding='utf-8', timeout=90)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout.strip())
        self.assertTrue(report['ok'], report)
        self.assertGreaterEqual(report['count'], 9)
        self.assertEqual(report['errors'], [])
        self.assertNotIn('AttributeError', result.stderr)
        self.assertNotIn('RuntimeError', result.stderr)


if __name__ == '__main__':
    unittest.main()
