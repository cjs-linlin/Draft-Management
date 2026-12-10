"""Window chrome geometry and gestures, using fresh offscreen storage."""
import unittest
from unittest.mock import patch
import test_workbench_iteration as fixture
from PySide6 import QtCore, QtGui, QtWidgets, QtTest


class TitleBarTests(unittest.TestCase):
    setUp = fixture.WorkbenchIteration.setUp
    tearDown = fixture.WorkbenchIteration.tearDown

    def test_title_alignment_and_page_navigation_keep_header_visible(self):
        bar = self.window.title_bar
        self.assertEqual(bar.geometry(), QtCore.QRect(0, 0, 1440, 52))
        self.assertEqual(bar.logo.size(), QtCore.QSize(20, 20))
        self.assertEqual(bar.logo.x(), 20)
        self.assertEqual(bar.caption.x() - bar.logo.geometry().right() - 1, 10)
        self.assertEqual(bar.caption.font().pixelSize(), 14)
        self.assertEqual(bar.caption.font().weight(), 600)
        self.assertEqual(self.window.page_stack.y(), 52)
        self.assertEqual(self.window.page_stack.height(), 848)
        for control in (bar.minimize_button, bar.maximize_button, bar.close_button):
            self.assertEqual(control.size(), QtCore.QSize(32, 32))
            self.assertEqual(control.y(), 10)
            self.assertEqual(control.iconSize(), QtCore.QSize(16, 16))
        settings = self.window.show_settings()
        fixture.settle()
        self.assertTrue(bar.isVisible())
        self.assertEqual(settings.size(), self.window.page_stack.size())
        settings.reject()
        fixture.settle()
        self.assertTrue(bar.isVisible())

    def test_window_buttons_and_title_double_click(self):
        bar = self.window.title_bar
        normal = self.window.size()
        bar.maximize_button.click()
        fixture.settle()
        self.assertTrue(self.window.isMaximized())
        self.assertEqual(bar.maximize_button.accessibleName(), '还原窗口')
        QtTest.QTest.mouseDClick(bar, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(300, 25))
        fixture.settle()
        self.assertFalse(self.window.isMaximized())
        self.assertEqual(self.window.size(), normal)
        bar.minimize_button.click()
        fixture.settle()
        self.assertTrue(self.window.isMinimized())
        self.window.showNormal()
        fixture.settle()
        bar.close_button.click()
        fixture.settle()
        self.assertFalse(self.window.isVisible())

    def test_move_and_resize_delegate_to_platform_and_do_not_capture_other_windows(self):
        handle = self.window.windowHandle()
        with patch.object(handle, 'startSystemMove', return_value=True) as move:
            QtTest.QTest.mouseClick(self.window.title_bar, QtCore.Qt.MouseButton.LeftButton,
                                   pos=QtCore.QPoint(300, 25))
            move.assert_called_once()
        local = QtCore.QPointF(1, self.window.height()-1)
        global_pos = QtCore.QPointF(self.window.mapToGlobal(local.toPoint()))
        event = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseButtonPress, local, global_pos,
                                 QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton,
                                 QtCore.Qt.KeyboardModifier.NoModifier)
        with patch.object(handle, 'startSystemResize', return_value=True) as resize:
            fixture.APP.sendEvent(self.window, event)
            resize.assert_called_once_with(QtCore.Qt.Edge.LeftEdge | QtCore.Qt.Edge.BottomEdge)
        other = QtWidgets.QWidget()
        with patch.object(handle, 'startSystemResize', return_value=True) as resize:
            self.assertFalse(self.window.resize_filter.eventFilter(other, event))
            resize.assert_not_called()
        other.deleteLater()
        self.window.showMaximized()
        fixture.settle()
        self.assertFalse(self.window.resize_filter.edges_at(QtCore.QPoint(1, 1)))


if __name__ == '__main__':
    unittest.main()
