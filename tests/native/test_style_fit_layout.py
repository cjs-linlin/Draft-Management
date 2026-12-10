"""Style editing fits the viewport; only overflowing list/editor content scrolls."""
import json
from pathlib import Path
import unittest

import test_ai_integration as f
from app_settings import AppSettings

EVIDENCE=Path(__file__).resolve().parents[2]/'output/interaction-feedback/layout-agent'


class StyleFitLayout(unittest.TestCase):
    setUp=f.AIIntegration.setUp
    tearDown=f.AIIntegration.tearDown

    def assert_visible_in(self,container,control):
        self.assertTrue(control.isVisible())
        rect=f.QtCore.QRect(control.mapTo(container,f.QtCore.QPoint()),control.size())
        self.assertTrue(container.rect().contains(rect),f'{control.objectName()}: {rect} in {container.rect()}')

    def test_all_actions_and_editor_fit_desktop_and_short_window(self):
        EVIDENCE.mkdir(parents=True,exist_ok=True)
        metrics=[]
        for width,height in ((1440,900),(900,580),(540,460)):
            self.window.resize(width,height);f.settle()
            dialog=self.window.show_settings('styles');f.settle()
            self.assertFalse(hasattr(dialog,'style_previous'))
            self.assertFalse(hasattr(dialog,'style_next'))
            self.assertEqual(dialog.content_scroll.verticalScrollBar().maximum(),0)
            self.assertEqual(dialog.content_scroll.horizontalScrollBar().maximum(),0)
            for control in (dialog.add_style_button,dialog.delete_style_button,
                            dialog.style_name,dialog.style_editor,dialog.style_list):
                self.assert_visible_in(dialog.content_scroll.viewport(),control)
            for control in (dialog.section_header,dialog.save_button,dialog.cancel_button):
                self.assert_visible_in(dialog,control)
            self.assertLessEqual(abs(dialog.add_style_button.width()-dialog.delete_style_button.width()),1)
            self.assertEqual(dialog.add_style_button.height(),dialog.delete_style_button.height())
            self.assertEqual(dialog.add_style_button.y(),dialog.delete_style_button.y())
            self.assertEqual(dialog.add_style_button.text(),'新增')
            self.assertEqual(dialog.delete_style_button.property('uiRole'),'danger')
            self.assertGreater(dialog.style_editor.height(),20)
            metrics.append({'window':[width,height],'outerScrollMaximum':dialog.content_scroll.verticalScrollBar().maximum(),
                            'list':dialog.style_list.geometry().getRect(),'editor':dialog.style_editor.geometry().getRect(),
                            'add':dialog.add_style_button.geometry().getRect(),'delete':dialog.delete_style_button.geometry().getRect()})
            self.window.grab().save(str(EVIDENCE/f'styles-fit-{width}x{height}.png'))
            dialog.reject();f.settle()
        (EVIDENCE/'layout-metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf-8')
        self.assertGreater(metrics[0]['editor'][3],metrics[-1]['editor'][3])

    def test_long_list_scrolls_internally_and_all_edits_survive_save(self):
        styles=[{'id':f'fit{i}','name':f'风格 {i}','prompt':f'提示词{i}'} for i in range(40)]
        self.window.settings_store.update({'styles':styles})
        self.window.resize(540,460);f.settle()
        dialog=self.window.show_settings('styles');f.settle()
        self.assertEqual(dialog.style_list.count(),41)
        self.assertGreater(dialog.style_list.verticalScrollBar().maximum(),0)
        for row in range(40):
            item=dialog.style_list.item(row)
            dialog.style_list.scrollToItem(item);f.settle()
            rect=dialog.style_list.visualItemRect(item)
            self.assertTrue(dialog.style_list.viewport().rect().contains(rect))
            f.QtTest.QTest.mouseClick(dialog.style_list.viewport(),f.QtCore.Qt.MouseButton.LeftButton,pos=rect.center());f.settle()
            self.assertEqual(dialog._style_id,f'fit{row}')
            dialog.style_name.setText(f'已编辑 {row}')
            dialog.style_editor.setPlainText(f'完整提示词 {row}')
            self.assertEqual(dialog.content_scroll.verticalScrollBar().maximum(),0)
            self.assert_visible_in(dialog.content_scroll.viewport(),dialog.add_style_button)
            self.assert_visible_in(dialog.content_scroll.viewport(),dialog.delete_style_button)
        dialog.save();f.settle()
        loaded=AppSettings(self.store.data_dir).snapshot()['styles']
        self.assertEqual(loaded,[{'id':f'fit{i}','name':f'已编辑 {i}','prompt':f'完整提示词 {i}'} for i in range(40)])

    def test_none_and_no_selection_disable_delete_and_cancel_is_transactional(self):
        original=self.window.settings_store.snapshot()
        dialog=self.window.show_settings('styles');f.settle()
        dialog.style_list.setCurrentRow(dialog.style_list.count()-1);f.settle()
        self.assertEqual(dialog._style_id,'none')
        self.assertFalse(dialog.delete_style_button.isEnabled())
        before=list(dialog.styles)
        dialog.delete_style_button.click();f.settle()
        self.assertEqual(dialog.styles,before)
        dialog.style_list.setCurrentRow(-1);f.settle()
        self.assertFalse(dialog.delete_style_button.isEnabled())
        dialog._render_style_list(select='enhance');f.settle()
        self.assertTrue(dialog.delete_style_button.isEnabled())
        dialog.delete_style_button.click();f.settle()
        self.assertNotIn('enhance',{item['id'] for item in dialog.styles})
        dialog.reject();f.settle()
        self.assertEqual(self.window.settings_store.snapshot(),original)


if __name__=='__main__':unittest.main()
