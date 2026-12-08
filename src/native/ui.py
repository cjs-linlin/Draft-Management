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
    from .ui_controls import COMBO_STYLE
    from . import windows_integration as windows
except ImportError:
    from storage import Storage
    from app_settings import AppSettings
    from ui_controls import COMBO_STYLE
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


STYLE = '''
QWidget {font-family:"Microsoft YaHei";font-size:13px;color:#1d2c43;}
QMainWindow,QWidget#main {background:#eef1f6;}
QWidget#sidebar {background:#f8f9fc;border-right:1px solid #e0e5ed;}
QPushButton {background:white;border:1px solid #dce3ed;border-radius:9px;padding:7px 12px;min-height:20px;}
QPushButton:hover {background:#e8eef8;border-color:#b8c8de;}
QPushButton:disabled {color:#a5afbe;background:#edf0f5;border-color:transparent;}
QPushButton#primary {background:#225287;color:white;border-color:#225287;}
QPushButton#primary:hover {background:#1b4474;}
QPushButton#danger {background:#bd4949;color:white;border-color:#bd4949;}
QPushButton#selected {background:#e6eefc;color:#28588d;border-color:#81a7d9;}
QPushButton#tab {color:#718198;}
QPushButton#iconButton {background:transparent;border:0;border-radius:6px;padding:2px;min-height:0;}
QPushButton#iconButton:hover {background:#e8edf4;}
QFrame#categoryRow {border:0;border-radius:9px;background:transparent;}
QFrame#categoryActive {border:0;border-radius:9px;background:#e5ecf8;}
QPushButton#categoryName {text-align:left;background:transparent;border:0;padding:10px 8px;}
QFrame#categoryActive QPushButton#categoryName {color:#234775;font-weight:600;border-left:3px solid #28588d;border-radius:0;}
QPushButton#newCategory {text-align:left;background:transparent;border:0;color:#718198;}
QFrame#workspace {background:#f7f9fc;border:1px solid #e0e5ee;border-radius:15px;}
QScrollArea {border:0;background:transparent;}
QWidget#canvas {background:transparent;}
QLabel#heading {font-size:19px;font-weight:700;color:#1d2d44;}
QPushButton#minor {border:0;background:transparent;color:#547398;padding:3px;}
QFrame#textCard,QFrame#mediaCard {border:1px solid #d5ddea;border-radius:10px;background:white;}
QFrame#textEmpty {border:1px dashed #b7c6de;border-radius:10px;background:#edf2fb;}
QTextEdit#cardEditor {border:0;background:transparent;padding:0;color:#26364c;selection-background-color:#bed3f0;}
QTextEdit#cardEditor:focus {border:0;}
QPushButton#paste {background:#edf2fb;border:1px dashed #b7c6de;border-radius:10px;color:#607b9e;}
QPushButton#inlinePaste {font-size:12px;padding:3px 5px;min-height:16px;border-radius:5px;color:#718198;}
QPushButton#preview {background:#e9eef5;border:0;border-radius:9px 9px 0 0;padding:0;min-height:0;}
QWidget#assetFooter {background:#f1f4f9;border:0;border-top:1px solid #e0e6ef;border-radius:0 0 9px 9px;}
QLineEdit#assetName {background:transparent;border:1px solid transparent;border-radius:4px;padding:3px 2px;font-size:12px;color:#334761;}
QLineEdit#assetName:focus {background:white;border-color:#a9bdd8;}
QLineEdit#field {background:#f7f9fc;border:1px solid #dbe3ee;border-radius:8px;padding:9px;}
QLineEdit#field:focus {background:white;border-color:#8da9cd;}
QFrame#modalPanel {background:white;border:1px solid #dce3ed;border-radius:15px;}
QLabel#modalTitle {font-size:18px;font-weight:700;}
QLabel#format {background:rgba(53,71,99,210);color:white;border:1px solid rgba(255,255,255,110);border-radius:4px;font-size:10px;padding:3px 5px;}
QWidget#categoriesCanvas,QWidget#tabsCanvas {background:transparent;}
QLabel#toast {background:#354763;color:white;border-radius:9px;padding:12px 18px;}
QLabel#errorToast {background:#9c4141;color:white;border-radius:9px;padding:12px 18px;}
QMenu {background:white;border:1px solid #dce3ed;border-radius:8px;padding:5px;}
QMenu::item {padding:9px 16px;border-radius:5px;}
QMenu::item:selected {background:#e8eef8;}
QSlider::groove:horizontal {height:4px;background:#d5deeb;border-radius:2px;}
QSlider::handle:horizontal {width:12px;margin:-4px 0;background:#28588d;border-radius:6px;}
'''
STYLE += COMBO_STYLE


def button(text='', name='', callback=None, glyph=None):
    value = QtWidgets.QPushButton(text)
    if name:
        value.setObjectName(name)
    if glyph:
        value.setIcon(icon(glyph))
        value.setIconSize(QtCore.QSize(18, 18))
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


class Modal(QtWidgets.QDialog):
    """Parent-sized custom overlay; Escape and backdrop close it."""
    def __init__(self, owner, title, width=460):
        super().__init__(owner, QtCore.Qt.WindowType.Dialog | QtCore.Qt.WindowType.FramelessWindowHint)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.setObjectName('overlay')
        self.panel = QtWidgets.QFrame(objectName='modalPanel')
        self.panel.setMaximumWidth(width)
        self.panel.setMinimumWidth(min(width, max(240, owner.width() - 48)))
        self.panel_layout = QtWidgets.QVBoxLayout(self.panel)
        self.panel_layout.setContentsMargins(22, 19, 22, 19)
        self.panel_layout.setSpacing(16)
        heading = QtWidgets.QHBoxLayout()
        self.title = QtWidgets.QLabel(title, objectName='modalTitle')
        heading.addWidget(self.title, 1)
        heading.addWidget(icon_button('close', '关闭', self.reject))
        self.panel_layout.addLayout(heading)
        self.content = QtWidgets.QVBoxLayout()
        self.content.setSpacing(12)
        self.panel_layout.addLayout(self.content)
        self.footer = QtWidgets.QHBoxLayout()
        self.footer.addStretch()
        self.panel_layout.addLayout(self.footer)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch()
        layout.addWidget(self.panel, alignment=QtCore.Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()

    def showEvent(self, event):
        owner = self.parentWidget()
        self.setGeometry(QtCore.QRect(owner.mapToGlobal(QtCore.QPoint(0, 0)), owner.size()))
        super().showEvent(event)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor(24, 42, 70, 102))

    def mousePressEvent(self, event):
        if not self.panel.geometry().contains(event.position().toPoint()):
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

    def insertFromMimeData(self, source):
        if source.hasUrls() or source.hasImage():
            self.owner.paste_media(source)
        else:
            super().insertFromMimeData(source)


class TextCard(QtWidgets.QFrame):
    def __init__(self, owner, page, model=None):
        super().__init__()
        self.owner, self.page, self.model = owner, page, model
        self.setObjectName('textCard' if model else 'textEmpty')
        self.setMinimumWidth(0)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(3)
        self.editor = CardEditor(owner)
        self.editor.setPlaceholderText('直接输入或粘贴文字…')
        self.editor.setAccessibleName('编辑文字卡片' if model else '输入新文字')
        self.editor.setPlainText(model.get('text', '') if model else '')
        layout.addWidget(self.editor, 1)
        self.actions = QtWidgets.QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.addStretch()
        layout.addLayout(self.actions)
        self.action = None
        self.update_action()
        self.editor.textChanged.connect(self.changed)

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
        else:
            self.model['text'] = value
        self.owner.schedule_save()


class PreviewButton(QtWidgets.QPushButton):
    def __init__(self, callback):
        super().__init__()
        self.setObjectName('preview')
        self.clicked.connect(callback)
        self.image = QtGui.QPixmap()
        self.kind = 'document'

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        if not self.image.isNull():
            scaled = self.image.scaled(self.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatioByExpanding, QtCore.Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap((self.width()-scaled.width())//2, (self.height()-scaled.height())//2, scaled)
        if self.kind == 'video':
            rect = QtCore.QRect((self.width()-40)//2, (self.height()-30)//2, 40, 30)
            painter.setBrush(QtGui.QColor(30, 45, 65, 185))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 7, 7)
            icon('play').paint(painter, QtCore.QRect(rect.center().x()-8, rect.center().y()-8, 16, 16))
        elif self.image.isNull():
            file_icon = self.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_FileIcon)
            file_icon.paint(painter, QtCore.QRect((self.width()-28)//2, (self.height()-34)//2, 28, 34))


class MediaCard(QtWidgets.QFrame):
    def __init__(self, owner, page, model):
        super().__init__()
        self.owner, self.page, self.model = owner, page, model
        self.setObjectName('mediaCard')
        self.setMinimumWidth(0)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        self.preview = PreviewButton(lambda: owner.preview_media(page, model))
        self.preview.setAccessibleName('预览 ' + model.get('title', model.get('name', '素材')))
        self.preview.kind = model['kind']
        self.preview.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Expanding)
        layout.addWidget(self.preview, 1)
        self.badge = QtWidgets.QLabel(str(model.get('ext', '')).upper(), self.preview, objectName='format')
        self.badge.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        footer = QtWidgets.QWidget(objectName='assetFooter')
        footer.setFixedHeight(32)
        line = QtWidgets.QHBoxLayout(footer)
        line.setContentsMargins(4, 2, 3, 2)
        line.setSpacing(0)
        self.name = QtWidgets.QLineEdit(model.get('title') or Path(model['name']).stem, objectName='assetName')
        self.name.setMinimumWidth(0)
        self.name.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
        self.name.setToolTip('修改文件名称')
        self.name.setAccessibleName('修改名称 ' + self.name.text())
        self.name.editingFinished.connect(self.rename)
        line.addWidget(self.name, 1)
        self.edit = icon_button('edit', '重命名素材', self.edit_name)
        self.delete = icon_button('trash', '删除素材 ' + self.name.text(), lambda: owner.delete_media(page, model))
        self.edit.setFixedSize(19, 23)
        self.delete.setFixedSize(19, 23)
        line.addWidget(self.edit)
        line.addWidget(self.delete)
        layout.addWidget(footer)
        path = owner.store.asset_path(model['id'])
        if model['kind'] == 'image':
            reader = QtGui.QImageReader(str(path))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(700, 700, QtCore.Qt.AspectRatioMode.KeepAspectRatio))
            image = reader.read()
            if not image.isNull():
                self.preview.image = QtGui.QPixmap.fromImage(image)
        elif model['kind'] == 'video':
            reference = weakref.ref(self)
            def thumbnail(image):
                card = reference()
                if card is not None and image is not None:
                    try:
                        card.preview.image = QtGui.QPixmap.fromImage(image)
                        card.preview.update()
                    except RuntimeError:
                        pass
            owner.thumbnails.request(path, thumbnail)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.badge.adjustSize()
        self.badge.move(max(3, self.preview.width()-self.badge.width()-6), 6)
        self.edit.setVisible(self.width() >= 100)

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
        self._ready_layout = False
        self.text_cards = []
        self.media_cards = []
        self.setWindowTitle('草稿箱')
        self.setWindowIcon(QtGui.QIcon(str(HERE / 'app.ico')))
        if self.windowIcon().isNull():
            self.setWindowIcon(QtGui.QIcon(str(HERE.parent / 'app.ico')))
        self.resize(1280, 820)
        self.setMinimumSize(540, 460)
        self.setStyleSheet(STYLE)
        self.setAcceptDrops(True)
        self.thumbnails = Thumbnailer(self)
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
        self._ready_layout = True
        self.render()
        self.apply_settings()
        if self.store.binding:
            self.sync_timer.start(750)

    def _build(self):
        root = QtWidgets.QWidget(objectName='main')
        self.setCentralWidget(root)
        outer = QtWidgets.QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.sidebar = QtWidgets.QWidget(objectName='sidebar')
        self.sidebar.setFixedWidth(190)
        side = QtWidgets.QVBoxLayout(self.sidebar)
        side.setContentsMargins(14, 24, 14, 17)
        side.setSpacing(6)
        self.category_scroll = QtWidgets.QScrollArea()
        self.category_scroll.setWidgetResizable(True)
        self.category_scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.category_scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        category_canvas = QtWidgets.QWidget(objectName='categoriesCanvas')
        self.categories_layout = QtWidgets.QVBoxLayout(category_canvas)
        self.categories_layout.setContentsMargins(0, 0, 0, 0)
        self.categories_layout.setSpacing(5)
        self.categories_layout.addStretch()
        self.category_scroll.setWidget(category_canvas)
        category_canvas.setAutoFillBackground(False)
        side.addWidget(self.category_scroll, 1)
        new_category = button('新建', 'newCategory', self.new_category, 'plus')
        new_category.setAccessibleName('新建分类')
        side.addWidget(new_category)
        side.addStretch(4)
        self.settings_button = icon_button('settings', '设置', self.show_settings)
        self.settings_button.setFixedSize(36, 36)
        self.settings_button.setStyleSheet('background:white;border:1px solid #dce3ed;border-radius:9px;')
        side.addWidget(self.settings_button, alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        outer.addWidget(self.sidebar)
        main = QtWidgets.QVBoxLayout()
        main.setContentsMargins(20, 14, 20, 20)
        main.setSpacing(14)
        self.main_layout = main
        self.toolbar = QtWidgets.QWidget()
        self.toolbar_layout = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.Direction.LeftToRight, self.toolbar)
        self.toolbar_layout.setContentsMargins(0, 0, 0, 0)
        self.toolbar_layout.setSpacing(9)
        self.tabs_scroll = QtWidgets.QScrollArea()
        self.tabs_scroll.setWidgetResizable(True)
        self.tabs_scroll.setFixedHeight(40)
        self.tabs_scroll.setMinimumWidth(0)
        self.tabs_scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self.tabs_scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.tabs_canvas = QtWidgets.QWidget(objectName='tabsCanvas')
        self.tabs_layout = QtWidgets.QHBoxLayout(self.tabs_canvas)
        self.tabs_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs_layout.setSpacing(6)
        self.tabs_scroll.setWidget(self.tabs_canvas)
        self.tabs_canvas.setAutoFillBackground(False)
        self.toolbar_layout.addWidget(self.tabs_scroll, 1)
        self.actions = QtWidgets.QWidget()
        self.actions_layout = QtWidgets.QGridLayout(self.actions)
        self.actions_layout.setContentsMargins(0, 0, 0, 0)
        self.actions_layout.setSpacing(7)
        self.open_button = button('打开文件夹', callback=self.open_current_folder, glyph='open-folder')
        self.copy_folder_button = button('复制文件夹路径', callback=self.copy_current_folder)
        self.copy_button = button('复制说明文档', 'primary', self.copy_index)
        self.toolbar_layout.addWidget(self.actions)
        main.addWidget(self.toolbar)
        frame = QtWidgets.QFrame(objectName='workspace')
        inside = QtWidgets.QVBoxLayout(frame)
        inside.setContentsMargins(1, 1, 1, 1)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self._layout_viewport = self.scroll.viewport()
        self._layout_viewport.installEventFilter(self)
        self.canvas = QtWidgets.QWidget(objectName='canvas')
        self.canvas.setMinimumWidth(0)
        self.grid = QtWidgets.QGridLayout(self.canvas)
        self.grid.setContentsMargins(20, 24, 20, 24)
        self.grid.setSpacing(12)
        self.grid.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        self.text_heading = QtWidgets.QLabel('文字', objectName='heading')
        self.media_heading = QtWidgets.QWidget()
        media_title_line = QtWidgets.QHBoxLayout(self.media_heading)
        media_title_line.setContentsMargins(0, 0, 0, 0)
        media_title_line.addWidget(QtWidgets.QLabel('图片 / 视频 / 文档', objectName='heading'), 1)
        self.upload_button = button('选择文件', 'minor', self.choose_files)
        media_title_line.addWidget(self.upload_button)
        self.media_paste = button('＋\n点击粘贴', 'paste', self.paste_media)
        self.media_paste.setAccessibleName('粘贴图片、视频或文档')
        self.scroll.setWidget(self.canvas)
        inside.addWidget(self.scroll)
        main.addWidget(frame, 1)
        outer.addLayout(main, 1)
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
            self.centralWidget().setEnabled(True)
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
            row = QtWidgets.QFrame(objectName='categoryActive' if category['id'] == self.state['activeCategory'] else 'categoryRow')
            line = QtWidgets.QHBoxLayout(row)
            line.setContentsMargins(0, 0, 4, 0)
            line.setSpacing(0)
            name = button(category['name'], 'categoryName', lambda _=False, c=category: self.select_category(c['id']))
            name.setMinimumWidth(0)
            name.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
            name.setToolTip(category['name'])
            line.addWidget(name, 1)
            edit = icon_button('edit', '编辑 ' + category['name'], lambda _=False, c=category, r=row: self.edit_category(c, r))
            delete = icon_button('trash', '删除 ' + category['name'], lambda _=False, c=category: self.delete_category(c))
            line.addWidget(edit)
            line.addWidget(delete)
            self.categories_layout.addWidget(row)
        self.categories_layout.addStretch()

    def select_category(self, category_id):
        self.save_now()
        self.state['activeCategory'] = category_id
        self.save_now()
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
        def finished(_):
            if dialog in self._dialogs:
                self._dialogs.remove(dialog)
            dialog.deleteLater()
        dialog.finished.connect(finished)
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
            tab.setFixedSize(35, 36)
            tab.setAccessibleName('第 '+str(i+1)+' 页')
            tab.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            tab.customContextMenuRequested.connect(lambda point, p=page, t=tab: self.page_menu(p, t.mapToGlobal(point)))
            self.tabs_layout.addWidget(tab)
        add = button(name='tab', callback=self.new_page, glyph='plus')
        add.setAccessibleName('新增页面')
        add.setFixedSize(35, 36)
        self.tabs_layout.addWidget(add)
        remove = button(name='tab', callback=lambda: self.delete_page(self.current_page()), glyph='minus')
        remove.setAccessibleName('删除当前页')
        remove.setFixedSize(35, 36)
        remove.setEnabled(len(category['pages']) > 1)
        self.tabs_layout.addWidget(remove)
        self.tabs_layout.addStretch()

    def page_menu(self, page, position):
        menu = QtWidgets.QMenu(self)
        action = menu.addAction('删除此页')
        action.setEnabled(len(self.current_category()['pages']) > 1)
        action.triggered.connect(lambda: self.delete_page(page))
        menu.popup(position)

    def select_page(self, page_id):
        self.save_now()
        self.current_category()['activePage'] = page_id
        self.save_now()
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
        for card in self.text_cards + self.media_cards:
            self.grid.removeWidget(card)
            card.deleteLater()
        page = self.current_page()
        self.text_cards = [TextCard(self, page, item) for item in page['text']]
        self.text_cards.append(TextCard(self, page))
        self.media_cards = [MediaCard(self, page, item) for item in page['media']]
        self.reflow()

    def append_empty_text(self):
        self.text_cards.append(TextCard(self, self.current_page()))
        self.reflow()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._ready_layout:
            self.layout_timer.start(0)
        if hasattr(self, 'toast') and self.toast.isVisible():
            self.toast.move((self.width()-self.toast.width())//2, 24)

    def showEvent(self, event):
        super().showEvent(event)
        if self._ready_layout:
            self.layout_timer.start(0)

    def reflow(self):
        if not self._ready_layout:
            return
        self.layout_timer.stop()
        width = self.width()
        self.sidebar.setFixedWidth(122 if width < 620 else 142 if width < 850 else 190)
        vertical_toolbar = width < 1000
        self.toolbar_layout.setDirection(QtWidgets.QBoxLayout.Direction.TopToBottom if vertical_toolbar else QtWidgets.QBoxLayout.Direction.LeftToRight)
        for control in (self.open_button, self.copy_folder_button, self.copy_button):
            self.actions_layout.removeWidget(control)
        if width < 850:
            self.actions_layout.addWidget(self.open_button, 0, 0)
            self.actions_layout.addWidget(self.copy_folder_button, 0, 1)
            self.actions_layout.addWidget(self.copy_button, 1, 0, 1, 2)
        else:
            self.actions_layout.addWidget(self.open_button, 0, 0)
            self.actions_layout.addWidget(self.copy_folder_button, 0, 1)
            self.actions_layout.addWidget(self.copy_button, 0, 2)
        self.toolbar_layout.activate()
        self.main_layout.activate()
        available = max(240, self.scroll.viewport().width()-40)
        if width >= 1150:
            columns, text_count, media_count, stacked = 8, 2, 6, False
        elif width >= 850:
            columns, text_count, media_count, stacked = 5, 2, 3, False
        elif width >= 620:
            columns, text_count, media_count, stacked = 6, 2, 3, True
        else:
            columns, text_count, media_count, stacked = 2, 1, 2, True
        self.grid_columns = columns
        while self.grid.count():
            self.grid.takeAt(0)
        for i in range(8):
            self.grid.setColumnMinimumWidth(i, 0)
            self.grid.setColumnStretch(i, 0)
        for i in range(100):
            self.grid.setRowStretch(i, 0)
        unit = max(1, (available - 12*(columns-1))//columns)
        for i in range(columns):
            self.grid.setColumnMinimumWidth(i, unit)
        if stacked:
            text_span = columns//text_count
            media_span = columns//media_count
            self.grid.addWidget(self.text_heading, 0, 0, 1, columns)
            for i, card in enumerate(self.text_cards):
                self._place(card, 1+i//text_count, (i%text_count)*text_span, text_span, unit)
            media_start = 2+(len(self.text_cards)-1)//text_count
            self.media_heading.setFixedWidth(columns*unit+12*(columns-1))
            self.grid.addWidget(self.media_heading, media_start, 0, 1, columns)
            for i, card in enumerate(self.media_cards+[self.media_paste]):
                self._place(card, media_start+1+i//media_count, (i%media_count)*media_span, media_span, unit)
            last = media_start+2+len(self.media_cards)//media_count
        else:
            self.grid.addWidget(self.text_heading, 0, 0, 1, text_count)
            self.media_heading.setFixedWidth(media_count*unit+12*(media_count-1))
            self.grid.addWidget(self.media_heading, 0, text_count, 1, media_count)
            for i, card in enumerate(self.text_cards):
                self._place(card, 1+i//text_count, i%text_count, 1, unit)
            for i, card in enumerate(self.media_cards+[self.media_paste]):
                self._place(card, 1+i//media_count, text_count+i%media_count, 1, unit)
            last = 2+max((len(self.text_cards)-1)//text_count, len(self.media_cards)//media_count)
        self.grid.setRowStretch(last, 1)
        self.grid.activate()
        self.canvas.updateGeometry()

    def _place(self, widget, row, column, span, unit):
        card_width = unit*span+12*(span-1)
        widget.setFixedSize(card_width, max(124, round(card_width/1.12)))
        self.grid.addWidget(widget, row, column, 1, span, QtCore.Qt.AlignmentFlag.AlignTop)

    def choose_files(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, '选择文件', '', '所有文件 (*)')
        if paths:
            self.add_files([Path(p) for p in paths])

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
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.paste_media(event.mimeData())
        event.acceptProposedAction()

    def keyPressEvent(self, event):
        if event.matches(QtGui.QKeySequence.StandardKey.Paste):
            focus = QtWidgets.QApplication.focusWidget()
            if isinstance(focus, (QtWidgets.QLineEdit, QtWidgets.QTextEdit)):
                return super().keyPressEvent(event)
            mime = QtWidgets.QApplication.clipboard().mimeData()
            if mime.hasUrls() or mime.hasImage() or mime.hasHtml():
                self.paste_media(mime)
            elif mime.hasText() and mime.text().strip():
                self.text_cards[-1].editor.insertPlainText(mime.text())
            return
        super().keyPressEvent(event)

    def delete_media(self, page, model):
        def remove():
            if model in page['media']:
                page['media'].remove(model)
                self.save_now()
                self.render_cards()
        return self.confirm('删除「'+model.get('title', model['name'])+'」？', '该素材将被删除。', remove)

    def preview_text(self, page, model):
        dialog = Modal(self, '文字', 760)
        editor = QtWidgets.QTextEdit()
        editor.setAcceptRichText(False)
        editor.setPlainText(model['text'])
        editor.setMinimumHeight(min(340, self.height()-220))
        editor.setVerticalScrollBarPolicy(HIDDEN_BAR)
        editor.setStyleSheet('background:#f6f8fb;border:1px solid #dce3ed;border-radius:9px;padding:12px;')
        dialog.content.addWidget(editor)
        def edit():
            model['text'] = editor.toPlainText()
            for card in self.text_cards:
                if card.model is model:
                    card.editor.blockSignals(True)
                    card.editor.setPlainText(model['text'])
                    card.editor.blockSignals(False)
            self.schedule_save()
        editor.textChanged.connect(edit)
        def remove():
            def confirmed():
                if model in page['text']:
                    page['text'].remove(model)
                    self.save_now()
                    dialog.accept()
                    self.render_cards()
            self.confirm('删除文字卡片？', '该文字卡片将被删除。', confirmed)
        dialog.footer.insertWidget(0, button('删除', callback=remove))
        dialog.footer.addWidget(button('复制文字', 'primary', lambda: QtWidgets.QApplication.clipboard().setText(editor.toPlainText())))
        self.show_modal(dialog)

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
            dialog=AIImageDialog(self,target,raw,self.settings_store,self.image_client)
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
        def commit(action,image,captured):
            if not dialog.session_active:
                return
            if self._maintenance_pending or self._importing or (self._job and self._job_kind!='sync'):
                return dialog.save_failed('正在处理文件，请稍候。')
            if not self.save_now():
                return dialog.save_failed('保存失败，原图已保留。')
            try:
                result=self.store.apply_generated(captured,image.data,
                    {'mime_type':image.mime_type,'extension':image.extension,'width':image.width,'height':image.height},action)
                self.state=deepcopy(result['state'])
                self._last_saved_hash=self._state_hash()
                self._storage_epoch=getattr(self.store,'storage_epoch',self._storage_epoch)
                self.render()
                if self.store.binding:
                    self.sync_timer.start(700)
                dialog.commit_succeeded()
            except Exception as exc:
                dialog.save_failed('未保存：'+str(exc))
        dialog.save_requested.connect(commit)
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
                preview.reload_settings()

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
        self.centralWidget().setEnabled(False)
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
        slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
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
            self.centralWidget().setEnabled(False)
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
        for dialog in list(self._dialogs):
            dialog.reject()
        if self._image_client is not None:
            self._image_client.shutdown()
        event.accept()
