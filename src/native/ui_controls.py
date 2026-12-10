"""Shared native combo controls with an explicit arrow and bounded popup."""
from PySide6 import QtCore, QtGui, QtWidgets
from pathlib import Path
try:
    from .interaction_feedback import FeedbackButton, FeedbackDelegate, Motion
except ImportError:
    from interaction_feedback import FeedbackButton, FeedbackDelegate, Motion
try:
    from .ui_baseline import token, pixels, stylesheet
except ImportError:
    from ui_baseline import token, pixels, stylesheet


class NavigationButton(FeedbackButton):
    """Borderless L5 navigation; keyboard focus stays distinct from selection."""
    def focusInEvent(self, event):
        self.setProperty('keyboardFocus', event.reason() in (
            QtCore.Qt.FocusReason.TabFocusReason, QtCore.Qt.FocusReason.BacktabFocusReason,
            QtCore.Qt.FocusReason.ShortcutFocusReason))
        self.style().unpolish(self); self.style().polish(self)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.setProperty('keyboardFocus', False)
        self.style().unpolish(self); self.style().polish(self)
        super().focusOutEvent(event)


class SettingsPageHeader(QtWidgets.QFrame):
    """L5's independent group heading, outside the scrolling form body."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('settingsPanelHead')
        layout=QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(pixels('l5-head-pad-x'),pixels('l5-head-pad-y'),
                                  pixels('l5-head-pad-x'),pixels('l5-head-pad-y'))
        layout.setSpacing(pixels('l5-head-title-gap'))
        self.title=QtWidgets.QLabel(objectName='settingsGroupTitle')
        self.subtitle=QtWidgets.QLabel(objectName='settingsGroupSubtitle')
        self.title.setFixedHeight(round(pixels('l5-head-title-size')*1.5))
        self.subtitle.setFixedHeight(round(pixels('l5-head-subtitle-size')*1.5))
        layout.addWidget(self.title)
        layout.addWidget(self.subtitle)
        self.setFixedHeight(pixels('l5-head-pad-y')*2+self.title.height()+self.subtitle.height()+pixels('l5-head-title-gap')+1)

    def setSection(self, title, subtitle):
        self.title.setText(title)
        self.subtitle.setText(subtitle)


class StatusPill(QtWidgets.QFrame):
    """Neutral status capsule, with only a small muted dot carrying status."""
    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self.setObjectName('statusPill')
        self.setFixedHeight(24)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum,QtWidgets.QSizePolicy.Policy.Fixed)
        layout=QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(8,2,8,2);layout.setSpacing(6)
        self.dot=QtWidgets.QLabel(objectName='statusDot');self.dot.setFixedSize(6,6)
        self.label=QtWidgets.QLabel(text,objectName='statusText')
        layout.addWidget(self.dot);layout.addWidget(self.label)
        self.setTone('draft')

    def setText(self, text):
        self.label.setText(text)

    def text(self):
        return self.label.text()

    def setTone(self, tone):
        self.dot.setProperty('tone',tone)
        self.dot.style().unpolish(self.dot);self.dot.style().polish(self.dot)


class CheckBox(QtWidgets.QCheckBox):
    """C17: native semantics, with the mother-kit indicator in every OS theme."""
    def __init__(self, text='', parent=None):
        super().__init__(text, parent)
        self.setProperty('uiClass', 'checkbox')
        self.setMinimumHeight(pixels('h-md'))
        self.setMouseTracking(True)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.feedback=Motion(self)

    def sizeHint(self):
        font = QtGui.QFont(self.font())
        font.setPixelSize(pixels('font-size-13'))
        return QtCore.QSize(QtGui.QFontMetrics(font).horizontalAdvance(self.text()) + 28, pixels('h-md'))

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.feedback.paint(painter)
        if not self.isEnabled():
            painter.setOpacity(.45)
        indicator = QtCore.QRectF(4, (self.height()-16)/2, 16, 16)
        active = self.isChecked() or self.checkState() == QtCore.Qt.CheckState.PartiallyChecked
        painter.setPen(QtGui.QPen(QtGui.QColor(token('accent') if active or self.underMouse() else token('text-tertiary')), 1.5))
        painter.setBrush(QtGui.QColor(token('accent') if active else token('bg-island')))
        painter.drawRoundedRect(indicator, 4, 4)
        if active:
            painter.setPen(QtGui.QPen(QtGui.QColor(token('accent-fg')), 2, QtCore.Qt.PenStyle.SolidLine,
                                     QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
            if self.checkState() == QtCore.Qt.CheckState.PartiallyChecked:
                painter.drawLine(indicator.center() + QtCore.QPointF(-4,0), indicator.center() + QtCore.QPointF(4,0))
            else:
                path = QtGui.QPainterPath(indicator.topLeft()+QtCore.QPointF(4,8))
                path.lineTo(indicator.topLeft()+QtCore.QPointF(7,11))
                path.lineTo(indicator.topLeft()+QtCore.QPointF(12,5))
                painter.drawPath(path)
        self._paint_label_and_focus(painter, indicator)

    def _paint_label_and_focus(self, painter, indicator):
        if self.hasFocus():
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(QtGui.QPen(QtGui.QColor(token('accent')), 1.5))
            painter.drawRoundedRect(indicator.adjusted(-3,-3,3,3), 6, 6)
        font = QtGui.QFont(self.font())
        font.setPixelSize(pixels('font-size-13'))
        painter.setFont(font)
        painter.setPen(QtGui.QColor(token('text-primary')))
        painter.drawText(self.rect().adjusted(28,0,0,0), QtCore.Qt.AlignmentFlag.AlignVCenter, self.text())


class RadioButton(QtWidgets.QRadioButton):
    """C17: checked circle uses project colors and keeps Qt keyboard grouping."""
    sizeHint = CheckBox.sizeHint
    hitButton = CheckBox.hitButton

    def __init__(self, text='', parent=None):
        super().__init__(text, parent)
        self.setProperty('uiClass', 'radio')
        self.setMinimumHeight(pixels('h-md'))
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.feedback=Motion(self)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.feedback.paint(painter)
        if not self.isEnabled():
            painter.setOpacity(.45)
        indicator = QtCore.QRectF(4,(self.height()-16)/2,16,16)
        painter.setPen(QtGui.QPen(QtGui.QColor(token('accent') if self.isChecked() else token('text-tertiary')), 1.5))
        painter.setBrush(QtGui.QColor(token('accent') if self.isChecked() else token('bg-island')))
        painter.drawEllipse(indicator)
        if self.isChecked():
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(token('accent-fg')))
            painter.drawEllipse(indicator.center(),3,3)
        CheckBox._paint_label_and_focus(self,painter,indicator)


class SegmentedChoice(QtWidgets.QWidget):
    """Small, keyboard accessible exclusive choices with stable data values."""
    def __init__(self, options, value, parent=None):
        super().__init__(parent)
        self.options = list(options)
        self.setObjectName('segmented')
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedHeight(pixels('h-md'))
        self.buttons = []
        self.group = QtWidgets.QButtonGroup(self)
        row = QtWidgets.QHBoxLayout(self)
        inset=pixels('segmented-inset')
        row.setContentsMargins(inset, inset, inset, inset)
        row.setSpacing(2)
        self.setMinimumWidth(0)
        for index, (key, label) in enumerate(self.options):
            control = FeedbackButton(label, objectName='aiChoice')
            control.setProperty('uiClass', 'seg-tab')
            control.setCheckable(True)
            control.setMinimumWidth(0)
            control.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,QtWidgets.QSizePolicy.Policy.Expanding)
            self.group.addButton(control, index)
            self.buttons.append(control)
            row.addWidget(control, 1)
            control.installEventFilter(self)
        self.setCurrentIndex(max(0, self.findData(value)))

    def findData(self, value):
        return next((i for i, item in enumerate(self.options) if item[0] == value), -1)

    def setCurrentIndex(self, index):
        if 0 <= index < len(self.buttons):
            self.buttons[index].setChecked(True)

    def currentData(self):
        index = self.group.checkedId()
        return self.options[index][0] if index >= 0 else None

    def eventFilter(self, watched, event):
        if watched in self.buttons and event.type() == QtCore.QEvent.Type.KeyPress:
            step = {QtCore.Qt.Key.Key_Left:-1,QtCore.Qt.Key.Key_Up:-1,QtCore.Qt.Key.Key_Right:1,QtCore.Qt.Key.Key_Down:1}.get(event.key())
            if step is not None:
                index = self.buttons.index(watched)
                for _ in self.buttons:
                    index = (index+step) % len(self.buttons)
                    if self.buttons[index].isEnabled():
                        self.setCurrentIndex(index)
                        self.buttons[index].setFocus()
                        break
                return True
        return super().eventFilter(watched,event)


COMBO_STYLE = stylesheet('''
QComboBox {background:@bg-island;border:1px solid @border-input;border-radius:@radius-control;
           padding:5px 28px 5px 10px;min-height:24px;font-size:@font-size-13;}
QComboBox:focus {border-color:@accent;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:top right;
                      width:25px;border:0;background:transparent;}
QComboBox::down-arrow {image:none;}
QComboBox QLineEdit {background:transparent;border:0;padding:0;}
''')

POPUP_STYLE = stylesheet('''
QListView {background:@bg-island;color:@text-primary;border:1px solid @border-hairline;border-radius:@radius-control;outline:0;padding:@select-popup-padding;font-size:@font-size-13;}
QListView::item {border:0;border-radius:5px;padding:0 8px;min-height:@h-md;}
QListView::item:hover,QListView::item:selected {background:@bg-hover;color:@text-primary;border:0;}
QListView::indicator {width:0;height:0;border:0;image:none;}
''')


class _ComboDelegate(FeedbackDelegate):
    def initStyleOption(self,option,index):
        super().initStyleOption(option,index)
        option.features &= ~QtWidgets.QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
        option.state &= ~QtWidgets.QStyle.StateFlag.State_HasFocus
        option.showDecorationSelected=False


class _ComboStyle(QtWidgets.QProxyStyle):
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        # Use Qt's list popup, rather than menu mode's extra scroller rows.
        if hint == QtWidgets.QStyle.StyleHint.SH_ComboBox_Popup:
            return 0
        return super().styleHint(hint,option,widget,returnData)


class ComboBox(QtWidgets.QComboBox):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.feedback=Motion(self)
        self._popup_style=_ComboStyle()
        self._popup_style.setParent(self)
        self.setStyle(self._popup_style)
        self.setMinimumWidth(0)
        self.setSizeAdjustPolicy(self.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(1)
        self.setMaxVisibleItems(8)
        view=QtWidgets.QListView()
        view.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        view.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setUniformItemSizes(True)
        view.setStyleSheet(POPUP_STYLE)
        view.setItemDelegate(_ComboDelegate(view))
        self.setView(view)
        glyph='chevron-down'
        pixmap=QtGui.QIcon(str(Path(__file__).parent/'icons'/f'{glyph}.svg')).pixmap(24,24)
        painter=QtGui.QPainter(pixmap)
        painter.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(),QtGui.QColor(token('text-secondary')))
        painter.end()
        self._arrow=QtGui.QIcon(pixmap)

    def arrow_rect(self):
        return QtCore.QRect(max(0,self.width()-21),(self.height()-12)//2,12,12)

    def setEditable(self,editable):
        super().setEditable(editable)
        if editable and self.lineEdit():self.lineEdit().setCursor(QtCore.Qt.CursorShape.IBeamCursor)

    def paintEvent(self,event):
        painter=QtWidgets.QStylePainter(self)
        option=QtWidgets.QStyleOptionComboBox();self.initStyleOption(option)
        option.state &= ~(QtWidgets.QStyle.StateFlag.State_MouseOver|QtWidgets.QStyle.StateFlag.State_Sunken)
        painter.drawComplexControl(QtWidgets.QStyle.ComplexControl.CC_ComboBox,option)
        self.feedback.paint(painter)
        if not self.isEditable():
            field=self.style().subControlRect(QtWidgets.QStyle.ComplexControl.CC_ComboBox,option,
                                              QtWidgets.QStyle.SubControl.SC_ComboBoxEditField,self)
            option.currentText=self.fontMetrics().elidedText(option.currentText,QtCore.Qt.TextElideMode.ElideRight,
                                                             max(0,field.width()-2))
        painter.drawControl(QtWidgets.QStyle.ControlElement.CE_ComboBoxLabel,option)
        mode=QtGui.QIcon.Mode.Normal if self.isEnabled() else QtGui.QIcon.Mode.Disabled
        self._arrow.paint(painter,self.arrow_rect(),QtCore.Qt.AlignmentFlag.AlignCenter,mode)

    def showPopup(self):
        super().showPopup()
        popup=self.view().window()
        popup.setObjectName('comboPopup')
        popup.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        # Paint the shell on the public view: Qt's private popup container can
        # skip its styled frame while using a translucent native window.
        popup.setStyleSheet('QFrame#comboPopup {background:transparent;border:0;}')
        popup.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground,True)
        # QComboBox's private container adds native layout margins independently
        # of the styled list's 4px padding. Remove that second source of space.
        if popup.layout():
            popup.layout().setContentsMargins(0,0,0,0)
            popup.layout().setSpacing(0)
            popup.layout().setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        popup.setMinimumHeight(0)
        # A window spanning two displays retains its original QWidget.screen().
        # Anchor to the display containing this control, not the owning window.
        screen=(QtGui.QGuiApplication.screenAt(self.mapToGlobal(self.rect().center()))
                or self.screen() or QtWidgets.QApplication.primaryScreen())
        if screen is None:
            return
        available=screen.availableGeometry().adjusted(4,4,-4,-4)
        origin=self.mapToGlobal(QtCore.QPoint(0,self.height()))
        rows=min(self.count(),self.maxVisibleItems())
        content_height=sum(max(1,self.view().sizeHintForRow(i)) for i in range(rows))
        height=min(available.height(),content_height+pixels('select-popup-padding')*2+2)
        text_width=max((self.fontMetrics().horizontalAdvance(self.itemText(i)) for i in range(self.count())),default=0)+36
        width=min(available.width(),max(self.width(),min(text_width,520)))
        x=max(available.left(),min(origin.x(),available.right()-width+1))
        y=origin.y()+3
        if y+height>available.bottom()+1:
            y=self.mapToGlobal(QtCore.QPoint(0,0)).y()-height-3
        y=max(available.top(),min(y,available.bottom()-height+1))
        popup.setGeometry(x,y,width,height)
        if popup.layout():popup.layout().activate()
