"""Shared native combo controls with an explicit arrow and bounded popup."""
from PySide6 import QtCore, QtGui, QtWidgets


class SegmentedChoice(QtWidgets.QWidget):
    """Small, keyboard accessible exclusive choices with stable data values."""
    def __init__(self, options, value, parent=None):
        super().__init__(parent)
        self.options = list(options)
        self.buttons = []
        self.group = QtWidgets.QButtonGroup(self)
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.setMinimumWidth(0)
        for index, (key, label) in enumerate(self.options):
            control = QtWidgets.QPushButton(label, objectName='aiChoice')
            control.setCheckable(True)
            control.setMinimumWidth(0)
            self.group.addButton(control, index)
            self.buttons.append(control)
            row.addWidget(control, 1)
        self.setCurrentIndex(max(0, self.findData(value)))

    def findData(self, value):
        return next((i for i, item in enumerate(self.options) if item[0] == value), -1)

    def setCurrentIndex(self, index):
        if 0 <= index < len(self.buttons):
            self.buttons[index].setChecked(True)

    def currentData(self):
        index = self.group.checkedId()
        return self.options[index][0] if index >= 0 else None


COMBO_STYLE = '''
QComboBox {background:#f7f9fc;border:1px solid #d8e0eb;border-radius:7px;
           padding:5px 28px 5px 8px;min-height:18px;}
QComboBox:focus {border-color:#8da9cd;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:top right;
                      width:25px;border:0;background:transparent;}
QComboBox::down-arrow {image:none;}
QComboBox QLineEdit {background:transparent;border:0;padding:0;}
'''

POPUP_STYLE = '''
QListView {background:white;color:#26364c;border:0;outline:0;padding:4px;}
QListView::item {border:0;border-radius:5px;padding:5px 8px;min-height:20px;}
QListView::item:hover,QListView::item:selected {background:#e8eef8;color:#244b78;border:0;}
QListView::indicator {width:0;height:0;border:0;image:none;}
'''


class _ComboDelegate(QtWidgets.QStyledItemDelegate):
    def initStyleOption(self,option,index):
        super().initStyleOption(option,index)
        option.features &= ~QtWidgets.QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
        option.state &= ~QtWidgets.QStyle.StateFlag.State_HasFocus
        option.showDecorationSelected=False


class ComboBox(QtWidgets.QComboBox):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setMinimumWidth(0)
        self.setSizeAdjustPolicy(self.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(1)
        self.setMaxVisibleItems(8)
        view=QtWidgets.QListView()
        view.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        view.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setStyleSheet(POPUP_STYLE)
        view.setItemDelegate(_ComboDelegate(view))
        self.setView(view)
        self._arrow=QtWidgets.QApplication.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_ArrowDown)

    def arrow_rect(self):
        return QtCore.QRect(max(0,self.width()-21),(self.height()-12)//2,12,12)

    def paintEvent(self,event):
        super().paintEvent(event)
        painter=QtGui.QPainter(self)
        mode=QtGui.QIcon.Mode.Normal if self.isEnabled() else QtGui.QIcon.Mode.Disabled
        self._arrow.paint(painter,self.arrow_rect(),QtCore.Qt.AlignmentFlag.AlignCenter,mode)

    def showPopup(self):
        super().showPopup()
        popup=self.view().window()
        popup.setObjectName('comboPopup')
        popup.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        popup.setStyleSheet('QFrame#comboPopup {background:white;border:1px solid #d7e0ec;border-radius:8px;}')
        # A window spanning two displays retains its original QWidget.screen().
        # Anchor to the display containing this control, not the owning window.
        screen=(QtGui.QGuiApplication.screenAt(self.mapToGlobal(self.rect().center()))
                or self.screen() or QtWidgets.QApplication.primaryScreen())
        if screen is None:
            return
        available=screen.availableGeometry().adjusted(4,4,-4,-4)
        origin=self.mapToGlobal(QtCore.QPoint(0,self.height()))
        row_height=max(28,self.view().sizeHintForRow(0))
        height=min(available.height(),min(self.count(),self.maxVisibleItems())*row_height+36)
        text_width=max((self.fontMetrics().horizontalAdvance(self.itemText(i)) for i in range(self.count())),default=0)+36
        width=min(available.width(),max(self.width(),min(text_width,520)))
        x=max(available.left(),min(origin.x(),available.right()-width+1))
        y=origin.y()+3
        if y+height>available.bottom()+1:
            y=self.mapToGlobal(QtCore.QPoint(0,0)).y()-height-3
        y=max(available.top(),min(y,available.bottom()-height+1))
        popup.setGeometry(x,y,width,height)
