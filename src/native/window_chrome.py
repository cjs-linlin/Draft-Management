"""Approved white title bar, with Qt's native move and resize gestures."""
from PySide6 import QtCore, QtGui, QtWidgets
try:
    from .interaction_feedback import FeedbackButton
except ImportError:
    from interaction_feedback import FeedbackButton


class TitleBar(QtWidgets.QFrame):
    def __init__(self, window, icon):
        super().__init__(window)
        self.owner = window
        self._icon = icon
        self.setObjectName('appTitleBar')
        self.setFixedHeight(52)
        self.setMouseTracking(True)
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(20, 0, 20, 0)
        row.setSpacing(10)
        self.logo = QtWidgets.QLabel()
        self.logo.setFixedSize(20, 20)
        self.logo.setPixmap(self._icon('app-panel').pixmap(20, 20))
        self.caption = QtWidgets.QLabel('草稿箱', objectName='appCaption')
        for label in (self.logo, self.caption):
            label.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(self.logo)
        row.addWidget(self.caption)
        row.addStretch()
        self.minimize_button = self._button('window-minus', '最小化', window.showMinimized)
        self.maximize_button = self._button('window-square', '最大化', self.toggle_maximized)
        self.close_button = self._button('window-close', '关闭', window.close)
        self.close_button.setObjectName('windowClose')
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            row.addWidget(button)

    def _button(self, glyph, label, callback):
        control = FeedbackButton(objectName='windowControl')
        control.setFixedSize(32, 32)
        control.setIcon(self._icon(glyph))
        control.setIconSize(QtCore.QSize(16, 16))
        control.setToolTip(label)
        control.setAccessibleName(label)
        control.clicked.connect(callback)
        return control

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
