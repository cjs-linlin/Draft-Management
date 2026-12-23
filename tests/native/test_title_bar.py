"""Window chrome geometry and gestures, using fresh offscreen storage."""
import unittest
from unittest.mock import patch
import test_workbench_iteration as fixture
from PySide6 import QtCore, QtGui, QtWidgets, QtTest


def rect_in_bar(bar, widget):
    return QtCore.QRect(widget.mapTo(bar, QtCore.QPoint()), widget.size())


def blank_title_point(bar, window):
    tabs = rect_in_bar(bar, window.tabs_scroll)
    actions = rect_in_bar(bar, bar.actions_host)
    return QtCore.QPoint((tabs.right() + actions.left()) // 2, bar.height() // 2)


class TitleBarTests(unittest.TestCase):
    setUp = fixture.WorkbenchIteration.setUp
    tearDown = fixture.WorkbenchIteration.tearDown

    def test_page_tabs_and_add_are_visible_after_creation_and_rerender(self):
        while len(self.window.current_category()['pages']) < 3:
            self.window.new_page()
        fixture.settle()
        self.window.render_tabs()
        fixture.settle()
        viewport = self.window.tabs_scroll.viewport()
        for index in range(4):
            control = self.window.tabs_layout.itemAt(index).widget()
            bounds = QtCore.QRect(control.mapTo(viewport, QtCore.QPoint()), control.size())
            self.assertTrue(viewport.rect().contains(bounds),
                            (control.accessibleName(), bounds, viewport.rect(),
                             self.window.title_bar.tabs_host.size(), self.window.tabs_scroll.sizeHint(),
                             self.window.tabs_canvas.size(), self.window.tabs_layout.sizeHint()))
        add = self.window.tabs_layout.itemAt(3).widget()
        self.assertEqual(add.accessibleName(), '新增页面')
        QtTest.QTest.mouseClick(add, QtCore.Qt.MouseButton.LeftButton)
        fixture.settle()
        self.assertEqual(len(self.window.current_category()['pages']), 4)
        self.assertEqual(len(self.store.state['categories'][0]['pages']), 4)
        self.window.tabs_layout.itemAt(1).widget().click()
        self.assertEqual(self.window.current_category()['activePage'],
                         self.window.current_category()['pages'][1]['id'])
        evidence = fixture.Path(__file__).resolve().parents[2] / 'output' / 'titlebar-fix'
        evidence.mkdir(parents=True, exist_ok=True)
        self.window.title_bar.grab().save(str(evidence / 'three-tabs-and-add.png'))

    def test_title_alignment_merged_controls_and_page_navigation_keep_header_visible(self):
        bar = self.window.title_bar
        workspace = self.window.findChild(QtWidgets.QFrame, 'workspace')
        self.assertFalse(hasattr(self.window, 'toolbar'))
        self.assertFalse(hasattr(self.window, 'upload_button'))
        self.assertFalse(hasattr(self.window, 'ai_image_button'))
        self.assertEqual(self.window.media_heading.findChildren(QtWidgets.QPushButton), [])
        self.assertTrue(bar.actions_host.isAncestorOf(self.window.refresh_button))
        self.assertEqual(bar.geometry(), QtCore.QRect(0, 0, 1440, 56))
        self.assertEqual(bar.bottom_border.geometry(), QtCore.QRect(0, 55, 1440, 1))
        self.assertEqual(bar.logo.size(), QtCore.QSize(20, 20))
        self.assertEqual(bar.logo.mapTo(bar, QtCore.QPoint()).x(), 20)
        self.assertEqual(bar.logo.mapTo(bar, QtCore.QPoint()).y(), 18)
        self.assertEqual(bar.caption.mapTo(bar, QtCore.QPoint()).x()
                         - bar.logo.mapTo(bar, QtCore.QPoint()).x() - 20, 10)
        self.assertEqual(bar.caption.font().pixelSize(), 14)
        self.assertEqual(bar.caption.font().weight(), 600)
        self.assertEqual(self.window.page_stack.y(), 56)
        self.assertEqual(self.window.page_stack.height(), 844)
        tabs = rect_in_bar(bar, self.window.tabs_scroll)
        self.assertEqual(tabs.left(), workspace.mapTo(self.window, QtCore.QPoint()).x() + 20)
        self.assertEqual(tabs.top(), 12)
        self.assertEqual(tabs.height(), 32)
        self.assertEqual(self.window.tabs_scroll.horizontalScrollBar().maximum(), 0)
        actions = rect_in_bar(bar, bar.actions_host)
        self.assertEqual(actions.height(), 32)
        self.assertEqual(actions.top(), 12)
        self.assertLess(tabs.right(), actions.left())
        controls_expected = (
            (self.window.refresh_button, '刷新', '刷新当前页素材'),
            (self.window.open_button, '目录', '打开当前页文件夹'),
            (self.window.copy_folder_button, '路径', '复制文件夹路径'),
            (self.window.copy_button, '复制文档', '复制说明文档'),
        )
        self.assertEqual(self.window.actions_layout.count(), 4)
        for control, label, tooltip in controls_expected:
            self.assertIs(control.window(), self.window)
            self.assertEqual(control.height(), 32)
            self.assertEqual(control.iconSize(), QtCore.QSize(16, 16))
            self.assertEqual(control.text(), label)
            self.assertEqual(control.toolTip(), tooltip)
            self.assertTrue(control.property('titleCompact') in (False, None))
        self.assertEqual(self.window.copy_button.objectName(), 'primary')
        self.assertEqual(self.window.copy_button.property('titlePill'), True)
        divider = rect_in_bar(bar, bar.divider)
        self.assertEqual(divider.size(), QtCore.QSize(1, 20))
        controls = rect_in_bar(bar, bar.controls_host)
        self.assertLess(actions.right(), divider.left())
        self.assertLess(divider.right(), controls.left())
        self.assertLessEqual(controls.right(), bar.width() - 16)
        for control in (bar.minimize_button, bar.maximize_button, bar.close_button):
            self.assertEqual(control.size(), QtCore.QSize(32, 32))
            self.assertEqual(control.mapTo(bar, QtCore.QPoint()).y(), 12)
            self.assertEqual(control.iconSize(), QtCore.QSize(16, 16))
        settings = self.window.show_settings()
        fixture.settle()
        self.assertTrue(bar.isVisible())
        self.assertEqual(settings.size(), self.window.page_stack.size())
        settings.reject()
        fixture.settle()
        self.assertTrue(bar.isVisible())

    def test_window_buttons_and_blank_title_double_click(self):
        bar = self.window.title_bar
        point = blank_title_point(bar, self.window)
        self.assertIsNone(bar.childAt(point))
        normal = self.window.size()
        bar.maximize_button.click()
        fixture.settle()
        self.assertTrue(self.window.isMaximized())
        self.assertEqual(bar.maximize_button.accessibleName(), '还原窗口')
        QtTest.QTest.mouseDClick(bar, QtCore.Qt.MouseButton.LeftButton, pos=point)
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
        bar = self.window.title_bar
        point = blank_title_point(bar, self.window)
        self.assertIsNone(bar.childAt(point))
        with patch.object(handle, 'startSystemMove', return_value=True) as move:
            QtTest.QTest.mouseClick(bar, QtCore.Qt.MouseButton.LeftButton, pos=point)
            move.assert_called_once()
        # Logo/caption are transparent to mouse events, so they keep dragging the window.
        with patch.object(handle, 'startSystemMove', return_value=True) as move:
            QtTest.QTest.mouseClick(bar, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(30, 24))
            move.assert_called_once()
        # Page tabs consume their own click and never start a window move.
        page_tab = self.window.tabs_layout.itemAt(0).widget()
        with patch.object(handle, 'startSystemMove', return_value=True) as move:
            QtTest.QTest.mouseClick(page_tab, QtCore.Qt.MouseButton.LeftButton, pos=page_tab.rect().center())
            move.assert_not_called()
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

    def test_compact_title_bar_aligns_compresses_and_never_overlaps(self):
        bar = self.window.title_bar
        workspace = self.window.findChild(QtWidgets.QFrame, 'workspace')
        for width in (1440, 1000, 999, 700, 540):
            self.window.resize(width, 900)
            fixture.settle()
            self.window.reflow()
            for _ in range(5):
                fixture.APP.processEvents()
            brand = rect_in_bar(bar, bar.brand)
            tabs = rect_in_bar(bar, self.window.tabs_scroll)
            actions = rect_in_bar(bar, bar.actions_host)
            divider = rect_in_bar(bar, bar.divider_host)
            controls = rect_in_bar(bar, bar.controls_host)
            self.assertEqual(brand.left(), 16, width)
            self.assertEqual(tabs.left(), workspace.mapTo(self.window, QtCore.QPoint()).x() + 20, width)
            self.assertEqual(tabs.top(), 12, width)
            self.assertEqual(tabs.height(), 32, width)
            self.assertGreater(tabs.width(), 0, width)
            self.assertEqual(actions.height(), 32, width)
            self.assertEqual(actions.top(), 12, width)
            self.assertEqual(controls.height(), 32, width)
            self.assertEqual(controls.top(), 12, width)
            self.assertLess(brand.right(), tabs.left(), width)
            self.assertLess(tabs.right(), actions.left(), width)
            self.assertGreaterEqual(actions.left() - tabs.right(), 8, width)
            self.assertLess(actions.right(), divider.left(), width)
            self.assertLess(divider.right(), controls.left(), width)
            self.assertLessEqual(controls.right(), width - 16, width)
            compact = width < 1000
            expected = ('', '', '', '') if compact else ('刷新', '目录', '路径', '复制文档')
            labels = ('刷新', '目录', '路径', '复制文档')
            tooltips = ('刷新当前页素材', '打开当前页文件夹', '复制文件夹路径', '复制说明文档')
            for control, text, label, tooltip in zip(
                    (self.window.refresh_button, self.window.open_button,
                     self.window.copy_folder_button, self.window.copy_button),
                    expected, labels, tooltips):
                self.assertEqual(control.text(), text, (width, label))
                self.assertEqual(control.accessibleName(), label, (width, label))
                self.assertEqual(control.toolTip(), tooltip, (width, label))
                self.assertEqual(control.height(), 32, (width, label))
                if compact:
                    self.assertEqual(control.width(), 32, (width, label))
            if width == 540:
                self.assertGreater(self.window.tabs_scroll.horizontalScrollBar().maximum(), 0)


if __name__ == '__main__':
    unittest.main()
