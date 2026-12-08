"""Unified native settings. Draft settings are committed only by Save."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import uuid

from PySide6 import QtCore, QtWidgets

try:
    from .app_settings import RATIO_CHOICES, SettingsError
    from .ai_config import style_entries
    from .ui_controls import ComboBox, SegmentedChoice
    from .image_platforms import PROVIDER_CHOICES, default_profiles
    from .ui import Modal, button, HIDDEN_BAR
except ImportError:
    from app_settings import RATIO_CHOICES, SettingsError
    from ai_config import style_entries
    from ui_controls import ComboBox, SegmentedChoice
    from image_platforms import PROVIDER_CHOICES, default_profiles
    from ui import Modal, button, HIDDEN_BAR


class SettingsDialog(Modal):
    def __init__(self, owner, section='storage'):
        super().__init__(owner, '设置', min(920, owner.width()-48))
        self.owner = owner
        self.store = owner.settings_store
        self.values = deepcopy(self.store.snapshot())
        self._profiles=deepcopy(self.values.get('profiles',default_profiles()))
        self._provider_id=self.values.get('selected_provider','volcengine')
        self._key_drafts={key:None for key,_ in PROVIDER_CHOICES}
        self._alive = True
        self._probe = None
        self._clear_key = False
        self._style_id = None
        self.styles = style_entries(self.values)[:-1]
        self._style_page = 0
        self._loading_style = False
        self.panel.setMaximumHeight(max(300, owner.height()-48))
        self.setObjectName('settingsOverlay')
        self.panel.setStyleSheet('''
            QLineEdit#field {padding:4px 7px;min-height:18px;}
            QPushButton {padding:4px 8px;min-height:18px;}
            QPushButton#aiChoice:checked {background:#e6eefc;color:#225287;border-color:#81a7d9;}
            QListWidget {background:#f7f9fc;border:1px solid #dbe3ee;border-radius:8px;outline:0;padding:3px;}
            QListWidget::item {padding:5px;border:0;border-radius:5px;}
            QListWidget::item:selected {background:#e6eefc;color:#225287;}
            QPlainTextEdit {background:#f7f9fc;border:1px solid #dbe3ee;border-radius:8px;padding:8px;}
            QCheckBox {spacing:8px;padding:3px 0;}
            QPushButton#settingsNav {text-align:left;border:0;background:transparent;padding:10px 8px;}
            QPushButton#settingsNav:checked {background:#e6eefc;color:#225287;font-weight:600;}
            QLabel#settingsSection {font-weight:600;color:#354763;}
        ''')
        body = QtWidgets.QWidget()
        body.setMinimumHeight(0)
        self.body = body
        self.panel_layout.setContentsMargins(18,14,18,14)
        self.panel_layout.setSpacing(10)
        self.content.setSpacing(6)
        self.layout().setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        layout = QtWidgets.QHBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(12)
        navigation = QtWidgets.QWidget()
        self.navigation_panel = navigation
        navigation.setFixedWidth(112 if owner.width()<700 else 140)
        nav = QtWidgets.QVBoxLayout(navigation)
        nav.setContentsMargins(0,0,0,0)
        nav.setSpacing(5)
        self.navigation = {}
        self.stack = QtWidgets.QStackedWidget()
        self.stack.setMinimumWidth(0)
        for index,(key,label) in enumerate((('storage','存储与导出'),('ai','AI 接口设置'),('styles','风格预设'),('general','常规与效率'))):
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
        self._build_styles()
        self._build_general()
        self.status = QtWidgets.QLabel()
        self.status.setFixedHeight(20)
        self.status.setMinimumWidth(0)
        self.status.setStyleSheet('color:#9c4141;')
        self.status.hide()
        self.content.addWidget(self.status)
        self.footer.addWidget(button('取消', callback=self.reject))
        self.save_button = button('保存', 'primary', self.save)
        self.footer.addWidget(self.save_button)
        self.select_section(tuple(self.navigation).index(section) if section in self.navigation else 0)
        if getattr(self.store,'load_error',''):
            self.show_error(self.store.load_error)
        self.owner.installEventFilter(self)

    def _page(self):
        canvas = QtWidgets.QWidget(objectName='settingsPage')
        canvas.setStyleSheet('QWidget#settingsPage {background:white;}')
        canvas.setMinimumSize(0, 0)
        layout = QtWidgets.QVBoxLayout(canvas)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(6)
        self.stack.addWidget(canvas)
        return layout

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.panel.setFixedSize(min(920, max(300, self.width()-48)), max(280, min(600, self.height()-48)))
        if hasattr(self, 'navigation_panel'):
            self.navigation_panel.setFixedWidth(112 if self.width()<700 else 140)
        if hasattr(self, 'style_list'):
            self._render_style_list()

    def eventFilter(self, watched, event):
        kind=event.type()
        if watched is self.owner and self._alive and kind in (QtCore.QEvent.Type.Resize,QtCore.QEvent.Type.Move):
            self.setGeometry(QtCore.QRect(self.owner.mapToGlobal(QtCore.QPoint()),self.owner.size()))
        elif hasattr(self,'style_list') and watched is self.style_list.viewport() and kind==QtCore.QEvent.Type.Resize:
            self._render_style_list()
        return super().eventFilter(watched,event)

    @staticmethod
    def _field(label, control):
        box=QtWidgets.QWidget()
        box.setMinimumWidth(0)
        layout=QtWidgets.QVBoxLayout(box)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(3)
        layout.addWidget(QtWidgets.QLabel(label,objectName='settingsSection'))
        layout.addWidget(control)
        return box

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
        widget=ComboBox()
        widget.setMinimumWidth(0)
        for key,label in options:
            widget.addItem(label,key)
        index=widget.findData(value)
        widget.setCurrentIndex(max(0,index))
        return widget

    def _build_storage(self):
        page=self._page()
        self.root_path=self._line()
        self.root_path.setReadOnly(True)
        self.refresh_binding()
        page.addWidget(self._field('数据保存目录',self.root_path))
        controls=QtWidgets.QHBoxLayout()
        self.change_root_button=button('更换目录',callback=self.choose_root)
        self.unlink_button=button('解除绑定',callback=self.unlink_root)
        self.unlink_button.setEnabled(bool(self.owner.store.binding))
        controls.addWidget(self.change_root_button)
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
        options=QtWidgets.QHBoxLayout()
        options.setSpacing(6)
        options.addWidget(self.absolute_paths)
        options.addWidget(self.grouped)
        options.addStretch()
        page.addLayout(options)
        page.addWidget(button('导出说明文档',callback=self.owner.export_index),alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        page.addStretch()

    def _build_ai(self):
        page=self._page()
        heading=QtWidgets.QHBoxLayout()
        heading.addWidget(QtWidgets.QLabel('API Key',objectName='settingsSection'),1)
        self.provider_selector=self._combo(PROVIDER_CHOICES,self._provider_id)
        self.provider_selector.setAccessibleName('API平台')
        self.provider_selector.setMaximumWidth(160)
        heading.addWidget(self.provider_selector)
        page.addLayout(heading)
        key_row=QtWidgets.QHBoxLayout()
        key_row.setSpacing(5)
        self.api_key=self._line(placeholder='已保存' if self.store.has_api_key() else '输入 API Key')
        self.api_key.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.api_key.setMaxLength(4096)
        self.api_key.textEdited.connect(lambda _:setattr(self,'_clear_key',False))
        key_row.addWidget(self.api_key,1)
        self.probe_button=button('测试连接',callback=self.test_connection)
        key_row.addWidget(self.probe_button)
        key_row.addWidget(button('清除',callback=self.clear_api_key))
        page.addLayout(key_row)
        self.endpoint=self._line(self.values['api_endpoint'])
        page.addWidget(self._field('Endpoint',self.endpoint))
        self.model=self._line(self.values['generation_model'])
        self.refinement_model=self._line(self.values['refinement_model'],'留空使用默认模型')
        models=QtWidgets.QHBoxLayout()
        models.setSpacing(10)
        models.addWidget(self._field('默认生图模型',self.model),1)
        models.addWidget(self._field('精修模型（可选）',self.refinement_model),1)
        page.addLayout(models)
        choices=QtWidgets.QHBoxLayout()
        choices.setSpacing(10)
        self.ratio=self._combo(RATIO_CHOICES,self.values['default_ratio'])
        self.beautify_save=SegmentedChoice((('new','存为新图'),('overwrite','覆盖原图')),self.values['default_beautify_save'])
        choices.addWidget(self._field('默认比例',self.ratio),1)
        choices.addWidget(self._field('美化默认保存',self.beautify_save),1)
        page.addLayout(choices)
        self.probe_status=QtWidgets.QLabel()
        self.probe_status.setMinimumWidth(0)
        self.probe_status.setFixedHeight(20)
        self.probe_status.setStyleSheet('color:#61748e;')
        page.addWidget(self.probe_status)
        page.addStretch()
        self._load_provider()
        self.provider_selector.currentIndexChanged.connect(self._change_provider)

    def _stash_provider(self):
        self._profiles[self._provider_id]={
            'api_endpoint':self.endpoint.text().strip(),
            'generation_model':self.model.text().strip(),
            'refinement_model':self.refinement_model.text().strip(),
        }
        self._key_drafts[self._provider_id]=self.api_key.text().strip() or ('' if self._clear_key else None)

    def _load_provider(self):
        profile=self._profiles[self._provider_id]
        for control,key in ((self.endpoint,'api_endpoint'),(self.model,'generation_model'),(self.refinement_model,'refinement_model')):
            control.setText(profile[key]);control.setCursorPosition(0)
        draft=self._key_drafts[self._provider_id]
        self._clear_key=draft==''
        self.api_key.setText(draft or '')
        self.api_key.setPlaceholderText('保存后清除' if draft=='' else ('已保存' if self.store.has_api_key(self._provider_id) else '输入 API Key'))
        self.probe_status.clear()

    def _change_provider(self,*_):
        if self._probe:
            blocker=QtCore.QSignalBlocker(self.provider_selector)
            self.provider_selector.setCurrentIndex(self.provider_selector.findData(self._provider_id))
            return
        self._stash_provider()
        self._provider_id=self.provider_selector.currentData()
        self._load_provider()

    def _build_styles(self):
        page=self._page()
        columns=QtWidgets.QHBoxLayout()
        columns.setSpacing(12)
        left=QtWidgets.QWidget()
        left.setMinimumWidth(95)
        left.setMaximumWidth(180)
        items=QtWidgets.QVBoxLayout(left)
        items.setContentsMargins(0,0,0,0)
        items.setSpacing(5)
        self.style_list=QtWidgets.QListWidget()
        self.style_list.setMinimumSize(0,0)
        self.style_list.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.style_list.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self.style_list.currentItemChanged.connect(self.change_style)
        items.addWidget(self.style_list,1)
        self.add_style_button=button('+ 新增风格',callback=self.add_style)
        items.addWidget(self.add_style_button)
        actions=QtWidgets.QHBoxLayout()
        actions.setSpacing(3)
        self.style_previous=button('‹',callback=lambda:self._page_styles(-1))
        self.style_next=button('›',callback=lambda:self._page_styles(1))
        self.delete_style_button=button('删除',callback=self.delete_style)
        actions.addWidget(self.style_previous)
        actions.addWidget(self.style_next)
        actions.addWidget(self.delete_style_button,1)
        items.addLayout(actions)
        columns.addWidget(left,1)
        right=QtWidgets.QVBoxLayout()
        right.setSpacing(5)
        self.style_name=self._line()
        self.style_name.setMaxLength(max(32767,max((len(v['name']) for v in self.styles),default=0)))
        self.style_name.textEdited.connect(self._rename_selected)
        right.addWidget(self._field('风格名称',self.style_name))
        self._label(right,'提示词模板')
        self.style_editor=QtWidgets.QPlainTextEdit()
        self.style_editor.setMinimumSize(0,30)
        self.style_editor.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.style_editor.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        right.addWidget(self.style_editor,1)
        columns.addLayout(right,2)
        page.addLayout(columns,1)
        self._render_style_list()
        self.style_list.viewport().installEventFilter(self)

    def _rename_selected(self, name):
        current=self.style_list.currentItem()
        if current and self._style_id!='none':
            current.setText(name or '未命名风格')
            current.setToolTip(name)

    def _flush_style(self):
        if self._style_id and self._style_id!='none':
            item=next((v for v in self.styles if v['id']==self._style_id),None)
            if item is not None:
                item['name']=self.style_name.text()
                item['prompt']=self.style_editor.toPlainText()

    def _style_capacity(self):
        return max(1, self.style_list.viewport().height()//30)

    def _render_style_list(self, select=None):
        self._flush_style()
        entries=self.styles+[{'id':'none','name':'无','prompt':''}]
        capacity=self._style_capacity()
        if select:
            index=next((i for i,v in enumerate(entries) if v['id']==select),0)
            self._style_page=index//capacity
        self._style_page=min(self._style_page,(len(entries)-1)//capacity)
        self._loading_style=True
        self.style_list.clear()
        start=self._style_page*capacity
        for entry in entries[start:start+capacity]:
            item=QtWidgets.QListWidgetItem(entry['name'] or '未命名风格')
            item.setData(QtCore.Qt.ItemDataRole.UserRole,entry['id'])
            item.setToolTip(entry['name'])
            item.setSizeHint(QtCore.QSize(0,30))
            self.style_list.addItem(item)
        self._loading_style=False
        chosen=next((i for i in range(self.style_list.count()) if self.style_list.item(i).data(QtCore.Qt.ItemDataRole.UserRole)==(select or self._style_id)),0)
        self._style_id=None
        self.style_list.setCurrentRow(chosen)
        self.style_previous.setEnabled(start>0)
        self.style_next.setEnabled(start+capacity<len(entries))

    def _page_styles(self, delta):
        self._flush_style()
        self._style_page+=delta
        self._render_style_list()

    def add_style(self):
        modal=Modal(self,'新增风格',360)
        field=self._line(placeholder='风格名称')
        modal.content.addWidget(field)
        error=QtWidgets.QLabel()
        modal.content.addWidget(error)
        def create():
            name=field.text().strip()
            if not name:
                error.setText('请填写风格名称。')
                return
            self._flush_style()
            key=uuid.uuid4().hex
            self.styles.append({'id':key,'name':name,'prompt':''})
            self._render_style_list(select=key)
            modal.accept()
            self.style_editor.setFocus()
        modal.footer.addWidget(button('取消',callback=modal.reject))
        modal.footer.addWidget(button('新增','primary',create))
        modal.open()
        field.setFocus()
        self._new_style_dialog=modal

    def delete_style(self):
        if self._style_id and self._style_id!='none':
            self.styles[:]=[v for v in self.styles if v['id']!=self._style_id]
            self._style_id=None
            self._render_style_list()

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
        if self._loading_style:
            return
        self._flush_style()
        current=self.style_list.currentItem()
        self._style_id=current.data(QtCore.Qt.ItemDataRole.UserRole) if current else 'none'
        entry=next((v for v in self.styles if v['id']==self._style_id),{'name':'无','prompt':''})
        self.style_name.setText(entry['name'])
        self.style_editor.setPlainText(entry['prompt'])
        locked=self._style_id=='none'
        self.style_name.setReadOnly(locked)
        self.style_editor.setReadOnly(locked)
        self.delete_style_button.setEnabled(not locked)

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
        self.status.setToolTip(str(message))
        self.status.setText(self.status.fontMetrics().elidedText(str(message),QtCore.Qt.TextElideMode.ElideRight,self.stack.width()))
        self.status.show()

    def test_connection(self):
        if self._probe:
            return
        try:
            key='' if self._clear_key else (self.api_key.text().strip() or self.store.get_api_key(self._provider_id))
            if not key:
                self.probe_status.setText('请填写 API Key。')
                return
            self.probe_button.setEnabled(False)
            self.provider_selector.setEnabled(False)
            self.probe_status.setText('正在检测…')
            operation=self.owner.image_client.probe(endpoint=self.endpoint.text().strip(),api_key=key,provider=self._provider_id)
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
                    self.provider_selector.setEnabled(True)
            operation.succeeded.connect(success)
            operation.failed.connect(failure)
            operation.finished.connect(finish)
        except Exception:
            self.probe_button.setEnabled(True)
            self.provider_selector.setEnabled(True)
            self.probe_status.setText('无法检测，请检查配置。')

    def save(self):
        self._flush_style()
        self._stash_provider()
        changes={
            'export_directory':self.export_path.text().strip(),
            'description_include_absolute_paths':self.absolute_paths.isChecked(),
            'description_grouped':self.grouped.isChecked(),
            'always_on_top':self.always_on_top.isChecked(),
            'paste_image_naming':self.naming.currentData(),
            'selected_provider':self._provider_id,
            'profiles':self._profiles,
            'default_ratio':self.ratio.currentData(),
            'default_beautify_save':self.beautify_save.currentData(),
            'styles':self.styles,
        }
        try:
            self.store.update(changes,api_keys=self._key_drafts)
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
        self.owner.removeEventFilter(self)
        if self._probe:
            self._probe.cancel()
            self._probe=None
        # Clear transient text without changing the persisted encrypted Key.
        if hasattr(self,'api_key'):
            self.api_key.clear()
        self._key_drafts.clear()
        super().done(result)
