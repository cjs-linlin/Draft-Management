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

    def test_provider_switch_preserves_images_enforces_limit_and_freezes_credentials(self):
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
        self.assertFalse(dialog.generate_button.isEnabled())
        self.assertFalse(dialog.ratio.isEnabled())
        self.assertEqual(dialog.ratio.currentData(),'original')
        self.assertIn('最多接收3张',dialog.status.text())
        while len(dialog.references)>2:
            candidates=[c for c in dialog.reference_tiles if getattr(c,'reference',None) is not None]
            if not candidates:
                QtTest.QTest.mouseClick(dialog.reference_tiles[0].page_controls[0],QtCore.Qt.MouseButton.LeftButton);settle()
                candidates=[c for c in dialog.reference_tiles if getattr(c,'reference',None) is not None]
            cell=candidates[0]
            cell.setFocus();QtTest.QTest.keyClick(cell,QtCore.Qt.Key.Key_Delete);settle()
        self.assertTrue(dialog.generate_button.isEnabled())
        self.assertFalse(dialog.choose_references_button.isEnabled())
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

    def test_unknown_models_and_extra_paste_are_rejected_without_dropping_existing(self):
        dialog=self.image_dialog()
        self.select(dialog.provider_selector,'siliconflow')
        dialog.model.setCurrentText('Qwen/Qwen-Image-Edit');settle()
        self.assertFalse(dialog.choose_references_button.isEnabled())
        mime=QtCore.QMimeData();mime.setImageData(QtGui.QImage.fromData(self.generated.data))
        self.assertTrue(dialog.add_reference_mime(mime));settle()
        self.assertEqual(dialog.references,[])
        dialog.model.setCurrentText('glm-image');settle()
        self.assertFalse(dialog.generate_button.isEnabled())
        dialog.generate();settle()
        self.assertEqual(self.client.requests,[])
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
