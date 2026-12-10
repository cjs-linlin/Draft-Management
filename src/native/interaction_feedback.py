"""Shared 150ms interaction states for the native UI (QSS has no transitions)."""
from PySide6 import QtCore, QtGui, QtWidgets
from shiboken6 import isValid
try:
    from .ui_baseline import token
except ImportError:
    from ui_baseline import token


def color(name):
    value=token(name)
    if value.startswith('rgba('):
        parts=value[5:-1].split(',')
        return QtGui.QColor(int(parts[0]),int(parts[1]),int(parts[2]),round(float(parts[3])*255))
    return QtGui.QColor(value)


def blend(a,b,amount):
    return QtGui.QColor.fromRgbF(*[x+(y-x)*amount for x,y in zip(a.getRgbF(),b.getRgbF())])


def is_danger(widget):
    return widget.property('uiRole')=='danger' or widget.objectName() in ('danger','windowClose','aiRemove')


class Motion(QtCore.QObject):
    """Interruptible CSS ease equivalent; 0=rest, 1=hover, 2=pressed."""
    def __init__(self,widget):
        super().__init__(widget)
        self.widget=widget;self.value=0.;self.hovered=False;self.pressed=False;self.disposed=False
        self.animation=QtCore.QVariantAnimation(self)
        self.animation.setDuration(int(token('dur-fast').removesuffix('ms')))
        ease=QtCore.QEasingCurve(QtCore.QEasingCurve.Type.BezierSpline)
        ease.addCubicBezierSegment(QtCore.QPointF(.25,.1),QtCore.QPointF(.25,1),QtCore.QPointF(1,1))
        self.animation.setEasingCurve(ease)
        self.animation.valueChanged.connect(self._changed)
        widget.setAttribute(QtCore.Qt.WidgetAttribute.WA_Hover)
        widget.installEventFilter(self)
        widget.destroyed.connect(self.dispose)
        self.update_cursor()

    @QtCore.Slot()
    def dispose(self):
        # Qt can emit owner.destroyed while cyclic GC has already cleared this
        # Python wrapper's attributes. Its C++ children are being torn down too.
        if getattr(self,'disposed',True):return
        self.disposed=True
        self.hovered=False;self.pressed=False
        if isValid(self.animation):
            self.animation.stop()
            self.animation.valueChanged.disconnect(self._changed)
        self.widget=None

    def update_cursor(self):
        if self.widget is None or not isValid(self.widget):return
        self.widget.setCursor(QtCore.Qt.CursorShape.PointingHandCursor if self.widget.isEnabled() else QtCore.Qt.CursorShape.ForbiddenCursor)

    @QtCore.Slot(object)
    def _changed(self,value):
        self.value=float(value)
        if self.widget is not None and isValid(self.widget):self.widget.update()

    def target(self,value):
        if self.disposed or not isValid(self.widget):return
        self.animation.stop()
        self.animation.setStartValue(self.value);self.animation.setEndValue(float(value));self.animation.start()

    def press(self,down):
        if self.disposed or self.widget is None or not isValid(self.widget):return
        self.pressed=down
        self.target(2 if down and self.widget.isEnabled() else 1 if self.hovered and self.widget.isEnabled() else 0)

    def eventFilter(self,watched,event):
        kind=event.type()
        if kind==QtCore.QEvent.Type.DeferredDelete:
            watched.removeEventFilter(self);self.dispose();return False
        if self.disposed:return False
        if kind in (QtCore.QEvent.Type.Enter,QtCore.QEvent.Type.HoverEnter):
            self.hovered=True;self.target(1 if watched.isEnabled() else 0)
        elif kind in (QtCore.QEvent.Type.Leave,QtCore.QEvent.Type.HoverLeave):
            self.hovered=False;self.pressed=False;self.target(0)
        elif kind==QtCore.QEvent.Type.MouseButtonPress and event.button()==QtCore.Qt.MouseButton.LeftButton:
            self.press(True)
        elif kind==QtCore.QEvent.Type.MouseButtonRelease:
            self.press(False)
        elif kind==QtCore.QEvent.Type.KeyPress and event.key() in (QtCore.Qt.Key.Key_Space,QtCore.Qt.Key.Key_Return,QtCore.Qt.Key.Key_Enter):
            self.press(True)
        elif kind==QtCore.QEvent.Type.KeyRelease:
            self.press(False)
        elif kind in (QtCore.QEvent.Type.EnabledChange,QtCore.QEvent.Type.Hide):
            self.pressed=False;self.hovered=False;self.animation.stop();self._changed(0);self.update_cursor()
        return False

    def tint(self,selected=False):
        if not self.widget.isEnabled():return QtGui.QColor(0,0,0,0)
        danger=is_danger(self.widget)
        hover=color('danger-bg' if danger else 'accent-hover' if self.widget.objectName()=='primary' else 'bg-hover')
        if selected: hover=blend(hover,color('text-primary'),.06)
        active=blend(hover,color('danger' if danger else 'accent'),.12)
        return blend(QtGui.QColor(hover.red(),hover.green(),hover.blue(),0),hover,self.value) if self.value<=1 else blend(hover,active,min(1,self.value-1))

    def paint(self,painter,rect=None,radius=8,selected=False,image=False):
        if self.value<=0 or not self.widget.isEnabled():return
        tint=self.tint(selected)
        if image:tint.setAlphaF(tint.alphaF()*.18)
        painter.save();painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtCore.Qt.PenStyle.NoPen);painter.setBrush(tint)
        painter.drawRoundedRect(QtCore.QRectF(rect or self.widget.rect()).adjusted(1,1,-1,-1),radius,radius)
        painter.restore()


class FeedbackButton(QtWidgets.QPushButton):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.feedback=Motion(self)

    def focusInEvent(self,event):
        self.setProperty('keyboardFocus',event.reason() in (QtCore.Qt.FocusReason.TabFocusReason,QtCore.Qt.FocusReason.BacktabFocusReason,QtCore.Qt.FocusReason.ShortcutFocusReason))
        super().focusInEvent(event)

    def focusOutEvent(self,event):
        self.setProperty('keyboardFocus',False);self.feedback.press(False)
        super().focusOutEvent(event)

    def paint_button(self,painter,option,draw_label=True,draw_feedback=True):
        option.state &= ~(QtWidgets.QStyle.StateFlag.State_MouseOver|QtWidgets.QStyle.StateFlag.State_Sunken)
        self.style().drawControl(QtWidgets.QStyle.ControlElement.CE_PushButtonBevel,option,painter,self)
        selected=self.isChecked() or self.objectName()=='selected' or (
            self.objectName()=='categoryName' and self.parentWidget() is not None
            and self.parentWidget().objectName()=='categoryActive')
        if draw_feedback:self.feedback.paint(painter,selected=selected)
        if draw_label:
            label=QtWidgets.QStyleOptionButton(option)
            label.rect=self.style().subElementRect(QtWidgets.QStyle.SubElement.SE_PushButtonContents,option,self)
            if is_danger(self) and self.isEnabled():
                label.palette.setColor(QtGui.QPalette.ColorRole.ButtonText,color('danger'))
            self.style().drawControl(QtWidgets.QStyle.ControlElement.CE_PushButtonLabel,label,painter,self)
        if self.hasFocus() and self.property('keyboardFocus'):
            painter.save();painter.setPen(QtGui.QPen(color('text-tertiary'),1));painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(2,2,-2,-2),6,6);painter.restore()

    def paintEvent(self,event):
        painter=QtWidgets.QStylePainter(self);option=QtWidgets.QStyleOptionButton();self.initStyleOption(option)
        self.paint_button(painter,option)


class FeedbackFrame(QtWidgets.QFrame):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.feedback=Motion(self)

    def paintEvent(self,event):
        super().paintEvent(event)
        category=self.objectName() in ('categoryRow','categoryActive')
        painter=QtGui.QPainter(self);self.feedback.paint(painter,radius=8 if category else 12,
                                                       selected=self.objectName()=='categoryActive')

    def eventFilter(self,watched,event):
        if event.type()==QtCore.QEvent.Type.MouseButtonPress:self.feedback.press(True)
        elif event.type()==QtCore.QEvent.Type.MouseButtonRelease:self.feedback.press(False)
        elif (event.type() in (QtCore.QEvent.Type.KeyPress,QtCore.QEvent.Type.KeyRelease)
              and event.key() in (QtCore.Qt.Key.Key_Space,QtCore.Qt.Key.Key_Return,QtCore.Qt.Key.Key_Enter)):
            self.feedback.press(event.type()==QtCore.QEvent.Type.KeyPress)
        return super().eventFilter(watched,event)


class FeedbackSlider(QtWidgets.QSlider):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.feedback=Motion(self)

    def paintEvent(self,event):
        painter=QtWidgets.QStylePainter(self)
        option=QtWidgets.QStyleOptionSlider();self.initStyleOption(option)
        option.state &= ~(QtWidgets.QStyle.StateFlag.State_MouseOver|QtWidgets.QStyle.StateFlag.State_Sunken)
        painter.drawComplexControl(QtWidgets.QStyle.ComplexControl.CC_Slider,option)
        rect=self.style().subControlRect(QtWidgets.QStyle.ComplexControl.CC_Slider,option,QtWidgets.QStyle.SubControl.SC_SliderHandle,self)
        value=self.feedback.value
        tint=color('text-tertiary') if not self.isEnabled() else (
            blend(color('accent'),color('accent-hover'),min(1,value)) if value<=1
            else blend(color('accent-hover'),color('text-secondary'),min(1,value-1)))
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtCore.Qt.PenStyle.NoPen);painter.setBrush(tint)
        painter.drawRoundedRect(QtCore.QRectF(rect),6,6)

    def keyPressEvent(self,event):
        if event.key() in (QtCore.Qt.Key.Key_Left,QtCore.Qt.Key.Key_Right,QtCore.Qt.Key.Key_Up,QtCore.Qt.Key.Key_Down):self.feedback.press(True)
        super().keyPressEvent(event)


class FeedbackMenu(QtWidgets.QMenu):
    """Keep native menu geometry, keyboard semantics and per-action danger tint."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.feedback=Motion(self);self._rows={};self._hovered=None
        self.hovered.connect(self._hover)

    def _hover(self,action):
        if action is self._hovered:return
        previous=self._hovered;self._hovered=action
        for item,target in ((previous,0),(action,1)):
            self._target(item,target)

    def _target(self,item,target):
        if item is None:return
        if item not in self._rows:
            animation=QtCore.QVariantAnimation(self);animation.setDuration(150)
            animation.setEasingCurve(self.feedback.animation.easingCurve())
            self._rows[item]=[0.,animation]
            animation.valueChanged.connect(lambda value,a=item:self._row_changed(a,value))
        value,animation=self._rows[item];animation.stop();animation.setStartValue(value);animation.setEndValue(float(target));animation.start()

    def mouseMoveEvent(self,event):
        super().mouseMoveEvent(event)
        action=self.actionAt(event.position().toPoint())
        self._hover(action if action and not action.isSeparator() and action.isEnabled() else None)

    def leaveEvent(self,event):
        self._hover(None);super().leaveEvent(event)

    def mousePressEvent(self,event):
        self._target(self.activeAction(),2);super().mousePressEvent(event)

    def mouseReleaseEvent(self,event):
        self._target(self.activeAction(),1);super().mouseReleaseEvent(event)

    def _row_changed(self,action,value):
        self._rows[action][0]=float(value);self.update(self.actionGeometry(action))

    def hideEvent(self,event):
        for value,animation in self._rows.values():animation.stop();animation.deleteLater()
        self._rows.clear();self._hovered=None
        super().hideEvent(event)

    def paintEvent(self,event):
        painter=QtWidgets.QStylePainter(self)
        panel=QtWidgets.QStyleOption();panel.initFrom(self)
        painter.drawPrimitive(QtWidgets.QStyle.PrimitiveElement.PE_PanelMenu,panel)
        for action in self.actions():
            option=QtWidgets.QStyleOptionMenuItem();self.initStyleOption(option,action)
            rect=self.actionGeometry(action)
            if action.isSeparator():
                painter.setPen(color('border-hairline'));painter.drawLine(rect.left()+8,rect.center().y(),rect.right()-8,rect.center().y());continue
            danger=action.text().startswith(('删除','清理','解除'))
            selected=action is self.activeAction() and action.isEnabled()
            amount=self._rows.get(action,[0])[0]
            if selected or amount:
                tint=color('danger-bg' if danger else 'bg-hover')
                tint.setAlphaF(min(1,amount)*tint.alphaF())
                if amount>1:tint=blend(tint,color('danger' if danger else 'accent'),min(1,amount-1)*.12)
                painter.setPen(QtCore.Qt.PenStyle.NoPen);painter.setBrush(tint)
                painter.drawRoundedRect(QtCore.QRectF(rect),5,5)
            painter.setPen(color('text-tertiary' if not action.isEnabled() else 'danger' if danger else 'text-primary'))
            painter.setFont(option.font)
            painter.drawText(rect.adjusted(16,0,-16,0),QtCore.Qt.AlignmentFlag.AlignVCenter,action.text())


class FeedbackDelegate(QtWidgets.QStyledItemDelegate):
    """Content-sized rows; the row colors transition without relaying out items."""
    def __init__(self,view):
        super().__init__(view);self.view=view;self.rows={};self.hovered=QtCore.QPersistentModelIndex();self.pressed=False
        view.setMouseTracking(True);view.viewport().setMouseTracking(True)
        view.viewport().setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        view.viewport().installEventFilter(self)
        view.installEventFilter(self);self._model=None;self._attach_model()

    def _attach_model(self):
        model=self.view.model()
        if model is not None and model is not self._model:
            self._clear_rows();self._model=model
            model.modelReset.connect(self._clear_rows);model.rowsRemoved.connect(self._clear_rows)

    def _clear_rows(self,*_):
        for value,animation in self.rows.values():animation.stop();animation.deleteLater()
        self.rows.clear();self.hovered=QtCore.QPersistentModelIndex();self.pressed=False

    def _animate(self,index,target):
        if not index.isValid():return
        key=QtCore.QPersistentModelIndex(index)
        if key not in self.rows:
            animation=QtCore.QVariantAnimation(self);animation.setDuration(150)
            ease=QtCore.QEasingCurve(QtCore.QEasingCurve.Type.BezierSpline)
            ease.addCubicBezierSegment(QtCore.QPointF(.25,.1),QtCore.QPointF(.25,1),QtCore.QPointF(1,1));animation.setEasingCurve(ease)
            self.rows[key]=[0.,animation]
            animation.valueChanged.connect(lambda value,k=key:self._changed(k,value))
        value,animation=self.rows[key];animation.stop();animation.setStartValue(value);animation.setEndValue(float(target));animation.start()

    def _changed(self,key,value):
        self.rows[key][0]=float(value)
        if key.isValid():self.view.viewport().update(self.view.visualRect(QtCore.QModelIndex(key)))

    def eventFilter(self,watched,event):
        kind=event.type()
        if kind==QtCore.QEvent.Type.EnabledChange:
            self.view.viewport().setCursor(QtCore.Qt.CursorShape.PointingHandCursor if self.view.isEnabled() else QtCore.Qt.CursorShape.ForbiddenCursor)
            if not self.view.isEnabled():self._clear_rows()
        elif kind==QtCore.QEvent.Type.MouseMove:
            index=QtCore.QPersistentModelIndex(self.view.indexAt(event.position().toPoint()))
            if index!=self.hovered:
                self._animate(self.hovered,0);self.hovered=index;self._animate(index,1);self.pressed=False
        elif kind in (QtCore.QEvent.Type.Leave,QtCore.QEvent.Type.Hide):
            self._animate(self.hovered,0);self.hovered=QtCore.QPersistentModelIndex();self.pressed=False
        elif kind==QtCore.QEvent.Type.MouseButtonPress:
            self.hovered=QtCore.QPersistentModelIndex(self.view.indexAt(event.position().toPoint()));self.pressed=True;self._animate(self.hovered,2)
        elif kind==QtCore.QEvent.Type.MouseButtonRelease:
            self.pressed=False;self._animate(self.hovered,1)
        return False

    def paint(self,painter,option,index):
        self._attach_model()
        prepared=QtWidgets.QStyleOptionViewItem(option);self.initStyleOption(prepared,index)
        selected=bool(prepared.state & QtWidgets.QStyle.StateFlag.State_Selected)
        enabled=bool(prepared.state & QtWidgets.QStyle.StateFlag.State_Enabled)
        value=self.rows.get(QtCore.QPersistentModelIndex(index),[0])[0] if enabled else 0
        base=color('bg-hover') if selected else QtGui.QColor(0,0,0,0)
        hover=blend(color('bg-hover'),color('text-primary'),.06) if selected else color('bg-hover')
        tint=blend(base,hover,min(1,value)) if value<=1 else blend(hover,color('text-tertiary'),min(1,value-1)*.35)
        painter.save();painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        rect=QtCore.QRectF(option.rect).adjusted(0,0,0,-4 if self.view.objectName()=='settingsStyleList' else 0)
        painter.setPen(QtCore.Qt.PenStyle.NoPen);painter.setBrush(tint);painter.drawRoundedRect(rect,6,6);painter.restore()
        prepared.state &= ~(QtWidgets.QStyle.StateFlag.State_Selected|QtWidgets.QStyle.StateFlag.State_MouseOver|QtWidgets.QStyle.StateFlag.State_HasFocus)
        prepared.backgroundBrush=QtGui.QBrush(QtCore.Qt.BrushStyle.NoBrush)
        prepared.palette.setColor(QtGui.QPalette.ColorRole.Text,color('text-primary' if enabled else 'text-tertiary'))
        self.view.style().drawControl(QtWidgets.QStyle.ControlElement.CE_ItemViewItem,prepared,painter,self.view)
        if enabled and self.view.hasFocus() and self.view.currentIndex()==index:
            painter.save();painter.setPen(QtCore.Qt.PenStyle.NoPen);painter.setBrush(color('text-tertiary'))
            painter.drawRoundedRect(QtCore.QRectF(rect.left()+2,rect.top()+9,2,max(1,rect.height()-18)),1,1);painter.restore()


def install_list_feedback(view):
    if not isinstance(view.itemDelegate(),FeedbackDelegate):view.setItemDelegate(FeedbackDelegate(view))


class TruncatedTooltip(QtCore.QObject):
    """Only elided text gets a native full-text tooltip; icon hints stay intact."""
    def __init__(self,widget,text,inset=24):
        super().__init__(widget);self.widget=widget;self.text=text;self.inset=inset
        widget.installEventFilter(self);self.update()

    def update(self):
        text=self.text() if callable(self.text) else self.text
        self.widget.setToolTip(text if self.widget.fontMetrics().horizontalAdvance(text)>max(0,self.widget.width()-self.inset) else '')

    def eventFilter(self,watched,event):
        if event.type() in (QtCore.QEvent.Type.Resize,QtCore.QEvent.Type.Show,QtCore.QEvent.Type.FontChange,QtCore.QEvent.Type.ToolTip):self.update()
        return False
