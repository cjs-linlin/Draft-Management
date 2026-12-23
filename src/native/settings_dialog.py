"""Unified native settings. Draft settings are committed only by Save."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import uuid

from PySide6 import QtCore, QtWidgets

try:
    from .app_settings import RATIO_CHOICES, SettingsError
    from .ai_config import style_entries
    from .ui_controls import CheckBox, ComboBox, SegmentedChoice, SettingsPageHeader, StatusPill
    from .ui_baseline import pixels
    from .interaction_feedback import install_list_feedback
    from .image_platforms import ALL_PROVIDER_CHOICES, default_profiles
    from .ui import Modal, button, HIDDEN_BAR
except ImportError:
    from app_settings import RATIO_CHOICES, SettingsError
    from ai_config import style_entries
    from ui_controls import CheckBox, ComboBox, SegmentedChoice, SettingsPageHeader, StatusPill
    from ui_baseline import pixels
    from interaction_feedback import install_list_feedback
    from image_platforms import ALL_PROVIDER_CHOICES, default_profiles
    from ui import Modal, button, HIDDEN_BAR


class SettingsDialog(Modal):
    SECTIONS = (
        ('storage', '存储与导出', 'folder', '管理保存目录、完整备份与说明文档。'),
        ('ai', 'AI 接口设置', 'link', '配置服务商、模型与图片生成偏好。'),
        ('styles', '风格预设', 'image', '管理风格名称与提示词模板。'),
        ('general', '常规与效率', 'settings', '设置窗口行为、命名方式与空间维护。'),
    )

    def __init__(self, owner, section='storage'):
        super().__init__(owner, '设置', full_page=True)
        self.owner = owner
        self.store = owner.settings_store
        self.values = deepcopy(self.store.snapshot())
        self._profiles=deepcopy(self.values.get('profiles',default_profiles()))
        self._provider_id=self.values.get('selected_provider','volcengine')
        self._key_drafts={key:None for key,_ in ALL_PROVIDER_CHOICES}
        self._text_ai_key_draft = None
        self._clear_text_ai_key = False
        self._text_ai_probe = None
        self._alive = True
        self._probe = None
        self._clear_key = False
        self._style_id = None
        self.styles = style_entries(self.values)[:-1]
        self._loading_style = False
        # Appearance is supplied by the project ui-kit's native adapter.
        # This module owns page structure and business state only.
        self.panel.setProperty('uiClass', 'settings-page')
        self.title.setObjectName('settingsPageTitle')
        self.back_button.setObjectName('pageBack')
        self.back_button.setAccessibleName('返回')
        self.heading.setSpacing(8)
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.panel_layout.setContentsMargins(16, 16, 16, 16)
        self.panel_layout.setSpacing(0)
        self.body = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        navigation = QtWidgets.QFrame(objectName='settingsNavigation')
        self.navigation_panel = navigation
        nav = QtWidgets.QVBoxLayout(navigation)
        nav.setContentsMargins(12, 12, 12, 12)
        nav.setSpacing(0)
        self.panel_layout.removeItem(self.heading)
        nav.addLayout(self.heading)
        nav.addSpacing(pixels('l5-nav-heading-gap'))
        navigation_list=QtWidgets.QWidget()
        nav_items=QtWidgets.QVBoxLayout(navigation_list)
        nav_items.setContentsMargins(0,0,0,0)
        nav_items.setSpacing(pixels('l5-nav-item-gap'))
        self.navigation = {}
        self.stack = QtWidgets.QStackedWidget()
        self.stack.setMinimumWidth(0)
        self.stack.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored,
                                 QtWidgets.QSizePolicy.Policy.Ignored)
        for index,(key,label,glyph,_) in enumerate(self.SECTIONS):
            control = button(label, 'settingsNav', lambda checked=False,i=index:self.select_section(i), glyph=glyph)
            control.setCheckable(True)
            control.setAccessibleName(label)
            control.setIconSize(QtCore.QSize(16, 16))
            control.setFixedHeight(pixels('l5-nav-item-height'))
            nav_items.addWidget(control)
            self.navigation[key] = control
        nav.addWidget(navigation_list)
        nav.addStretch()
        layout.addWidget(navigation)
        form = QtWidgets.QFrame(objectName='settingsForm')
        self.form_layout = QtWidgets.QVBoxLayout(form)
        self.form_layout.setContentsMargins(0, 0, 0, 0)
        self.form_layout.setSpacing(0)
        self.section_header = SettingsPageHeader()
        self.form_layout.addWidget(self.section_header)
        self.content_scroll = QtWidgets.QScrollArea(objectName='settingsContent')
        self.content_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.content_scroll.setWidgetResizable(True)
        self.content_scroll.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self.content_scroll.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.content_scroll.setWidget(self.stack)
        # QScrollArea.setWidget enables palette filling by default. The shared
        # settingsForm island supplies the surface for this single scroll area.
        self.stack.setAutoFillBackground(False)
        self.content_scroll.viewport().setAutoFillBackground(False)
        self.form_layout.addWidget(self.content_scroll, 1)
        layout.addWidget(form, 1)
        self.content.addWidget(self.body, 1)
        self.panel_layout.setStretchFactor(self.content, 1)
        self.page_layouts = []
        self.form_groups = {}
        self._build_storage()
        self._build_ai()
        self._build_styles()
        self._build_general()
        self.status = QtWidgets.QLabel(objectName='settingsStatus')
        self.status.setFixedHeight(20)
        self.status.setMinimumWidth(0)
        self.status.setProperty('uiTone', 'danger')
        self.status.hide()
        self.form_layout.addWidget(self.status)
        footer = QtWidgets.QFrame(objectName='settingsFooter')
        self.panel_layout.removeItem(self.footer)
        self.footer.setContentsMargins(16, 12, 16, 12)
        footer.setLayout(self.footer)
        self.form_layout.addWidget(footer)
        self.cancel_button = button('取消', callback=self.reject)
        self.footer.addWidget(self.cancel_button)
        self.save_button = button('保存设置', 'primary', self.save)
        self.footer.addWidget(self.save_button)
        self.select_section(tuple(self.navigation).index(section) if section in self.navigation else 0)
        if getattr(self.store,'load_error',''):
            self.show_error(self.store.load_error)
        for control in self.stack.findChildren(QtWidgets.QWidget):
            control.installEventFilter(self)
        self._adapt_layout()

    def _page(self, section, maximum_width=600):
        canvas = QtWidgets.QWidget()
        canvas.setMinimumSize(0, 0)
        outer = QtWidgets.QHBoxLayout(canvas)
        form = QtWidgets.QWidget()
        form.setMaximumWidth(maximum_width)
        form.setMinimumWidth(0)
        layout = QtWidgets.QVBoxLayout(form)
        layout.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(form, 1)
        outer.addStretch()
        self.stack.addWidget(canvas)
        self.page_layouts.append((outer, layout))
        self.form_groups[section] = []
        return layout

    def _adapt_layout(self):
        narrow = self.width() < 700
        self.navigation_panel.setFixedWidth(144 if narrow else 220)
        self.navigation_panel.layout().setContentsMargins(8 if narrow else 12, 16, 8 if narrow else 12, 16)
        self.panel_layout.setContentsMargins(16,16,16,16)
        self.body.layout().setSpacing(12)
        self.footer.setContentsMargins(pixels('l5-body-pad-x'),16,pixels('l5-body-pad-x'),16)
        for outer, layout in self.page_layouts:
            outer.setContentsMargins(pixels('l5-body-pad-x'),pixels('l5-body-pad-y'),
                                     pixels('l5-body-pad-x'),pixels('l5-body-pad-y'))
            layout.setSpacing(pixels('l5-group-gap'))
        if self.stack.currentIndex() == 2:
            self._refresh_style_tooltips()
        self._update_content_height()

    def _update_content_height(self):
        page = self.stack.currentWidget()
        if page is not None:
            page.layout().activate()
            # The style editor is a viewport-filling workspace: only its list
            # and text editor scroll, while both bottom actions stay visible.
            self.stack.setMinimumHeight(0 if self.stack.currentIndex()==2
                                        else max(0, page.minimumSizeHint().height()))

    def _ensure_visible(self, control):
        if self._alive and self.stack.isAncestorOf(control):
            # QScrollArea.ensureWidgetVisible follows a line editor's cursor
            # rectangle; that can leave its border clipped at the viewport.
            # Keep the entire shared-height control in view instead.
            bar=self.content_scroll.verticalScrollBar()
            top=control.mapTo(self.stack,QtCore.QPoint()).y()
            height=self.content_scroll.viewport().height()
            margin=pixels('l5-label-gap')
            if control.height()+margin*2 > height:
                bar.setValue(top-margin)
            elif top < bar.value()+margin:
                bar.setValue(top-margin)
            elif top+control.height() > bar.value()+height-margin:
                bar.setValue(top+control.height()-height+margin)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'save_button'):
            self._adapt_layout()

    def eventFilter(self, watched, event):
        if watched is getattr(self, '_style_viewport', None) and self._alive and event.type() == QtCore.QEvent.Type.Resize:
            self._refresh_style_tooltips()
        elif self._alive and event.type() == QtCore.QEvent.Type.LayoutRequest and watched is self.stack.currentWidget():
            self._update_content_height()
        elif self._alive and event.type() == QtCore.QEvent.Type.FocusIn:
            self._ensure_visible(watched)
        return super().eventFilter(watched, event)

    @staticmethod
    def _field(label, control):
        box=QtWidgets.QWidget(objectName='settingsGroup')
        box.setMinimumWidth(0)
        box.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        layout=QtWidgets.QVBoxLayout(box)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(pixels('l5-label-gap'))
        caption = QtWidgets.QLabel(label,objectName='settingsSection')
        caption.setBuddy(control)
        layout.addWidget(caption)
        if control.maximumWidth() < 600:
            layout.addWidget(control,alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        else:
            layout.addWidget(control)
        return box

    def _add_group(self, page, section, group, stretch=0):
        self.form_groups[section].append(group)
        page.addWidget(group, stretch)
        return group

    @staticmethod
    def _row():
        box=QtWidgets.QWidget()
        box.setMinimumWidth(0)
        layout=QtWidgets.QHBoxLayout(box)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(pixels('l5-label-gap'))
        return box, layout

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
        page=self._page('storage')
        self.root_path=self._line()
        self.root_path.setReadOnly(True)
        data_controls=QtWidgets.QWidget()
        data_layout=QtWidgets.QVBoxLayout(data_controls)
        data_layout.setContentsMargins(0,0,0,0)
        data_layout.setSpacing(pixels('l5-label-gap'))
        root_row, controls=self._row()
        controls.addWidget(self.root_path, 1)
        self.change_root_button=button('更换目录',callback=self.choose_root)
        self.unlink_button=button('解除绑定',callback=self.unlink_root)
        controls.addWidget(self.change_root_button)
        data_layout.addWidget(root_row)
        binding_row, binding=self._row()
        self.binding_status = StatusPill('未绑定')
        binding.addWidget(self.binding_status)
        self.unlink_button.setObjectName('minor')
        binding.addWidget(self.unlink_button)
        binding.addStretch()
        data_layout.addWidget(binding_row)
        self._add_group(page,'storage',self._field('数据保存目录',data_controls))
        self.refresh_binding()
        self.export_path=self._line(self.values['export_directory'],'每次选择')
        export_controls, export_row=self._row()
        export_row.addWidget(self.export_path,1)
        self.choose_export_button=button('选择目录',callback=self.choose_export_directory)
        export_row.addWidget(self.choose_export_button)
        self._add_group(page,'storage',self._field('默认导出位置',export_controls))
        backup_controls, backup=self._row()
        self.export_backup_button=button('导出备份',callback=self.owner.export_backup)
        self.restore_button=button('导入恢复备份',callback=self.owner.restore_backup)
        backup.addWidget(self.export_backup_button)
        backup.addWidget(self.restore_button)
        backup.addStretch()
        self._add_group(page,'storage',self._field('备份与恢复',backup_controls))
        self.absolute_paths=CheckBox('附带绝对路径')
        self.absolute_paths.setChecked(self.values['description_include_absolute_paths'])
        self.grouped=CheckBox('按分组排版')
        self.grouped.setChecked(self.values['description_grouped'])
        description_controls=QtWidgets.QWidget()
        description_layout=QtWidgets.QVBoxLayout(description_controls)
        description_layout.setContentsMargins(0,0,0,0)
        description_layout.setSpacing(pixels('l5-label-gap'))
        options_row, options=self._row()
        options.setSpacing(16)
        options.addWidget(self.absolute_paths)
        options.addWidget(self.grouped)
        options.addStretch()
        description_layout.addWidget(options_row)
        self.export_description_button=button('导出说明文档',callback=self.owner.export_index)
        description_layout.addWidget(self.export_description_button,alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        self._add_group(page,'storage',self._field('说明文档格式',description_controls))
        page.addStretch()

    def _build_ai(self):
        page=self._page('ai')
        self.provider_selector=self._combo(ALL_PROVIDER_CHOICES,self._provider_id)
        self.provider_selector.setAccessibleName('API平台')
        self.provider_selector.setFixedWidth(pixels('l5-select-width'))
        self._add_group(page,'ai',self._field('服务商/平台',self.provider_selector))
        key_controls, key_row=self._row()
        self.api_key=self._line(placeholder='已保存' if self.store.has_api_key() else '输入 API Key')
        self.api_key.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.api_key.setMaxLength(4096)
        self.api_key.textEdited.connect(lambda _:setattr(self,'_clear_key',False))
        key_row.addWidget(self.api_key,1)
        self.probe_button=button('测试连接',callback=self.test_connection)
        key_row.addWidget(self.probe_button)
        key_row.addWidget(button('清除',callback=self.clear_api_key))
        self._add_group(page,'ai',self._field('API Key',key_controls))
        self.endpoint=self._line(self.values['api_endpoint'])
        self._add_group(page,'ai',self._field('Endpoint',self.endpoint))
        self.model=self._line(self.values['generation_model'])
        self.refinement_model=self._line(self.values['refinement_model'],'留空使用默认模型')
        model_controls, models=self._row()
        models.addWidget(self._field('默认生图模型',self.model),1)
        models.addWidget(self._field('精修模型（可选）',self.refinement_model),1)
        model_controls.setObjectName('settingsGroup')
        model_controls.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,QtWidgets.QSizePolicy.Policy.Fixed)
        self._add_group(page,'ai',model_controls)
        choice_controls, choices=self._row()
        self.ratio=self._combo(RATIO_CHOICES,self.values['default_ratio'])
        self.beautify_save=SegmentedChoice((('new','存为新图'),('overwrite','覆盖原图')),self.values['default_beautify_save'])
        choices.addWidget(self._field('默认比例',self.ratio),1)
        choices.addWidget(self._field('美化默认保存',self.beautify_save),1)
        choice_controls.setObjectName('settingsGroup')
        choice_controls.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,QtWidgets.QSizePolicy.Policy.Fixed)
        self._add_group(page,'ai',choice_controls)
        self.probe_status=QtWidgets.QLabel(objectName='settingsHint')
        self.probe_status.setMinimumWidth(0)
        self.probe_status.setWordWrap(True)
        self.probe_status.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self._build_text_ai(page)
        page.addWidget(self.probe_status)
        page.addStretch()
        self._load_provider()
        self.provider_selector.currentIndexChanged.connect(self._change_provider)

    def _build_text_ai(self, page):
        text_ai = self.values.get('text_ai', {}) or {}
        container = QtWidgets.QWidget(objectName='settingsGroup')
        container.setMinimumWidth(0)
        container.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(pixels('l5-label-gap'))
        caption = QtWidgets.QLabel('文本 AI / 提示词模型（OpenAI 兼容）', objectName='settingsSection')
        layout.addWidget(caption)
        top, top_row = self._row()
        self.text_ai_endpoint = self._line(text_ai.get('api_endpoint', ''))
        self.text_ai_endpoint.setCursorPosition(0)
        self.text_ai_model = self._line(text_ai.get('model', ''))
        top_row.addWidget(self._field('Endpoint（OpenAI 兼容）', self.text_ai_endpoint), 1)
        top_row.addWidget(self._field('模型', self.text_ai_model), 1)
        layout.addWidget(top)
        bottom, bottom_row = self._row()
        key_box, key_row = self._row()
        self.text_ai_key = self._line(placeholder='已保存' if self.store.has_api_key('text_ai') else '输入 API Key（可留空）')
        self.text_ai_key.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.text_ai_key.setMaxLength(4096)
        self.text_ai_key.textEdited.connect(lambda _: setattr(self, '_clear_text_ai_key', False))
        key_row.addWidget(self.text_ai_key, 1)
        self.text_ai_probe_button = button('测试连接', callback=self.test_text_ai_connection)
        key_row.addWidget(self.text_ai_probe_button)
        key_row.addWidget(button('清除', callback=self.clear_text_ai_key))
        bottom_row.addWidget(self._field('API Key（可留空）', key_box), 1)
        layout.addWidget(bottom)
        self.text_ai_probe_status = QtWidgets.QLabel(objectName='settingsHint')
        self.text_ai_probe_status.setMinimumWidth(0)
        self.text_ai_probe_status.setWordWrap(True)
        self.text_ai_probe_status.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        layout.addWidget(self.text_ai_probe_status)
        self._add_group(page, 'ai', container)

    def clear_text_ai_key(self):
        self._clear_text_ai_key = True
        self._text_ai_key_draft = ''
        self.text_ai_key.clear()
        self.text_ai_key.setPlaceholderText('保存后清除')

    def test_text_ai_connection(self):
        if self._text_ai_probe:
            return
        try:
            key = ('' if self._clear_text_ai_key else
                   (self.text_ai_key.text().strip() or self.store.get_api_key('text_ai')))
            self.text_ai_probe_button.setEnabled(False)
            self.text_ai_probe_status.setText('文本 AI：正在检测…')
            operation = self.owner.text_ai_client.probe(endpoint=self.text_ai_endpoint.text().strip(), api_key=key)
            self._text_ai_probe = operation
            def success(result):
                if self._alive:
                    self.text_ai_probe_status.setText('文本 AI：' + ('连接正常，鉴权通过。' if result.get('authenticated') else '服务可达，鉴权未确认。'))
            def failure(message):
                if self._alive:
                    self.text_ai_probe_status.setText('文本 AI：' + str(message))
            def finish():
                self._text_ai_probe = None
                if self._alive:
                    self.text_ai_probe_button.setEnabled(True)
            operation.succeeded.connect(success)
            operation.failed.connect(failure)
            operation.finished.connect(finish)
        except Exception:
            self.text_ai_probe_button.setEnabled(True)
            self.text_ai_probe_status.setText('文本 AI：无法检测，请检查配置。')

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
        page=self._page('styles',820)
        columns=QtWidgets.QHBoxLayout()
        columns.setSpacing(pixels('gap-section'))
        left=QtWidgets.QWidget()
        left.setMinimumWidth(140)
        left.setMaximumWidth(180)
        items=QtWidgets.QVBoxLayout(left)
        items.setContentsMargins(0,0,0,0)
        items.setSpacing(pixels('l5-label-gap'))
        self.style_list=QtWidgets.QListWidget(objectName='settingsStyleList')
        install_list_feedback(self.style_list)
        self.style_list.setMinimumSize(0,0)
        self.style_list.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,QtWidgets.QSizePolicy.Policy.Ignored)
        self.style_list.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.style_list.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        self.style_list.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.style_list.currentItemChanged.connect(self.change_style)
        items.addWidget(self.style_list,1)
        self.add_style_button=button('新增',callback=self.add_style,glyph='plus')
        actions=QtWidgets.QHBoxLayout()
        actions.setSpacing(pixels('l5-label-gap'))
        self.delete_style_button=button('删除',callback=self.delete_style)
        self.delete_style_button.setProperty('uiRole','danger')
        for control in (self.add_style_button,self.delete_style_button):
            control.setMinimumWidth(0)
            control.setFixedHeight(pixels('h-md'))
            control.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored,QtWidgets.QSizePolicy.Policy.Fixed)
        actions.addWidget(self.add_style_button,1)
        actions.addWidget(self.delete_style_button,1)
        items.addLayout(actions)
        columns.addWidget(left,1)
        right_panel = QtWidgets.QWidget()
        right_panel.setMinimumWidth(0)
        right_panel.setMaximumWidth(600)
        right=QtWidgets.QVBoxLayout(right_panel)
        right.setContentsMargins(0,0,0,0)
        right.setSpacing(pixels('l5-group-gap'))
        self.style_name=self._line()
        self.style_name.setMaxLength(max(32767,max((len(v['name']) for v in self.styles),default=0)))
        self.style_name.textEdited.connect(self._rename_selected)
        name_group=self._field('风格名称',self.style_name)
        right.addWidget(name_group)
        self.style_editor=QtWidgets.QPlainTextEdit(objectName='field')
        self.style_editor.setMinimumSize(0,0)
        self.style_editor.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,QtWidgets.QSizePolicy.Policy.Ignored)
        self.style_editor.setVerticalScrollBarPolicy(HIDDEN_BAR)
        self.style_editor.setHorizontalScrollBarPolicy(HIDDEN_BAR)
        template_group=self._field('提示词模板',self.style_editor)
        template_group.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,QtWidgets.QSizePolicy.Policy.Expanding)
        template_group.layout().setStretch(1,1)
        right.addWidget(template_group,1)
        self.form_groups['styles'].extend((name_group,template_group))
        columns.addWidget(right_panel,2)
        columns.addStretch()
        page.addLayout(columns,1)
        self._render_style_list()
        self._style_viewport = self.style_list.viewport()
        self._style_viewport.installEventFilter(self)

    def _rename_selected(self, name):
        current=self.style_list.currentItem()
        if current and self._style_id!='none':
            current.setText(name or '未命名风格')
            self._refresh_style_tooltips()

    def _flush_style(self):
        if self._style_id and self._style_id!='none':
            item=next((v for v in self.styles if v['id']==self._style_id),None)
            if item is not None:
                item['name']=self.style_name.text()
                item['prompt']=self.style_editor.toPlainText()

    def _refresh_style_tooltips(self):
        if not hasattr(self,'style_list'):
            return
        available=max(0,self.style_list.viewport().width()-20)
        metrics=self.style_list.fontMetrics()
        for row in range(self.style_list.count()):
            item=self.style_list.item(row)
            item.setToolTip(item.text() if metrics.horizontalAdvance(item.text())>available else '')

    def _render_style_list(self, select=None):
        self._flush_style()
        entries=self.styles+[{'id':'none','name':'无','prompt':''}]
        self._loading_style=True
        self.style_list.clear()
        for entry in entries:
            item=QtWidgets.QListWidgetItem(entry['name'] or '未命名风格')
            item.setData(QtCore.Qt.ItemDataRole.UserRole,entry['id'])
            item.setSizeHint(QtCore.QSize(0,pixels('h-md')+pixels('l5-nav-item-gap')))
            self.style_list.addItem(item)
        self._loading_style=False
        chosen=next((i for i in range(self.style_list.count()) if self.style_list.item(i).data(QtCore.Qt.ItemDataRole.UserRole)==(select or self._style_id)),0)
        self._style_id=None
        self.style_list.setCurrentRow(chosen)
        self._refresh_style_tooltips()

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
        page=self._page('general')
        self.always_on_top=CheckBox('窗口置顶')
        self.always_on_top.setChecked(self.values['always_on_top'])
        self._add_group(page,'general',self._field('窗口行为',self.always_on_top))
        self.naming=self._combo((('sequence','序号命名'),('timestamp','时间戳命名')),self.values['paste_image_naming'])
        self.naming.setFixedWidth(pixels('l5-select-width'))
        self._add_group(page,'general',self._field('粘贴图片命名',self.naming))
        self.cleanup_button=button('清理孤儿文件与临时缓存',callback=self.owner.cleanup_storage)
        maintenance, maintenance_row=self._row()
        maintenance_row.addWidget(self.cleanup_button)
        maintenance_row.addStretch()
        self._add_group(page,'general',self._field('空间维护',maintenance))
        page.addStretch()

    def select_section(self,index):
        self.stack.setCurrentIndex(index)
        if 0 <= index < len(self.SECTIONS):
            _, title, _, subtitle=self.SECTIONS[index]
            self.section_header.setSection(title,subtitle)
        for i,control in enumerate(self.navigation.values()):
            control.setChecked(i==index)
        if hasattr(self, 'content_scroll'):
            self._update_content_height()
            self.content_scroll.verticalScrollBar().setValue(0)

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
        if hasattr(self, 'binding_status'):
            self.binding_status.setText('已绑定' if binding else '未绑定')
            self.binding_status.setTone('done' if binding else 'draft')
            self.unlink_button.setEnabled(bool(binding))
            self.unlink_button.setVisible(bool(binding))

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
        self.status.setProperty('uiTone', 'danger' if error else 'muted')
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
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
            self.probe_status.setText('平台：正在检测…')
            operation=self.owner.image_client.probe(endpoint=self.endpoint.text().strip(),api_key=key,provider=self._provider_id)
            self._probe=operation
            def success(result):
                if self._alive:
                    if result.get('authenticated'):
                        text = '连接正常，鉴权通过。'
                    else:
                        text = result.get('note') or '服务可达，鉴权未确认。'
                    self.probe_status.setText('平台：' + text)
            def failure(message):
                if self._alive:
                    self.probe_status.setText('平台：' + str(message))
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
            self.probe_status.setText('平台：无法检测，请检查配置。')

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
            'text_ai':{'api_endpoint':self.text_ai_endpoint.text().strip(),
                        'model':self.text_ai_model.text().strip()},
            'default_ratio':self.ratio.currentData(),
            'default_beautify_save':self.beautify_save.currentData(),
            'styles':self.styles,
        }
        api_keys=dict(self._key_drafts)
        if self._clear_text_ai_key:
            api_keys['text_ai']=''
        elif self.text_ai_key.text().strip():
            api_keys['text_ai']=self.text_ai_key.text().strip()
        try:
            self.store.update(changes,api_keys=api_keys)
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
        if self._text_ai_probe:
            self._text_ai_probe.cancel()
            self._text_ai_probe=None
        # Clear transient text without changing the persisted encrypted Key.
        if hasattr(self,'api_key'):
            self.api_key.clear()
        if hasattr(self,'text_ai_key'):
            self.text_ai_key.clear()
        self._key_drafts.clear()
        self._text_ai_key_draft=None
        super().done(result)
