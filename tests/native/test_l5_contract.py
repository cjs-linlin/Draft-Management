"""User-approved L5 geometry, states and content-sized popup regression."""
import unittest
import test_ai_integration as f
from ui_baseline import pixels
from ui_controls import SettingsPageHeader, StatusPill


class L5Contract(unittest.TestCase):
    setUp=f.AIIntegration.setUp
    tearDown=f.AIIntegration.tearDown

    def test_four_headers_and_fixed_spacing_at_desktop_and_short_window(self):
        for width,height in ((1440,900),(540,460)):
            self.window.resize(width,height);f.settle()
            dialog=self.window.show_settings();f.settle()
            first=next(iter(dialog.navigation.values()))
            first_y=first.mapTo(dialog.navigation_panel,f.QtCore.QPoint()).y()
            heading=dialog.heading.geometry()
            self.assertEqual(heading.height(),36)
            self.assertEqual(dialog.back_button.height(),36)
            self.assertEqual(first_y,71)
            self.assertEqual(first_y-heading.y()-heading.height(),18)
            nav=list(dialog.navigation.values())
            self.assertTrue(all(button.height()==40 for button in nav))
            self.assertEqual(nav[1].y()-nav[0].y()-nav[0].height(),4)
            self.assertIsInstance(dialog.section_header,SettingsPageHeader)
            for index,key in enumerate(dialog.navigation):
                dialog.navigation[key].click();f.settle()
                header=dialog.section_header
                self.assertEqual(header.title.text(),dialog.navigation[key].text())
                self.assertTrue(header.subtitle.text())
                margins=header.layout().contentsMargins()
                self.assertEqual((margins.left(),margins.top(),margins.right(),margins.bottom()),(28,20,28,20))
                self.assertEqual(header.title.font().pixelSize(),16)
                self.assertEqual(int(header.title.font().weight()),600)
                self.assertEqual(header.subtitle.font().pixelSize(),12)
                outer,layout=dialog.page_layouts[index]
                margins=outer.contentsMargins()
                self.assertEqual((margins.left(),margins.top(),margins.right(),margins.bottom()),(28,24,28,24))
                groups=dialog.form_groups[key]
                for group in groups:
                    self.assertEqual(group.layout().spacing(),8)
                    label=group.layout().itemAt(0).widget()
                    control=group.layout().itemAt(1).widget()
                    if isinstance(label,f.QtWidgets.QLabel):
                        self.assertEqual(control.y()-label.y()-label.height(),8)
                    else:
                        for nested in group.findChildren(f.QtWidgets.QWidget,'settingsGroup'):
                            label=nested.layout().itemAt(0).widget()
                            control=nested.layout().itemAt(1).widget()
                            self.assertEqual(control.y()-label.y()-label.height(),8)
                for previous,current in zip(groups,groups[1:]):
                    if previous.parentWidget() is current.parentWidget():
                        self.assertEqual(current.y()-previous.y()-previous.height(),24,key)
                before=header.geometry()
                dialog.content_scroll.verticalScrollBar().setValue(dialog.content_scroll.verticalScrollBar().maximum());f.settle()
                self.assertEqual(header.geometry(),before)
                self.assertTrue(header.isVisible())
                for control in (dialog.save_button,dialog.back_button):
                    rect=f.QtCore.QRect(control.mapTo(dialog,f.QtCore.QPoint()),control.size())
                    self.assertTrue(dialog.rect().contains(rect))
            dialog.reject();f.settle()

    def test_capsule_platform_and_style_action_contract(self):
        dialog=self.window.show_settings();f.settle()
        self.assertIsInstance(dialog.binding_status,StatusPill)
        self.assertEqual(dialog.binding_status.text(),'未绑定')
        self.assertFalse(dialog.unlink_button.isVisible())
        dialog.navigation['ai'].click();f.settle()
        self.assertEqual(dialog.provider_selector.width(),260)
        self.assertIs(dialog.form_groups['ai'][0].layout().itemAt(1).widget(),dialog.provider_selector)
        segment=dialog.beautify_save
        self.assertEqual(segment.height(),36)
        self.assertTrue(all(button.height()==30 and button.y()==3 for button in segment.buttons))
        dialog.navigation['styles'].click();f.settle()
        self.assertLessEqual(abs(dialog.add_style_button.width()-dialog.delete_style_button.width()),1)
        self.assertEqual(dialog.add_style_button.y(),dialog.delete_style_button.y())
        self.assertEqual(dialog.add_style_button.width()+dialog.delete_style_button.width()+8,dialog.style_list.width())
        self.assertEqual(dialog.delete_style_button.height(),36)
        self.assertFalse(hasattr(dialog,'style_previous'))
        self.assertFalse(hasattr(dialog,'style_next'))
        dialog.reject();f.settle()

    def test_two_and_three_option_popups_have_only_content_and_four_px_padding(self):
        dialog=self.window.show_settings('general');f.settle()
        for key,combo in (('general',dialog.naming),('ai',dialog.provider_selector)):
            dialog.navigation[key].click();f.settle()
            combo.showPopup();f.settle()
            view=combo.view();popup=view.window()
            heights=[view.visualRect(combo.model().index(i,0)).height() for i in range(combo.count())]
            self.assertEqual(heights,[36]*combo.count())
            self.assertEqual(popup.height(),sum(heights)+10)
            self.assertEqual(view.mapTo(popup,view.viewport().pos()).y(),5)
            self.assertEqual(view.viewport().height(),sum(heights))
            self.assertGreater(popup.grab().toImage().pixelColor(popup.width()//2,0).alpha(),0)
            self.assertTrue(view.viewport().rect().contains(view.visualRect(combo.model().index(combo.count()-1,0))))
            combo.hidePopup()
        dialog.reject();f.settle()


if __name__=='__main__':unittest.main()
