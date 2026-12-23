"""Scoped, in-memory image generation UI. Persistence belongs to the owner."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import threading

from PySide6 import QtCore, QtGui, QtWidgets
try:
    from .theme import AI_STYLE
except ImportError:
    from theme import AI_STYLE

try:
    from .ui import Modal, button, icon_button, STYLE
    from .app_settings import RATIO_CHOICES
    from .ai_config import style_entries, style_prompt
    from .ui_controls import ComboBox
    from .interaction_feedback import TruncatedTooltip, FeedbackMenu
    from .image_platforms import (ALL_PROVIDER_CHOICES, PROVIDER_CHOICES, TEXT_PROVIDER_CHOICES,
                                  PROVIDER_MODELS, reference_limits)
    from .volcengine_images import build_prompt
    from .openai_text import build_messages as build_prompt_messages
except ImportError:
    from ui import Modal, button, icon_button, STYLE
    from app_settings import RATIO_CHOICES
    from ai_config import style_entries, style_prompt
    from ui_controls import ComboBox
    from interaction_feedback import TruncatedTooltip, FeedbackMenu
    from image_platforms import (ALL_PROVIDER_CHOICES, PROVIDER_CHOICES, TEXT_PROVIDER_CHOICES,
                                 PROVIDER_MODELS, reference_limits)
    from volcengine_images import build_prompt
    from openai_text import build_messages as build_prompt_messages


MAX_IMAGE_BYTES = 30 * 1024 * 1024
MAX_REQUEST_BYTES = 96 * 1024 * 1024
MAX_EXTRA_REFERENCES = 13
MAX_PIXELS = 64_000_000
HIDDEN_BAR = QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
IMAGE_SUFFIXES = {'.' + bytes(value).decode('ascii').lower()
                  for value in QtGui.QImageReader.supportedImageFormats()}

def _decode(data: bytes, size: QtCore.QSize) -> QtGui.QImage:
    buffer = QtCore.QBuffer()
    buffer.setData(data)
    buffer.open(QtCore.QIODevice.OpenModeFlag.ReadOnly)
    reader = QtGui.QImageReader(buffer)
    reader.setAutoTransform(True)
    dimensions = reader.size()
    if (not dimensions.isValid() or dimensions.width() * dimensions.height() > MAX_PIXELS):
        raise ValueError('图片尺寸过大或格式无效')
    reader.setScaledSize(dimensions.scaled(size, QtCore.Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError('无法读取图片')
    return image


@dataclass
class _Reference:
    data: bytes
    thumbnail: QtGui.QImage


class _ReferenceCell(QtWidgets.QWidget):
    """One equally sized reference tile; overlays do not consume row space."""
    def __init__(self, pixmap, reference=None, remove=None, busy=False):
        super().__init__()
        self.setMinimumSize(0,0)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,QtWidgets.QSizePolicy.Policy.Expanding)
        self.pixmap=pixmap
        self.reference=reference
        self.page_controls=[]
        self.remove_button=None
        self._busy=busy
        self._remove=lambda:remove(reference) if remove else None
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        if reference is None:
            self.badge=QtWidgets.QLabel('主',self,objectName='mainReferenceBadge')
            self.badge.setStyleSheet('background:#30343b;color:#fff;border-radius:4px;font-size:10px;')
            self.badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.badge.setGeometry(4,4,20,18)
            self.setAccessibleName('主参考图')
        else:
            self.remove_button=button('×','aiRemove',self._remove)
            self.remove_button.setParent(self)
            self.remove_button.setFixedSize(18,18)
            self.remove_button.setAccessibleName('移除参考图')
            self.remove_button.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
            self.remove_button.setEnabled(not busy)
            self.remove_button.hide()
            self.setAccessibleName('额外参考图，按 Delete 移除')

    def paintEvent(self,event):
        painter=QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        rect=QtCore.QRectF(self.rect()).adjusted(.5,.5,-.5,-.5)
        clip=QtGui.QPainterPath()
        clip.addRoundedRect(rect,8,8)
        painter.fillPath(clip,QtGui.QColor('#f2f3f5'))
        painter.save()
        painter.setClipPath(clip)
        size=self.pixmap.size().scaled(self.size(),QtCore.Qt.AspectRatioMode.KeepAspectRatio)
        target=QtCore.QRect(QtCore.QPoint((self.width()-size.width())//2,(self.height()-size.height())//2),size)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(target,self.pixmap)
        painter.restore()
        painter.setPen(QtGui.QColor('#e0e3e7'))
        painter.drawPath(clip)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.remove_button:
            self.remove_button.move(self.width()-22,4)
        for index,control in enumerate(self.page_controls):
            control.setGeometry(3 if index==0 else self.width()-21,self.height()-21,18,18)

    def keyPressEvent(self,event):
        if self.reference is not None and event.key() in (QtCore.Qt.Key.Key_Delete,QtCore.Qt.Key.Key_Backspace) and not self._busy:
            self._remove()
            event.accept()
        else:
            super().keyPressEvent(event)

    def enterEvent(self,event):
        if self.remove_button:self.remove_button.show()
        super().enterEvent(event)

    def leaveEvent(self,event):
        if self.remove_button and not self.hasFocus():self.remove_button.hide()
        super().leaveEvent(event)

    def focusInEvent(self,event):
        if self.remove_button:self.remove_button.show()
        super().focusInEvent(event)

    def focusOutEvent(self,event):
        if self.remove_button:self.remove_button.hide()
        super().focusOutEvent(event)


class _ReferenceSignals(QtCore.QObject):
    completed = QtCore.Signal(object)


class _ReferenceLoader(QtCore.QRunnable):
    """Own immutable inputs only; closing never waits for encoding or decoding."""
    def __init__(self, token, *, path=None, image=None, data=None):
        super().__init__()
        self.token = token
        self.path = Path(path) if path is not None else None
        self.image, self.data = image, data
        self.cancelled = threading.Event()
        self.started = threading.Event()
        self.finished = threading.Event()
        self.signals = _ReferenceSignals()

    def run(self):
        result = {'token': self.token}
        try:
            if self.cancelled.is_set():
                return
            self.started.set()
            if self.path is not None:
                if self.path.stat().st_size > MAX_IMAGE_BYTES:
                    raise ValueError('单张参考图不能超过30MiB')
                with self.path.open('rb') as handle:
                    data = handle.read(MAX_IMAGE_BYTES + 1)
            elif self.image is not None:
                buffer = QtCore.QBuffer()
                buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
                if not self.image.save(buffer, 'PNG'):
                    raise ValueError('无法读取参考图')
                if self.cancelled.is_set():
                    return
                data = bytes(buffer.data())
            else:
                data = self.data
            if self.cancelled.is_set():
                return
            if len(data) > MAX_IMAGE_BYTES:
                raise ValueError('单张参考图不能超过30MiB')
            thumbnail = (self.image.scaled(128, 128, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                                           QtCore.Qt.TransformationMode.SmoothTransformation)
                         if self.image is not None else _decode(data, QtCore.QSize(128, 128)))
            result['reference'] = _Reference(data, thumbnail)
        except ValueError as exc:
            result['error'] = str(exc)
        except (OSError, TypeError):
            result['error'] = '无法读取参考图'
        finally:
            self.image = self.data = None
            if not self.cancelled.is_set() and ('reference' in result or 'error' in result):
                self.signals.completed.emit(result)
            self.finished.set()


class _ImageStage(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.image = QtGui.QPixmap()
        self.placeholder = '无法预览图片'
        self.setMinimumSize(0, 80)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Expanding)
        self.setAcceptDrops(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName('图片预览')

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor('#f5f6f8'))
        painter.drawRoundedRect(self.rect(), 12, 12)
        painter.setPen(QtGui.QColor('#606979'))
        if self.image.isNull():
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, self.placeholder)
            return
        rect = self.rect().adjusted(8, 8, -8, -8)
        size = self.image.size().scaled(rect.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio)
        target = QtCore.QRect(QtCore.QPoint(), size)
        target.moveCenter(rect.center())
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(target, self.image)


class _PromptEdit(QtWidgets.QTextEdit):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.setAcceptRichText(False)
        self.setObjectName('aiPrompt')
        self.setAcceptDrops(True)
        self.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.setHorizontalScrollBarPolicy(HIDDEN_BAR)

    def insertFromMimeData(self, source):
        if self.dialog._has_media(source):
            self.dialog.add_reference_mime(source)
        else:
            super().insertFromMimeData(source)

    def contextMenuEvent(self, event):
        self.dialog._paste_menu(self, event.globalPos())


class AIImageDialog(Modal):
    save_requested = QtCore.Signal(str, object, dict)
    settings_requested = QtCore.Signal(str)

    def __init__(self, owner, target: dict, original_bytes: bytes, settings_store, client,
                 text_client=None, initial_mode=None):
        super().__init__(owner, '图片处理', full_page=True)
        self.owner = owner
        self.setStyleSheet(STYLE + AI_STYLE)
        self.target = deepcopy(target)
        self.original_bytes = bytes(original_bytes)
        self.settings_store, self.client = settings_store, client
        self.text_client = text_client
        self._provider_id='volcengine'
        self._capability_error=''
        self._loading_models=False
        self.busy = False
        self.session_active = True
        self.mode = 'beautify'
        self._prompt_operation = None
        self._prompt_connections = []
        self._prompt_busy = False
        self._prompt_token = 0
        self.style_id = 'enhance'
        self.references: list[_Reference] = []
        self._reference_jobs = {}
        self._next_reference_token = 0
        self._operation = None
        self._operation_connections = []
        self._generation_token = 0
        self._candidate = None
        self._candidate_mode = 'beautify'
        self._candidate_saved = False
        self._commit_pending = False
        self._compare_pressed = False
        self._compare_before_press = False
        self._compare_time = QtCore.QElapsedTimer()
        self._narrow = False
        self._active_tools = True
        self._filter_installed = False
        self._original_pixmap = QtGui.QPixmap()
        self._result_pixmap = QtGui.QPixmap()
        try:
            self._original_pixmap = QtGui.QPixmap.fromImage(_decode(self.original_bytes, QtCore.QSize(1800, 1400)))
        except ValueError:
            pass
        self.setAcceptDrops(True)
        # Image actions live in the stage/tools islands; the empty Modal footer
        # must not reserve another inter-row gap in a short native window.
        self.panel_layout.removeItem(self.footer)
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.panel_layout.setContentsMargins(16, 16, 16, 16)
        self.panel_layout.setSpacing(12)
        self.image_name = QtWidgets.QLabel(objectName='aiImageName')
        self.image_name.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.set_image_name(target.get('name', ''))
        self.heading.setStretchFactor(self.title, 0)
        self.heading.addWidget(self.image_name, 1)
        self.ai_toggle = button('收起AI')
        self.ai_toggle.setCheckable(True)
        self.ai_toggle.setChecked(True)
        self.ai_toggle.setAccessibleName('切换图片和AI工具')
        self.ai_toggle.toggled.connect(self._apply_layout)
        self.heading.addWidget(self.ai_toggle)
        self.body = QtWidgets.QHBoxLayout()
        self.body.setSpacing(12)
        self.content.addLayout(self.body, 1)
        self.panel_layout.setStretch(1, 1)
        self._build_stage()
        self._build_tools()
        if initial_mode in ('beautify', 'reference', 'text2img'):
            self.mode = initial_mode
        elif not self.original_bytes:
            self.mode = 'text2img'
        for key, control in self.mode_buttons.items():
            control.setChecked(key == self.mode)
        self.reload_settings()
        self._apply_mode_visibility()
        self._refresh_preview()
        app = QtWidgets.QApplication.instance()
        app.installEventFilter(self)
        self._filter_installed = True
        self.finished.connect(self._end_session)

    def set_image_name(self, name):
        self.image_name._title_tooltip=TruncatedTooltip(self.image_name,name,0)
        self.image_name.setAccessibleName(name)
        self.image_name.setText(name)

    def _build_stage(self):
        self.stage_panel = QtWidgets.QFrame(objectName='aiStage')
        self.stage_panel.setMinimumWidth(0)
        self.stage_layout = QtWidgets.QVBoxLayout(self.stage_panel)
        self.stage_layout.setContentsMargins(24, 24, 24, 20)
        self.stage_layout.setSpacing(12)
        self.preview_label = QtWidgets.QLabel('原图', objectName='aiLabel')
        self.preview_label.hide()
        self.compare_button = button('原图', 'aiChoice')
        self.compare_button.setCheckable(True)
        self.compare_button.pressed.connect(self._compare_start)
        self.compare_button.released.connect(self._compare_end)
        self.compare_button.toggled.connect(self._refresh_preview)
        self.compare_button.clicked.connect(self._compare_clicked)
        self.heading.addWidget(self.compare_button)
        self.result_button = button('生成结果', 'aiChoice', self._show_result)
        self.result_button.setCheckable(True)
        self.heading.addWidget(self.result_button)
        self.preview = _ImageStage()
        self.stage_layout.addWidget(self.preview, 1)
        self.stage_status = QtWidgets.QLabel('', objectName='aiStatus')
        self.stage_status.setWordWrap(True)
        self.stage_status.hide()
        self.stage_layout.addWidget(self.stage_status)
        self.stage_actions = QtWidgets.QWidget()
        self.stage_layout.addWidget(self.stage_actions)
        self.stage_save_row = QtWidgets.QHBoxLayout(self.stage_actions)
        self.stage_save_row.setContentsMargins(0, 0, 0, 0)
        self.stage_save_row.addStretch()
        self.body.addWidget(self.stage_panel, 1)

    def _build_tools(self):
        self.tools = QtWidgets.QWidget(objectName='aiTools')
        self.tools.setMinimumSize(0,0)
        self.tools.setAcceptDrops(True)
        self.tools_scroll = self.tools
        self._tools_max_width = self.tools.maximumWidth()
        self.tools_layout = layout = QtWidgets.QVBoxLayout(self.tools)
        layout.setContentsMargins(20,20,20,20)
        layout.setSpacing(10)
        modes = QtWidgets.QHBoxLayout()
        modes.setSpacing(5)
        self.mode_group = QtWidgets.QButtonGroup(self)
        self.mode_buttons = {}
        for mode, text in [('beautify', '美化'), ('reference', '参考生图'), ('text2img', '文生图')]:
            control = button(text, 'aiChoice')
            control.setCheckable(True)
            control.setChecked(mode == self.mode)
            control.clicked.connect(lambda checked=False, value=mode: self._set_mode(value))
            self.mode_group.addButton(control)
            self.mode_buttons[mode] = control
            modes.addWidget(control, 1)
        layout.addLayout(modes)
        styles_heading=QtWidgets.QHBoxLayout()
        styles_heading.setSpacing(4)
        styles_heading.addWidget(QtWidgets.QLabel('风格',objectName='aiLabel'),1)
        self.style_previous=button('‹','minor',lambda:self._page_styles(-1))
        self.style_next=button('›','minor',lambda:self._page_styles(1))
        self.style_previous.setAccessibleName('上一页风格')
        self.style_next.setAccessibleName('下一页风格')
        self.manage_styles_button=button('管理风格','minor',lambda:self.settings_requested.emit('styles'))
        for control in (self.style_previous,self.style_next,self.manage_styles_button):
            styles_heading.addWidget(control)
        layout.addLayout(styles_heading)
        self.styles_layout=QtWidgets.QGridLayout()
        self.styles_layout.setSpacing(4)
        self.style_group = QtWidgets.QButtonGroup(self)
        self.style_buttons = {}
        self._style_page=0
        self._compact=False
        layout.addLayout(self.styles_layout)
        self.reference_label = QtWidgets.QLabel('参考图', objectName='aiLabel')
        layout.addWidget(self.reference_label)
        self.refs_canvas=QtWidgets.QWidget(objectName='aiReferences')
        self.refs_canvas.setMinimumWidth(0)
        self.refs_layout=QtWidgets.QHBoxLayout(self.refs_canvas)
        self.refs_layout.setContentsMargins(0,0,0,0)
        self.refs_layout.setSpacing(5)
        self._reference_page=0
        layout.addWidget(self.refs_canvas)
        parameters = QtWidgets.QHBoxLayout()
        parameters.setSpacing(6)
        self.model = ComboBox()
        self.model.setAccessibleName('生成模型')
        self.model._title_tooltip = TruncatedTooltip(self.model, self.model.currentText, 36)
        self.provider_selector = ComboBox()
        for key, label in ALL_PROVIDER_CHOICES:
            self.provider_selector.addItem('OpenAI' if key == 'openai_compat' else label, key)
        self.provider_selector.setAccessibleName('出图平台')
        self.provider_selector.setFixedWidth(126)
        self.settings_button = icon_button('settings', 'AI 接口设置', lambda: self.settings_requested.emit('ai'))
        parameters.addWidget(self.provider_selector)
        parameters.addWidget(self.model, 1)
        parameters.addWidget(self.settings_button)
        self.parameters_label = QtWidgets.QLabel('平台 / 模型', objectName='aiLabel')
        layout.addWidget(self.parameters_label)
        layout.addLayout(parameters)
        ratio_row = QtWidgets.QHBoxLayout()
        self.ratio = ComboBox()
        for value, label in RATIO_CHOICES:
            self.ratio.addItem(label, value)
        self.ratio.setAccessibleName('生成比例')
        self.ratio.setMinimumWidth(124)
        ratio_row.addWidget(QtWidgets.QLabel('比例', objectName='aiLabel'))
        ratio_row.addWidget(self.ratio)
        ratio_row.addStretch()
        layout.addLayout(ratio_row)
        prompt_heading = QtWidgets.QHBoxLayout()
        prompt_heading.setSpacing(6)
        self.prompt_label = QtWidgets.QLabel('提示词', objectName='aiLabel')
        prompt_heading.addWidget(self.prompt_label)
        prompt_heading.addStretch()
        self.prompt_ai_button = button('AI 生成提示词', 'minor', self.generate_prompt)
        self.prompt_ai_button.setAccessibleName('AI 生成提示词')
        self.prompt_ai_button.setToolTip('按所选风格预设，扩写提示词或提炼当前页文字')
        prompt_heading.addWidget(self.prompt_ai_button)
        layout.addLayout(prompt_heading)
        self.prompt = _PromptEdit(self)
        self.prompt.setPlaceholderText('描述画面或希望的调整…')
        self.prompt.setAccessibleName('AI图片提示词')
        self.prompt.setMinimumSize(0, 30)
        self.prompt.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        layout.addWidget(self.prompt, 1)
        self.generate_button = button('生成', 'primary', self.generate)
        layout.addWidget(self.generate_button)
        self.tool_actions = QtWidgets.QWidget()
        self.tool_save_row = QtWidgets.QHBoxLayout(self.tool_actions)
        self.tool_save_row.setContentsMargins(0, 0, 0, 0)
        self.overwrite_button = button('覆盖原图', callback=lambda: self._request_save('overwrite'))
        self.add_button = button('添加到画板', 'primary', lambda: self._request_save('new'))
        self.new_button = self.add_button
        layout.addWidget(self.tool_actions)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(3)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status = QtWidgets.QLabel('', objectName='aiStatus')
        self.status.setMinimumWidth(0)
        self.status.setFixedHeight(17)
        self.status.hide()
        layout.addWidget(self.status)
        self.body.addWidget(self.tools)
        self.provider_selector.currentIndexChanged.connect(self._change_provider)
        self.model.currentTextChanged.connect(self._apply_model_limits)
        self.model.currentTextChanged.connect(self.model._title_tooltip.update)
        self.ratio.currentIndexChanged.connect(self._refresh_actions)
        self._render_references()

    def _reload_styles(self):
        entries=style_entries(self._settings)
        keys={v['id'] for v in entries}
        if self.style_id not in keys:
            self.style_id=entries[0]['id']
            self._style_page=0
        for control in self.style_buttons.values():
            self.style_group.removeButton(control)
            control.deleteLater()
        self.style_buttons={}
        for entry in entries:
            key=entry['id']
            control=button(entry['name'],'aiChoice')
            control.setProperty('styleName',entry['name'])
            control.setAccessibleName(entry['name'])
            control.setMinimumWidth(0)
            control._title_tooltip=TruncatedTooltip(control,entry['name'],16)
            control.setEnabled(not self.busy)
            control.setCheckable(True)
            control.setChecked(key==self.style_id)
            control.clicked.connect(lambda checked=False,value=key:setattr(self,'style_id',value))
            self.style_group.addButton(control)
            self.style_buttons[key]=control
        self._layout_styles()

    def _layout_styles(self):
        while self.styles_layout.count():
            item=self.styles_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
        keys=[key for key in self.style_buttons if key!='none']
        capacity=2 if self._compact else 5
        self._style_page=max(0,min(self._style_page,max(0,(len(keys)-1)//capacity)))
        start=self._style_page*capacity
        shown=keys[start:start+capacity]+['none']
        for i,key in enumerate(shown):
            control=self.style_buttons[key]
            # Elide long custom names without increasing panel minimum width.
            control.setText(control.fontMetrics().elidedText(control.property('styleName'),QtCore.Qt.TextElideMode.ElideRight,85))
            self.styles_layout.addWidget(control,i//3,i%3)
            control.show()
        self.style_previous.setEnabled(start>0)
        self.style_next.setEnabled(start+capacity<len(keys))
        self.style_previous.setVisible(len(keys)>capacity)
        self.style_next.setVisible(len(keys)>capacity)

    def _page_styles(self,delta):
        self._style_page+=delta
        self._layout_styles()

    def reload_settings(self, preserve_session=False):
        if not self.session_active:
            return
        try:
            self._settings = deepcopy(self.settings_store.snapshot())
        except Exception:
            self._set_status('无法读取AI设置', True)
            return
        if preserve_session:
            profile = self._settings.get('profiles', {}).get(self._provider_id, {})
            self._settings.update(profile)
            model, ratio = self.model.currentText(), self.ratio.currentData()
        else:
            self._provider_id = self._settings.get('selected_provider', 'volcengine')
            allowed = [key for key, _label in self._providers_for_mode()]
            if self._provider_id not in allowed:
                self._provider_id = allowed[0]
            self._merge_provider_profile()
            model = ratio = None
        self._reload_styles()
        self._populate_providers()
        self._load_models(model, ratio)
        self._apply_mode_visibility()

    def _providers_for_mode(self, mode=None):
        return TEXT_PROVIDER_CHOICES if (mode or self.mode) == 'text2img' else ALL_PROVIDER_CHOICES

    def _merge_provider_profile(self):
        profiles = self._settings.get('profiles', {})
        if isinstance(profiles, dict) and self._provider_id in profiles:
            self._settings.update(deepcopy(profiles[self._provider_id]))

    def _populate_providers(self):
        blocker = QtCore.QSignalBlocker(self.provider_selector)
        self.provider_selector.clear()
        for key, label in self._providers_for_mode():
            self.provider_selector.addItem('OpenAI' if key == 'openai_compat' else label, key)
        index = self.provider_selector.findData(self._provider_id)
        self.provider_selector.setCurrentIndex(max(0, index))
        self.provider_selector.setToolTip('自定义 OpenAI 兼容' if self._provider_id == 'openai_compat'
                                          else '选择出图平台')
        del blocker

    def _load_models(self, model=None, ratio=None):
        self._loading_models = True
        self.model.clear()
        choices = [self._settings.get('generation_model', ''), self._settings.get('refinement_model', '')]
        if self._provider_id != 'volcengine':
            choices += PROVIDER_MODELS.get(self._provider_id, [])
        selected = self._default_model() if model is None else model
        # A suspended image session can retain an ID removed from settings.
        # Keep that complete ID selectable until the session ends.
        for value in dict.fromkeys([*choices, selected]):
            if value:
                self.model.addItem(value)
        self.model.setCurrentText(selected)
        self.model._title_tooltip.update()
        index = self.ratio.findData(ratio if ratio is not None else self._settings.get('default_ratio', 'original'))
        self.ratio.setCurrentIndex(max(0, index))
        self._loading_models = False
        self._apply_model_limits()

    def _change_provider(self,*_):
        provider=self.provider_selector.currentData()
        if provider==self._provider_id:return
        if self.busy or self._commit_pending:
            blocker=QtCore.QSignalBlocker(self.provider_selector)
            self.provider_selector.setCurrentIndex(self.provider_selector.findData(self._provider_id))
            return
        try:
            self.settings_store.update({'selected_provider':provider})
            self._settings=deepcopy(self.settings_store.snapshot())
        except Exception:
            blocker=QtCore.QSignalBlocker(self.provider_selector)
            self.provider_selector.setCurrentIndex(self.provider_selector.findData(self._provider_id))
            self._set_status('无法保存平台选择，请重新打开AI设置',True)
            return
        self._provider_id=provider
        self.provider_selector.setToolTip('自定义 OpenAI 兼容' if provider == 'openai_compat'
                                          else '选择出图平台')
        self._load_models()
        self._render_references()

    def _apply_model_limits(self,*_):
        if self._loading_models:return
        old=self._capability_error
        if self.mode == 'text2img':
            self._capability_error=''
            self.ratio.setEnabled(not self.busy)
            self.ratio.setToolTip('')
            if hasattr(self,'choose_references_button'):
                self.choose_references_button.setEnabled(False)
            if old and getattr(self,'_status_text','')==old:self._set_status('')
            self._refresh_actions()
            return
        try:
            limits=reference_limits(self._provider_id,self.model.currentText().strip())
            error=('最多可上传'+str(limits['max_images'])+'张参考图，请移除多余图片'
                   if len(self.references)+1>limits['max_images'] else '')
            self.ratio.setEnabled(not self.busy and not limits['original_ratio_only'])
            self.ratio.setToolTip('此模型跟随原图比例' if limits['original_ratio_only'] else '')
            if limits['original_ratio_only']:
                self.ratio.setCurrentIndex(self.ratio.findData('original'))
            self.choose_references_button.setEnabled(not self.busy and
                len(self.references)+len(self._reference_jobs)+1<limits['max_images'])
        except ValueError as exc:
            error=str(exc)
            self.choose_references_button.setEnabled(False)
            self.ratio.setEnabled(False)
        self._capability_error=error
        if error:self._set_status(error,True)
        elif old and getattr(self,'_status_text','')==old:self._set_status('')
        self._refresh_actions()

    def _default_model(self):
        if self.mode == 'beautify' and self._settings.get('refinement_model'):
            return self._settings['refinement_model']
        return self._settings.get('generation_model', '')

    def _apply_mode_visibility(self):
        text = self.mode == 'text2img'
        if hasattr(self, 'refs_canvas'):
            self.refs_canvas.setVisible(not text)
        if hasattr(self, 'prompt_ai_button'):
            self.prompt_ai_button.setVisible(text)
            self._refresh_prompt_ai_button()
        if hasattr(self, 'compare_button'):
            self.compare_button.setVisible(not text)
        self._apply_layout()

    def _refresh_prompt_ai_button(self):
        if not hasattr(self, 'prompt_ai_button'):
            return
        busy = self._prompt_busy or self.busy or not self.session_active
        self.prompt_ai_button.setEnabled(not busy)
        self.prompt_ai_button.setText('生成中…' if self._prompt_busy else 'AI 生成提示词')

    def _set_mode(self, mode):
        if mode not in ('beautify', 'reference', 'text2img') or mode == self.mode:
            return
        if self.busy or self._commit_pending:
            for key, control in self.mode_buttons.items():
                control.setChecked(key == self.mode)
            return
        self.mode = mode
        self.reference_label.setText('主参考图' if mode == 'reference' else '参考图')
        allowed = [key for key, _label in self._providers_for_mode()]
        if self._provider_id not in allowed:
            stored = self._settings.get('selected_provider', '')
            self._provider_id = allowed[0]
            if mode != 'text2img' and stored in allowed:
                self._provider_id = stored
            self._merge_provider_profile()
            self._populate_providers()
            self._load_models()
        else:
            self._populate_providers()
            self.model.setCurrentText(self._default_model())
        self._apply_mode_visibility()
        self._render_references()
        self._refresh_preview()
        self._refresh_actions()

    def _set_status(self, text='', error=False):
        self._status_text=str(text)[:300]
        self.status.setToolTip(self._status_text)
        self.status.setText(self.status.fontMetrics().elidedText(self._status_text,QtCore.Qt.TextElideMode.ElideRight,max(100,self.tools.width()-20)))
        self.status.setVisible(bool(text) and (error or self._narrow))
        self.status.setObjectName('aiError' if error else 'aiStatus')
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self._update_stage_status()

    def _update_stage_status(self):
        self.stage_status.setText(self.status.text())
        self.stage_status.setObjectName(self.status.objectName())
        self.stage_status.style().unpolish(self.stage_status)
        self.stage_status.style().polish(self.stage_status)
        self.stage_status.setVisible(bool(self.status.text()))

    def _set_busy(self, busy):
        self.busy = busy
        self.generate_button.setText('生成中…' if busy else '生成')
        self.progress.setVisible(busy)
        for control in [self.prompt, self.model, self.ratio, self.choose_references_button,self.provider_selector,
                        *self.mode_buttons.values(), *self.style_buttons.values()]:
            control.setEnabled(not busy)
        self._render_references()
        self._apply_model_limits()
        self._refresh_prompt_ai_button()
        self._refresh_actions()

    def generate(self):
        if not self.session_active or self.busy or self._commit_pending:
            return
        if self.mode != 'text2img' and self._reference_jobs:
            self._set_status('正在读取参考图')
            return
        self._apply_model_limits()
        if self._capability_error:return
        text_mode = self.mode == 'text2img'
        try:
            if not self.settings_store.has_api_key(self._provider_id):
                self._set_status('请先配置API Key', True)
                self.settings_requested.emit('ai')
                return
            config = deepcopy(self._settings)
            model = self.model.currentText().strip()
            if not model:
                self._set_status('请选择模型', True)
                return
            if text_mode:
                if not str(config.get('api_endpoint', '')).strip():
                    self._set_status('请先在AI设置中填写BASE_URL', True)
                    self.settings_requested.emit('ai')
                    return
                images = []
            else:
                images = [self.original_bytes] + [ref.data for ref in self.references]
                if any(len(data) > MAX_IMAGE_BYTES for data in images) or sum(map(len, images)) > MAX_REQUEST_BYTES:
                    self._set_status('单图上限30MiB，合计上限96MiB', True)
                    return
            prompt = build_prompt(self.mode, self.prompt.toPlainText(), style_prompt(config,self.style_id))
            operation = self.client.generate(endpoint=config['api_endpoint'], api_key=self.settings_store.get_api_key(self._provider_id),
                                             model=model, prompt=prompt, images=images, ratio=self.ratio.currentData(),provider=self._provider_id)
        except Exception:
            self._set_status('无法开始生成，请检查AI设置', True)
            return
        self._generation_token += 1
        token, mode = self._generation_token, self.mode
        self._operation = operation
        self._set_status('正在生成')
        self._set_busy(True)
        callbacks = [(operation.succeeded, lambda result: self._generated(token, mode, result)),
                     (operation.failed, lambda message: self._generation_failed(token, message)),
                     (operation.finished, lambda: self._generation_finished(token))]
        self._operation_connections = callbacks
        for signal, callback in callbacks:
            signal.connect(callback)

    def _generated(self, token, mode, result):
        if not self.session_active or token != self._generation_token:
            return
        try:
            pixmap = QtGui.QPixmap.fromImage(_decode(bytes(result.data), QtCore.QSize(1800, 1400)))
        except (AttributeError, TypeError, ValueError):
            self._set_status('生成结果不是有效图片', True)
            return
        self._candidate = result
        self._candidate_mode = mode
        self._candidate_saved = self._commit_pending = False
        self._result_pixmap = pixmap
        self.compare_button.setChecked(False)
        self._compare_pressed = False
        self._set_status('生成完成')
        self._refresh_preview()
        self._refresh_actions()
        if self._narrow:
            self.ai_toggle.setChecked(False)

    def _generation_failed(self, token, message):
        if self.session_active and token == self._generation_token:
            self._set_status(message or '生成失败', True)

    def _generation_finished(self, token):
        if not self.session_active or token != self._generation_token:
            return
        self._disconnect_operation()
        self._operation = None
        self._set_busy(False)
        if (self._candidate is not None and self._candidate_mode == 'text2img'
                and not self._candidate_saved):
            self._request_save('create')

    def _disconnect_operation(self):
        connections, self._operation_connections = self._operation_connections, []
        for signal, callback in connections:
            try:
                signal.disconnect(callback)
            except (RuntimeError, TypeError):
                pass

    def _request_save(self, action):
        if (not self.session_active or self.busy or self._candidate is None or
                self._candidate_saved or self._commit_pending):
            return
        if action not in ('new','overwrite','create'):
            return
        if action == 'create' and self._candidate_mode != 'text2img':
            return
        if action != 'create' and self._candidate_mode == 'text2img':
            return
        self._commit_pending = True
        self._refresh_actions()
        self._set_status('正在保存')
        self.save_requested.emit(action, self._candidate, deepcopy(self.target))

    def commit_succeeded(self):
        if self.session_active and self._candidate is not None and self._commit_pending:
            self._commit_pending = False
            self._candidate_saved = True
            self._set_status('已保存')
            self._refresh_actions()

    def save_failed(self, message):
        if self.session_active:
            self._commit_pending = False
            self._set_status(message or '保存失败', True)
            self._refresh_actions()

    def _refresh_actions(self):
        has_result = self._candidate is not None
        text = self.mode == 'text2img'
        enabled = has_result and not (self.busy or self._commit_pending or self._candidate_saved)
        for control in (self.overwrite_button,self.add_button):
            control.setVisible(has_result and not text)
            control.setEnabled(enabled)
        self.compare_button.setEnabled(has_result)
        self.compare_button.setVisible(not text)
        self.result_button.setVisible(has_result)
        self.stage_actions.setVisible(has_result and not text and not self._active_tools)
        self.tool_actions.setVisible(has_result and not text and self._active_tools)
        self.generate_button.setObjectName('' if has_result else 'primary')
        self.generate_button.style().unpolish(self.generate_button)
        self.generate_button.style().polish(self.generate_button)
        if not self.busy:
            self.generate_button.setText('重新生成' if has_result else '生成')
        self.generate_button.setEnabled(not (self.busy or self._commit_pending or self._capability_error))

    def _show_result(self):
        if self._narrow:
            self.ai_toggle.setChecked(False)
        self.compare_button.setChecked(False)
        self._refresh_preview()

    def _compare_start(self):
        self._compare_time.start()
        self._compare_before_press = self.compare_button.isChecked()
        self._compare_pressed = True
        self._refresh_preview()

    def _compare_end(self):
        self._compare_pressed = False
        self._refresh_preview()

    def _compare_clicked(self):
        if self._narrow:
            self.ai_toggle.setChecked(False)
        if self._compare_time.isValid() and self._compare_time.elapsed() >= 250:
            self.compare_button.setChecked(self._compare_before_press)

    def _refresh_preview(self, *_):
        text = self.mode == 'text2img'
        original = self._candidate is None or self._compare_pressed or (not text and self.compare_button.isChecked())
        self.preview.image = self._original_pixmap if original else self._result_pixmap
        if text:
            self.preview.placeholder = '文生图结果将在这里显示'
            self.preview_label.setText('' if original else '生成结果')
        else:
            self.preview.placeholder = '无法预览图片'
            self.preview_label.setText('原图' if original else '生成结果')
        self.result_button.setChecked(not original)
        self.preview.update()

    def _resize_references(self):
        side=max(30,(self.refs_canvas.width()-3*self.refs_layout.spacing())//4)
        height=min(side, 52 if self._compact else 78)
        if self.refs_canvas.height()!=height:self.refs_canvas.setFixedHeight(height)

    def _render_references(self):
        old_picker=getattr(self,'choose_references_button',None)
        if old_picker is not None and self.refs_layout.indexOf(old_picker)<0:
            # A full page retains an off-layout add handle for busy state and
            # next-page access. It must be released just like laid-out cells.
            old_picker.hide()
            old_picker.deleteLater()
        while self.refs_layout.count():
            item = self.refs_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        # The primary occupies column one on every page. The remaining three
        # slots page all existing references followed by one add-image slot.
        self._reference_page=max(0,min(self._reference_page,len(self.references)//3))
        primary=_ReferenceCell(self._original_pixmap)
        self.refs_layout.addWidget(primary,1)
        self.reference_tiles=[primary]
        if len(self.references)>=3:
            for delta,text,enabled in [(-1,'‹',self._reference_page>0),(1,'›',self._reference_page<len(self.references)//3)]:
                control=button(text,'aiRemove',lambda checked=False,d=delta:self._page_references(d))
                control.setParent(primary)
                control.setAccessibleName('上一组参考图' if delta<0 else '下一组参考图')
                control.setToolTip(control.accessibleName())
                control.setEnabled(enabled)
                primary.page_controls.append(control)
                control.show()
        start=self._reference_page*3
        items=self.references+[None]
        self.choose_references_button=button('+\n粘贴/拖入','referencePicker',self.choose_references)
        self.choose_references_button.setParent(self.refs_canvas)
        self.choose_references_button.setMinimumSize(0,0)
        self.choose_references_button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,QtWidgets.QSizePolicy.Policy.Expanding)
        self.choose_references_button.setAccessibleName('添加参考图')
        self.choose_references_button.setToolTip('点击选择、拖入或 Ctrl+V 粘贴参考图')
        self.choose_references_button.setEnabled(not self.busy)
        self.choose_references_button.hide()
        for ref in items[start:start+3]:
            cell=(self.choose_references_button if ref is None else
                  _ReferenceCell(QtGui.QPixmap.fromImage(ref.thumbnail),ref,self.remove_reference,self.busy))
            self.refs_layout.addWidget(cell,1)
            self.reference_tiles.append(cell)
            cell.show()
        for _ in range(4-len(self.reference_tiles)):
            self.refs_layout.addStretch(1)
        primary.show()
        self._resize_references()
        if hasattr(self,'model'):self._apply_model_limits()

    def _page_references(self,delta):
        self._reference_page+=delta
        self._render_references()

    def remove_reference(self, reference):
        if self.busy:
            return
        if reference in self.references:
            self.references.remove(reference)
            self._render_references()

    def choose_references(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, '添加参考图', '', '图片 (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff)')
        self.add_reference_paths(paths)

    def add_reference_paths(self, paths):
        if not self.session_active or self.busy:
            return
        self.ai_toggle.setChecked(True)
        for path in paths:
            if len(self.references) + len(self._reference_jobs) >= MAX_EXTRA_REFERENCES:
                self._set_status('最多添加13张额外参考图', True)
                break
            self._start_reference_job(path=path)

    def _start_reference_job(self, **source):
        try:
            maximum=reference_limits(self._provider_id,self.model.currentText().strip())['max_images']
        except ValueError as exc:
            self._set_status(str(exc),True)
            return
        if len(self.references)+len(self._reference_jobs)+1>=maximum:
            self._set_status('该模型最多接收'+str(maximum)+'张参考图',True)
            return
        self._next_reference_token += 1
        worker = _ReferenceLoader(self._next_reference_token, **source)
        self._reference_jobs[worker.token] = worker
        self._apply_model_limits()
        worker.signals.completed.connect(self._reference_ready)
        QtCore.QThreadPool.globalInstance().start(worker)

    @QtCore.Slot(object)
    def _reference_ready(self, result):
        self._reference_jobs.pop(result['token'], None)
        if not self.session_active:
            return
        if result.get('error'):
            self._set_status(result['error'], True)
        else:
            self._append_reference(result['reference'])
        self._apply_model_limits()

    def _append_reference(self, ref):
        if any(existing.data == ref.data for existing in self.references):
            self._set_status('已添加这张参考图')
            return
        if len(self.original_bytes) + sum(len(item.data) for item in self.references) + len(ref.data) > MAX_REQUEST_BYTES:
            self._set_status('参考图合计不能超过96MiB', True)
            return
        self.references.append(ref)
        self._reference_page=(len(self.references)-1)//3
        self._render_references()

    @staticmethod
    def _image_paths(source):
        return [url.toLocalFile() for url in source.urls()
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_SUFFIXES]

    @staticmethod
    def _has_media(source):
        return source is not None and (source.hasImage() or
                                       any(value.startswith('image/') for value in source.formats()) or
                                       bool(AIImageDialog._image_paths(source)))

    def add_reference_mime(self, source):
        """Consume image MIME, including invalid images; never forward it to the board."""
        if not self.session_active or not self._has_media(source):
            return False
        self.ai_toggle.setChecked(True)
        if self.busy:
            self._set_status('生成期间不能更改参考图')
            return True
        paths = self._image_paths(source)
        if paths and not source.hasImage() and not any(value.startswith('image/') for value in source.formats()):
            self.add_reference_paths(paths)
            return True
        if len(self.references) + len(self._reference_jobs) >= MAX_EXTRA_REFERENCES:
            self._set_status('最多添加13张额外参考图', True)
            return True
        try:
            if source.hasImage():
                image = source.imageData()
                if isinstance(image, QtGui.QPixmap):
                    image = image.toImage()
                if not isinstance(image, QtGui.QImage) or image.isNull() or image.width() * image.height() > MAX_PIXELS:
                    raise ValueError('图片尺寸过大或格式无效')
                # Deep-copy once on the GUI thread: a clipboard QImage may wrap
                # externally owned pixels. All compression/scaling is off-thread.
                self._start_reference_job(image=image.copy())
            else:
                raw = source.data(next(value for value in source.formats() if value.startswith('image/')))
                if raw.size() > MAX_IMAGE_BYTES:
                    raise ValueError('单张参考图不能超过30MiB')
                self._start_reference_job(data=bytes(raw))
        except (ValueError, TypeError):
            self._set_status('参考图格式无效或超过30MiB', True)
        return True

    def _clipboard_mime_data(self):
        return QtWidgets.QApplication.clipboard().mimeData()

    def _paste(self, editor=None):
        source = self._clipboard_mime_data()
        if self.add_reference_mime(source):
            return
        if source is not None and source.hasText():
            if isinstance(editor, QtWidgets.QTextEdit):
                editor.insertPlainText(source.text())
            elif isinstance(editor, QtWidgets.QLineEdit):
                editor.insert(source.text())

    def _text_editor(self, widget):
        while widget is not None and widget is not self:
            if isinstance(widget, (QtWidgets.QTextEdit, QtWidgets.QLineEdit)):
                return widget
            widget = widget.parentWidget()
        return None

    def _paste_menu(self, editor, position):
        menu = FeedbackMenu(self)
        if isinstance(editor, (QtWidgets.QTextEdit, QtWidgets.QLineEdit)):
            menu.addAction('剪切', editor.cut)
            menu.addAction('复制', editor.copy)
        paste = menu.addAction('粘贴', lambda: self._paste(editor))
        source = self._clipboard_mime_data()
        paste.setEnabled(source is not None and (source.hasText() or self._has_media(source)))
        if isinstance(editor, (QtWidgets.QTextEdit, QtWidgets.QLineEdit)):
            menu.addAction('全选', editor.selectAll)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(position)
        return menu

    def eventFilter(self, watched, event):
        if not self.session_active or not self.isVisible() or not isinstance(watched, QtWidgets.QWidget) or not (watched is self or self.isAncestorOf(watched)):
            return super().eventFilter(watched, event)
        kind = event.type()
        if kind==QtCore.QEvent.Type.Resize and watched is self.refs_canvas:
            self._resize_references()
        if kind in (QtCore.QEvent.Type.ShortcutOverride, QtCore.QEvent.Type.KeyPress):
            paste = event.matches(QtGui.QKeySequence.StandardKey.Paste) or (
                event.key() == QtCore.Qt.Key.Key_Insert and event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier)
            if paste:
                # Reserve all paste shortcuts while this preview owns focus.
                # Text is inserted into the focused editor; URL text cannot
                # activate a MainWindow media shortcut or be mistaken for an image.
                event.accept()
                if kind == QtCore.QEvent.Type.KeyPress:
                    self._paste(self._text_editor(watched))
                return True
        elif kind in (QtCore.QEvent.Type.DragEnter, QtCore.QEvent.Type.DragMove, QtCore.QEvent.Type.Drop):
            if self._has_media(event.mimeData()):
                event.acceptProposedAction()
                if kind == QtCore.QEvent.Type.Drop:
                    self.add_reference_mime(event.mimeData())
                return True
        elif kind == QtCore.QEvent.Type.ContextMenu and not isinstance(watched, _PromptEdit):
            # QTextEdit dispatches context menus to its viewport first.
            self._paste_menu(self._text_editor(watched), event.globalPos())
            return True
        return super().eventFilter(watched, event)

    def _apply_layout(self, *_):
        expanded = self.ai_toggle.isChecked()
        self._narrow = self.width() < 820
        self._active_tools = expanded
        self.tools.setVisible(expanded)
        if self._narrow:
            self.tools.setMinimumWidth(0)
            self.tools.setMaximumWidth(self._tools_max_width)
        else:
            self.tools.setFixedWidth(340)
        self.stage_panel.setVisible(not self._narrow or not expanded)
        self.ai_toggle.setText(('查看图片' if expanded else 'AI工具') if self._narrow else ('收起AI' if expanded else 'AI工具'))
        compact = self.height() < 600
        changed = compact != self._compact
        self._compact = compact
        margin = 10 if compact else 16
        self.panel_layout.setContentsMargins(margin, margin, margin, margin)
        self.panel_layout.setSpacing(8 if compact else 12)
        self.tools_layout.setSpacing(3 if compact else 10)
        margin = 8 if compact else 16
        self.tools_layout.setContentsMargins(margin, margin, margin, margin)
        preview_margins = (12, 12, 12, 12) if compact else (24, 24, 24, 20)
        self.stage_layout.setContentsMargins(*preview_margins)
        text_mode = self.mode == 'text2img'
        for label in (self.reference_label, self.parameters_label, self.prompt_label):
            label.setVisible(not compact and not (text_mode and label is self.reference_label))
        if hasattr(self, 'refs_canvas') and text_mode:
            self.refs_canvas.setVisible(False)
        if hasattr(self, 'prompt_ai_button'):
            self.prompt_ai_button.setVisible(text_mode)
        self._refresh_prompt_ai_button()
        actions = self.tool_save_row if expanded else self.stage_save_row
        for control in (self.overwrite_button, self.add_button):
            if actions.indexOf(control) < 0:
                actions.addWidget(control, 1 if expanded else 0)
        if changed:
            self._layout_styles()
            self._render_references()
        self._resize_references()
        self._refresh_actions()
        self._update_stage_status()

    def _prompt_client(self):
        if self.text_client is None:
            try:
                from .openai_text import TextClient
            except ImportError:
                from openai_text import TextClient
            self.text_client = TextClient(self, allow_loopback_http=bool(getattr(self.owner, 'test_mode', False)))
        return self.text_client

    def generate_prompt(self):
        if not self.session_active or self._prompt_busy or self.busy or self.mode != 'text2img':
            return
        existing = self.prompt.toPlainText().strip()
        source = existing
        if not existing:
            getter = getattr(self.owner, 'page_text_for_ai', None)
            source = ''
            if callable(getter):
                try:
                    source = (getter(self.target.get('category_id'), self.target.get('page_id')) or '').strip()
                except Exception:
                    source = ''
            if not source:
                self._set_status('当前页没有文字，请先输入提示词或添加文字卡片', True)
                return
        try:
            api_key = self.settings_store.get_api_key('text_ai')  # optional; empty omits Authorization
            config = self._settings.get('text_ai') or {}
            endpoint = str(config.get('api_endpoint', '')).strip()
            model = str(config.get('model', '')).strip()
            if not endpoint or not model:
                self._set_status('请先完善文本 AI 设置', True)
                self.settings_requested.emit('ai')
                return
            messages = build_prompt_messages(style_prompt(self._settings, self.style_id), source, bool(existing))
            operation = self._prompt_client().complete(endpoint=endpoint, api_key=api_key,
                                                         model=model, messages=messages)
        except Exception:
            self._set_status('无法调用文本 AI，请检查AI设置', True)
            return
        self._prompt_token += 1
        token = self._prompt_token
        self._prompt_operation = operation
        self._prompt_busy = True
        self._refresh_prompt_ai_button()
        self._set_status('正在生成提示词')
        callbacks = [(operation.succeeded, lambda text: self._prompt_generated(token, text)),
                     (operation.failed, lambda message: self._prompt_failed(token, message)),
                     (operation.finished, lambda: self._prompt_finished(token))]
        self._prompt_connections = callbacks
        for signal, callback in callbacks:
            signal.connect(callback)

    def _disconnect_prompt(self):
        connections, self._prompt_connections = self._prompt_connections, []
        for signal, callback in connections:
            try:
                signal.disconnect(callback)
            except (RuntimeError, TypeError):
                pass

    def _prompt_generated(self, token, text):
        if not self.session_active or token != self._prompt_token:
            return
        if not isinstance(text, str) or not text.strip():
            self._set_status('文本 AI 未返回有效提示词', True)
            return
        self.prompt.setPlainText(text.strip())
        self._set_status('提示词已生成，请确认后点击生成')

    def _prompt_failed(self, token, message):
        if self.session_active and token == self._prompt_token:
            self._set_status(message or '提示词生成失败', True)

    def _prompt_finished(self, token):
        if not self.session_active or token != self._prompt_token:
            return
        self._disconnect_prompt()
        self._prompt_operation = None
        self._prompt_busy = False
        self._refresh_prompt_ai_button()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'tools'):
            self._apply_layout()

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_layout()

    def _end_session(self, *_):
        if not self.session_active:
            return
        self.session_active = False
        self._generation_token += 1
        self._prompt_token += 1
        operation, self._operation = self._operation, None
        self._disconnect_operation()
        if operation is not None:
            operation.cancel()
        prompt_operation, self._prompt_operation = self._prompt_operation, None
        self._disconnect_prompt()
        if prompt_operation is not None:
            prompt_operation.cancel()
        self._prompt_busy = False
        self.busy = False
        if self._filter_installed:
            QtWidgets.QApplication.instance().removeEventFilter(self)
            self._filter_installed = False
        for worker in self._reference_jobs.values():
            worker.cancelled.set()
            try:
                worker.signals.completed.disconnect(self._reference_ready)
            except (RuntimeError, TypeError):
                pass
        self._reference_jobs.clear()

    def done(self, result):
        self._end_session()
        super().done(result)

    def closeEvent(self, event):
        self._end_session()
        super().closeEvent(event)
