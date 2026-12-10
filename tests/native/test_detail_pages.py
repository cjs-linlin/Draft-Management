"""Full-page image processing and settings checks with temporary data."""
from pathlib import Path
import unittest

import test_ai_integration as fixture

QtCore = fixture.QtCore
EVIDENCE = Path(__file__).parent / 'ui-iteration-evidence' / 'detail'


class DetailPages(unittest.TestCase):
    setUp = fixture.AIIntegration.setUp
    tearDown = fixture.AIIntegration.tearDown
    image_dialog = fixture.AIIntegration.image_dialog
    generate = fixture.AIIntegration.generate

    def grab(self, name):
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        self.assertTrue(self.window.grab().save(str(EVIDENCE / f'{name}.png')))

    def assert_visible_inside(self, ancestor, control):
        self.assertTrue(control.isVisible(), control.objectName())
        bounds = QtCore.QRect(control.mapTo(ancestor, QtCore.QPoint()), control.size())
        self.assertTrue(ancestor.rect().contains(bounds), f'{control.objectName()} {bounds} in {ancestor.rect()}')

    def test_image_layout_and_result_actions_at_both_sizes(self):
        self.window.resize(1440, 900)
        fixture.settle()
        dialog = self.image_dialog()
        self.assertIs(self.window.page_stack.currentWidget(), dialog)
        self.generate(dialog)
        for control in (dialog.preview, dialog.tools, dialog.overwrite_button, dialog.add_button):
            self.assert_visible_inside(dialog, control)
        self.assertLess(dialog.stage_panel.geometry().right(), dialog.tools.geometry().left())
        dialog.compare_button.click()
        self.assertEqual(dialog.preview.image.cacheKey(), dialog._original_pixmap.cacheKey())
        dialog.result_button.click()
        self.assertEqual(dialog.preview.image.cacheKey(), dialog._result_pixmap.cacheKey())
        self.grab('image-result-1440')
        self.window.resize(540, 460)
        fixture.settle()
        self.assertFalse(dialog.stage_panel.isVisible())
        for control in (dialog.back_button, dialog.ai_toggle, dialog.model, dialog.generate_button,
                        dialog.overwrite_button, dialog.add_button):
            self.assert_visible_inside(dialog, control)
        self.grab('image-tools-540')
        dialog.ai_toggle.click()
        fixture.settle()
        self.assertFalse(dialog.tools.isVisible())
        for control in (dialog.preview, dialog.overwrite_button, dialog.add_button):
            self.assert_visible_inside(dialog, control)
        self.grab('image-result-540')

    def test_settings_islands_and_all_narrow_sections(self):
        self.window.resize(1440, 900)
        fixture.settle()
        dialog = self.window.show_settings()
        fixture.settle()
        self.assertLessEqual(dialog.root_path.parentWidget().width(), 600)
        self.assertLess(dialog.root_path.mapTo(dialog.stack, QtCore.QPoint()).x(), 40)
        self.assertGreater(dialog.save_button.mapTo(dialog, QtCore.QPoint()).y(), dialog.height()-100)
        self.grab('settings-storage-1440')
        self.window.resize(540, 460)
        fixture.settle()
        sections = {
            'storage': (dialog.root_path, dialog.export_path, dialog.restore_button),
            'ai': (dialog.api_key, dialog.probe_button, dialog.model, dialog.beautify_save),
            'styles': (dialog.style_list, dialog.style_editor, dialog.add_style_button),
            'general': (dialog.always_on_top, dialog.naming, dialog.cleanup_button),
        }
        for name, controls in sections.items():
            dialog.navigation[name].click()
            fixture.settle()
            for control in controls:
                dialog._ensure_visible(control)
                fixture.settle()
                viewport=dialog.content_scroll.viewport()
                if control.height() <= viewport.height():
                    self.assert_visible_inside(viewport, control)
                else:
                    top=control.mapTo(viewport,QtCore.QPoint())
                    self.assertTrue(viewport.rect().contains(top))
                    bottom=control.mapTo(dialog.stack,QtCore.QPoint(0,control.height()-1)).y()
                    dialog.content_scroll.verticalScrollBar().setValue(bottom-viewport.height()+1)
                    fixture.settle()
                    self.assertTrue(viewport.rect().contains(control.mapTo(viewport,QtCore.QPoint(0,control.height()-1))))
            for control in (dialog.back_button,dialog.save_button):
                self.assert_visible_inside(dialog,control)
            self.grab(f'settings-{name}-540')

    def test_setting_cancel_returns_to_same_inflight_image(self):
        dialog = self.image_dialog()
        dialog.prompt.setPlainText('synthetic image prompt')
        self.window.settings_store.update({'generation_model': 'synthetic-model-id', 'refinement_model': ''})
        dialog.reload_settings()
        dialog.generate_button.click()
        self.assertTrue(dialog.busy)
        operation = self.window._image_client.operations[-1]
        dialog.settings_button.click()
        fixture.settle()
        settings = self.window._settings_dialog
        self.assertIs(self.window.page_stack.currentWidget(), settings)
        self.assertTrue(dialog.session_active)
        settings.api_key.setText('discard-this-test-key')
        operation.succeeded.emit(self.generated)
        operation.finished.emit()
        fixture.settle()
        settings.back_button.click()
        fixture.settle()
        self.assertIs(self.window.page_stack.currentWidget(), dialog)
        self.assertFalse(dialog.busy)
        self.assertEqual(dialog.prompt.toPlainText(), 'synthetic image prompt')
        self.assertEqual(dialog.model.currentText(), 'synthetic-model-id')
        self.assertIs(dialog._candidate, self.generated)
        self.assertEqual(self.window.settings_store.get_api_key(), 'synthetic-ui-only-key')

    def test_saving_settings_keeps_image_parameters_and_refreshes_configuration(self):
        dialog = self.image_dialog()
        self.generate(dialog)
        self.window.settings_store.update({'generation_model': 'custom-image-model', 'refinement_model': ''})
        dialog.reload_settings()
        dialog.ratio.setCurrentIndex(dialog.ratio.findData('1:1'))
        dialog.prompt.setPlainText('keep this prompt')
        dialog.add_reference_mime(self.reference())
        fixture.settle(lambda: not dialog._reference_jobs)
        self.assertEqual(len(dialog.references), 1)
        selected_provider = dialog.provider_selector.currentData()
        dialog.settings_button.click()
        fixture.settle()
        settings = self.window._settings_dialog
        settings.endpoint.setText('https://example.com/api/v3/images/generations')
        settings.provider_selector.setCurrentIndex(1)
        next_provider = settings.provider_selector.currentData()
        self.assertNotEqual(next_provider, selected_provider)
        settings.navigation['general'].click()
        settings.naming.setCurrentIndex(settings.naming.findData('timestamp'))
        settings.save_button.click()
        fixture.settle()
        self.assertIs(self.window.page_stack.currentWidget(), dialog)
        self.assertEqual(dialog.provider_selector.currentData(), selected_provider)
        self.assertEqual(dialog.model.currentText(), 'custom-image-model')
        self.assertEqual(dialog.ratio.currentData(), '1:1')
        self.assertEqual(dialog.prompt.toPlainText(), 'keep this prompt')
        self.assertEqual(len(dialog.references), 1)
        self.assertIs(dialog._candidate, self.generated)
        self.assertEqual(dialog._settings['api_endpoint'], 'https://example.com/api/v3/images/generations')
        persisted = self.window.settings_store.snapshot()
        self.assertEqual(persisted['paste_image_naming'], 'timestamp')
        self.assertEqual(persisted['selected_provider'], next_provider)

    def reference(self):
        mime = QtCore.QMimeData()
        mime.setImageData(fixture.QtGui.QImage.fromData(self.generated.data))
        return mime
