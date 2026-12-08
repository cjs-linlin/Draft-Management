"""Scoped, in-memory image generation UI. Persistence belongs to the owner."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import threading

from PySide6 import QtCore, QtGui, QtWidgets

try:
    from .ui import Modal, button, STYLE
    from .app_settings import STYLE_PRESETS, RATIO_CHOICES
    from .volcengine_images import build_prompt
except ImportError:
    from ui import Modal, button, STYLE
    from app_settings import STYLE_PRESETS, RATIO_CHOICES
    from volcengine_images import build_prompt


MAX_IMAGE_BYTES = 30 * 1024 * 1024
MAX_REQUEST_BYTES = 96 * 1024 * 1024
MAX_EXTRA_REFERENCES = 13
MAX_PIXELS = 64_000_000
HIDDEN_BAR = QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
IMAGE_SUFFIXES = {'.' + bytes(value).decode('ascii').lower()
                  for value in QtGui.QImageReader.supportedImageFormats()}

AI_STYLE = '''
QFrame#aiStage {background:#edf1f7;border:1px solid #dce3ed;border-radius:11px;}
QWidget#aiTools {background:#f6f8fc;border-radius:11px;}
QWidget#aiReferences {background:transparent;}
QTextEdit#aiPrompt,QComboBox {background:white;border:1px solid #d8e0eb;border-radius:8px;padding:7px;}
QTextEdit#aiPrompt:focus,QComboBox:focus {border-color:#8da9cd;}
QComboBox {min-height:22px;}
QComboBox::drop-down {border:0;width:22px;}
QPushButton#aiChoice {padding:6px 4px;min-height:20px;border-radius:7px;}
QPushButton#aiChoice:checked {background:#e6eefc;color:#28588d;border-color:#81a7d9;}
QLabel#aiStatus {color:#61748e;}
QLabel#aiError {color:#a13e46;}
QLabel#aiLabel {font-weight:600;color:#465b76;}
QPushButton#aiRemove {padding:0;min-height:0;border-radius:9px;background:white;}
'''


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
        self.setMinimumSize(0, 80)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Expanding)
        self.setAcceptDrops(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName('图片预览')

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        if self.image.isNull():
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, '无法预览图片')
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


class _ModelEdit(QtWidgets.QLineEdit):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog

    def contextMenuEvent(self, event):
        self.dialog._paste_menu(self, event.globalPos())


class AIImageDialog(Modal):
    save_requested = QtCore.Signal(str, object, dict)
    settings_requested = QtCore.Signal(str)

    def __init__(self, owner, target: dict, original_bytes: bytes, settings_store, client):
        super().__init__(owner, '图片预览', 1180)
        self.setStyleSheet(STYLE + AI_STYLE)
        self.target = deepcopy(target)
        self.original_bytes = bytes(original_bytes)
        self.settings_store, self.client = settings_store, client
        self.busy = False
        self.session_active = True
        self.mode = 'beautify'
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
        self._filter_installed = False
        self._original_pixmap = QtGui.QPixmap()
        self._result_pixmap = QtGui.QPixmap()
        try:
            self._original_pixmap = QtGui.QPixmap.fromImage(_decode(self.original_bytes, QtCore.QSize(1800, 1400)))
        except ValueError:
            pass
        self.setAcceptDrops(True)
        self.panel.setMinimumWidth(0)
        self.panel_layout.setContentsMargins(18, 16, 18, 16)
        self.panel_layout.setSpacing(12)
        self.layout().setContentsMargins(16, 16, 16, 16)
        # Modal's fixed content width must not become the overlay's minimum size.
        self.layout().setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        self.ai_toggle = button('收起AI')
        self.ai_toggle.setCheckable(True)
        self.ai_toggle.setChecked(True)
        self.ai_toggle.setAccessibleName('显示或收起AI面板')
        self.ai_toggle.toggled.connect(self._apply_layout)
        self.panel_layout.itemAt(0).layout().insertWidget(1, self.ai_toggle)
        self.body = QtWidgets.QHBoxLayout()
        self.body.setSpacing(12)
        self.content.addLayout(self.body, 1)
        self.panel_layout.setStretch(1, 1)
        self._build_stage()
        self._build_tools()
        self.reload_settings()
        self._refresh_preview()
        app = QtWidgets.QApplication.instance()
        app.installEventFilter(self)
        self._filter_installed = True
        self.finished.connect(self._end_session)

    def _build_stage(self):
        self.stage_panel = QtWidgets.QFrame(objectName='aiStage')
        self.stage_panel.setMinimumWidth(0)
        layout = QtWidgets.QVBoxLayout(self.stage_panel)
        layout.setContentsMargins(12, 10, 12, 12)
        row = QtWidgets.QHBoxLayout()
        self.preview_label = QtWidgets.QLabel('原图', objectName='aiLabel')
        row.addWidget(self.preview_label, 1)
        self.compare_button = button('对比原图')
        self.compare_button.setCheckable(True)
        self.compare_button.pressed.connect(self._compare_start)
        self.compare_button.released.connect(self._compare_end)
        self.compare_button.toggled.connect(self._refresh_preview)
        self.compare_button.clicked.connect(self._compare_clicked)
        row.addWidget(self.compare_button)
        layout.addLayout(row)
        self.preview = _ImageStage()
        layout.addWidget(self.preview, 1)
        self.stage_status = QtWidgets.QLabel('', objectName='aiStatus')
        self.stage_status.setWordWrap(True)
        self.stage_status.hide()
        layout.addWidget(self.stage_status)
        self.save_row = QtWidgets.QHBoxLayout()
        self.save_row.addStretch()
        self.overwrite_button = button('覆盖原图', callback=lambda: self._request_save('overwrite'))
        self.new_button = button('存为新图', callback=lambda: self._request_save('new'))
        self.add_button = button('添加到画板', 'primary', lambda: self._request_save('new'))
        for control in (self.overwrite_button, self.new_button, self.add_button):
            self.save_row.addWidget(control)
        layout.addLayout(self.save_row)
        self.body.addWidget(self.stage_panel, 1)

    def _build_tools(self):
        self.tools_scroll = QtWidgets.QScrollArea()
        self.tools_scroll.setWidgetResizable(True)
        self.tools_scroll.setMinimumWidth(0)
        self.tools_scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.tools_scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self.tools = QtWidgets.QWidget(objectName='aiTools')
        self.tools.setAcceptDrops(True)
        layout = QtWidgets.QVBoxLayout(self.tools)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)
        modes = QtWidgets.QHBoxLayout()
        modes.setSpacing(6)
        self.mode_group = QtWidgets.QButtonGroup(self)
        self.mode_buttons = {}
        for mode, text in [('beautify', '美化原图'), ('reference', '参考生新图')]:
            control = button(text, 'aiChoice')
            control.setCheckable(True)
            control.setChecked(mode == self.mode)
            control.clicked.connect(lambda checked=False, value=mode: self._set_mode(value))
            self.mode_group.addButton(control)
            self.mode_buttons[mode] = control
            modes.addWidget(control, 1)
        layout.addLayout(modes)
        layout.addWidget(QtWidgets.QLabel('风格', objectName='aiLabel'))
        styles = QtWidgets.QGridLayout()
        styles.setSpacing(6)
        self.style_group = QtWidgets.QButtonGroup(self)
        self.style_buttons = {}
        for index, (key, label, _) in enumerate(STYLE_PRESETS):
            control = button(label, 'aiChoice')
            control.setCheckable(True)
            control.setChecked(key == self.style_id)
            control.clicked.connect(lambda checked=False, value=key: setattr(self, 'style_id', value))
            self.style_group.addButton(control)
            self.style_buttons[key] = control
            styles.addWidget(control, index // 3, index % 3)
        layout.addLayout(styles)
        refs_heading = QtWidgets.QHBoxLayout()
        self.reference_label = QtWidgets.QLabel('参考图', objectName='aiLabel')
        refs_heading.addWidget(self.reference_label, 1)
        self.choose_references_button = button('添加参考图', callback=self.choose_references)
        refs_heading.addWidget(self.choose_references_button)
        layout.addLayout(refs_heading)
        self.refs_scroll = QtWidgets.QScrollArea()
        self.refs_scroll.setWidgetResizable(True)
        self.refs_scroll.setFixedHeight(84)
        self.refs_scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.refs_scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self.refs_canvas = QtWidgets.QWidget(objectName='aiReferences')
        self.refs_layout = QtWidgets.QHBoxLayout(self.refs_canvas)
        self.refs_layout.setContentsMargins(0, 0, 0, 0)
        self.refs_layout.setSpacing(8)
        self.refs_scroll.setWidget(self.refs_canvas)
        layout.addWidget(self.refs_scroll)
        self._render_references()
        layout.addWidget(QtWidgets.QLabel('提示词', objectName='aiLabel'))
        self.prompt = _PromptEdit(self)
        self.prompt.setPlaceholderText('描述希望的画面或调整…')
        self.prompt.setAccessibleName('AI图片提示词')
        self.prompt.setFixedHeight(88)
        layout.addWidget(self.prompt)
        layout.addWidget(QtWidgets.QLabel('模型', objectName='aiLabel'))
        self.model = QtWidgets.QComboBox()
        self.model.setEditable(True)
        self.model.setLineEdit(_ModelEdit(self))
        self.model.setMinimumWidth(0)
        self.model.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model.setMinimumContentsLength(8)
        self.model.setAccessibleName('生成模型')
        layout.addWidget(self.model)
        layout.addWidget(QtWidgets.QLabel('比例', objectName='aiLabel'))
        self.ratio = QtWidgets.QComboBox()
        for value, label in RATIO_CHOICES:
            self.ratio.addItem(label, value)
        self.ratio.setAccessibleName('生成比例')
        layout.addWidget(self.ratio)
        self.generate_button = button('生成', 'primary', self.generate)
        layout.addWidget(self.generate_button)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(4)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status = QtWidgets.QLabel('', objectName='aiStatus')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.settings_button = button('AI设置', 'minor', lambda: self.settings_requested.emit('ai'))
        layout.addWidget(self.settings_button, alignment=QtCore.Qt.AlignmentFlag.AlignRight)
        layout.addStretch()
        self.tools_scroll.setWidget(self.tools)
        self.body.addWidget(self.tools_scroll)

    def reload_settings(self):
        if not self.session_active:
            return
        try:
            self._settings = deepcopy(self.settings_store.snapshot())
        except Exception:
            self._set_status('无法读取AI设置', True)
            return
        current = self._default_model()
        self.model.clear()
        for value in dict.fromkeys([self._settings.get('generation_model', ''), self._settings.get('refinement_model', '')]):
            if value:
                self.model.addItem(value)
        self.model.setCurrentText(current)
        index = self.ratio.findData(self._settings.get('default_ratio', 'original'))
        self.ratio.setCurrentIndex(max(0, index))
        self._refresh_actions()

    def _default_model(self):
        if self.mode == 'beautify' and self._settings.get('refinement_model'):
            return self._settings['refinement_model']
        return self._settings.get('generation_model', '')

    def _set_mode(self, mode):
        self.mode = mode
        self.reference_label.setText('主参考图' if mode == 'reference' else '参考图')
        self.model.setCurrentText(self._default_model())
        self._render_references()

    def _set_status(self, text='', error=False):
        self.status.setText(str(text)[:300])
        self.status.setObjectName('aiError' if error else 'aiStatus')
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self._update_stage_status()

    def _update_stage_status(self):
        self.stage_status.setText(self.status.text())
        self.stage_status.setObjectName(self.status.objectName())
        self.stage_status.style().unpolish(self.stage_status)
        self.stage_status.style().polish(self.stage_status)
        self.stage_status.setVisible(bool(self.status.text()) and self._narrow and not self.ai_toggle.isChecked())

    def _set_busy(self, busy):
        self.busy = busy
        self.generate_button.setText('生成中…' if busy else '生成')
        self.progress.setVisible(busy)
        for control in [self.prompt, self.model, self.ratio, self.choose_references_button,
                        *self.mode_buttons.values(), *self.style_buttons.values()]:
            control.setEnabled(not busy)
        self._refresh_actions()

    def generate(self):
        if not self.session_active or self.busy or self._commit_pending:
            return
        if self._reference_jobs:
            self._set_status('正在读取参考图')
            return
        try:
            if not self.settings_store.has_api_key():
                self._set_status('请先配置API Key', True)
                self.settings_requested.emit('ai')
                return
            config = deepcopy(self._settings)
            model = self.model.currentText().strip()
            if not model:
                self._set_status('请选择模型', True)
                return
            images = [self.original_bytes] + [ref.data for ref in self.references]
            if any(len(data) > MAX_IMAGE_BYTES for data in images) or sum(map(len, images)) > MAX_REQUEST_BYTES:
                self._set_status('单图上限30MiB，合计上限96MiB', True)
                return
            prompt = build_prompt(self.mode, self.prompt.toPlainText(), config.get('style_prompts', {}).get(self.style_id, ''))
            operation = self.client.generate(endpoint=config['api_endpoint'], api_key=self.settings_store.get_api_key(),
                                             model=model, prompt=prompt, images=images, ratio=self.ratio.currentData())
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
        if self._candidate_mode == 'reference' and action != 'new':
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
        beautify = self._candidate_mode == 'beautify'
        self.overwrite_button.setVisible(has_result and beautify)
        self.new_button.setVisible(has_result and beautify)
        self.add_button.setVisible(has_result and not beautify)
        enabled = has_result and not (self.busy or self._commit_pending or self._candidate_saved)
        for control in (self.overwrite_button, self.new_button, self.add_button):
            control.setEnabled(enabled)
        self.compare_button.setVisible(has_result)
        self.generate_button.setEnabled(not (self.busy or self._commit_pending))
        default = self._settings.get('default_beautify_save', 'new') if hasattr(self, '_settings') else 'new'
        for control, action in [(self.overwrite_button, 'overwrite'), (self.new_button, 'new')]:
            control.setObjectName('primary' if action == default else '')
            control.style().unpolish(control)
            control.style().polish(control)

    def _compare_start(self):
        self._compare_time.start()
        self._compare_before_press = self.compare_button.isChecked()
        self._compare_pressed = True
        self._refresh_preview()

    def _compare_end(self):
        self._compare_pressed = False
        self._refresh_preview()

    def _compare_clicked(self):
        if self._compare_time.isValid() and self._compare_time.elapsed() >= 250:
            self.compare_button.setChecked(self._compare_before_press)

    def _refresh_preview(self, *_):
        original = self._candidate is None or self._compare_pressed or self.compare_button.isChecked()
        self.preview.image = self._original_pixmap if original else self._result_pixmap
        self.preview_label.setText('原图' if original else '生成结果')
        self.preview.update()

    def _render_references(self):
        while self.refs_layout.count():
            item = self.refs_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        images = [None] + self.references
        for index, ref in enumerate(images):
            cell = QtWidgets.QWidget()
            cell.setFixedSize(66, 82)
            thumb = QtWidgets.QLabel(cell)
            thumb.setGeometry(0, 3, 64, 56)
            thumb.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            pixmap = self._original_pixmap if ref is None else QtGui.QPixmap.fromImage(ref.thumbnail)
            thumb.setPixmap(pixmap.scaled(64, 56, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                                          QtCore.Qt.TransformationMode.SmoothTransformation))
            if ref is None:
                label = QtWidgets.QLabel('主参考图' if self.mode == 'reference' else '原图', cell)
                label.setGeometry(0, 62, 66, 20)
                label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            else:
                remove = button(name='aiRemove', glyph='close')
                remove.setParent(cell)
                remove.setGeometry(46, 0, 20, 20)
                remove.setAccessibleName('移除参考图')
                remove.clicked.connect(lambda checked=False, value=ref: self.remove_reference(value))
            self.refs_layout.addWidget(cell)
        self.refs_layout.addStretch()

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
        self._next_reference_token += 1
        worker = _ReferenceLoader(self._next_reference_token, **source)
        self._reference_jobs[worker.token] = worker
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

    def _append_reference(self, ref):
        if any(existing.data == ref.data for existing in self.references):
            self._set_status('已添加这张参考图')
            return
        if len(self.original_bytes) + sum(len(item.data) for item in self.references) + len(ref.data) > MAX_REQUEST_BYTES:
            self._set_status('参考图合计不能超过96MiB', True)
            return
        self.references.append(ref)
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
        menu = QtWidgets.QMenu(self)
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
        if not self.session_active or not isinstance(watched, QtWidgets.QWidget) or not (watched is self or self.isAncestorOf(watched)):
            return super().eventFilter(watched, event)
        kind = event.type()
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
        elif kind == QtCore.QEvent.Type.ContextMenu and not isinstance(watched, (_PromptEdit, _ModelEdit)):
            # QTextEdit dispatches context menus to its viewport first.
            self._paste_menu(self._text_editor(watched), event.globalPos())
            return True
        return super().eventFilter(watched, event)

    def _apply_layout(self, *_):
        expanded = self.ai_toggle.isChecked()
        self._narrow = self.width() < 820
        self.tools_scroll.setVisible(expanded)
        self.tools_scroll.setFixedWidth(max(0, self.panel.width() - 36) if self._narrow else 340)
        self.stage_panel.setVisible(not self._narrow or not expanded)
        self.ai_toggle.setText(('查看图片' if expanded else 'AI工具') if self._narrow else ('收起AI' if expanded else 'AI工具'))
        self._update_stage_status()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.panel.setFixedSize(min(1180, max(240, self.width() - 32)), max(260, min(780, self.height() - 32)))
        if hasattr(self, 'tools_scroll'):
            self._apply_layout()

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_layout()

    def _end_session(self, *_):
        if not self.session_active:
            return
        self.session_active = False
        self._generation_token += 1
        operation, self._operation = self._operation, None
        self._disconnect_operation()
        if operation is not None:
            operation.cancel()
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
