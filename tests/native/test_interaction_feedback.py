"""Real Qt hover/press/disable pixels and interruptible animation contract."""
import unittest
from unittest.mock import patch
import test_ai_integration as f
from ui import CategoryButton, button
from interaction_feedback import FeedbackButton, FeedbackDelegate, FeedbackMenu, FeedbackSlider


def pixels(widget):
    image=widget.grab().toImage()
    return bytes(image.constBits())


def hover(widget):
    f.QtTest.QTest.mouseMove(widget,widget.rect().center())
    f.QtTest.QTest.qWait(180)


class InteractionFeedback(unittest.TestCase):
    setUp=f.AIIntegration.setUp
    tearDown=f.AIIntegration.tearDown

    def test_button_roles_hover_pressed_disabled_and_transition(self):
        host=f.QtWidgets.QWidget(self.window)
        layout=f.QtWidgets.QVBoxLayout(host)
        controls=[button('测试',name) for name in ('','settingsNav','tab','selected','toolbarAction','primary','iconButton','minor')]
        controls.append(button('删除'))
        for control in controls:layout.addWidget(control)
        host.setGeometry(300,80,300,600);host.show();f.settle()
        for control in controls:
            f.QtTest.QTest.mouseMove(self.window,f.QtCore.QPoint(1,1));f.QtTest.QTest.qWait(180)
            rest=pixels(control)
            self.assertIsInstance(control,FeedbackButton)
            self.assertEqual(control.cursor().shape(),f.QtCore.Qt.CursorShape.PointingHandCursor)
            self.assertEqual(control.feedback.animation.duration(),150)
            hover(control)
            self.assertNotEqual(rest,pixels(control),control.objectName())
            hovered=pixels(control)
            f.QtTest.QTest.mousePress(control,f.QtCore.Qt.MouseButton.LeftButton);f.QtTest.QTest.qWait(180)
            self.assertNotEqual(hovered,pixels(control),control.objectName())
            f.QtTest.QTest.mouseRelease(control,f.QtCore.Qt.MouseButton.LeftButton,pos=f.QtCore.QPoint(-4,-4))
            control.setEnabled(False);f.settle()
            disabled=pixels(control);hover(control)
            self.assertEqual(disabled,pixels(control))
            self.assertEqual(control.feedback.value,0)
            self.assertEqual(control.cursor().shape(),f.QtCore.Qt.CursorShape.ForbiddenCursor)
            control.setEnabled(True)
        control=controls[0]
        f.QtTest.QTest.mouseMove(self.window,f.QtCore.QPoint(1,1));f.QtTest.QTest.qWait(180)
        f.QtTest.QTest.mouseMove(control,control.rect().center());f.QtTest.QTest.qWait(40)
        self.assertGreater(control.feedback.value,0);self.assertLess(control.feedback.value,1)
        starts=[]
        target=control.feedback.target
        def observe_target(value):
            before=control.feedback.value
            target(value)
            starts.append((value,before,float(control.feedback.animation.startValue())))
        # mouseMove may dispatch more animation ticks before Leave. Compare
        # values at that event boundary, not against an earlier wall-clock sample.
        with patch.object(control.feedback,'target',side_effect=observe_target):
            f.QtTest.QTest.mouseMove(self.window,f.QtCore.QPoint(1,1));f.settle()
        leaving=[(before,start) for target_value,before,start in starts if target_value==0]
        self.assertTrue(leaving)
        self.assertGreater(leaving[0][0],0)
        for before,start in leaving:self.assertAlmostEqual(start,before,places=7)
        f.QtTest.QTest.qWait(180);self.assertEqual(control.feedback.value,0)

    def test_real_navigation_list_and_danger_feedback_and_short_titles(self):
        self.window.resize(1440,900);f.settle()
        categories=self.window.findChildren(CategoryButton)
        self.assertGreaterEqual(len(categories),2)
        for category in categories:
            self.assertEqual(category.toolTip(),'')
            f.QtTest.QTest.mouseMove(self.window,f.QtCore.QPoint(1,1));f.QtTest.QTest.qWait(180)
            surface=category.parentWidget()
            rest=pixels(surface)
            rest_color=surface.grab().toImage().pixelColor(6,surface.height()//2)
            hover(category);self.assertNotEqual(rest,pixels(surface))
            self.assertNotEqual(rest_color,surface.grab().toImage().pixelColor(6,surface.height()//2))
        dialog=self.window.show_settings('styles');f.settle()
        nav=dialog.navigation['general'];rest=pixels(nav);hover(nav);self.assertNotEqual(rest,pixels(nav))
        view=dialog.style_list;delegate=view.itemDelegate();self.assertIsInstance(delegate,FeedbackDelegate)
        for row in (0,1):
            f.QtTest.QTest.mouseMove(dialog,f.QtCore.QPoint(0,0));f.QtTest.QTest.qWait(180)
            rest=pixels(view)
            rect=view.visualItemRect(view.item(row))
            f.QtTest.QTest.mouseMove(view.viewport(),rect.center());f.QtTest.QTest.qWait(180)
            self.assertNotEqual(rest,pixels(view))
        delete=dialog.delete_style_button
        hover(delete)
        sample=delete.grab().toImage().pixelColor(6,delete.height()//2)
        self.assertGreater(sample.red(),sample.green())
        dialog.style_list.setCurrentRow(view.count()-1);f.settle()
        self.assertFalse(delete.isEnabled())
        disabled=pixels(delete);hover(delete);self.assertEqual(disabled,pixels(delete))
        dialog.reject();f.settle()

    def test_dropdown_items_transition_without_padding_or_selection_regression(self):
        dialog=self.window.show_settings('general');f.settle();combo=dialog.naming
        combo.showPopup();f.settle();view=combo.view()
        self.assertIsInstance(view.itemDelegate(),FeedbackDelegate)
        self.assertEqual(view.window().height(),82)
        rect=view.visualRect(combo.model().index(1,0));rest=pixels(view)
        f.QtTest.QTest.mouseMove(view.viewport(),rect.center());f.QtTest.QTest.qWait(180)
        self.assertNotEqual(rest,pixels(view))
        f.QtTest.QTest.mouseClick(view.viewport(),f.QtCore.Qt.MouseButton.LeftButton,pos=rect.center());f.settle()
        self.assertEqual(combo.currentData(),'timestamp')
        dialog.reject();f.settle()

    def test_video_slider_keeps_value_and_keyboard_with_animated_states(self):
        slider=FeedbackSlider(f.QtCore.Qt.Orientation.Horizontal,self.window)
        slider.setGeometry(300,200,300,36);slider.setValue(50);slider.show();f.settle()
        rest=pixels(slider);hover(slider);self.assertNotEqual(rest,pixels(slider))
        self.assertEqual(slider.cursor().shape(),f.QtCore.Qt.CursorShape.PointingHandCursor)
        f.QtTest.QTest.keyClick(slider,f.QtCore.Qt.Key.Key_Right);f.settle()
        self.assertEqual(slider.value(),51)
        slider.setEnabled(False);f.settle();disabled=pixels(slider);hover(slider)
        self.assertEqual(disabled,pixels(slider));self.assertEqual(slider.feedback.value,0)
        self.assertEqual(slider.cursor().shape(),f.QtCore.Qt.CursorShape.ForbiddenCursor)

    def test_cards_have_real_hover_and_press_and_menu_rows_fade_independently(self):
        self.window.resize(1440,900)
        page=self.window.current_page()
        page['text']=[{'id':'state-note','text':'交互反馈样本','created':1}]
        self.window.render_cards();self.window.add_blob(self.original,'hover.png','image/png');f.settle()
        card=self.window.text_cards[0]
        f.QtTest.QTest.mouseMove(self.window,f.QtCore.QPoint(1,1));f.QtTest.QTest.qWait(180)
        rest=pixels(card);hover(card.editor.viewport());self.assertNotEqual(rest,pixels(card))
        hovered=pixels(card)
        f.QtTest.QTest.mousePress(card.editor.viewport(),f.QtCore.Qt.MouseButton.LeftButton);f.QtTest.QTest.qWait(180)
        self.assertNotEqual(hovered,pixels(card))
        f.QtTest.QTest.mouseRelease(card.editor.viewport(),f.QtCore.Qt.MouseButton.LeftButton,pos=f.QtCore.QPoint(-4,-4))
        media=self.window.media_cards[0].preview
        f.QtTest.QTest.mouseMove(self.window,f.QtCore.QPoint(1,1));f.QtTest.QTest.qWait(180)
        rest=pixels(media);hover(media);self.assertNotEqual(rest,pixels(media))
        menu=FeedbackMenu(self.window)
        first=menu.addAction('编辑');menu.addSeparator();last=menu.addAction('删除')
        menu.popup(self.window.mapToGlobal(f.QtCore.QPoint(400,300)));f.settle()
        for action in (first,last):
            f.QtTest.QTest.mouseMove(menu,menu.actionGeometry(action).center());f.QtTest.QTest.qWait(40)
            self.assertGreater(menu._rows[action][0],0);self.assertLess(menu._rows[action][0],1)
            f.QtTest.QTest.qWait(160);self.assertEqual(menu._rows[action][0],1)
        separator=menu.actions()[1]
        f.QtTest.QTest.mouseMove(menu,menu.actionGeometry(separator).center());f.QtTest.QTest.qWait(180)
        self.assertEqual(menu._rows[last][0],0)
        menu.hide();f.settle();self.assertEqual(menu._rows,{})


if __name__=='__main__':unittest.main()
