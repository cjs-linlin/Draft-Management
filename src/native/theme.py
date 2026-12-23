"""Shared Qt styles, resolved from the project's physical mother-kit tokens."""
try:
    from .ui_baseline import token, pixels, stylesheet
except ImportError:
    from ui_baseline import token, pixels, stylesheet

TOKENS = {
    'db-canvas': token('bg-canvas'), 'db-surface': token('bg-island'), 'db-subtle': token('bg-subtle'),
    'db-hover': token('bg-hover'), 'db-text': token('text-primary'), 'db-muted': token('text-secondary'),
    'db-line': token('border-hairline'), 'db-input-line': token('border-input'), 'db-accent': token('accent'),
    'db-radius-island': pixels('radius-island'), 'db-radius-card': pixels('radius-card'), 'db-radius-control': pixels('radius-control'),
    'db-control-height': pixels('h-md'), 'db-font': 'Noto Sans SC',
}

STYLE = '''
QWidget {font-family:"Noto Sans SC","Microsoft YaHei UI","Microsoft YaHei";font-size:14px;color:#111827;}
QMainWindow,QWidget#main,QWidget#pageView {background:@workbench-bg;}
QFrame#appTitleBar {background:@bg-island;border:0;}
QFrame#titleBottomBorder {background:@line-soft;border:0;}
QFrame#titleDivider {background:@card-divider;border:0;}
QFrame#sectionDivider {background:@line-soft;border:0;}
QLabel#appCaption {font-size:14px;font-weight:600;color:#111827;}
QPushButton#windowControl,QPushButton#windowClose {background:transparent;border:0;border-radius:8px;padding:0;min-height:0;}
QPushButton#windowControl:hover {background:#F3F4F6;}
QPushButton#windowClose:hover {background:#FEE2E2;}
QPushButton#windowControl:focus,QPushButton#windowClose:focus {border:1px solid #9CA3AF;}
QWidget#sidebar,QFrame#pagePanel {background:white;border:0;border-radius:16px;}
QFrame#workspace {background:@workbench-bg;border:0;border-radius:16px;}
QPushButton {background:white;border:1px solid rgba(0,0,0,28);border-radius:8px;padding:7px 12px;min-height:20px;}
QPushButton:hover {background:#F3F4F6;}
QPushButton:focus {border-color:#9CA3AF;}
QPushButton:disabled {color:#9CA3AF;background:#F3F4F6;border-color:transparent;}
QPushButton#primary {background:#18181B;color:white;border-color:#18181B;}
QPushButton#primary:hover {background:#27272A;}
QPushButton#danger {background:#DC2626;color:white;border-color:#DC2626;}
QPushButton#selected {background:#EBEDF0;border-color:transparent;color:#111827;}
QPushButton#tab {border:0;background:transparent;color:#6B7280;padding:7px 10px;}
QPushButton#iconButton {background:transparent;border:0;border-radius:6px;padding:2px;min-height:0;}
QPushButton#iconButton:hover {background:#EBEDF0;}
QPushButton#iconButton:focus {border:1px solid #9CA3AF;}
QPushButton#iconButton::menu-indicator {image:none;width:0px;height:0px;}
QFrame#categoryRow {border:0;border-radius:8px;background:transparent;}
QFrame#categoryActive {border:0;border-radius:8px;background:#EBEDF0;}
QPushButton#categoryName {text-align:left;background:transparent;border:0;padding:7px 6px;}
QFrame#categoryActive QPushButton#categoryName {color:#111827;font-weight:500;}
QPushButton#newCategory {text-align:left;background:transparent;border:0;color:#6B7280;}
QPushButton#sidebarSettings {text-align:left;background:transparent;border:0;color:#6B7280;padding:7px 12px;}
QScrollArea {border:0;background:transparent;}
QWidget#canvas,QWidget#categoriesCanvas,QWidget#tabsCanvas {background:transparent;}
QLabel#heading {font-size:14px;font-weight:600;color:#111827;}
QLabel#muted {color:#6B7280;font-size:12px;}
QPushButton#minor {border:0;background:transparent;color:#6B7280;padding:4px 6px;min-height:20px;font-size:12px;}
QPushButton#toolbarAction {border:1px solid @line-soft;background:@bg-island;color:@text-primary;border-radius:8px;padding:5px 8px;font-size:14px;}
QPushButton#primary[titlePill="true"] {border-radius:16px;padding:5px 10px;}
QPushButton#primary[titleCompact="true"],QPushButton#toolbarAction[titleCompact="true"] {padding:0;}
QPushButton#primary {font-weight:500;}
QFrame#textCard,QFrame#mediaCard {border:1px solid @card-border;border-radius:12px;background:@bg-island;}
QFrame#textCard:hover,QFrame#mediaCard:hover {border-color:@card-border-hover;}
QFrame#textEmpty {border:0;border-radius:12px;background:@placeholder-bg;}
QTextEdit#cardEditor {border:0;background:transparent;padding:0;color:#111827;selection-background-color:#DDE0E4;selection-color:#111827;}
QTextEdit#cardEditor:focus {border:0;}
QPushButton#paste {background:@placeholder-bg;border:0;border-radius:12px;color:#6B7280;}
QPushButton#inlinePaste {font-size:12px;padding:0 4px;min-height:16px;border:0;background:transparent;color:#6B7280;}
QPushButton#preview {background:@preview-bg;border:0;border-radius:11px 11px 0 0;padding:0;min-height:0;}
QWidget#assetFooter {background:@bg-island;border:0;border-top:1px solid @card-divider;border-radius:0 0 11px 11px;}
QLineEdit#assetName {background:transparent;border:1px solid transparent;border-radius:4px;padding:3px 2px;font-size:12px;color:#374151;}
QLineEdit#assetName:focus {background:#F3F4F6;border-color:#9CA3AF;}
QLineEdit,QTextEdit,QPlainTextEdit {selection-background-color:#DDE0E4;selection-color:#111827;}
QLineEdit#field {background:#FFFFFF;border:1px solid rgba(0,0,0,28);border-radius:8px;padding:8px;}
QLineEdit#field:focus {background:white;border-color:#9CA3AF;}
QFrame#modalPanel {background:white;border:1px solid rgba(0,0,0,15);border-radius:16px;}
QLabel#modalTitle {font-size:16px;font-weight:600;}
QLabel#format {background:#EBEDF0;color:#6B7280;border:0;border-radius:4px;font-size:10px;padding:3px 5px;}
QLabel#toast {background:#374151;color:white;border-radius:8px;padding:12px 18px;}
QLabel#errorToast {background:#991B1B;color:white;border-radius:8px;padding:12px 18px;}
QMenu {background:white;border:1px solid rgba(0,0,0,15);border-radius:8px;padding:5px;}
QMenu::item {padding:9px 16px;border-radius:5px;}
QMenu::item:selected {background:#EBEDF0;}
QSlider::groove:horizontal {height:4px;background:#DDE0E4;border-radius:2px;}
QSlider::handle:horizontal {width:12px;margin:-4px 0;background:#18181B;border-radius:6px;}
'''

# Preserve the approved workbench geometry while putting its existing palette
# under the same real token source as the settings/detail components.
import re as _re
_PALETTE = {
    '#F5F6F8':'bg-canvas', '#FFFFFF':'bg-island', '#F3F4F6':'bg-subtle',
    '#EBEDF0':'bg-hover', '#111827':'text-primary', '#6B7280':'text-secondary',
    '#9CA3AF':'text-tertiary', '#18181B':'accent', '#27272A':'accent-hover',
    '#DC2626':'danger', '#DDE0E4':'selection-bg',
}
STYLE = _re.sub(r'#[0-9a-fA-F]{6}', lambda m: '@'+_PALETTE[m[0].upper()] if m[0].upper() in _PALETTE else m[0], STYLE)
STYLE = STYLE.replace('rgba(0,0,0,28)', '@border-input').replace('rgba(0,0,0,15)', '@border-hairline')
STYLE = STYLE.replace('background:white', 'background:@bg-island').replace('color:white', 'color:@accent-fg')
STYLE = stylesheet(STYLE)

# C01/C02/C07/C18-C20: native counterparts of the documented standard classes.
# Business pages set roles/object names and layout only, never base QSS.
STYLE += stylesheet('''
QLineEdit#field,QPlainTextEdit#field,QTextEdit#field {
 background:@bg-island;color:@text-primary;border:1px solid @border-input;
 border-radius:@radius-control;padding:7px 10px;font-size:@font-size-13;
 selection-background-color:@selection-bg;selection-color:@selection-text;
}
QLineEdit#field:focus,QPlainTextEdit#field:focus,QTextEdit#field:focus {border-color:@accent;}
QLineEdit#field {min-height:20px;}
QLineEdit#field:disabled,QPlainTextEdit#field:disabled {color:@text-tertiary;}
QFrame#pagePanel[uiClass="settings-page"] {background:transparent;}
QFrame#settingsNavigation,QFrame#settingsForm {background:@bg-island;border:1px solid @border-hairline;border-radius:@radius-island;}
QPushButton#settingsNav {text-align:left;padding:0 12px;min-height:@l5-nav-item-height;border:0;background:transparent;color:@text-secondary;font-size:@font-size-13;}
QPushButton#settingsNav:hover,QPushButton#settingsNav:checked {background:@nav-active-bg;color:@nav-active-text;border:0;}
QPushButton#settingsNav:checked {font-weight:@font-weight-medium;}
QPushButton#settingsNav[keyboardFocus="true"]:focus {background:@selection-bg;font-weight:@font-weight-semibold;border:0;}
QPushButton#pageBack {border:0;background:transparent;padding:0;min-height:@h-md;max-height:@h-md;}
QPushButton#pageBack:hover,QPushButton#pageBack:focus {background:@bg-subtle;border:0;}
QLabel#settingsPageTitle {font-size:@font-size-14;font-weight:@font-weight-semibold;}
QFrame#settingsPanelHead {background:transparent;border:0;border-bottom:1px solid @border-hairline;}
QLabel#settingsGroupTitle {font-size:@l5-head-title-size;font-weight:@font-weight-semibold;color:@text-primary;}
QLabel#settingsGroupSubtitle {font-size:@l5-head-subtitle-size;color:@text-secondary;}
QFrame#statusPill {background:@status-bg;border:1px solid @status-border;border-radius:12px;}
QLabel#statusText {font-size:@font-size-12;color:@status-text;}
QLabel#statusDot {background:@status-draft-dot;border-radius:3px;}
QLabel#statusDot[tone="done"] {background:@status-done-dot;}
QLabel#settingsSection,QLabel#fieldLabel {font-size:@font-size-13;font-weight:@font-weight-medium;color:@text-primary;min-height:20px;}
QLabel#settingsHint {font-size:@font-size-12;color:@text-secondary;}
QLabel#settingsStatus[uiTone="danger"] {font-size:@font-size-12;color:@danger;}
QLabel#settingsStatus[uiTone="muted"] {font-size:@font-size-12;color:@text-secondary;}
QFrame#settingsForm QPushButton {font-size:@font-size-13;}
QFrame#settingsFooter {background:transparent;border:0;border-top:1px solid @border-hairline;}
QWidget#segmented {background:@bg-subtle;border-radius:@radius-control;}
QWidget#segmented QPushButton[uiClass="seg-tab"] {background:transparent;border:0;border-radius:6px;padding:0 8px;min-height:0;font-size:@font-size-12;color:@text-secondary;}
QWidget#segmented QPushButton[uiClass="seg-tab"]:checked {background:@bg-island;color:@text-primary;font-weight:@font-weight-medium;}
QWidget#segmented QPushButton[uiClass="seg-tab"]:focus {border:1px solid @border-strong;}
QWidget#segmented QPushButton[uiClass="seg-tab"]:disabled {color:@text-tertiary;}
QPushButton#settingsListIcon,QPushButton#settingsListAction {padding:0;border-radius:@radius-control;}
QPushButton#settingsListIcon {background:transparent;border:0;min-width:@l5-list-action-size;max-width:@l5-list-action-size;min-height:@l5-list-action-size;max-height:@l5-list-action-size;}
QPushButton#settingsListIcon:hover,QPushButton#settingsListIcon:focus {background:@bg-subtle;}
QPushButton#settingsListIcon:disabled {color:@text-tertiary;background:transparent;}
QListWidget#settingsStyleList {background:transparent;border:0;outline:0;padding:0;}
QListWidget#settingsStyleList::item {padding:6px 10px;margin-bottom:4px;border:0;border-radius:@radius-control;color:@text-secondary;font-size:@font-size-13;}
QListWidget#settingsStyleList::item:hover,QListWidget#settingsStyleList::item:selected {background:@bg-hover;color:@text-primary;border:0;}
''')

# QSS minimum height is the content height; the standard secondary button has
# a 1px border on each side, so the final footer action is exactly 32px tall.
STYLE += f'QPushButton#settingsListAction {{min-height:{pixels("l5-list-action-size")-2}px;max-height:{pixels("l5-list-action-size")-2}px;}}'

AI_STYLE = stylesheet('''
QWidget#pageView QFrame#pagePanel {background:transparent;}
QFrame#aiStage,QWidget#aiTools {background:@bg-island;border-radius:@radius-island;}
QLabel#aiStatus,QLabel#aiLabel,QLabel#aiImageName {color:@text-secondary;}
QLabel#aiError {color:@danger;}
QLabel#aiLabel {font-size:@font-size-12;}
QTextEdit#aiPrompt {background:@bg-island;border:1px solid @border-input;border-radius:@radius-control;padding:8px;}
QTextEdit#aiPrompt:focus {border-color:@accent;}
QPushButton#aiChoice {padding:4px 6px;min-height:20px;border-radius:@radius-control;}
QPushButton#aiChoice:checked {background:@bg-hover;color:@text-primary;border-color:transparent;}
QPushButton#aiRemove {padding:0;min-height:0;border-radius:@radius-control;background:@bg-island;}
QPushButton#referencePicker {padding:2px;min-height:0;background:@bg-subtle;border:1px dashed @border-strong;border-radius:@radius-control;color:@text-secondary;}
''')

# All native instances share these states; FeedbackButton/Motion supplies the
# interruptible 150ms color transition instead of unsupported CSS transitions.
INTERACTION_STYLE = stylesheet('''
QPushButton:enabled:hover {background:@bg-hover;}
QPushButton:enabled:pressed {background:@bg-hover;border-color:@border-strong;}
QPushButton#categoryName:enabled:hover,QPushButton#tab:enabled:hover,
QPushButton#toolbarAction:enabled:hover,QPushButton#minor:enabled:hover,
QPushButton#newCategory:enabled:hover,QPushButton#inlinePaste:enabled:hover,
QPushButton#pageBack:enabled:hover,QPushButton#settingsListIcon:enabled:hover,
QPushButton#aiChoice:enabled:hover,QPushButton#referencePicker:enabled:hover {background:@bg-hover;}
QPushButton#settingsNav:enabled:hover {background:@bg-hover;color:@text-primary;}
QPushButton#settingsNav:enabled:pressed,QPushButton#categoryName:enabled:pressed,
QPushButton#selected:enabled:pressed,QPushButton#tab:enabled:pressed {background:@selection-bg;color:@text-primary;}
QPushButton#primary:enabled:hover {background:@accent-hover;color:@accent-fg;}
QPushButton#primary:enabled:pressed {background:@accent;color:@accent-fg;}
QWidget#segmented QPushButton:enabled:hover {background:@bg-hover;color:@text-primary;}
QWidget#segmented QPushButton:enabled:pressed {background:@selection-bg;}
QPushButton[uiRole="danger"],QPushButton#danger,QPushButton#windowClose,QPushButton#aiRemove {color:@danger;background:transparent;border-color:@border-input;}
QPushButton[uiRole="danger"]:enabled:hover,QPushButton#danger:enabled:hover,
QPushButton#windowClose:enabled:hover,QPushButton#aiRemove:enabled:hover {background:@danger-bg;color:@danger;border-color:transparent;}
QPushButton[uiRole="danger"]:enabled:pressed,QPushButton#danger:enabled:pressed,
QPushButton#windowClose:enabled:pressed,QPushButton#aiRemove:enabled:pressed {background:@danger-bg;color:@danger-hover;border-color:@danger;}
QPushButton:disabled,QPushButton#primary:disabled,QPushButton#danger:disabled,
QPushButton#settingsNav:disabled,QPushButton#selected:disabled,QPushButton#aiChoice:disabled,
QPushButton[uiRole="danger"]:disabled {background:@bg-subtle;color:@text-tertiary;border-color:transparent;}
QLineEdit:enabled:hover,QPlainTextEdit:enabled:hover,QTextEdit#field:enabled:hover,QComboBox:enabled:hover {border-color:@border-strong;}
QComboBox:disabled,QLineEdit:disabled,QPlainTextEdit:disabled,QTextEdit:disabled {background:@bg-subtle;color:@text-tertiary;border-color:@border-hairline;}
QSlider::handle:horizontal:hover {background:@accent-hover;}
QSlider::handle:horizontal:pressed {background:@text-secondary;}
QSlider::handle:horizontal:disabled {background:@text-tertiary;}
''')
STYLE += INTERACTION_STYLE
AI_STYLE += INTERACTION_STYLE
