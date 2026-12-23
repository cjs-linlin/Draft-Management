"""Native Qt Widgets UI. No web engine, local server or browser permissions."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import hashlib
import json
import mimetypes
import re
from pathlib import Path
import time
import uuid
import weakref

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtMultimediaWidgets import QVideoWidget

try:
    from .storage import Storage
    from .app_settings import AppSettings
    from .ui_controls import COMBO_STYLE, NavigationButton
    from .interaction_feedback import FeedbackButton, FeedbackFrame, FeedbackMenu, FeedbackSlider, TruncatedTooltip
    from .window_chrome import TitleBar, WindowResizeFilter
    from .thumbnails import ThumbnailManager, bucket_for
    from . import windows_integration as windows
except ImportError:
    from storage import Storage
    from app_settings import AppSettings
    from ui_controls import COMBO_STYLE, NavigationButton
    from interaction_feedback import FeedbackButton, FeedbackFrame, FeedbackMenu, FeedbackSlider, TruncatedTooltip
    from window_chrome import TitleBar, WindowResizeFilter
    from thumbnails import ThumbnailManager, bucket_for
    import windows_integration as windows


HERE = Path(__file__).resolve().parent
ALIGN_CENTER = QtCore.Qt.AlignmentFlag.AlignCenter
HIDDEN_BAR = QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff


def uid():
    return str(uuid.uuid4())


def now_ms():
    return int(time.time() * 1000)


def asset_extension(name, mime_type):
    suffix = Path(name).suffix.lstrip('.').lower()
    if re.fullmatch(r'[a-z0-9]{1,16}', suffix):
        return suffix
    candidate = (mimetypes.guess_extension(mime_type) or '').lstrip('.')
    return candidate if re.fullmatch(r'[a-zA-Z0-9]{1,16}', candidate) else 'bin'


def icon(name):
    return QtGui.QIcon(str(HERE / 'icons' / (name + '.svg')))


try:
    from .theme import STYLE as THEME_STYLE
    from .ui_baseline import token
except ImportError:
    from theme import STYLE as THEME_STYLE
    from ui_baseline import token
STYLE = THEME_STYLE + COMBO_STYLE


def button(text='', name='', callback=None, glyph=None):
    value = NavigationButton(text) if name == 'settingsNav' else FeedbackButton(text)
    if name=='danger' or text.startswith(('删除','清理','清除','解除')) or glyph=='trash':
        value.setProperty('uiRole','danger')
    if name:
        value.setObjectName(name)
    if glyph:
        value.setIcon(icon(glyph))
        value.setIconSize(QtCore.QSize(18, 18))
        if name in ('primary', 'settingsNav'):
            source = value.icon()
            themed = QtGui.QIcon()
            for state, color in ((QtGui.QIcon.State.Off, token('accent-fg') if name == 'primary' else token('nav-text')),
                                 (QtGui.QIcon.State.On, token('accent-fg') if name == 'primary' else token('nav-active-text'))):
                pixmap = source.pixmap(18, 18)
                painter = QtGui.QPainter(pixmap)
                painter.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceIn)
                painter.fillRect(pixmap.rect(), QtGui.QColor(color))
                painter.end()
                themed.addPixmap(pixmap, QtGui.QIcon.Mode.Normal, state)
            value.setIcon(themed)
    if callback:
        value.clicked.connect(callback)
    return value


def icon_button(glyph, label, callback):
    value = button(name='iconButton', callback=callback, glyph=glyph)
    value.setFixedSize(24, 25)
    value.setToolTip(label)
    value.setAccessibleName(label)
    value.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    return value


class PageTabsScroll(QtWidgets.QScrollArea):
    """Size the page strip to its buttons while allowing it to shrink and scroll."""

    def sizeHint(self):
        canvas = self.widget()
        layout = canvas.layout() if canvas is not None else None
        if layout is None:
            return super().sizeHint()
        layout.activate()
        return QtCore.QSize(layout.sizeHint().width(), 32)

    def minimumSizeHint(self):
        return QtCore.QSize(48, 32)


class CategoryButton(FeedbackButton):
    def paintEvent(self, event):
        option = QtWidgets.QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ''
        option.icon = QtGui.QIcon()
        painter = QtWidgets.QStylePainter(self)
        self.paint_button(painter,option,draw_label=False,draw_feedback=False)
        icon('folder').paint(painter, QtCore.QRect(10, (self.height()-18)//2, 18, 18),QtCore.Qt.AlignmentFlag.AlignCenter,
                             QtGui.QIcon.Mode.Normal if self.isEnabled() else QtGui.QIcon.Mode.Disabled)
        rect = QtCore.QRect(38, 0, max(1, self.width()-40), self.height())
        painter.setPen(option.palette.color(QtGui.QPalette.ColorGroup.Active if self.isEnabled() else QtGui.QPalette.ColorGroup.Disabled,QtGui.QPalette.ColorRole.ButtonText))
        painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignVCenter, self.fontMetrics().elidedText(self.text(), QtCore.Qt.TextElideMode.ElideRight, rect.width()))


class Modal(QtWidgets.QDialog):
    """Parent-sized custom overlay; Escape and backdrop close it."""
    def __init__(self, owner, title, width=460, full_page=False):
        super().__init__(owner, QtCore.Qt.WindowType.Dialog | QtCore.Qt.WindowType.FramelessWindowHint)
        self.full_page = full_page
        self._embedded = False
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, not full_page)
        self.setModal(True)
        self.setObjectName('pageView' if full_page else 'overlay')
        self.setMouseTracking(full_page)
        self.panel = QtWidgets.QFrame(objectName='pagePanel' if full_page else 'modalPanel')
        if not full_page:
            self.panel.setMaximumWidth(width)
            self.panel.setMinimumWidth(min(width, max(240, owner.width() - 48)))
        self.panel_layout = QtWidgets.QVBoxLayout(self.panel)
        self.panel_layout.setContentsMargins(20, 16, 20, 16)
        self.panel_layout.setSpacing(12)
        heading = QtWidgets.QHBoxLayout()
        self.heading = heading
        if full_page:
            self.back_button = icon_button('arrow-left', '返回', self.reject)
            self.back_button.setFixedSize(36, 36)
            heading.addWidget(self.back_button)
        self.title = QtWidgets.QLabel(title, objectName='modalTitle')
        heading.addWidget(self.title, 1)
        if not full_page:
            heading.addWidget(icon_button('close', '关闭', self.reject))
        self.panel_layout.addLayout(heading)
        self.content = QtWidgets.QVBoxLayout()
        self.content.setSpacing(12)
        self.panel_layout.addLayout(self.content)
        self.footer = QtWidgets.QHBoxLayout()
        self.footer.addStretch()
        self.panel_layout.addLayout(self.footer)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(*( (16, 16, 16, 16) if full_page else (24, 24, 24, 24)))
        if full_page:
            self.content.setContentsMargins(0, 0, 0, 0)
            self.panel_layout.setStretch(1, 1)
            layout.addWidget(self.panel, 1)
        else:
            layout.addStretch()
            layout.addWidget(self.panel, alignment=QtCore.Qt.AlignmentFlag.AlignHCenter)
            layout.addStretch()

    def showEvent(self, event):
        owner = self.parentWidget()
        if not self._embedded:
            self.setGeometry(QtCore.QRect(owner.mapToGlobal(QtCore.QPoint(0, 0)), owner.size()))
        super().showEvent(event)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor('#F5F6F8') if self.full_page else QtGui.QColor(17, 24, 39, 82))

    def mousePressEvent(self, event):
        if not self.full_page and not self.panel.geometry().contains(event.position().toPoint()):
            self.reject()
        else:
            super().mousePressEvent(event)


class Job(QtCore.QThread):
    result = QtCore.Signal(object)
    failure = QtCore.Signal(str)

    def __init__(self, work):
        super().__init__()
        self.work = work

    def run(self):
        try:
            self.result.emit(self.work())
        except Exception as exc:
            self.failure.emit(str(exc))


class _RefreshSignals(QtCore.QObject):
    completed = QtCore.Signal(object)


class _RefreshTask(QtCore.QRunnable):
    """Background scan/ingest for the 刷新 action without touching widgets."""

    def __init__(self, store, category_id, page_id):
        super().__init__()
        self.store = store
        self.category_id = category_id
        self.page_id = page_id
        self.signals = _RefreshSignals()

    def run(self):
        try:
            result = self.store.absorb_page_media(self.category_id, self.page_id)
            self.signals.completed.emit({'ok': True, 'result': result})
        except Exception as exc:
            try:
                self.signals.completed.emit({'ok': False, 'error': str(exc)})
            except RuntimeError:
                pass


class Thumbnailer(QtCore.QObject):
    """One native decoder, lazily filling visible video previews."""
    def __init__(self, parent):
        super().__init__(parent)
        self.queue = []
        self.current = None
        self.player = QMediaPlayer(self)
        self.sink = QVideoSink(self)
        self.player.setVideoOutput(self.sink)
        self.sink.videoFrameChanged.connect(self.frame)
        self.player.errorOccurred.connect(lambda *_: self.finish(None))
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self.finish(None))

    def request(self, path, callback):
        self.queue.append((path, callback))
        if self.current is None:
            self.next()

    def next(self):
        if not self.queue:
            return
        self.current = self.queue.pop(0)
        self.player.setSource(QtCore.QUrl.fromLocalFile(str(self.current[0])))
        self.timer.start(4000)
        self.player.play()

    def frame(self, frame):
        if self.current and frame.isValid():
            image = frame.toImage()
            if not image.isNull():
                self.finish(image)

    def finish(self, image):
        if self.current is None:
            return
        _, callback = self.current
        self.current = None
        self.timer.stop()
        self.player.stop()
        try:
            callback(image)
        except RuntimeError:
            pass  # An old page was destroyed while a thumbnail was decoding.
        QtCore.QTimer.singleShot(0, self.next)

    def stop(self):
        self.queue.clear()
        self.current = None
        self.timer.stop()
        self.player.stop()
        self.player.setSource(QtCore.QUrl())


class CardEditor(QtWidgets.QTextEdit):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setAcceptRichText(False)
        self.setObjectName('cardEditor')
        self.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Expanding)
        self.setMinimumWidth(0)
        self.card = None
        font = self.font()
        font.setPixelSize(14)
        self.setFont(font)
        self.document().setDocumentMargin(0)

    def insertFromMimeData(self, source):
        if source.hasUrls() or source.hasImage():
            self.owner.paste_media(source)
        else:
            super().insertFromMimeData(source)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if self.card is not None and self.card.model is not None:
            self.setReadOnly(True)
            self.viewport().update()

    def mouseDoubleClickEvent(self, event):
        if self.card is not None and self.card.model is not None:
            self.owner.preview_text(self.card.page, self.card.model)
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        if self.isReadOnly():
            event.ignore()
        else:
            super().wheelEvent(event)

    def keyPressEvent(self, event):
        if self.isReadOnly() and event.matches(QtGui.QKeySequence.StandardKey.Paste):
            source = QtWidgets.QApplication.clipboard().mimeData()
            editor = self.owner.text_cards[-1].editor
            editor.setFocus()
            editor.insertFromMimeData(source)
            event.accept()
        elif self.isReadOnly() and event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
            self.owner.preview_text(self.card.page, self.card.model)
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        if not self.isReadOnly():
            return super().contextMenuEvent(event)
        menu = FeedbackMenu(self)
        menu.addAction('编辑全文', lambda: self.owner.preview_text(self.card.page, self.card.model))
        menu.addAction('复制文字', lambda: QtWidgets.QApplication.clipboard().setText(self.toPlainText()))
        menu.addAction('删除', lambda: self.owner.delete_text(self.card.page, self.card.model))
        self._card_menu = menu
        menu.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(event.globalPos())

    def paintEvent(self, event):
        if not self.isReadOnly():
            return super().paintEvent(event)
        painter = QtGui.QPainter(self.viewport())
        painter.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
        painter.setPen(QtGui.QColor('#111827'))
        width = max(1, self.viewport().width())
        paragraphs = self.toPlainText().split('\n')
        lines = []
        layouts = []
        for paragraph_index, paragraph in enumerate(paragraphs):
            layout = QtGui.QTextLayout(paragraph or ' ', self.font())
            option = QtGui.QTextOption()
            option.setWrapMode(QtGui.QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            layout.setTextOption(option)
            layout.beginLayout()
            while len(lines) < 5:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(width)
                lines.append((line, paragraph, paragraph_index))
            layout.endLayout()
            layouts.append(layout)
            if len(lines) >= 5:
                break
        for index, (line, paragraph, paragraph_index) in enumerate(lines[:4]):
            y = index * 21
            if index == 3 and len(lines) > 4:
                # QTextLine positions count UTF-16 code units, including emoji pairs.
                tail = paragraph.encode('utf-16-le')[line.textStart() * 2:].decode('utf-16-le')
                tail += ' …' if paragraph_index < len(paragraphs) - 1 else ''
                text = QtGui.QFontMetrics(self.font()).elidedText(tail, QtCore.Qt.TextElideMode.ElideRight, width)
                painter.drawText(QtCore.QPointF(0, y + QtGui.QFontMetricsF(self.font()).ascent()), text)
            else:
                line.draw(painter, QtCore.QPointF(0, y))


class TextCard(FeedbackFrame):
    def __init__(self, owner, page, model=None):
        super().__init__(owner.text_section)
        self.owner, self.page, self.model = owner, page, model
        self.setObjectName('textCard' if model else 'textEmpty')
        self.setMinimumWidth(0)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(3)
        self.editor = CardEditor(owner)
        self.editor.card = self
        self.editor.viewport().installEventFilter(self)
        self.editor.setPlaceholderText('输入或粘贴文字…')
        self.editor.setAccessibleName('编辑文字卡片' if model else '输入新文字')
        self.editor.setPlainText(model.get('text', '') if model else '')
        self.editor.setReadOnly(model is not None)
        self.editor.viewport().setCursor(QtCore.Qt.CursorShape.PointingHandCursor if model is not None else QtCore.Qt.CursorShape.IBeamCursor)
        layout.addWidget(self.editor, 1)
        self.actions = QtWidgets.QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.addStretch()
        layout.addLayout(self.actions)
        self.action = None
        self.update_action()
        self.editor.textChanged.connect(self.changed)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.objectName() == 'textEmpty':
            painter = QtGui.QPainter(self)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            pen = QtGui.QPen(QtGui.QColor(token('placeholder-border')), 1.5)
            pen.setStyle(QtCore.Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75), 12, 12)

    def mouseDoubleClickEvent(self, event):
        if self.model is not None:
            self.owner.preview_text(self.page, self.model)
        else:
            super().mouseDoubleClickEvent(event)

    def update_action(self):
        if self.action:
            self.actions.removeWidget(self.action)
            self.action.deleteLater()
        if self.model:
            self.action = icon_button('expand', '展开文字卡片', lambda: self.owner.preview_text(self.page, self.model))
        else:
            self.action = button('粘贴', 'inlinePaste', self.paste, 'paste')
            self.action.setAccessibleName('粘贴到新输入框')
        self.actions.addWidget(self.action)
        if self.action:self.action.installEventFilter(self)

    def paste(self):
        text = QtWidgets.QApplication.clipboard().text()
        if not text.strip():
            return self.owner.notify('剪贴板没有文字。')
        self.editor.insertPlainText(text)
        self.editor.setFocus()

    def changed(self):
        value = self.editor.toPlainText()
        if self.model is None:
            if not value.strip():
                return
            self.model = {'id': uid(), 'text': value, 'created': now_ms()}
            self.page['text'].append(self.model)
            self.setObjectName('textCard')
            self.style().unpolish(self)
            self.style().polish(self)
            self.editor.setAccessibleName('编辑文字卡片')
            self.update_action()
            self.owner.append_empty_text()
            self.editor.viewport().setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        else:
            self.model['text'] = value
        self.owner.schedule_save()


class MediaAddButton(FeedbackButton):
    def __init__(self, callback):
        super().__init__()
        self.setObjectName('paste')
        self.clicked.connect(callback)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        if not self.isEnabled():painter.setOpacity(.45)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        pen = QtGui.QPen(QtGui.QColor(token('placeholder-border')), 1.5)
        pen.setStyle(QtCore.Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75), 12, 12)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        icon('clipboard-paste').paint(painter, QtCore.QRect((self.width()-26)//2, self.height()//2-48, 26, 26))
        font = self.font()
        font.setPixelSize(14)
        font.setWeight(QtGui.QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QtGui.QColor('#111827'))
        painter.drawText(QtCore.QRect(4, self.height()//2-6, self.width()-8, 24), ALIGN_CENTER, '点击粘贴或拖入文件')
        font.setPixelSize(12)
        font.setWeight(QtGui.QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QtGui.QColor('#6B7280'))
        painter.drawText(QtCore.QRect(4, self.height()//2+28, self.width()-8, 20), ALIGN_CENTER, '图片 / 视频 / 文档')


class PreviewButton(FeedbackButton):
    def __init__(self, callback):
        super().__init__()
        self.setObjectName('preview')
        self.clicked.connect(callback)
        self.image = QtGui.QPixmap()
        self.kind = 'document'
        self.extension = ''
        self._scaled_key = None
        self._scaled = None

    def set_image(self, pixmap):
        self.image = pixmap
        self._scaled_key = None
        self._scaled = None
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        if not self.isEnabled():painter.setOpacity(.45)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        clip = QtGui.QPainterPath()
        clip.setFillRule(QtCore.Qt.FillRule.WindingFill)
        clip.addRoundedRect(QtCore.QRectF(self.rect()), 11, 11)
        clip.addRect(QtCore.QRectF(0, self.height() / 2, self.width(), self.height() / 2))
        painter.setClipPath(clip)
        if not self.image.isNull():
            key = (self.image.cacheKey(), self.width(), self.height())
            if self._scaled_key != key or self._scaled is None:
                self._scaled = self.image.scaled(self.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatioByExpanding, QtCore.Qt.TransformationMode.SmoothTransformation)
                self._scaled_key = key
            scaled = self._scaled
            painter.drawPixmap((self.width()-scaled.width())//2, (self.height()-scaled.height())//2, scaled)
        if self.kind == 'video':
            rect = QtCore.QRect((self.width()-40)//2, (self.height()-30)//2, 40, 30)
            painter.setBrush(QtGui.QColor(30, 45, 65, 185))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 7, 7)
            icon('play').paint(painter, QtCore.QRect(rect.center().x()-8, rect.center().y()-8, 16, 16))
        elif self.image.isNull() and self.kind == 'image':
            painter.setOpacity(painter.opacity() * .35)
            icon('image').paint(painter, QtCore.QRect((self.width()-38)//2, self.height()//2-19, 38, 38))
        elif self.image.isNull():
            icon('file-code' if self.extension in ('md', 'txt') else 'file-text').paint(painter, QtCore.QRect((self.width()-38)//2, self.height()//2-32, 38, 38))
            font = self.font()
            font.setPixelSize(12)
            painter.setFont(font)
            painter.setPen(QtGui.QColor('#6B7280'))
            painter.drawText(QtCore.QRect(0, self.height()//2+18, self.width(), 20), ALIGN_CENTER, self.extension.upper())
        self.feedback.paint(painter,radius=11,image=True)


class MediaCard(FeedbackFrame):
    def __init__(self, owner, page, model, source=None):
        super().__init__(owner.media_section)
        self.owner, self.page, self.model = owner, page, model
        self.source = source
        self._requested_bucket = None
        self.setObjectName('mediaCard')
        self.setMinimumWidth(0)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        self.preview = PreviewButton(lambda: owner.preview_media(page, model))
        self.preview.installEventFilter(self)
        self.preview.setAccessibleName('预览 ' + model.get('title', model.get('name', '素材')))
        self.preview.kind = model['kind']
        self.preview.extension = model.get('ext', '')
        self.preview.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Expanding)
        layout.addWidget(self.preview, 1)
        self.badge = QtWidgets.QLabel(str(model.get('ext', '')).upper(), self.preview, objectName='format')
        self.badge.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.badge.hide()
        footer = QtWidgets.QWidget(objectName='assetFooter')
        footer.setFixedHeight(32)
        line = QtWidgets.QHBoxLayout(footer)
        line.setContentsMargins(4, 1, 3, 1)
        line.setSpacing(0)
        self.name = QtWidgets.QLineEdit(model.get('title') or Path(model['name']).stem, objectName='assetName')
        self.name.setMinimumWidth(0)
        self.name.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
        self._name_tooltip=TruncatedTooltip(self.name,self.name.text,12)
        self.name.setAccessibleName('修改名称 ' + self.name.text())
        self.name.editingFinished.connect(self.rename)
        line.addWidget(self.name, 1)
        self.edit = icon_button('edit', '重命名素材', self.edit_name)
        self.delete = icon_button('trash', '删除素材 ' + self.name.text(), lambda: owner.delete_media(page, model))
        self.edit.setFixedSize(19, 23)
        self.delete.setFixedSize(19, 23)
        self.edit.hide()
        self.delete.hide()
        self.more = icon_button('more', '素材更多操作', lambda: None)
        self.more.setFixedSize(24, 24)
        menu = FeedbackMenu(self.more)
        menu.addAction('重命名', self.edit_name)
        menu.addAction('删除', lambda: owner.delete_media(page, self.model))
        self.more.setMenu(menu)
        line.addWidget(self.more)
        layout.addWidget(footer)
        path = source['path'] if source else None
        if model['kind'] == 'image':
            pass  # Thumbnails are decoded off the GUI thread and requested in reflow().
        elif model['kind'] == 'video':
            if path is None:
                path = owner.store.asset_path(model['id'])
            reference = weakref.ref(self)
            def thumbnail(image):
                card = reference()
                if card is not None and image is not None:
                    try:
                        card.preview.set_image(QtGui.QPixmap.fromImage(image))
                    except RuntimeError:
                        pass
            owner.thumbnails.request(path, thumbnail)

    def resizeEvent(self, event):
        super().resizeEvent(event)

    def edit_name(self):
        self.name.setFocus()
        self.name.selectAll()

    def rename(self):
        value = self.name.text().strip()
        for char in '\\/:*?"<>|':
            value = value.replace(char, '_')
        value = ''.join(c for c in value if ord(c) >= 32).strip('. ')[:82]
        if not value:
            self.name.setText(self.model.get('title', '素材'))
            return self.owner.notify('名称不能为空。')
        ext = self.model.get('ext', '')
        if ext and value.lower().endswith('.' + ext.lower()):
            value = value[:-len(ext)-1].strip('. ')
        if value and value != self.model.get('title'):
            self.model['title'] = value
            self.name.setText(value)
            self.owner.schedule_save()


class NativeWindow(QtWidgets.QMainWindow):
    def __init__(self, store: Storage, test_mode=False):
        super().__init__()
        self.store = store
        self.settings_store = AppSettings(store.data_dir)
        self._image_client = None
        self._text_ai_client = None
        self._ai_previews = []
        self._settings_dialog = None
        self._maintenance_pending = False
        self._storage_epoch = getattr(store, 'storage_epoch', 0)
        self.state = deepcopy(store.state)
        self._last_saved_hash = self._state_hash()
        self._synced_revision = -1 if store.binding else store.revision
        self._closing_sync_failed = False
        self._importing = False
        self.test_mode = test_mode
        self._closing = False
        self._save_error = False
        self._job = None
        self._job_kind = None
        self._sync_again = False
        self._after_sync = []
        self._dialogs = []
        self._refreshing = False
        self._refresh_task = None
        self._refresh_target = None
        self._refresh_save_pending = False
        self._refresh_pool = QtCore.QThreadPool(self)
        self._refresh_pool.setMaxThreadCount(1)
        self._ready_layout = False
        self._text_expanded = {}
        self._text_card_cache = {}
        self._cache_epoch = self._storage_epoch
        self.text_cards = []
        self.media_cards = []
        self.setWindowTitle('草稿箱')
        self.setWindowFlag(QtCore.Qt.WindowType.FramelessWindowHint, True)
        self.setWindowIcon(QtGui.QIcon(str(HERE / 'app.ico')))
        if self.windowIcon().isNull():
            self.setWindowIcon(QtGui.QIcon(str(HERE.parent / 'app.ico')))
        self.resize(1280, 820)
        self.setMinimumSize(540, 460)
        self.setStyleSheet(STYLE)
        self.setAcceptDrops(True)
        self.thumbnails = Thumbnailer(self)
        cache_dir = getattr(store, 'thumbnail_cache_dir', None)
        self.image_thumbs = ThumbnailManager(self, cache_dir=cache_dir)
        self._thumb_generation = 0
        self.save_timer = QtCore.QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.save_now)
        self.sync_timer = QtCore.QTimer(self)
        self.sync_timer.setSingleShot(True)
        self.sync_timer.timeout.connect(self.start_sync)
        self.toast_timer = QtCore.QTimer(self)
        self.toast_timer.setSingleShot(True)
        self.toast_timer.timeout.connect(lambda: self.toast.hide())
        self.layout_timer = QtCore.QTimer(self)
        self.layout_timer.setSingleShot(True)
        self.layout_timer.timeout.connect(self.reflow)
        self._build()
        self.work_page.setFocus()
        self.resize_filter = WindowResizeFilter(self)
        self._ready_layout = True
        self.render()
        self.apply_settings()
        if self.store.binding:
            self.sync_timer.start(750)

    def _build(self):
        root = QtWidgets.QWidget(objectName='main')
        root.setMouseTracking(True)
        self.work_page = root
        root.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.page_stack = QtWidgets.QStackedWidget()
        self.page_stack.setMinimumSize(0, 0)
        shell = QtWidgets.QWidget(objectName='main')
        shell.setMouseTracking(True)
        shell_layout = QtWidgets.QVBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        self.page_stack.addWidget(root)
        outer = QtWidgets.QHBoxLayout(root)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(12)
        self.sidebar = QtWidgets.QWidget(objectName='sidebar')
        self.sidebar.setFixedWidth(208)
        side = QtWidgets.QVBoxLayout(self.sidebar)
        side.setContentsMargins(12, 12, 12, 12)
        side.setSpacing(8)
        category_heading = QtWidgets.QWidget()
        category_heading.setFixedHeight(36)
        category_heading_layout = QtWidgets.QHBoxLayout(category_heading)
        category_heading_layout.setContentsMargins(8, 0, 8, 0)
        category_heading_layout.addWidget(QtWidgets.QLabel('分类', objectName='muted'))
        side.addWidget(category_heading)
        self.category_scroll = QtWidgets.QScrollArea()
        self.category_scroll.setWidgetResizable(True)
        self.category_scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.category_scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        category_canvas = QtWidgets.QWidget(objectName='categoriesCanvas')
        self.category_canvas = category_canvas
        self.categories_layout = QtWidgets.QVBoxLayout(category_canvas)
        self.categories_layout.setContentsMargins(0, 0, 0, 0)
        self.categories_layout.setSpacing(8)
        self.categories_layout.addStretch()
        self.category_scroll.setWidget(category_canvas)
        category_canvas.setAutoFillBackground(False)
        side.addWidget(self.category_scroll, 1)
        self.settings_button = button('设置', 'sidebarSettings', self.show_settings, 'settings')
        self.settings_button.setAccessibleName('设置')
        self.settings_button.setFlat(True)
        self.settings_button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        side.addWidget(self.settings_button)
        outer.addWidget(self.sidebar)
        frame = QtWidgets.QFrame(objectName='workspace')
        main = QtWidgets.QVBoxLayout(frame)
        main.setContentsMargins(20, 16, 20, 12)
        main.setSpacing(0)
        self.main_layout = main
        self.tabs_scroll = PageTabsScroll()
        self.tabs_scroll.setWidgetResizable(True)
        self.tabs_scroll.setFixedHeight(32)
        self.tabs_scroll.setMinimumWidth(0)
        self.tabs_scroll.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Fixed)
        self.tabs_scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self.tabs_scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.tabs_canvas = QtWidgets.QWidget(objectName='tabsCanvas')
        self.tabs_layout = QtWidgets.QHBoxLayout(self.tabs_canvas)
        self.tabs_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs_layout.setSpacing(6)
        self.tabs_scroll.setWidget(self.tabs_canvas)
        self.tabs_canvas.setAutoFillBackground(False)
        self.actions = QtWidgets.QWidget()
        self.actions_layout = QtWidgets.QGridLayout(self.actions)
        self.actions_layout.setContentsMargins(0, 0, 0, 0)
        self.actions_layout.setSpacing(7)
        self.refresh_button = button('刷新', 'toolbarAction', self.refresh_media, 'refresh')
        self.open_button = button('目录', 'toolbarAction', self.open_current_folder, 'open-folder')
        self.copy_folder_button = button('路径', 'toolbarAction', self.copy_current_folder, 'link')
        self.copy_button = button('复制文档', 'primary', self.copy_index, 'copy')
        self.copy_button.setProperty('titlePill', True)
        for control, tooltip in (
                (self.refresh_button, '刷新当前页素材'),
                (self.open_button, '打开当前页文件夹'),
                (self.copy_folder_button, '复制文件夹路径'),
                (self.copy_button, '复制说明文档')):
            control.setFixedHeight(32)
            control.setIconSize(QtCore.QSize(16, 16))
            control.setToolTip(tooltip)
        for i, control in enumerate((self.refresh_button, self.open_button,
                                     self.copy_folder_button, self.copy_button)):
            self.actions_layout.addWidget(control, 0, i)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self._layout_viewport = self.scroll.viewport()
        self._layout_viewport.installEventFilter(self)
        self.canvas = QtWidgets.QWidget(objectName='canvas')
        self.canvas.setMinimumWidth(0)
        self.grid = QtWidgets.QGridLayout(self.canvas)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(0)
        self.grid.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        self.text_heading = QtWidgets.QWidget()
        text_title_line = QtWidgets.QHBoxLayout(self.text_heading)
        text_title_line.setContentsMargins(0, 0, 0, 0)
        text_title_line.setSpacing(8)
        text_icon = QtWidgets.QLabel()
        text_icon.setFixedSize(18, 18)
        text_icon.setPixmap(icon('type').pixmap(18, 18))
        text_title_line.addWidget(text_icon)
        self.text_title = QtWidgets.QLabel('文字', objectName='heading')
        text_title_line.addWidget(self.text_title, 1)
        self.text_toggle = button('展开', 'minor', self.toggle_text)
        self.text_toggle.setAccessibleName('展开或收起文字区')
        text_title_line.addWidget(self.text_toggle)
        self.text_heading.setFixedHeight(24)
        self.media_heading = QtWidgets.QWidget()
        media_title_line = QtWidgets.QHBoxLayout(self.media_heading)
        media_title_line.setContentsMargins(0, 0, 0, 0)
        media_title_line.setSpacing(8)
        media_icon = QtWidgets.QLabel()
        media_icon.setFixedSize(18, 18)
        media_icon.setPixmap(icon('image').pixmap(18, 18))
        media_title_line.addWidget(media_icon)
        self.media_heading.setFixedHeight(24)
        media_title_line.addWidget(QtWidgets.QLabel('图片 / 视频 / 文档', objectName='heading'), 1)
        self.media_paste = MediaAddButton(self.paste_media)
        self.media_paste.setAccessibleName('粘贴图片、视频或文档')
        self.text_section = QtWidgets.QWidget()
        self.text_grid = QtWidgets.QGridLayout(self.text_section)
        self.media_section = QtWidgets.QWidget()
        self.media_grid = QtWidgets.QGridLayout(self.media_section)
        for grid in (self.text_grid, self.media_grid):
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(12)
            grid.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        self.section_divider = QtWidgets.QFrame(objectName='sectionDivider')
        self.section_divider.setFixedHeight(1)
        self.section_divider.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                                           QtWidgets.QSizePolicy.Policy.Fixed)
        self.grid.addWidget(self.text_heading, 0, 0)
        self.grid.setRowMinimumHeight(1, 8)
        self.grid.addWidget(self.text_section, 2, 0)
        self.grid.setRowMinimumHeight(3, 10)
        self.grid.addWidget(self.section_divider, 4, 0)
        self.grid.setRowMinimumHeight(5, 10)
        self.grid.addWidget(self.media_heading, 6, 0)
        self.grid.setRowMinimumHeight(7, 8)
        self.grid.addWidget(self.media_section, 8, 0)
        self.grid.setRowStretch(9, 1)
        self.scroll.setWidget(self.canvas)
        main.addWidget(self.scroll, 1)
        outer.addWidget(frame, 1)
        self.title_bar = TitleBar(self, icon)
        self.title_bar.attach_workbench(
            self.tabs_scroll,
            self.actions,
            (
                (self.refresh_button, '刷新'),
                (self.open_button, '目录'),
                (self.copy_folder_button, '路径'),
                (self.copy_button, '复制文档'),
            ),
        )
        shell_layout.addWidget(self.title_bar)
        shell_layout.addWidget(self.page_stack, 1)
        self.setCentralWidget(shell)
        self.toast = QtWidgets.QLabel(self, objectName='toast')
        self.toast.setWordWrap(True)
        self.toast.setAlignment(ALIGN_CENTER)
        self.toast.hide()

    def current_category(self):
        return next((c for c in self.state['categories'] if c['id'] == self.state['activeCategory']), self.state['categories'][0])

    def current_page(self):
        category = self.current_category()
        return next((p for p in category['pages'] if p['id'] == category['activePage']), category['pages'][0])

    def notify(self, message, error=False):
        settings=getattr(self,'_settings_dialog',None)
        if settings is not None and getattr(settings,'_alive',False):
            settings.show_status(str(message),error)
        self.toast.setObjectName('errorToast' if error else 'toast')
        self.toast.setText(str(message))
        self.toast.setMaximumWidth(max(240, min(560, self.width()-32)))
        self.toast.adjustSize()
        self.toast.style().unpolish(self.toast)
        self.toast.style().polish(self.toast)
        self.toast.move((self.width()-self.toast.width())//2, 24)
        self.toast.show()
        self.toast.raise_()
        self.toast_timer.start(4200)

    def schedule_save(self):
        if self._importing or self._maintenance_pending:
            return
        self.save_timer.start(180)

    def _state_hash(self):
        return hashlib.sha256(json.dumps(self.state, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode('utf-8')).hexdigest()

    def save_now(self, additions=None):
        self.save_timer.stop()
        if self._importing or self._maintenance_pending:
            return False
        if self._refreshing:
            if additions:
                return False
            self._refresh_save_pending = True
            return True
        try:
            current_hash = self._state_hash()
            if not additions and current_hash == self._last_saved_hash:
                return True
            self.store.save(self.state, additions=additions or {})
            self._last_saved_hash = current_hash
            self._save_error = False
            if self.store.binding:
                self.sync_timer.start(700)
            return True
        except Exception as exc:
            self._save_error = True
            self.notify('保存失败：' + str(exc), True)
            return False

    def start_sync(self, callback=None):
        self.sync_timer.stop()
        if self._maintenance_pending or self._importing:
            return
        if callback:
            self._after_sync.append(callback)
        if not self.store.binding:
            self._after_sync.clear()
            return
        if self._refreshing:
            self._sync_again = True
            return
        if self._job:
            self._sync_again = True
            return
        self._job_kind = 'sync'
        job = Job(self.store.sync)
        self._job = job
        job.result.connect(self._sync_success)
        job.failure.connect(self._sync_failure)
        job.finished.connect(self._job_finished)
        job.start()

    def _sync_success(self, result):
        if isinstance(result, dict) and result.get('storage_epoch', self._storage_epoch) != self._storage_epoch:
            self._after_sync.clear()
            return
        revision = result.get('revision', result.get('synced_revision', self.store.revision)) if isinstance(result, dict) else self.store.revision
        self._synced_revision = revision
        if revision != self.store.revision:
            self._sync_again = True
        elif not self._sync_again:
            callbacks, self._after_sync = self._after_sync, []
            for callback in callbacks:
                callback()

    def _sync_failure(self, message):
        if self._closing:
            self._closing_sync_failed = True
        self._after_sync.clear()
        self.copy_button.setEnabled(True)
        self.notify('目录同步失败，本地草稿已保留。' + ('\n' + message if message else ''), True)

    def _job_finished(self):
        old = self._job
        self._job = None
        self._job_kind = None
        if self._importing:
            self.save_timer.stop()
            current_epoch=getattr(self.store,'storage_epoch',0)
            if current_epoch!=self._storage_epoch:
                for preview in list(self._ai_previews):
                    preview.reject()
            self.state = deepcopy(self.store.state)
            self._last_saved_hash = self._state_hash()
            self.render()
            self._importing = False
            self._maintenance_pending = False
            self._storage_epoch = getattr(self.store, 'storage_epoch', 0)
            self._synced_revision = -1 if self.store.binding else self.store.revision
            self._after_sync.clear()
            self._sync_again = bool(self.store.binding)
            self.page_stack.setEnabled(True)
        if old:
            old.deleteLater()
        if self._closing:
            self.close()
        elif self._sync_again:
            self._sync_again = False
            self.sync_timer.start(100)

    def render(self):
        self.render_categories()
        self.render_tabs()
        self.render_cards()
        self.update_binding()

    @staticmethod
    def clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def render_categories(self):
        self.clear_layout(self.categories_layout)
        for category in self.state['categories']:
            row = FeedbackFrame(objectName='categoryActive' if category['id'] == self.state['activeCategory'] else 'categoryRow')
            row.setFixedHeight(40)
            line = QtWidgets.QHBoxLayout(row)
            line.setContentsMargins(0, 0, 4, 0)
            line.setSpacing(0)
            name = CategoryButton(category['name'], objectName='categoryName')
            name.clicked.connect(lambda _=False, c=category: self.select_category(c['id']))
            name.setFixedHeight(40)
            name.setMinimumWidth(0)
            name.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
            name._title_tooltip=TruncatedTooltip(name,category['name'],40)
            name.installEventFilter(row)
            line.addWidget(name, 1)
            more = icon_button('more', '分类更多操作', lambda: None)
            more.setFixedSize(24, 24)
            more.setIconSize(QtCore.QSize(16, 16))
            more.installEventFilter(row)
            category_menu = FeedbackMenu(more)
            category_menu.addAction('编辑分类', lambda _=False, c=category, r=row: self.edit_category(c, r))
            category_menu.addAction('删除分类', lambda _=False, c=category: self.delete_category(c))
            more.setMenu(category_menu)
            line.addWidget(more)
            # Parent first: showing an unattached QPushButton creates a native
            # top-level window (and a detached shadow) in the screen centre.
            more.setVisible(category['id'] == self.state['activeCategory'])
            name.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            def show_menu(position, c=category, r=row, control=name):
                menu = FeedbackMenu(control)
                menu.addAction('编辑分类', lambda: self.edit_category(c, r))
                menu.addAction('删除分类', lambda: self.delete_category(c))
                menu.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
                menu.popup(control.mapToGlobal(position))
            name.customContextMenuRequested.connect(show_menu)
            self.categories_layout.addWidget(row)
        new_category = button('新建分类', 'newCategory', self.new_category, 'plus')
        new_category.setAccessibleName('新建分类')
        self.categories_layout.addWidget(new_category)
        self.categories_layout.addStretch()

    def select_category(self, category_id):
        QtGui.QGuiApplication.inputMethod().commit()
        if not self.save_now():
            return
        previous = self.state['activeCategory']
        self.state['activeCategory'] = category_id
        if not self.save_now():
            self.state['activeCategory'] = previous
            return
        self.render()
        self.scroll.verticalScrollBar().setValue(0)

    def edit_category(self, category, row):
        line = row.layout()
        self.clear_layout(line)
        field = QtWidgets.QLineEdit(category['name'], objectName='field')
        field.setMinimumWidth(0)
        line.addWidget(field, 1)
        def commit():
            value = field.text().strip()
            if not value:
                return self.notify('名称不能为空。')
            category['name'] = value[:100]
            self.save_now()
            self.render_categories()
        line.addWidget(icon_button('plus', '保存分类名称', commit))
        line.addWidget(icon_button('close', '取消编辑', self.render_categories))
        field.returnPressed.connect(commit)
        field.installEventFilter(self)
        field.setProperty('categoryEdit', True)
        field.setFocus()
        field.selectAll()

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Type.KeyPress and event.key() == QtCore.Qt.Key.Key_Escape and watched.property('categoryEdit'):
            self.render_categories()
            return True
        if (event.type() == QtCore.QEvent.Type.Resize and self._ready_layout and
                watched is getattr(self, '_layout_viewport', None)):
            # Child layouts settle after the top-level resize notification.
            self.layout_timer.start(0)
        return super().eventFilter(watched, event)

    def show_modal(self, dialog):
        self._dialogs.append(dialog)
        page_mode = getattr(dialog, 'full_page', False)
        source = self.page_stack.currentWidget() if page_mode else None
        return_focus = QtWidgets.QApplication.focusWidget()
        if page_mode:
            dialog._embedded = True
            dialog.setWindowFlags(QtCore.Qt.WindowType.Widget)
            dialog.setModal(False)
            dialog.setWindowModality(QtCore.Qt.WindowModality.NonModal)
            self.page_stack.addWidget(dialog)
            self.page_stack.setCurrentWidget(dialog)
        def finished(_):
            if page_mode:
                self.page_stack.removeWidget(dialog)
                if source is not None and self.page_stack.indexOf(source) >= 0:
                    self.page_stack.setCurrentWidget(source)
            if dialog in self._dialogs:
                self._dialogs.remove(dialog)
            if return_focus is not None:
                try:
                    if return_focus.isVisible():
                        return_focus.setFocus()
                except RuntimeError:
                    pass
            dialog.deleteLater()
        dialog.finished.connect(finished)
        if page_mode:
            dialog.show()
        else:
            dialog.open()
        return dialog

    def confirm(self, title, message, accepted, action_label='删除'):
        dialog = Modal(self, title)
        label = QtWidgets.QLabel(message)
        label.setWordWrap(True)
        dialog.content.addWidget(label)
        cancel = button('取消', callback=dialog.reject)
        accept = button(action_label, 'danger' if action_label == '删除' else 'primary', dialog.accept)
        dialog.footer.addWidget(cancel)
        dialog.footer.addWidget(accept)
        dialog.accepted.connect(accepted)
        self.show_modal(dialog)
        cancel.setFocus()
        return dialog

    def new_category(self):
        dialog = Modal(self, '新建分类')
        field = QtWidgets.QLineEdit(objectName='field')
        field.setPlaceholderText('分类名称')
        dialog.content.addWidget(field)
        def add():
            value = field.text().strip()
            if not value:
                return self.notify('请输入名称。')
            page = {'id':uid(), 'text':[], 'media':[]}
            category = {'id':uid(), 'name':value[:100], 'pages':[page], 'activePage':page['id']}
            self.state['categories'].append(category)
            self.state['activeCategory'] = category['id']
            self.save_now()
            self.render()
            dialog.accept()
        dialog.footer.addWidget(button('取消', callback=dialog.reject))
        dialog.footer.addWidget(button('新建', 'primary', add))
        field.returnPressed.connect(add)
        self.show_modal(dialog)
        field.setFocus()

    def delete_category(self, category):
        def remove():
            categories = self.state['categories']
            index = categories.index(category)
            categories.remove(category)
            if not categories:
                page = {'id':uid(), 'text':[], 'media':[]}
                categories.append({'id':uid(), 'name':'小标题 1', 'pages':[page], 'activePage':page['id']})
            if self.state['activeCategory'] == category['id']:
                self.state['activeCategory'] = categories[min(index, len(categories)-1)]['id']
            self.save_now()
            self.render()
        self.confirm('删除「'+category['name']+'」？', '该分类下的草稿和素材将被删除。', remove)

    def render_tabs(self):
        self.clear_layout(self.tabs_layout)
        category = self.current_category()
        for i, page in enumerate(category['pages']):
            tab = button(str(i+1), 'selected' if page['id'] == category['activePage'] else 'tab', lambda _=False, p=page: self.select_page(p['id']))
            tab.setFixedSize(35, 32)
            tab.setAccessibleName('第 '+str(i+1)+' 页')
            tab.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            tab.customContextMenuRequested.connect(lambda point, p=page, t=tab: self.page_menu(p, t.mapToGlobal(point)))
            self.tabs_layout.addWidget(tab)
        add = button(name='tab', callback=self.new_page, glyph='plus')
        add.setAccessibleName('新增页面')
        add.setFixedSize(35, 32)
        self.tabs_layout.addWidget(add)
        remove = button(name='tab', callback=lambda: self.delete_page(self.current_page()), glyph='minus')
        remove.setAccessibleName('删除当前页')
        remove.setFixedSize(35, 32)
        remove.setEnabled(len(category['pages']) > 1)
        self.tabs_layout.addWidget(remove)
        self.tabs_layout.addStretch()
        self.tabs_scroll.updateGeometry()
        if hasattr(self, 'title_bar'):
            self.title_bar.tabs_changed()

    def page_menu(self, page, position):
        menu = FeedbackMenu(self)
        action = menu.addAction('删除此页')
        action.setEnabled(len(self.current_category()['pages']) > 1)
        action.triggered.connect(lambda: self.delete_page(page))
        menu.popup(position)

    def select_page(self, page_id):
        QtGui.QGuiApplication.inputMethod().commit()
        category = self.current_category()
        if category['activePage'] == page_id:
            return
        previous = category['activePage']
        category['activePage'] = page_id
        if not self.save_now():
            category['activePage'] = previous
            return
        self.render_tabs()
        self.render_cards()
        self.scroll.verticalScrollBar().setValue(0)

    def new_page(self):
        page = {'id':uid(), 'text':[], 'media':[]}
        category = self.current_category()
        category['pages'].append(page)
        category['activePage'] = page['id']
        self.save_now()
        self.render_tabs()
        self.render_cards()

    def delete_page(self, page):
        category = self.current_category()
        if len(category['pages']) <= 1:
            return self.notify('至少保留一个页面。')
        number = category['pages'].index(page)+1
        def remove():
            index = category['pages'].index(page)
            category['pages'].remove(page)
            if category['activePage'] == page['id']:
                category['activePage'] = category['pages'][min(index,len(category['pages'])-1)]['id']
            self.save_now()
            self.render_tabs()
            self.render_cards()
        self.confirm('删除第 '+str(number)+' 页？', '该页的草稿和素材将被删除。', remove)

    def render_cards(self):
        self.thumbnails.stop()
        self._thumb_generation += 1
        self.image_thumbs.begin_generation(self._thumb_generation)
        for card in self.text_cards:
            self.text_grid.removeWidget(card)
            card.hide()
        for card in self.media_cards:
            self.media_grid.removeWidget(card)
            card.deleteLater()
        valid_pages = {p['id'] for c in self.state['categories'] for p in c['pages']}
        for page_id in list(self._text_card_cache):
            if page_id not in valid_pages or self._cache_epoch != self._storage_epoch:
                for card in self._text_card_cache.pop(page_id):
                    card.deleteLater()
        self._cache_epoch = self._storage_epoch
        page = self.current_page()
        cached = self._text_card_cache.get(page['id'], [])
        by_id = {c.model['id']: c for c in cached if c.model is not None}
        cards = []
        for item in page['text']:
            card = by_id.pop(item['id'], None)
            if card is None:
                card = TextCard(self, page, item)
            else:
                card.page, card.model = page, item
                if card.editor.toPlainText() != item['text']:
                    blocker = QtCore.QSignalBlocker(card.editor)
                    card.editor.setPlainText(item['text'])
                    del blocker
            cards.append(card)
        for card in by_id.values():
            card.deleteLater()
        empty = next((c for c in cached if c.model is None), None)
        focus_empty = empty is None and not page['text']
        if empty is None:
            empty = TextCard(self, page)
        empty.page = page
        cards.append(empty)
        self.text_cards = cards
        self._text_card_cache[page['id']] = cards
        media = page['media']
        image_ids = [item['id'] for item in media if item.get('kind') == 'image']
        sources = {}
        if image_ids and hasattr(self.store, 'thumbnail_sources'):
            try:
                sources = self.store.thumbnail_sources(image_ids)
            except Exception:
                sources = {}
        self.media_cards = [MediaCard(self, page, item, sources.get(item['id'])) for item in media]
        self.reflow()
        if focus_empty:
            def focus_input():
                if not self._closing and empty in self.text_cards and self.page_stack.currentWidget() is self.work_page:
                    empty.editor.setFocus()
            QtCore.QTimer.singleShot(0, focus_input)

    def append_empty_text(self):
        page_id = self.current_page()['id']
        if len(self.current_page()['text']) > 2 * getattr(self, 'text_columns', 4) - 1:
            self._text_expanded[page_id] = True
        self.text_cards.append(TextCard(self, self.current_page()))
        self.reflow()

    def toggle_text(self):
        QtGui.QGuiApplication.inputMethod().commit()
        page_id = self.current_page()['id']
        self._text_expanded[page_id] = not self._text_expanded.get(page_id, False)
        self.text_toggle.setFocus()
        self.reflow()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._ready_layout:
            self.layout_timer.start(0)
        if hasattr(self, 'toast') and self.toast.isVisible():
            self.toast.move((self.width()-self.toast.width())//2, 24)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.WindowStateChange and hasattr(self, 'title_bar'):
            self.title_bar.update_maximized()

    def showEvent(self, event):
        super().showEvent(event)
        if self._ready_layout:
            self.layout_timer.start(0)

    def reflow(self):
        if not self._ready_layout:
            return
        self.layout_timer.stop()
        width = self.width()
        sidebar_width = 144 if width < 700 else 164 if width < 1150 else 208
        self.sidebar.setFixedWidth(sidebar_width)
        self.title_bar.set_sidebar_width(sidebar_width)
        self.title_bar.set_actions_compact(width < 1000)
        self.main_layout.activate()
        available = max(1, self.scroll.viewport().width())
        self.grid_columns = max(1, min(5, (available + 16) // 186))
        self.text_columns = self.media_columns = self.grid_columns
        capacity = 2 * self.text_columns - 1
        page_id = self.current_page()['id']
        overflow = len(self.text_cards) > 2 * self.text_columns
        expanded = self._text_expanded.get(page_id, False)
        focus = QtWidgets.QApplication.focusWidget()
        focused_card = next((c for c in self.text_cards if c.editor is focus and not c.editor.isReadOnly()), None)
        if focused_card is not None and focused_card in self.text_cards[capacity:-1]:
            expanded = True
            self._text_expanded[page_id] = True
        self.text_title.setText('文字 (' + str(len(self.current_page()['text'])) + ')' if overflow else '文字')
        self.text_toggle.setVisible(overflow)
        self.text_toggle.setText('收起' if expanded else '展开')
        visible_text = self.text_cards if expanded or not overflow else self.text_cards[:capacity] + self.text_cards[-1:]
        for card in self.text_cards:
            card.setVisible(card in visible_text)
        self._place_grid(self.text_grid, visible_text, self.text_columns, available)
        self._place_grid(self.media_grid, self.media_cards + [self.media_paste], self.media_columns, available)
        self.grid.activate()
        self.canvas.setMinimumHeight(self.grid.minimumSize().height())
        self.canvas.updateGeometry()
        self._request_media_thumbnails(available)

    def _request_media_thumbnails(self, available):
        if not self._ready_layout:
            return
        gap = 16
        columns = max(1, self.media_columns)
        unit = max(1, (available - gap * (columns - 1)) // columns)
        try:
            dpr = float(self.devicePixelRatioF())
        except Exception:
            dpr = 1.0
        bucket = bucket_for(round(unit * max(1.0, dpr)))
        generation = self._thumb_generation
        for card in self.media_cards:
            if card.model.get('kind') != 'image' or card.source is None:
                continue
            if not card.preview.image.isNull() or card._requested_bucket == bucket:
                continue
            card._requested_bucket = bucket
            reference = weakref.ref(card)
            def delivered(pixmap, reference=reference, generation=generation):
                target = reference()
                if target is None:
                    return
                if generation != self._thumb_generation:
                    return
                try:
                    target.preview.set_image(pixmap)
                except RuntimeError:
                    pass
            self.image_thumbs.request(generation=generation, source=card.source, bucket=bucket, callback=delivered)

    @staticmethod
    def _place_grid(grid, cards, columns, available):
        while grid.count():
            grid.takeAt(0)
        for i in range(5):
            grid.setColumnMinimumWidth(i, 0)
            grid.setColumnStretch(i, 0)
        gap = 16
        row_gap = 12
        unit = max(1, (available - gap * (columns - 1)) // columns)
        grid.setHorizontalSpacing(gap)
        grid.setVerticalSpacing(row_gap)
        grid.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop)
        height = round(unit * 0.62) + 34
        for i in range(columns):
            grid.setColumnMinimumWidth(i, unit)
            grid.setColumnStretch(i, 0)
        for i, card in enumerate(cards):
            card.setFixedSize(unit, height)
            grid.addWidget(card, i // columns, i % columns, QtCore.Qt.AlignmentFlag.AlignLeft)
        rows = (len(cards) + columns - 1) // columns
        section = grid.parentWidget()
        section.setFixedWidth(columns * unit + max(0, columns - 1) * gap)
        section.setFixedHeight(rows * height + max(0, rows - 1) * row_gap)
        grid.activate()

    def choose_files(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, '选择文件', '', '所有文件 (*)')
        if paths:
            self.add_files([Path(p) for p in paths])

    def refresh_media(self):
        QtGui.QGuiApplication.inputMethod().commit()
        if self._refreshing or self._importing or self._maintenance_pending:
            return
        if self._job:
            return self.notify('正在处理其他任务，请稍候。')
        if not self.save_now():
            return
        category = self.current_category()
        page = self.current_page()
        self._refreshing = True
        self._refresh_target = (category['id'], page['id'])
        self._refresh_save_pending = False
        self.sync_timer.stop()
        self.refresh_button.setEnabled(False)
        self.refresh_button.setToolTip('正在刷新当前页素材…')
        task = _RefreshTask(self.store, category['id'], page['id'])
        task.signals.completed.connect(self._refresh_finished)
        self._refresh_task = task
        self._refresh_pool.start(task)

    @QtCore.Slot(object)
    def _refresh_finished(self, outcome):
        self._refreshing = False
        self._refresh_task = None
        self.refresh_button.setEnabled(True)
        self.refresh_button.setToolTip('刷新当前页素材')
        if self._closing:
            self.close()
            return
        ok = isinstance(outcome, dict) and outcome.get('ok')
        result = (outcome.get('result') if ok else None) or {}
        if not ok:
            self.notify('刷新失败：' + (outcome.get('error', '未知错误') if isinstance(outcome, dict) else '未知错误'), True)
            self._resume_after_refresh()
            return
        added = result.get('added') or []
        synced_revision = result.get('synced_revision')
        if synced_revision is not None and synced_revision > self._synced_revision:
            self._synced_revision = synced_revision
        if not added:
            self.notify('没有发现新素材，已是最新。')
            self._resume_after_refresh()
            return
        if self._state_hash() == self._last_saved_hash:
            self.state = deepcopy(self.store.state)
            self._last_saved_hash = self._state_hash()
            if synced_revision is not None:
                self._synced_revision = max(self._synced_revision, synced_revision)
            self.render_cards()
        else:
            self._merge_refresh_additions(deepcopy(self.store.state))
            self.render_cards()
            self.save_now()
        self.notify('已导入 ' + str(len(added)) + ' 个新素材。')
        self._resume_after_refresh()

    def _merge_refresh_additions(self, store_state):
        if not self._refresh_target:
            return
        category_id, page_id = self._refresh_target
        local_category = next((item for item in self.state['categories'] if item['id'] == category_id), None)
        store_category = next((item for item in store_state['categories'] if item['id'] == category_id), None)
        if local_category is None or store_category is None:
            return
        local_page = next((item for item in local_category['pages'] if item['id'] == page_id), None)
        store_page = next((item for item in store_category['pages'] if item['id'] == page_id), None)
        if local_page is None or store_page is None:
            return
        existing = {item.get('id') for item in local_page.get('media', [])}
        for card in store_page.get('media', []):
            if card.get('id') not in existing:
                local_page['media'].append(deepcopy(card))

    def _resume_after_refresh(self):
        if self._closing:
            return
        if self._refresh_save_pending and self._state_hash() != self._last_saved_hash:
            self._refresh_save_pending = False
            self.save_now()
        if self.store.binding and (self._synced_revision != self.store.revision or self._after_sync or self._sync_again):
            self._sync_again = False
            self.sync_timer.start(100)

    def add_files(self, paths):
        page = self.current_page()
        models, additions = [], {}
        for path in paths:
            path = Path(path)
            if not path.is_file():
                continue
            kind_type = mimetypes.guess_type(str(path))[0] or 'application/octet-stream'
            kind = 'image' if kind_type.startswith('image/') else 'video' if kind_type.startswith('video/') else 'document'
            ext = asset_extension(path.name, kind_type)
            name = path.name
            label = {'image':'图片', 'video':'视频', 'document':'文档'}[kind]
            if kind == 'document':
                title = path.stem
            else:
                number = 1
                while any(x.get('title') == label+' '+str(number) for x in page['media']+models):
                    number += 1
                title = label+' '+str(number)
            model = {'id':uid(), 'kind':kind, 'name':name, 'title':title, 'ext':ext, 'type':kind_type, 'size':path.stat().st_size, 'created':now_ms()}
            models.append(model)
            additions[model['id']] = path
        if not models:
            return self.notify('未读取到文件。')
        page['media'].extend(models)
        if not self.save_now(additions):
            page['media'] = [x for x in page['media'] if x not in models]
            return
        self.render_cards()

    def paste_media(self, mime=None):
        if isinstance(mime, bool) or mime is None:
            mime = QtWidgets.QApplication.clipboard().mimeData()
        preview = self.active_ai_preview()
        if preview:
            preview.add_reference_mime(mime)
            return
        if self._maintenance_pending or self._importing:
            return
        if mime.hasUrls():
            files = [Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile()]
            if files:
                self.add_files(files)
                return
        if mime.hasImage():
            image = QtGui.QImage(mime.imageData())
            data = QtCore.QByteArray()
            stream = QtCore.QBuffer(data)
            stream.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
            if image.save(stream, 'PNG'):
                self.add_blob(bytes(data), '粘贴图片.png', 'image/png', pasted=True)
                return
        if mime.hasHtml():
            self.add_blob(mime.html().encode('utf-8'), '网页.html', 'text/html')
            return
        self.notify('剪贴板没有可用素材。')

    def add_blob(self, data, name, mime_type, pasted=False):
        page = self.current_page()
        kind = 'image' if mime_type.startswith('image/') else 'video' if mime_type.startswith('video/') else 'document'
        label = {'image':'图片', 'video':'视频', 'document':'文档'}[kind]
        number = 1
        while any(m.get('title') == label+' '+str(number) for m in page['media']):
            number += 1
        title=label+' '+str(number)
        if pasted and kind=='image':
            if self.settings_store.snapshot()['paste_image_naming']=='timestamp':
                stamp=datetime.now().strftime('%Y%m%d-%H%M%S-%f')[:-3]
                name='图片-'+stamp+'.png'
                title='图片 '+stamp
            else:
                name='图片-'+str(number)+'.png'
        model = {'id':uid(), 'name':name, 'title':title, 'kind':kind, 'type':mime_type, 'ext':asset_extension(name, mime_type), 'size':len(data), 'created':now_ms()}
        page['media'].append(model)
        if self.save_now({model['id']:data}):
            self.render_cards()
        else:
            page['media'].remove(model)

    def dragEnterEvent(self, event):
        if self.page_stack.currentWidget() is not self.work_page:
            event.ignore()
            return
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.page_stack.currentWidget() is not self.work_page:
            event.ignore()
            return
        self.paste_media(event.mimeData())
        event.acceptProposedAction()

    def keyPressEvent(self, event):
        if self.page_stack.currentWidget() is not self.work_page:
            return super().keyPressEvent(event)
        if event.matches(QtGui.QKeySequence.StandardKey.Paste):
            focus = QtWidgets.QApplication.focusWidget()
            if isinstance(focus, (QtWidgets.QLineEdit, QtWidgets.QTextEdit)):
                return super().keyPressEvent(event)
            mime = QtWidgets.QApplication.clipboard().mimeData()
            if mime.hasUrls() or mime.hasImage() or mime.hasHtml():
                self.paste_media(mime)
            elif mime.hasText() and mime.text().strip():
                editor = self.text_cards[-1].editor
                editor.setFocus()
                editor.insertPlainText(mime.text())
            return
        super().keyPressEvent(event)

    def delete_media(self, page, model):
        def remove():
            if model in page['media']:
                page['media'].remove(model)
                self.save_now()
                self.render_cards()
        return self.confirm('删除「'+model.get('title', model['name'])+'」？', '该素材将被删除。', remove)

    def delete_text(self, page, model, editing_dialog=None):
        def remove():
            if model not in page['text']:
                return
            index = page['text'].index(model)
            page['text'].remove(model)
            if not self.save_now():
                page['text'].insert(index, model)
                return
            if editing_dialog is not None:
                editing_dialog.accept()
            self.render_cards()
        return self.confirm('删除文字卡片？', '该文字卡片将被删除。', remove)

    def preview_text(self, page, model):
        if not self.save_now():
            return
        dialog = Modal(self, '编辑文字', 720)
        position = self.scroll.verticalScrollBar().value()
        editor = QtWidgets.QTextEdit()
        dialog.text_editor = editor
        editor.setAccessibleName('文字全文')
        editor.setAcceptRichText(False)
        editor.setPlainText(model['text'])
        editor.setMinimumHeight(max(80, min(340, self.height() - 240)))
        editor.setVerticalScrollBarPolicy(HIDDEN_BAR)
        editor.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        editor.setObjectName('field')
        dialog.content.addWidget(editor)
        error = QtWidgets.QLabel()
        error.setWordWrap(True)
        error.hide()
        dialog.content.addWidget(error)
        def save():
            if model not in page['text']:
                error.setText('文字已不存在。')
                error.show()
                return
            old_text = model['text']
            model['text'] = editor.toPlainText()
            if not self.save_now():
                model['text'] = old_text
                error.setText('未能保存，请重试。')
                error.show()
                return
            for card in self.text_cards:
                if card.model is model:
                    blocker = QtCore.QSignalBlocker(card.editor)
                    card.editor.setPlainText(model['text'])
                    card.editor.viewport().update()
                    del blocker
            dialog.accept()
        menu_button = icon_button('edit', '文字操作', lambda: None)
        menu = FeedbackMenu(menu_button)
        menu.addAction('复制文字', lambda: QtWidgets.QApplication.clipboard().setText(editor.toPlainText()))
        menu.addAction('删除', lambda: self.delete_text(page, model, dialog))
        menu_button.setMenu(menu)
        dialog.footer.insertWidget(0, menu_button)
        dialog.footer.addWidget(button('取消', callback=dialog.reject))
        dialog.save_button = button('保存', 'primary', save)
        dialog.footer.addWidget(dialog.save_button)
        def restore(_):
            if self.current_page()['id'] == page['id']:
                self.scroll.verticalScrollBar().setValue(position)
        dialog.finished.connect(restore)
        self.show_modal(dialog)
        editor.setFocus()
        return dialog

    def preview_media(self, page, model):
        if model['kind']=='image':
            return self.preview_image(page,model)
        dialog = Modal(self, model.get('title', model['name']), min(900, self.width()-48))
        path = self.store.asset_path(model['id'])
        if model['kind'] == 'image':
            area = QtWidgets.QScrollArea()
            area.setWidgetResizable(True)
            area.setVerticalScrollBarPolicy(HIDDEN_BAR)
            area.setHorizontalScrollBarPolicy(HIDDEN_BAR)
            label = QtWidgets.QLabel()
            label.setAlignment(ALIGN_CENTER)
            pixmap = QtGui.QPixmap(str(path))
            label.setPixmap(pixmap.scaled(max(200, min(800,self.width()-150)), max(160,min(500,self.height()-260)), QtCore.Qt.AspectRatioMode.KeepAspectRatio, QtCore.Qt.TransformationMode.SmoothTransformation))
            area.setWidget(label)
            area.setMinimumHeight(min(450, self.height()-240))
            dialog.content.addWidget(area)
        elif model['kind'] == 'video':
            self._video_preview(dialog, path)
        else:
            if model.get('type','').startswith('text/') or model.get('ext','') in ('json','md','csv','xml'):
                preview = QtWidgets.QTextEdit()
                preview.setReadOnly(True)
                with path.open('rb') as handle:
                    raw = handle.read(512 * 1024)
                preview.setPlainText(raw.decode('utf-8-sig', errors='replace'))
                preview.setMinimumHeight(min(350, self.height()-260))
                preview.setVerticalScrollBarPolicy(HIDDEN_BAR)
                dialog.content.addWidget(preview)
            else:
                label = QtWidgets.QLabel(model['name'])
                label.setWordWrap(True)
                label.setMinimumHeight(100)
                label.setAlignment(ALIGN_CENTER)
                dialog.content.addWidget(label)
        def replace():
            files, _ = QtWidgets.QFileDialog.getOpenFileNames(self, '替换素材', '', '所有文件 (*)')
            if not files:
                return
            chosen = Path(files[0])
            kind_type = mimetypes.guess_type(str(chosen))[0] or 'application/octet-stream'
            original = deepcopy(model)
            model.update(name=chosen.name, ext=asset_extension(chosen.name, kind_type), type=kind_type, size=chosen.stat().st_size, kind='image' if kind_type.startswith('image/') else 'video' if kind_type.startswith('video/') else 'document')
            if self.save_now({model['id']:chosen}):
                dialog.accept()
                self.render_cards()
            else:
                model.clear()
                model.update(original)
        dialog.footer.insertWidget(0, button('删除', callback=lambda: self.delete_media(page, model)))
        dialog.footer.addWidget(button('替换文件', callback=replace))
        dialog.footer.addWidget(button('打开原文件', 'primary', lambda: self.open_asset(model)))
        self.show_modal(dialog)

    @property
    def image_client(self):
        if self._image_client is None:
            try:
                from .volcengine_images import ImageClient
            except ImportError:
                from volcengine_images import ImageClient
            self._image_client=ImageClient(self,allow_loopback_http=self.test_mode)
        return self._image_client

    @property
    def text_ai_client(self):
        if self._text_ai_client is None:
            try:
                from .openai_text import TextClient
            except ImportError:
                from openai_text import TextClient
            self._text_ai_client=TextClient(self,allow_loopback_http=self.test_mode)
        return self._text_ai_client

    def page_text_for_ai(self, category_id, page_id):
        """Page text for prompt assistance: bound 文字.txt first, then text cards."""
        if not category_id or not page_id:
            return ''
        try:
            if self.store.binding:
                directory = self.store.page_directory(category_id, page_id, create=False)
                path = directory / '文字.txt'
                if path.is_file() and not path.is_symlink():
                    with path.open('rb') as stream:
                        raw = stream.read(256 * 1024 + 1)
                    if len(raw) <= 256 * 1024:
                        text = raw.decode('utf-8-sig', errors='replace')
                        if text.strip():
                            return text
        except Exception:
            pass
        for category in self.state['categories']:
            if category.get('id') == category_id:
                for page in category.get('pages', []):
                    if page.get('id') == page_id:
                        return '\n\n'.join(card.get('text', '') for card in page.get('text', []))
        return ''

    def open_ai_text_image(self):
        if self._importing or self._maintenance_pending or (self._job and self._job_kind != 'sync'):
            return self.notify('请稍候。')
        if not self.save_now():
            return
        try:
            from .ai_widgets import AIImageDialog
        except ImportError:
            from ai_widgets import AIImageDialog
        category, page = self.current_category(), self.current_page()
        target = {'category_id': category['id'], 'page_id': page['id'], 'media_id': None}
        dialog = AIImageDialog(self, target, b'', self.settings_store, self.image_client,
                               text_client=self.text_ai_client, initial_mode='text2img')
        self._ai_previews.append(dialog)
        def closed(_):
            if dialog in self._ai_previews:
                self._ai_previews.remove(dialog)
        dialog.finished.connect(closed)
        dialog.settings_requested.connect(self.show_settings)
        dialog.save_requested.connect(
            lambda action, image, captured: self._commit_ai_generation(dialog, action, image, captured))
        return self.show_modal(dialog)

    def _commit_ai_generation(self, dialog, action, image, captured):
        if not dialog.session_active:
            return
        if self._maintenance_pending or self._importing or (self._job and self._job_kind != 'sync'):
            return dialog.save_failed('正在处理文件，请稍候。')
        if not self.save_now():
            return dialog.save_failed('保存失败，原图已保留。')
        try:
            metadata = {'mime_type': image.mime_type, 'extension': image.extension,
                        'width': image.width, 'height': image.height}
            if action == 'create':
                result = self.store.create_generated(captured['category_id'], captured['page_id'],
                                                     image.data, metadata)
            else:
                result = self.store.apply_generated(captured, image.data, metadata, action)
            self.state = deepcopy(result['state'])
            self._last_saved_hash = self._state_hash()
            self._storage_epoch = getattr(self.store, 'storage_epoch', self._storage_epoch)
            self.render()
            if self.store.binding:
                self.sync_timer.start(700)
            dialog.commit_succeeded()
        except Exception as exc:
            dialog.save_failed('未保存：'+str(exc))

    def active_ai_preview(self):
        return next((dialog for dialog in reversed(self._ai_previews) if dialog.session_active),None)

    def preview_image(self,page,model):
        if self._importing or self._maintenance_pending or (self._job and self._job_kind!='sync'):
            return self.notify('请稍候。')
        if not self.save_now():
            return
        try:
            from .ai_widgets import AIImageDialog
        except ImportError:
            from ai_widgets import AIImageDialog
        lease=None
        try:
            category=next(c for c in self.state['categories'] if any(p['id']==page['id'] for p in c['pages']))
            target=self.store.capture_target(category['id'],page['id'],model['id'])
            lease=self.store.pin_asset(model['id'])
            # Bounded reads avoid loading arbitrary multi-gigabyte files as an image.
            with lease.path.open('rb') as source:
                raw=source.read(64*1024*1024+1)
            if len(raw)>64*1024*1024:
                raise ValueError('图片过大，请使用“打开原文件”。')
            dialog=AIImageDialog(self,target,raw,self.settings_store,self.image_client,
                                 text_client=self.text_ai_client)
            if hasattr(dialog, 'set_image_name'):
                dialog.set_image_name(model.get('name', ''))
        except Exception as exc:
            if lease:
                lease.release()
            self.notify('无法预览图片：'+str(exc),True)
            return
        self._ai_previews.append(dialog)
        def closed(_):
            lease.release()
            if dialog in self._ai_previews:
                self._ai_previews.remove(dialog)
        dialog.finished.connect(closed)
        dialog.settings_requested.connect(self.show_settings)
        dialog.save_requested.connect(
            lambda action, image, captured: self._commit_ai_generation(dialog, action, image, captured))
        def replace():
            files,_=QtWidgets.QFileDialog.getOpenFileNames(dialog,'替换素材','','所有文件 (*)')
            if not files or self._maintenance_pending or self._importing:
                return
            chosen=Path(files[0])
            kind_type=mimetypes.guess_type(str(chosen))[0] or 'application/octet-stream'
            current=next((m for c in self.state['categories'] for p in c['pages'] for m in p['media'] if m['id']==model['id']),None)
            if current is None:
                return dialog.save_failed('原图片已删除。')
            original=deepcopy(current)
            current.update(name=chosen.name,ext=asset_extension(chosen.name,kind_type),type=kind_type,size=chosen.stat().st_size,
                           kind='image' if kind_type.startswith('image/') else 'video' if kind_type.startswith('video/') else 'document')
            if self.save_now({current['id']:chosen}):
                dialog.accept()
                self.render_cards()
            else:
                current.clear();current.update(original)
        def remove_source():
            if self._maintenance_pending or self._importing:
                return dialog.save_failed('正在处理文件，请稍候。')
            for category in self.state['categories']:
                for current_page in category['pages']:
                    if current_page['id']==target['page_id']:
                        current=next((item for item in current_page['media'] if item['id']==target['media_id']),None)
                        if current is not None:
                            return self.delete_media(current_page,current)
            dialog.save_failed('原图片已删除。')
        dialog.footer.insertWidget(0,button('删除',callback=remove_source))
        dialog.footer.addWidget(button('替换文件',callback=replace))
        dialog.footer.addWidget(button('打开原文件',callback=lambda:self.open_asset(model)))
        return self.show_modal(dialog)

    def apply_settings(self):
        values=self.settings_store.snapshot()
        desired=values['always_on_top']
        current=bool(self.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint)
        if current!=desired:
            visible=self.isVisible()
            self.setWindowFlag(QtCore.Qt.WindowType.WindowStaysOnTopHint,desired)
            if visible:
                if not self.test_mode:
                    windows.configure_window(int(self.winId()),HERE/'app.pyw',self.store.data_dir,HERE/'app.ico')
                self.show()
        for preview in list(self._ai_previews):
            if preview.session_active:
                preview.reload_settings(preserve_session=True)

    def export_default(self,name):
        directory=self.settings_store.snapshot()['export_directory']
        return str(Path(directory)/name) if directory else name

    def _with_description(self,callback=None,message=None,destination=None):
        if self._maintenance_pending or self._importing or (self._job and self._job_kind!='sync'):
            return self.notify('请稍候。')
        if not self.save_now():
            return
        values=self.settings_store.snapshot()
        options={'include_absolute_paths':values['description_include_absolute_paths'],'group_by_category':values['description_grouped']}
        epoch=self._storage_epoch
        def ready():
            if self._closing:
                return
            if epoch!=self._storage_epoch or self._maintenance_pending or self._importing:
                self.copy_button.setEnabled(True)
                return
            # QThread.result is delivered before QThread.finished. Its final
            # callback must not start a new file Job until the sync Job releases.
            if self._job:
                QtCore.QTimer.singleShot(10,ready)
                return
            if self.store.binding and self._synced_revision!=self.store.revision:
                self.start_sync(ready)
                return
            revision=self.store.revision
            def produced(result):
                self.copy_button.setEnabled(True)
                # Export validates its snapshot under Storage's publication
                # lock. Later edits do not turn that committed export into a
                # failure. Clipboard publication still needs the UI-side guard.
                if destination is None and (epoch!=self._storage_epoch or revision!=self.store.revision):
                    self.notify('草稿已变化，请重试。')
                    return False
                if callback:
                    callback(result)
            work=(lambda:self.store.export_description(destination,**options,expected_revision=revision,expected_epoch=epoch)) if destination else (lambda:self.store.description_text(**options))
            self.run_file_job(work,message,produced)
        if self.store.binding:
            self.copy_button.setEnabled(False)
            self.start_sync(ready)
        else:
            ready()

    def restore_backup(self):
        if self._maintenance_pending or self._importing:
            return self.notify('请稍候。')
        filename,_=QtWidgets.QFileDialog.getOpenFileName(self,'导入恢复备份',self.settings_store.snapshot()['export_directory'],'ZIP 文件 (*.zip)')
        if not filename:
            return
        def restore():
            self._begin_maintenance(lambda revision:self.store.restore_backup(Path(filename),expected_revision=revision),'已恢复备份。')
        return self.confirm('恢复这个备份？','将替换当前草稿并更新当前保存目录。恢复前会自动备份。',restore,'恢复备份')

    def cleanup_storage(self):
        if self._job or self._maintenance_pending or self._importing or any(p.busy for p in self._ai_previews):
            return self.notify('请先结束当前任务。')
        if not self.save_now():
            return
        def proposed(plan):
            count=plan.get('count',0)
            if not count:
                return self.notify('没有可清理的文件。')
            size=plan.get('bytes',0)/1024/1024
            def clean():
                self._begin_maintenance(lambda revision:self.store.cleanup_orphans(expected_revision=plan['revision']),'清理完成。')
            self.confirm('清理这些文件？',f'将清理 {count} 个孤儿文件或缓存，约 {size:.1f} MB。有效素材和备份保留。',clean,'清理')
        self.run_file_job(self.store.cleanup_preview,'已完成空间检查。',proposed)

    def _begin_maintenance(self,work,message):
        if self._maintenance_pending or self._importing or (self._job and self._job_kind!='sync'):
            return self.notify('请稍候。')
        if any(p.busy for p in self._ai_previews):
            return self.notify('请先结束图片生成。')
        if not self.save_now():
            return
        self._maintenance_pending=True
        self.save_timer.stop()
        self.sync_timer.stop()
        self._after_sync.clear()
        self._sync_again=False
        self.page_stack.setEnabled(False)
        def begin():
            if self._job:
                QtCore.QTimer.singleShot(25,begin)
                return
            self._importing=True
            revision=self.store.revision
            self.run_file_job(lambda:work(revision),message)
        begin()

    def _video_preview(self, dialog, path):
        stage = QVideoWidget()
        stage.setMinimumSize(250, min(400, self.height()-270))
        dialog.content.addWidget(stage)
        player = QMediaPlayer(dialog)
        audio = QAudioOutput(dialog)
        if self.test_mode:
            audio.setVolume(0)
        player.setAudioOutput(audio)
        player.setVideoOutput(stage)
        controls = QtWidgets.QHBoxLayout()
        toggle = button('暂停')
        toggle.clicked.connect(lambda: player.pause() if player.playbackState() == QMediaPlayer.PlaybackState.PlayingState else player.play())
        player.playbackStateChanged.connect(lambda state: toggle.setText('暂停' if state == QMediaPlayer.PlaybackState.PlayingState else '播放'))
        slider = FeedbackSlider(QtCore.Qt.Orientation.Horizontal)
        slider.setRange(0, 0)
        player.durationChanged.connect(lambda duration: slider.setRange(0, int(duration)))
        player.positionChanged.connect(lambda position: slider.setValue(int(position)) if not slider.isSliderDown() else None)
        slider.sliderMoved.connect(player.setPosition)
        player.errorOccurred.connect(lambda _, message: self.notify('视频无法播放：'+message, True))
        controls.addWidget(toggle)
        controls.addWidget(slider, 1)
        dialog.content.addLayout(controls)
        dialog.player = player
        dialog.video = stage
        def stop(_):
            player.stop()
            player.setSource(QtCore.QUrl())
        dialog.finished.connect(stop)
        player.setSource(QtCore.QUrl.fromLocalFile(str(path)))
        player.play()

    def open_asset(self, model):
        try:
            path = self.store.materialize_asset(model)
            if not self.test_mode:
                QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))
            return path
        except Exception as exc:
            self.notify('无法打开文件：'+str(exc), True)

    def update_binding(self):
        dialog=self._settings_dialog
        if dialog is not None and getattr(dialog,'_alive',False):
            dialog.refresh_binding()

    def folder_settings(self):
        return self.show_settings('storage')

    def set_storage_directory(self,path,done=None):
        if self._job or self._maintenance_pending or self._importing:
            return self.notify('请稍候。')
        if not self.save_now():
            return
        path=Path(path)
        def bind(expected):
            if self._job or self._maintenance_pending:
                return self.notify('请稍候。')
            try:
                self.store.bind(path,expected_root_id=expected)
                self._synced_revision=-1
                self.update_binding()
                if done:
                    done()
                self.start_sync()
            except Exception as exc:
                self.notify('无法绑定目录：'+str(exc),True)
        try:
            current=self.store.binding
            same=current and Path(current['path']).resolve()==path.resolve()
            manifest_path=path/'草稿箱文件'/'草稿箱目录.json'
            if not same and manifest_path.is_file() and self.store.revision>0:
                if manifest_path.stat().st_size>64*1024*1024:
                    raise ValueError('目录清单过大')
                manifest=json.loads(manifest_path.read_text(encoding='utf-8-sig'))
                root_id=manifest.get('rootId')
                if manifest.get('format')!='draftbox-files-v1' or not isinstance(root_id,str) or not re.fullmatch(r'[a-zA-Z0-9-]{8,80}',root_id):
                    raise ValueError('目录清单无效')
                self.confirm('使用这个保存目录？','目录中已有草稿，将使用当前草稿箱内容更新。',lambda:bind(root_id),'使用此目录')
            else:
                bind(current.get('rootId') if same else None)
        except Exception as exc:
            self.notify('无法绑定目录：'+str(exc),True)

    def clear_storage_directory(self,done=None):
        if self._job or self._maintenance_pending or self._importing:
            return self.notify('请稍候。')
        try:
            self.store.unbind()
            self.update_binding()
            self._synced_revision=self.store.revision
            self._after_sync.clear()
            if done:
                done()
            self.notify('已解除绑定，目录文件保留。')
        except Exception as exc:
            self.notify('无法解除绑定：'+str(exc),True)

    def open_current_folder(self):
        if not self.store.binding:
            self.folder_settings()
            return
        if not self.save_now():
            return
        try:
            path = self.store.page_directory(self.current_category()['id'], self.current_page()['id'])
            if not self.test_mode:
                windows.open_folder(path)
            return path
        except Exception as exc:
            self.notify('无法打开文件夹：'+str(exc), True)

    def copy_index(self):
        def copy(text):
            QtWidgets.QApplication.clipboard().setText(text)
        self._with_description(copy,'已复制说明文档。')

    def copy_current_folder(self):
        if not self.store.binding:
            return self.folder_settings()
        if not self.save_now():
            return
        try:
            path = self.store.page_directory(self.current_category()['id'], self.current_page()['id'])
            QtWidgets.QApplication.clipboard().setText(str(path))
            self.notify('已复制文件夹路径。')
            return path
        except Exception as exc:
            self.notify('无法复制路径：'+str(exc), True)

    def show_settings(self,section='storage'):
        if not isinstance(section,str):
            section='storage'
        if self._settings_dialog is not None and getattr(self._settings_dialog,'_alive',False):
            dialog=self._settings_dialog
            if section in dialog.navigation:
                dialog.select_section(tuple(dialog.navigation).index(section))
            if getattr(dialog, 'full_page', False):
                self.page_stack.setCurrentWidget(dialog)
            else:
                dialog.raise_()
            return dialog
        try:
            from .settings_dialog import SettingsDialog
        except ImportError:
            from settings_dialog import SettingsDialog
        dialog=SettingsDialog(self,section)
        self._settings_dialog=dialog
        def closed(_):
            if self._settings_dialog is dialog:
                self._settings_dialog=None
        dialog.finished.connect(closed)
        return self.show_modal(dialog)

    def export_backup(self):
        if self._maintenance_pending or self._importing:
            return self.notify('请稍候。')
        if not self.save_now():
            return
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(self, '导出备份', self.export_default('草稿箱-'+datetime.now().strftime('%Y-%m-%d')+'.zip'), 'ZIP 文件 (*.zip)')
        if not filename:
            return
        self.run_file_job(lambda: self.store.export_backup(Path(filename)), '已导出备份。')

    def export_index(self):
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(self, '导出说明文档', self.export_default('草稿箱说明.md'), 'Markdown 文件 (*.md)')
        if filename:
            self._with_description(message='已导出说明文档。',destination=Path(filename))

    def import_package(self):
        if self._job or self._importing:
            return self.notify('请稍候。')
        if self._state_hash() != self._last_saved_hash or self.store.revision != 0:
            return self.notify('当前草稿箱已有内容，未执行导入。')
        filename, _ = QtWidgets.QFileDialog.getOpenFileName(self, '导入迁移包', '', 'ZIP 文件 (*.zip)')
        if filename:
            self._importing = True
            self.save_timer.stop()
            self.sync_timer.stop()
            self.page_stack.setEnabled(False)
            def complete(_):
                self.state = deepcopy(self.store.state)
                self._last_saved_hash = self._state_hash()
                self.render()
            self.run_file_job(lambda: self.store.import_package(Path(filename)), '已导入草稿。', complete)

    def run_file_job(self, work, message, done=None):
        if self._job:
            return self.notify('请稍候。')
        self._job_kind = 'file'
        job = Job(work)
        self._job = job
        def completed(result):
            accepted=done(result) if done else None
            if message and accepted is not False:
                self.notify(message)
        job.result.connect(completed)
        def failed(reason):
            self.copy_button.setEnabled(True)
            self.notify('操作失败：'+reason,True)
        job.failure.connect(failed)
        job.finished.connect(self._job_finished)
        self.notify('正在处理…')
        job.start()

    def closeEvent(self, event):
        self._closing = True
        self.sync_timer.stop()
        if self._maintenance_pending:
            event.ignore()
            self.notify('正在处理文件…')
            return
        if self._importing:
            event.ignore()
            self.notify('正在导入…')
            return
        if self._refreshing:
            event.ignore()
            self.notify('正在刷新素材…')
            return
        if not self.save_now():
            self._closing = False
            event.ignore()
            return
        self.sync_timer.stop()
        if self._job:
            event.ignore()
            self.notify('正在保存…')
            return
        if self.store.binding and self._synced_revision != self.store.revision and not self._closing_sync_failed:
            self.start_sync()
            event.ignore()
            self.notify('正在保存…')
            return
        self.thumbnails.stop()
        self.image_thumbs.shutdown()
        for dialog in list(self._dialogs):
            dialog.reject()
        if self._image_client is not None:
            self._image_client.shutdown()
        if self._text_ai_client is not None:
            self._text_ai_client.shutdown()
        event.accept()
