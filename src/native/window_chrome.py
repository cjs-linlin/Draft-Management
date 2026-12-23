"""Approved white title bar, with Qt's native move and resize gestures."""
from PySide6 import QtCore, QtGui, QtWidgets
try:
    from .interaction_feedback import FeedbackButton
except ImportError:
    from interaction_feedback import FeedbackButton


class TitleBar(QtWidgets.QFrame):
    HEIGHT = 56

    def __init__(self, window, icon):
        super().__init__(window)
        self.owner = window
        self._icon = icon
        self._action_buttons = ()
        self._actions_compact = None
        self.tabs_scroll = None
        self.actions = None
        self.setObjectName('appTitleBar')
        self.bottom_border = QtWidgets.QFrame(self, objectName='titleBottomBorder')
        self.bottom_border.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.bottom_border.setFixedHeight(1)
        self.setFixedHeight(self.HEIGHT)
        self.setMouseTracking(True)
        row = QtWidgets.QHBoxLayout(self)
        self.row = row
        row.setContentsMargins(16, 0, 16, 0)
        row.setSpacing(0)
        self.brand = QtWidgets.QWidget(self, objectName='titleBrand')
        self.brand.setFixedWidth(240)
        self.brand.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        brand_layout = QtWidgets.QHBoxLayout(self.brand)
        brand_layout.setContentsMargins(4, 0, 0, 0)
        brand_layout.setSpacing(10)
        self.logo = QtWidgets.QLabel()
        self.logo.setFixedSize(20, 20)
        self.logo.setPixmap(self._icon('app-panel').pixmap(20, 20))
        self.caption = QtWidgets.QLabel('草稿箱', objectName='appCaption')
        for label in (self.logo, self.caption):
            label.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        brand_layout.addWidget(self.logo)
        brand_layout.addWidget(self.caption)
        brand_layout.addStretch(1)
        row.addWidget(self.brand)
        self.tabs_host = QtWidgets.QWidget(self, objectName='titleTabs')
        self.tabs_host.setMinimumWidth(0)
        self.tabs_host.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Fixed)
        tabs_layout = QtWidgets.QHBoxLayout(self.tabs_host)
        self.tabs_host_layout = tabs_layout
        tabs_layout.setContentsMargins(0, 0, 0, 0)
        tabs_layout.setSpacing(0)
        row.addWidget(self.tabs_host)
        row.addSpacing(8)
        row.addStretch(1)
        self.actions_host = QtWidgets.QWidget(self, objectName='titleActions')
        self.actions_host.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        actions_layout = QtWidgets.QHBoxLayout(self.actions_host)
        self.actions_host_layout = actions_layout
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(0)
        row.addWidget(self.actions_host)
        self.divider_host = QtWidgets.QWidget(self)
        self.divider_host.setFixedWidth(17)
        self.divider_host.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        divider_layout = QtWidgets.QHBoxLayout(self.divider_host)
        divider_layout.setContentsMargins(8, 0, 8, 0)
        divider_layout.setSpacing(0)
        self.divider = QtWidgets.QFrame(objectName='titleDivider')
        self.divider.setFixedSize(1, 20)
        divider_layout.addWidget(self.divider)
        row.addWidget(self.divider_host)
        self.controls_host = QtWidgets.QWidget(self, objectName='titleWindowControls')
        self.controls_host.setFixedSize(104, 32)
        controls_layout = QtWidgets.QHBoxLayout(self.controls_host)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(4)
        self.minimize_button = self._button('window-minus', '最小化', window.showMinimized)
        self.maximize_button = self._button('window-square', '最大化', self.toggle_maximized)
        self.close_button = self._button('window-close', '关闭', window.close)
        self.close_button.setObjectName('windowClose')
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            controls_layout.addWidget(button)
        row.addWidget(self.controls_host)

    def _button(self, glyph, label, callback):
        control = FeedbackButton(objectName='windowControl')
        control.setFixedSize(32, 32)
        control.setIcon(self._icon(glyph))
        control.setIconSize(QtCore.QSize(16, 16))
        control.setToolTip(label)
        control.setAccessibleName(label)
        control.clicked.connect(callback)
        return control

    def attach_workbench(self, tabs_scroll, actions, action_buttons):
        self.tabs_scroll = tabs_scroll
        # Global button padding must not enlarge 32px title-bar page controls.
        tabs_scroll.widget().setStyleSheet(
            'QPushButton#tab,QPushButton#selected {min-height:0;padding:0;}')
        self.actions = actions
        self._action_buttons = tuple(action_buttons)
        self.tabs_host_layout.addWidget(tabs_scroll)
        self.actions_host_layout.addWidget(actions)
        self.set_actions_compact(False)
        self.refresh_layout()

    def set_sidebar_width(self, width):
        self.brand.setFixedWidth(width + 32)
        self.refresh_layout()

    def set_actions_compact(self, compact):
        compact = bool(compact)
        if self._actions_compact == compact:
            return
        self._actions_compact = compact
        for control, label in self._action_buttons:
            control.setText('' if compact else label)
            control.setAccessibleName(label)
            control.setProperty('titleCompact', compact)
            control.style().unpolish(control)
            control.style().polish(control)
            if compact:
                control.setFixedSize(32, 32)
            else:
                control.setMinimumWidth(0)
                control.setMaximumWidth(16777215)
                control.setFixedHeight(32)
            control.updateGeometry()
        self.refresh_layout()

    def refresh_layout(self):
        if self.actions is not None:
            self.actions.layout().activate()
            self.actions_host_layout.activate()
            self.actions_host.setFixedWidth(max(0, self.actions.sizeHint().width()))
        if self.tabs_scroll is not None:
            self.tabs_scroll.updateGeometry()
            self.tabs_host_layout.activate()
            self._size_page_strip()
        self.tabs_host.updateGeometry()
        self.row.activate()

    def tabs_changed(self):
        if self.tabs_scroll is not None:
            self.tabs_scroll.updateGeometry()
            self._size_page_strip()
        self.tabs_host_layout.invalidate()
        self.tabs_host.updateGeometry()
        self.row.activate()

    def _size_page_strip(self):
        """Reserve the real tab width; QScrollArea's cached host hint is 48px."""
        if self.tabs_scroll is None:
            return
        canvas = self.tabs_scroll.widget()
        layout = canvas.layout()
        layout.invalidate()
        layout.activate()
        buttons = [layout.itemAt(i).widget() for i in range(layout.count())
                   if layout.itemAt(i).widget() is not None]
        wanted = (sum(control.width() for control in buttons)
                  + max(0, len(buttons) - 1) * layout.spacing())
        margins = self.row.contentsMargins()
        available = (self.width() - margins.left() - margins.right()
                     - self.brand.width() - self.actions_host.width()
                     - self.divider_host.width() - self.controls_host.width() - 8)
        width = max(0, min(wanted, available))
        self.tabs_host.setFixedWidth(width)
        self.tabs_scroll.setFixedWidth(width)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._size_page_strip()
        border = getattr(self, 'bottom_border', None)
        if border is not None:
            border.setGeometry(0, self.height() - 1, self.width(), 1)
            border.raise_()

    def toggle_maximized(self):
        if self.owner.isMaximized():
            self.owner.showNormal()
        else:
            self.owner.showMaximized()
        self.update_maximized()

    def update_maximized(self):
        maximized = self.owner.isMaximized()
        label = '还原窗口' if maximized else '最大化'
        self.maximize_button.setToolTip(label)
        self.maximize_button.setAccessibleName(label)
        self.maximize_button.setIcon(
            self.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_TitleBarNormalButton)
            if maximized else self._icon('window-square'))

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            handle = self.owner.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.toggle_maximized()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


class WindowResizeFilter(QtCore.QObject):
    def __init__(self, window):
        super().__init__(window)
        self.owner = window
        window.setMouseTracking(True)
        QtWidgets.QApplication.instance().installEventFilter(self)

    def edges_at(self, point):
        edges = QtCore.Qt.Edge(0)
        if self.owner.isMaximized() or self.owner.isFullScreen():
            return edges
        if not self.owner.rect().contains(point):
            return edges
        if point.x() < 6:
            edges |= QtCore.Qt.Edge.LeftEdge
        elif point.x() >= self.owner.width() - 6:
            edges |= QtCore.Qt.Edge.RightEdge
        if point.y() < 6:
            edges |= QtCore.Qt.Edge.TopEdge
        elif point.y() >= self.owner.height() - 6:
            edges |= QtCore.Qt.Edge.BottomEdge
        return edges

    def eventFilter(self, watched, event):
        if (event.type() not in (QtCore.QEvent.Type.MouseButtonPress, QtCore.QEvent.Type.MouseMove)
                or not isinstance(watched, QtWidgets.QWidget)
                or watched.window() is not self.owner):
            return False
        edges = self.edges_at(self.owner.mapFromGlobal(event.globalPosition().toPoint()))
        if event.type() == QtCore.QEvent.Type.MouseMove:
            cursors = {
                QtCore.Qt.Edge.LeftEdge: QtCore.Qt.CursorShape.SizeHorCursor,
                QtCore.Qt.Edge.RightEdge: QtCore.Qt.CursorShape.SizeHorCursor,
                QtCore.Qt.Edge.TopEdge: QtCore.Qt.CursorShape.SizeVerCursor,
                QtCore.Qt.Edge.BottomEdge: QtCore.Qt.CursorShape.SizeVerCursor,
                QtCore.Qt.Edge.LeftEdge | QtCore.Qt.Edge.TopEdge: QtCore.Qt.CursorShape.SizeFDiagCursor,
                QtCore.Qt.Edge.RightEdge | QtCore.Qt.Edge.BottomEdge: QtCore.Qt.CursorShape.SizeFDiagCursor,
                QtCore.Qt.Edge.LeftEdge | QtCore.Qt.Edge.BottomEdge: QtCore.Qt.CursorShape.SizeBDiagCursor,
                QtCore.Qt.Edge.RightEdge | QtCore.Qt.Edge.TopEdge: QtCore.Qt.CursorShape.SizeBDiagCursor,
            }
            if edges:
                self.owner.setCursor(cursors[edges])
            else:
                self.owner.unsetCursor()
            return False
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return False
        handle = self.owner.windowHandle()
        return bool(edges and handle is not None and handle.startSystemResize(edges))
