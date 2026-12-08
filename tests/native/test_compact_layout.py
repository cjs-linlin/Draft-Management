"""One-screen controls, editable styles and real popup interaction regression."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src/native'))
from PySide6 import QtCore,QtGui,QtWidgets,QtTest
import test_ai_integration as fixtures
from test_ai_integration import settle,EVIDENCE,APP
from app_settings import AppSettings
from ai_config import style_entries
from ui_controls import ComboBox

class CompactLayout(unittest.TestCase):
    setUp=fixtures.AIIntegration.setUp
    tearDown=fixtures.AIIntegration.tearDown
    image_dialog=fixtures.AIIntegration.image_dialog
    def assert_contained(self, container, control):
        self.assertTrue(control.isVisible(),control.objectName())
        rect=QtCore.QRect(control.mapTo(container,QtCore.QPoint()),control.size())
        self.assertTrue(container.rect().contains(rect),f'{control.objectName()}: {rect} in {container.rect()}')

    def test_style_crud_cancel_save_restart_and_none(self):
        dialog=self.window.show_settings('styles');settle()
        original=self.window.settings_store.snapshot()
        dialog.add_style_button.click();settle()
        add=dialog._new_style_dialog
        field=add.findChild(QtWidgets.QLineEdit)
        field.setText('自定义风格')
        next(b for b in add.findChildren(QtWidgets.QPushButton) if b.text()=='新增').click();settle()
        key=dialog._style_id
        self.assertNotIn(key,{v['id'] for v in original['styles']})
        dialog.style_name.setText('品牌摄影')
        dialog.style_editor.setPlainText('干净背景，保留品牌标识')
        dialog._render_style_list(select='enhance');settle()
        self.assertEqual(next(v for v in dialog.styles if v['id']==key)['name'],'品牌摄影')
        dialog.delete_style_button.click();settle()
        self.assertNotIn('enhance',{v['id'] for v in dialog.styles})
        dialog.save();settle()
        loaded=AppSettings(self.store.data_dir).snapshot()
        custom=next(v for v in loaded['styles'] if v['id']==key)
        self.assertEqual(custom,{'id':key,'name':'品牌摄影','prompt':'干净背景，保留品牌标识'})
        self.assertEqual(style_entries(loaded)[-1],{'id':'none','name':'无','prompt':''})
        dialog=self.window.show_settings('styles');settle()
        dialog.style_name.setText('不保存的名称')
        dialog.reject();settle()
        self.assertEqual(AppSettings(self.store.data_dir).snapshot(),loaded)
        dialog=self.window.show_settings('styles');settle()
        dialog.styles=[];dialog._style_id=None;dialog._render_style_list();settle()
        self.assertEqual(dialog.style_list.count(),1)
        self.assertTrue(dialog.style_name.isReadOnly())
        self.assertTrue(dialog.style_editor.isReadOnly())
        self.assertFalse(dialog.delete_style_button.isEnabled())
        dialog.save();settle()
        self.assertEqual(AppSettings(self.store.data_dir).snapshot()['styles'],[])

    def test_many_styles_are_paged_and_dynamic_panel_routes_manage(self):
        styles=[{'id':f'custom{i}','name':f'风格 {i}','prompt':f'独立提示词{i}'} for i in range(24)]
        self.window.settings_store.update({'styles':styles})
        self.window.resize(540,460);settle()
        settings=self.window.show_settings('styles');settle()
        reached=set()
        while True:
            self.assertEqual(settings.style_list.verticalScrollBar().maximum(),0)
            self.assertEqual(settings.style_list.horizontalScrollBar().maximum(),0)
            for i in range(settings.style_list.count()):
                reached.add(settings.style_list.item(i).data(QtCore.Qt.ItemDataRole.UserRole))
                self.assertTrue(settings.style_list.viewport().rect().contains(settings.style_list.visualItemRect(settings.style_list.item(i))))
            if not settings.style_next.isEnabled():break
            settings.style_next.click();settle()
        self.assertEqual(reached,{v['id'] for v in styles}|{'none'})
        settings.reject();settle()
        dialog=self.image_dialog();settle()
        seen=set()
        while True:
            visible=[k for k,b in dialog.style_buttons.items() if b.isVisible()]
            self.assertEqual(visible[-1],'none')
            for key in visible:
                seen.add(key)
                self.assert_contained(dialog.tools,dialog.style_buttons[key])
            if not dialog.style_next.isEnabled():break
            dialog.style_next.click();settle()
        self.assertEqual(seen,{v['id'] for v in styles}|{'none'})
        dialog.style_buttons['custom23'].click()
        self.window.settings_store.update({'styles':styles[:2]})
        dialog.reload_settings();settle()
        self.assertEqual(dialog.style_id,'custom0')
        dialog.manage_styles_button.click();settle()
        self.assertEqual(self.window._settings_dialog.stack.currentIndex(),2)
        self.window._settings_dialog.reject();settle()

    def test_all_settings_sections_and_panel_fit_busy_long_status_refs(self):
        for width,height in [(1280,704),(1000,640),(700,540),(540,460)]:
            self.window.resize(width,height);settle()
            settings=self.window.show_settings();settle()
            self.assertEqual(tuple(settings.navigation),('storage','ai','styles','general'))
            for index in range(4):
                settings.select_section(index);settle()
                self.assertFalse(settings.stack.findChildren(QtWidgets.QScrollArea))
                for control in settings.stack.currentWidget().findChildren(QtWidgets.QWidget):
                    if control.isVisible() and not control.isWindow():
                        self.assert_contained(settings.stack.currentWidget(),control)
                self.assert_contained(settings,settings.save_button)
            settings.reject();settle()
        dialog=self.image_dialog()
        for i in range(13):
            mime=QtCore.QMimeData()
            image=QtGui.QImage(60,40,QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor.fromHsv(i*23,128,180))
            mime.setImageData(image)
            dialog.add_reference_mime(mime)
        settle(lambda:not dialog._reference_jobs)
        self.assertEqual(len(dialog.references),13)
        for width,height in [(1280,704),(1000,640),(700,540),(540,460)]:
            dialog.resize(width,height);settle()
            dialog._set_status('很长的状态说明，用于验证底部按钮不会因接口错误说明而被挤出屏幕。'*10,True)
            dialog._set_busy(True);settle()
            for control in [dialog.generate_button,dialog.prompt,dialog.model,dialog.ratio,dialog.manage_styles_button,dialog.choose_references_button]:
                self.assert_contained(dialog.tools,control)
            self.assertFalse(dialog.tools.findChildren(QtWidgets.QScrollArea))
            self.assertLess(abs(dialog.model.width()/dialog.ratio.width()-65/35),.15)
            dialog.grab().save(str(EVIDENCE/f'compact-ai-busy-{width}.png'))
            dialog._set_busy(False);settle()
        dialog._page_references(-1);settle()
        remove=next(c for c in dialog.refs_canvas.findChildren(QtWidgets.QPushButton) if c.accessibleName()=='移除参考图' and not c.parentWidget().isHidden())
        cell=remove.parentWidget();cell.setFocus();settle()
        self.assertTrue(remove.isVisible())
        QtTest.QTest.keyClick(cell,QtCore.Qt.Key.Key_Delete);settle()
        self.assertEqual(len(dialog.references),12)

    def test_combos_use_arrow_and_popup_bounds_and_mouse_keyboard(self):
        settings=self.window.show_settings('ai');settle()
        self.assertEqual(settings.api_key.geometry().y(),settings.probe_button.geometry().y())
        for combo in settings.findChildren(QtWidgets.QComboBox):
            self.assertIsInstance(combo,ComboBox)
        self.assertEqual(len(settings.beautify_save.buttons),2)
        QtTest.QTest.mouseClick(settings.beautify_save.buttons[1],QtCore.Qt.MouseButton.LeftButton)
        self.assertEqual(settings.beautify_save.currentData(),'overwrite')
        for combo in [settings.ratio,settings.naming]:
            settings.select_section(1 if combo is settings.ratio else 3);settle()
            self._exercise_combo(combo)
        settings.grab().save(str(EVIDENCE/'compact-settings-ai.png'))
        settings.reject();settle()
        dialog=self.image_dialog();settle()
        dialog.model.addItems(['custom-edit','custom-generation'])
        for combo in [dialog.model,dialog.ratio]:
            self._exercise_combo(combo)
        dialog.ratio.showPopup();settle()
        dialog.ratio.view().window().grab().save(str(EVIDENCE/'compact-combo-popup.png'))
        dialog.ratio.hidePopup()

    def _exercise_combo(self,combo):
        self.assertFalse(combo._arrow.isNull())
        self.assertTrue(combo.rect().contains(combo.arrow_rect()))
        QtTest.QTest.mouseClick(combo,QtCore.Qt.MouseButton.LeftButton,pos=combo.arrow_rect().center());settle()
        popup=combo.view().window()
        self.assertTrue(popup.isVisible())
        self.assertTrue(combo.screen().availableGeometry().contains(popup.geometry()))
        rect=combo.view().visualRect(combo.model().index(1,0))
        self.assertTrue(combo.view().viewport().rect().contains(rect))
        QtTest.QTest.mouseMove(combo.view().viewport(),rect.center());settle()
        QtTest.QTest.mouseClick(combo.view().viewport(),QtCore.Qt.MouseButton.LeftButton,pos=rect.center());settle()
        self.assertEqual(combo.currentIndex(),1,combo.accessibleName())
        self.assertFalse(popup.isVisible())
        QtTest.QTest.keyClick(combo,QtCore.Qt.Key.Key_Down);settle()
        self.assertEqual(combo.currentIndex(),min(2,combo.count()-1))

if __name__=='__main__':unittest.main()
