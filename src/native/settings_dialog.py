"""Unified native settings. Draft settings are committed only by Save."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from PySide6 import QtCore, QtWidgets

try:
    from .app_settings import STYLE_PRESETS, RATIO_CHOICES, SettingsError
    from .ui import Modal, button, HIDDEN_BAR
except ImportError:
    from app_settings import STYLE_PRESETS, RATIO_CHOICES, SettingsError
    from ui import Modal, button, HIDDEN_BAR


class SettingsDialog(Modal):
    def __init__(self, owner, section='storage'):
        super().__init__(owner, '设置', min(920, owner.width()-48))
        self.owner = owner
        self.store = owner.settings_store
        self.values = deepcopy(self.store.snapshot())
        self._alive = True
        self._probe = None
        self._clear_key = False
        self._style_id = None
        self.panel.setMaximumHeight(max(300, owner.height()-48))
        self.setObjectName('settingsOverlay')
        self.panel.setStyleSheet('''
            QComboBox {background:#f7f9fc;border:1px solid #dbe3ee;border-radius:7px;padding:7px;min-height:19px;}
            QComboBox::drop-down {border:0;width:20px;}
            QComboBox QAbstractItemView {background:white;selection-background-color:#e6eefc;color:#26364c;}
            QPlainTextEdit {background:#f7f9fc;border:1px solid #dbe3ee;border-radius:8px;padding:8px;}
            QCheckBox {spacing:8px;padding:3px 0;}
            QPushButton#settingsNav {text-align:left;border:0;background:transparent;padding:10px 8px;}
            QPushButton#settingsNav:checked {background:#e6eefc;color:#225287;font-weight:600;}
            QLabel#settingsSection {font-weight:600;color:#354763;}
        ''')
        body = QtWidgets.QWidget()
        body.setMinimumHeight(min(430, max(140, owner.height()-270)))
        layout = QtWidgets.QHBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(20)
        navigation = QtWidgets.QWidget()
        navigation.setFixedWidth(124 if owner.width()<700 else 150)
        nav = QtWidgets.QVBoxLayout(navigation)
        nav.setContentsMargins(0,0,0,0)
        nav.setSpacing(5)
        self.navigation = {}
        self.stack = QtWidgets.QStackedWidget()
        self.stack.setMinimumWidth(0)
        for index,(key,label) in enumerate((('storage','存储与导出'),('ai','AI 生图设置'),('general','常规与效率'))):
            control = button(label, 'settingsNav', lambda checked=False,i=index:self.select_section(i))
            control.setCheckable(True)
            nav.addWidget(control)
            self.navigation[key] = control
        nav.addStretch()
        layout.addWidget(navigation)
        layout.addWidget(self.stack,1)
        self.content.addWidget(body,1)
        self._build_storage()
        self._build_ai()
        self._build_general()
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet('color:#9c4141;')
        self.status.hide()
        self.content.addWidget(self.status)
        self.footer.addWidget(button('取消', callback=self.reject))
        self.save_button = button('保存', 'primary', self.save)
        self.footer.addWidget(self.save_button)
        self.select_section(tuple(self.navigation).index(section) if section in self.navigation else 0)
        if getattr(self.store,'load_error',''):
            self.show_error(self.store.load_error)

    def _page(self):
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        canvas = QtWidgets.QWidget(objectName='settingsPage')
        canvas.setStyleSheet('QWidget#settingsPage {background:white;}')
        canvas.setMinimumWidth(0)
        layout = QtWidgets.QVBoxLayout(canvas)
        layout.setContentsMargins(0,0,8,0)
        layout.setSpacing(10)
        scroll.setWidget(canvas)
        self.stack.addWidget(scroll)
        return layout

    @staticmethod
    def _label(layout, text):
        value=QtWidgets.QLabel(text,objectName='settingsSection')
        layout.addWidget(value)

    @staticmethod
    def _line(text='', placeholder=''):
        value=QtWidgets.QLineEdit(str(text),objectName='field')
        value.setPlaceholderText(placeholder)
        value.setMinimumWidth(0)
        value.setCursorPosition(0)
        return value

    @staticmethod
    def _combo(options, value):
        widget=QtWidgets.QComboBox()
        widget.setMinimumWidth(0)
        for key,label in options:
            widget.addItem(label,key)
        index=widget.findData(value)
        widget.setCurrentIndex(max(0,index))
        return widget

    def _build_storage(self):
        page=self._page()
        self._label(page,'数据保存目录')
        self.root_path=self._line()
        self.root_path.setReadOnly(True)
        self.refresh_binding()
        page.addWidget(self.root_path)
        controls=QtWidgets.QHBoxLayout()
        self.change_root_button=button('更换目录',callback=self.choose_root)
        controls.addWidget(self.change_root_button)
        self.unlink_button=button('解除绑定',callback=self.unlink_root)
        self.unlink_button.setEnabled(bool(self.owner.store.binding))
        controls.addWidget(self.unlink_button)
        controls.addStretch()
        page.addLayout(controls)
        self._label(page,'默认导出位置')
        self.export_path=self._line(self.values['export_directory'],'每次选择')
        export_row=QtWidgets.QHBoxLayout()
        export_row.addWidget(self.export_path,1)
        export_row.addWidget(button('选择目录',callback=self.choose_export_directory))
        page.addLayout(export_row)
        self._label(page,'备份与恢复')
        backup=QtWidgets.QHBoxLayout()
        self.export_backup_button=button('导出备份',callback=self.owner.export_backup)
        self.restore_button=button('导入恢复备份',callback=self.owner.restore_backup)
        backup.addWidget(self.export_backup_button)
        backup.addWidget(self.restore_button)
        backup.addStretch()
        page.addLayout(backup)
        self._label(page,'说明文档格式')
        self.absolute_paths=QtWidgets.QCheckBox('附带绝对路径')
        self.absolute_paths.setChecked(self.values['description_include_absolute_paths'])
        self.grouped=QtWidgets.QCheckBox('按分组排版')
        self.grouped.setChecked(self.values['description_grouped'])
        page.addWidget(self.absolute_paths)
        page.addWidget(self.grouped)
        page.addWidget(button('导出说明文档',callback=self.owner.export_index),alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        page.addStretch()

    def _build_ai(self):
        page=self._page()
        self._label(page,'火山方舟 API Key')
        key_row=QtWidgets.QHBoxLayout()
        self.api_key=self._line(placeholder='已保存' if self.store.has_api_key() else '输入 API Key')
        self.api_key.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.api_key.setMaxLength(4096)
        self.api_key.textEdited.connect(lambda _:setattr(self,'_clear_key',False))
        key_row.addWidget(self.api_key,1)
        key_row.addWidget(button('清除',callback=self.clear_api_key))
        page.addLayout(key_row)
        self._label(page,'Endpoint')
        self.endpoint=self._line(self.values['api_endpoint'])
        page.addWidget(self.endpoint)
        self._label(page,'默认生图模型')
        self.model=self._line(self.values['generation_model'])
        page.addWidget(self.model)
        self._label(page,'精修模型')
        self.refinement_model=self._line(self.values['refinement_model'],'可选')
        page.addWidget(self.refinement_model)
        connection=QtWidgets.QHBoxLayout()
        self.probe_button=button('测试连接',callback=self.test_connection)
        connection.addWidget(self.probe_button)
        self.probe_status=QtWidgets.QLabel()
        self.probe_status.setWordWrap(True)
        connection.addWidget(self.probe_status,1)
        page.addLayout(connection)
        self._label(page,'生成与保存')
        self.ratio=self._combo(RATIO_CHOICES,self.values['default_ratio'])
        page.addWidget(self.ratio)
        self.beautify_save=self._combo((('new','存为新图'),('overwrite','覆盖原图')),self.values['default_beautify_save'])
        page.addWidget(self.beautify_save)
        self._label(page,'风格预设')
        self.style_selector=QtWidgets.QComboBox()
        for key,label,_ in STYLE_PRESETS:
            self.style_selector.addItem(label,key)
        page.addWidget(self.style_selector)
        self.style_editor=QtWidgets.QPlainTextEdit()
        self.style_editor.setMaximumBlockCount(100)
        self.style_editor.setMinimumHeight(94)
        self.style_editor.setMaximumHeight(150)
        self.style_editor.setVerticalScrollBarPolicy(HIDDEN_BAR)
        page.addWidget(self.style_editor)
        self.style_selector.currentIndexChanged.connect(self.change_style)
        self.change_style()
        page.addStretch()

    def _build_general(self):
        page=self._page()
        self._label(page,'窗口行为')
        self.always_on_top=QtWidgets.QCheckBox('窗口置顶')
        self.always_on_top.setChecked(self.values['always_on_top'])
        page.addWidget(self.always_on_top)
        self._label(page,'粘贴图片命名')
        self.naming=self._combo((('sequence','序号命名'),('timestamp','时间戳命名')),self.values['paste_image_naming'])
        page.addWidget(self.naming)
        self._label(page,'空间维护')
        self.cleanup_button=button('清理孤儿文件与临时缓存',callback=self.owner.cleanup_storage)
        page.addWidget(self.cleanup_button,alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        page.addStretch()

    def select_section(self,index):
        self.stack.setCurrentIndex(index)
        for i,control in enumerate(self.navigation.values()):
            control.setChecked(i==index)

    def change_style(self,*_):
        if self._style_id is not None:
            self.values['style_prompts'][self._style_id]=self.style_editor.toPlainText()
        self._style_id=self.style_selector.currentData()
        self.style_editor.setPlainText(self.values['style_prompts'][self._style_id])
        self.style_editor.setReadOnly(self._style_id=='none')

    def clear_api_key(self):
        self._clear_key=True
        self.api_key.clear()
        self.api_key.setPlaceholderText('保存后清除')

    def refresh_binding(self):
        binding=self.owner.store.binding
        self.root_path.setText(binding['path'] if binding else '')
        self.root_path.setPlaceholderText('尚未设置')
        self.root_path.setCursorPosition(0)
        if hasattr(self,'unlink_button'):
            self.unlink_button.setEnabled(bool(binding))

    def choose_root(self):
        current=self.owner.store.binding
        path=QtWidgets.QFileDialog.getExistingDirectory(self,'选择保存目录',current['path'] if current else '')
        if path:
            self.owner.set_storage_directory(Path(path),lambda:self.refresh_binding() if self._alive else None)

    def unlink_root(self):
        self.owner.clear_storage_directory(lambda:self.refresh_binding() if self._alive else None)

    def choose_export_directory(self):
        path=QtWidgets.QFileDialog.getExistingDirectory(self,'选择导出目录',self.export_path.text())
        if path:
            self.export_path.setText(path)

    def show_error(self,message):
        self.show_status(message,True)

    def show_status(self,message,error=False):
        self.status.setStyleSheet('color:#9c4141;' if error else 'color:#547398;')
        self.status.setText(str(message))
        self.status.show()

    def test_connection(self):
        if self._probe:
            return
        try:
            key='' if self._clear_key else (self.api_key.text().strip() or self.store.get_api_key())
            if not key:
                self.probe_status.setText('请填写 API Key。')
                return
            self.probe_button.setEnabled(False)
            self.probe_status.setText('正在检测…')
            operation=self.owner.image_client.probe(endpoint=self.endpoint.text().strip(),api_key=key)
            self._probe=operation
            def success(result):
                if self._alive:
                    self.probe_status.setText('连接正常，鉴权通过。' if result.get('authenticated') else '服务可达，鉴权未确认。')
            def failure(message):
                if self._alive:
                    self.probe_status.setText(str(message))
            def finish():
                self._probe=None
                if self._alive:
                    self.probe_button.setEnabled(True)
            operation.succeeded.connect(success)
            operation.failed.connect(failure)
            operation.finished.connect(finish)
        except Exception:
            self.probe_button.setEnabled(True)
            self.probe_status.setText('无法检测，请检查配置。')

    def save(self):
        self.change_style()
        changes={
            'export_directory':self.export_path.text().strip(),
            'description_include_absolute_paths':self.absolute_paths.isChecked(),
            'description_grouped':self.grouped.isChecked(),
            'always_on_top':self.always_on_top.isChecked(),
            'paste_image_naming':self.naming.currentData(),
            'api_endpoint':self.endpoint.text().strip(),
            'generation_model':self.model.text().strip(),
            'refinement_model':self.refinement_model.text().strip(),
            'default_ratio':self.ratio.currentData(),
            'default_beautify_save':self.beautify_save.currentData(),
            'style_prompts':self.values['style_prompts'],
        }
        key=self.api_key.text().strip() or ('' if self._clear_key else None)
        try:
            self.store.update(changes,api_key=key)
            self.owner.apply_settings()
        except SettingsError as exc:
            self.show_error(str(exc))
            return
        except Exception:
            self.show_error('保存设置失败，原配置已保留。')
            return
        self.accept()
        self.owner.notify('设置已保存。')

    def done(self,result):
        self._alive=False
        if self._probe:
            self._probe.cancel()
            self._probe=None
        # Clear transient text without changing the persisted encrypted Key.
        if hasattr(self,'api_key'):
            self.api_key.clear()
        super().done(result)
