"""Multi-provider user flows with real preferences and synthetic drafts only."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
from copy import deepcopy
from pathlib import Path
import unittest
from PySide6 import QtCore,QtGui,QtWidgets,QtTest
import test_ai_integration as fixtures
from test_ai_integration import APP,settle
from app_settings import AppSettings
from image_platforms import PROVIDER_CHOICES

EVIDENCE=Path(__file__).resolve().parents[2]/'output/multi-provider-ui'
EVIDENCE.mkdir(parents=True,exist_ok=True)


class CapturingClient(fixtures.FakeClient):
    def __init__(self,parent):
        super().__init__(parent)
        self.requests=[]
        self.probes=[]

    def generate(self,**parameters):
        self.requests.append(deepcopy(parameters))
        return super().generate(**parameters)

    def probe(self,**parameters):
        self.probes.append(deepcopy(parameters))
        return super().probe(**parameters)


class MultiProviderUI(unittest.TestCase):
    tearDown=fixtures.AIIntegration.tearDown
    image_dialog=fixtures.AIIntegration.image_dialog

    def setUp(self):
        fixtures.AIIntegration.setUp(self)
        self.client=CapturingClient(self.window)
        self.window._image_client=self.client
        self.keys={key:'synthetic-ui-'+key for key,_ in PROVIDER_CHOICES}
        self.window.settings_store.update({},api_keys=self.keys)

    def select(self,combo,key):
        combo.setCurrentIndex(combo.findData(key));settle()
        option=QtWidgets.QStyleOptionComboBox();combo.initStyleOption(option)
        field=combo.style().subControlRect(QtWidgets.QStyle.ComplexControl.CC_ComboBox,option,
                                          QtWidgets.QStyle.SubControl.SC_ComboBoxEditField,combo)
        self.assertGreaterEqual(field.width(),combo.fontMetrics().horizontalAdvance(combo.currentText()))

    def type_key(self,dialog,value):
        dialog.api_key.setFocus();dialog.api_key.selectAll()
        QtTest.QTest.keyClicks(dialog.api_key,value);settle()

    def test_settings_switch_stashes_inputs_cancel_and_atomic_multi_key_save(self):
        settings=self.window.settings_store
        before=settings.snapshot();raw=settings.path.read_bytes()
        dialog=self.window.show_settings('ai');settle()
        self.type_key(dialog,'changed-volcengine')
        dialog.model.setText('custom-volc-model')
        self.select(dialog.provider_selector,'minimax')
        self.type_key(dialog,'changed-minimax')
        dialog.model.setText('MiniMax-H3-Image-Highspeed')
        self.select(dialog.provider_selector,'siliconflow')
        self.type_key(dialog,'changed-siliconflow')
        self.select(dialog.provider_selector,'volcengine')
        self.assertEqual(dialog.api_key.text(),'changed-volcengine')
        self.assertEqual(dialog.model.text(),'custom-volc-model')
        self.select(dialog.provider_selector,'minimax')
        self.assertEqual(dialog.api_key.text(),'changed-minimax')
        self.assertEqual(dialog.model.text(),'MiniMax-H3-Image-Highspeed')
        dialog.reject();settle()
        self.assertEqual(dialog._key_drafts,{})
        self.assertEqual(settings.path.read_bytes(),raw)
        self.assertEqual(settings.snapshot(),before)
        dialog=self.window.show_settings('ai');settle()
        for provider,_ in PROVIDER_CHOICES:
            self.select(dialog.provider_selector,provider)
            self.type_key(dialog,'saved-'+provider)
        dialog.save();settle()
        self.assertEqual(dialog._key_drafts,{})
        loaded=AppSettings(self.store.data_dir)
        self.assertEqual(loaded.snapshot()['selected_provider'],'siliconflow')
        for provider,_ in PROVIDER_CHOICES:self.assertEqual(loaded.get_api_key(provider),'saved-'+provider)
        self.assertNotIn('saved-',repr(loaded.snapshot()))

    def test_clear_one_key_and_probe_freezes_current_provider_without_generation(self):
        dialog=self.window.show_settings('ai');settle()
        self.select(dialog.provider_selector,'minimax')
        dialog.test_connection();settle()
        self.assertEqual(self.client.probes[-1]['provider'],'minimax')
        self.assertEqual(self.client.probes[-1]['api_key'],self.keys['minimax'])
        self.assertFalse(dialog.provider_selector.isEnabled())
        self.assertEqual(self.client.requests,[])
        operation=self.client.operations[-1]
        operation.succeeded.emit({'authenticated':True});operation.finished.emit();settle()
        self.assertTrue(dialog.provider_selector.isEnabled())
        self.assertIn('鉴权通过',dialog.probe_status.text())
        dialog.clear_api_key();dialog.save();settle()
        loaded=AppSettings(self.store.data_dir)
        self.assertFalse(loaded.has_api_key('minimax'))
        self.assertEqual(loaded.get_api_key('volcengine'),self.keys['volcengine'])
        self.assertEqual(loaded.get_api_key('siliconflow'),self.keys['siliconflow'])

    def test_provider_switch_preserves_all_images_and_freezes_credentials(self):
        dialog=self.image_dialog()
        self.select(dialog.provider_selector,'minimax')
        self.assertEqual(dialog.model.currentText(),'MiniMax-H3-Image')
        for index in range(4):
            mime=QtCore.QMimeData()
            image=QtGui.QImage(160,160,QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor.fromHsv(index*50,160,200));mime.setImageData(image)
            dialog.add_reference_mime(mime)
        settle(lambda:not dialog._reference_jobs)
        self.assertEqual(len(dialog.references),4)
        self.select(dialog.provider_selector,'siliconflow')
        self.assertEqual(len(dialog.references),4,'switch must not truncate existing references')
        self.assertTrue(dialog.generate_button.isEnabled())
        self.assertTrue(dialog.ratio.isEnabled())
        self.assertEqual(dialog.ratio.currentData(),'original')
        self.assertTrue(dialog.generate_button.isEnabled())
        self.assertTrue(dialog.choose_references_button.isEnabled())
        expected=[dialog.original_bytes]+[ref.data for ref in dialog.references]
        QtTest.QTest.mouseClick(dialog.generate_button,QtCore.Qt.MouseButton.LeftButton);settle()
        request=self.client.requests[-1]
        self.assertEqual(request['provider'],'siliconflow')
        self.assertEqual(request['api_key'],self.keys['siliconflow'])
        self.assertEqual(request['images'],expected)
        self.assertEqual(request['model'],'Qwen/Qwen-Image-Edit-2509')
        self.assertTrue(dialog.busy)
        self.select(dialog.provider_selector,'volcengine')
        self.assertEqual(dialog.provider_selector.currentData(),'siliconflow')
        self.assertEqual(self.window.settings_store.snapshot()['selected_provider'],'siliconflow')
        operation=self.client.operations[-1]
        operation.succeeded.emit(self.generated);operation.finished.emit();settle()
        self.assertTrue(dialog.overwrite_button.isVisible())
        self.assertTrue(dialog.add_button.isVisible())
        self.assertEqual(AppSettings(self.store.data_dir).snapshot()['selected_provider'],'siliconflow')

    def test_custom_models_from_settings_are_selected_and_submitted_with_references(self):
        dialog=self.image_dialog()
        # image_dialog configures its own synthetic Volcengine credential.
        self.keys['volcengine']='synthetic-ui-only-key'
        mime=QtCore.QMimeData();mime.setImageData(QtGui.QImage.fromData(self.generated.data))
        self.assertTrue(dialog.add_reference_mime(mime));settle()
        settle(lambda:not dialog._reference_jobs)
        self.assertEqual(len(dialog.references),1)
        evidence=EVIDENCE.parent/'custom-model-ui'
        evidence.mkdir(parents=True,exist_ok=True)
        for provider,model in [('minimax','image-01-live'),('siliconflow','custom/image-next-v9'),
                               ('volcengine','ep-user-custom-v9')]:
            self.select(dialog.provider_selector,provider)
            self.window.settings_store.update({'generation_model': model, 'refinement_model': ''})
            dialog.reload_settings();settle()
            self.assertFalse(dialog.model.isEditable())
            self.assertEqual(dialog.model.currentText(),model)
            self.assertTrue(dialog.generate_button.isEnabled())
            self.assertTrue(dialog.ratio.isEnabled())
            self.assertNotIn('已确认',dialog.status.text())
            self.assertTrue(dialog.choose_references_button.isEnabled())
            dialog.grab().save(str(evidence/f'{provider}-custom-ready.png'))
            QtTest.QTest.mouseClick(dialog.generate_button,QtCore.Qt.MouseButton.LeftButton);settle()
            request=self.client.requests[-1]
            self.assertEqual(request['model'],model)
            self.assertEqual(request['provider'],provider)
            self.assertEqual(request['api_key'],self.keys[provider])
            self.assertEqual(request['images'],[dialog.original_bytes,dialog.references[0].data])
            operation=self.client.operations[-1]
            operation.failed.emit('服务请求失败（HTTP 400）。 平台返回：ModelNotFound：自定义模型未开通')
            operation.finished.emit();settle()
            self.assertIn('ModelNotFound',dialog._status_text)
            self.assertTrue(dialog.generate_button.isEnabled())
            dialog.grab().save(str(evidence/f'{provider}-platform-error.png'))
        self.assertNotIn('zhipu',[dialog.provider_selector.itemData(i) for i in range(dialog.provider_selector.count())])

    def test_settings_and_panel_all_providers_fit_one_screen(self):
        for width,height in [(1280,704),(1920,1080),(540,460)]:
            self.window.resize(width,height);settle()
            settings=self.window.show_settings('ai');settle()
            for provider,_ in PROVIDER_CHOICES:
                self.select(settings.provider_selector,provider)
                page=settings.stack.currentWidget()
                for control in page.findChildren(QtWidgets.QWidget):
                    if control.isVisible() and not control.isWindow():
                        rect=QtCore.QRect(control.mapTo(page,QtCore.QPoint()),control.size())
                        self.assertTrue(page.rect().contains(rect),f'{provider}: {type(control).__name__} {rect}')
                settings.grab().save(str(EVIDENCE/f'settings-{provider}-{width}.png'))
            settings.reject();settle()
        dialog=self.image_dialog()
        for width,height in [(1280,704),(1920,1080),(540,460)]:
            self.window.resize(width,height);settle()
            for provider,_ in PROVIDER_CHOICES:
                self.select(dialog.provider_selector,provider)
                dialog._set_status('验证长错误提示下依然完整显示生成按钮。'*10,True)
                dialog._set_busy(True);settle()
                for control in [dialog.provider_selector,dialog.settings_button,dialog.generate_button,dialog.model,dialog.ratio,dialog.prompt]:
                    rect=QtCore.QRect(control.mapTo(dialog.tools,QtCore.QPoint()),control.size())
                    self.assertTrue(dialog.tools.rect().contains(rect),f'{provider}: {control} {rect}')
                dialog.grab().save(str(EVIDENCE/f'panel-{provider}-{width}.png'))
                dialog._set_busy(False);settle()


if __name__=='__main__':unittest.main()
