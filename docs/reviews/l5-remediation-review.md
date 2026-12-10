# L5 设置整改独立审查

- 任务：desktop-ui-003；2026-12-10；L2 独立审查。审查者未参与实现，仅写本报告。
- 基准：HEAD `245e7a392c30c42a19cd67415646cae00342e251` 加本轮现有未提交成果；L5 改造与 `output/l5-remediation/before-native`、`before-master` 对比。未清理或重置工作区。
- 输入：项目规则、软件开发 Skill、reviewer/review-rules、当前个人规范、母版 V1.8 手册及 `docs/l5-remediation.md`。旧 preferences 路径已迁移，实际读取 `01-个人规范/个人规范.md` 与 `05-记忆账本/待审核记忆.md`。
- 范围：共享 tokens/components/手册/独立 L5 参考页、项目完整 ui-kit、Qt 公共 Header/StatusPill/NavigationButton/ComboBox 与四 Tab 设置骨架。没有读取母版预览.html 源码或遍历 UI vendor，没有改正式源码。

## 当前结论

独立审查通过。R1 修复已通过代码、几何、行为与重拍图的独立复核，当前没有未解决阻断问题。固定页头、正文分组、弹层内容高度均有实际结构改造，已超出单纯控件换皮。该结论不替代用户人工验收或正式发布授权。

| 问题 | 影响与优先级 | 证据 | 复审条件 | 状态 |
| --- | --- | --- | --- | --- |
| R1 左标题区/返回按钮被压缩到 18px | Required / P2：母版 `.settings-sidebar-head` 最小36px，当前 Qt 左标题区仅18px，返回按钮点击目标也变成36×18；标准桌面首导航上移22px，标题区骨架与母版不一致。 | `theme.py` 的 `QPushButton#pageBack` 使用 `min-height:0`；`settings_dialog.py` 将既有 `self.heading` 直接加入 nav，未保留36px标题区。1440×900实测 heading=(13,13,194,18)、back=36×18、首导航global=(29,117)；母版截图首导航y139。 | 显式映射36px标题区并统一侧栏顶部内边距；标准/短窗下验证标题区不缩水、其后18px间距、导航40/4；重拍母版并排图。 | 已修复；代码、几何、行为与重拍截图复审通过 |

## 已独立执行的验证

1. `test_l5_contract.py`：3/3 通过。四 Tab 右页头91px、内边距20/28、标题16/600与副标题12、正文24/28、组间24、标签8，页头不随正文滚动；状态胶囊与未绑定隐藏解绑、260px平台/命名、36/30/3分段器、等宽风格新增和32px图标动作均通过。
2. `test_ui_kit_adoption.py`：4/4 通过。实体资源及摘要校验、打包依赖、正文可达、键盘与取消不提交。
3. 业务定点回归：设置保存/命名/重启、在进行中图片会话取消设置、保存设置后保留图片参数与参考图/结果，共3/3通过。
4. 额外离屏 Qt 探测：连续30轮打开设置，Space展开、Down/Enter选中、Escape收起不退出设置；分段器方向键；540×460字段获焦自动滚动；取消不落盘；每轮对话销毁（`shiboken6.isValid` 为 false），均通过。
5. 额外弹层边界：15项公共 Combo 只显示8行，总高298px；End将最后一项滚入视口，Enter可选中；2项82px、3项118px，无额外空白行。
6. 125%/150%/200%真实Qt DPR，各测1440×900、900×580、540×460和四Tab：固定页头、保存取消可见，平台/命名弹层等宽及内容高度均通过。另核700/699宽度断点与540风格编辑区/动作在正文范围内。
7. 已查看母版AI展开/风格和原生存储/风格、两类弹层图，确认页头分割、组节奏、浅灰无框导航和弹层末行留白。R1由该对照发现，现有contract只验证heading后的18px，未验证heading本身高度，故能漏过。

所有运行使用新建 TemporaryDirectory、合成图片与 FakeClient；不读正式或开放预览库/Key、不接管桌面鼠标键盘、不调用收费服务、不安装/发布。未运行需要临时改源码的 mutation 验证，因为本轮审查权限明确仅允许写本报告。人工验收和正式交付不由本报告替代。

## 版本指纹

首次审查时：
- settings_dialog.py SHA256 `2B13F8ED45B56F606878D2B027D96818E9135500DC471F9EB596859466C018CB`
- ui_controls.py SHA256 `BD46A32FF7A1F3DD188224F4E0E70285C2A87D54AF63AE7AD3FA90F0569D0DFE`
- theme.py SHA256 `8DFF930399CFCF2E53D187DE8ED1E96274E33F57DF2446FA9132583D1089ED15`

视觉证据：`output/l5-remediation/master-*.png`、`native-storage.png`、`native-styles.png`、`native-ai-popup-window.png`、`native-general-popup-window.png`；测量记录 `native-metrics.json`、`master-metrics.json`、`control-metrics.json`。本报告只将其中视觉文件用作实看证据，额外独立探测结果以上述运行输出为据。


## R1 修复及风格布局补充复审

- 已读取 `#pageBack` 的36px最小/最大高度、导航上下16px、新风格列20px间距/动作8px间距/列表36px+4px节奏，以及450px模板编辑器与外部正文滚动结构。母版参考页采用更准确的 textarea 选择器恢复450px；未更改业务状态契约。
- 独立重跑最新 `test_l5_contract` 3项及风格CRUD、24项分页、resize重分页、超长名称4项，共7/7通过。
- 三窗口几何实测：1440×900和900×580时heading=(13,17,194,36)，540×460时=(9,17,126,36)；返回按钮均36px高、首导航panel-relative y71/global y139，R1已闭环；模板编辑器均450px高，宽度600/378/179px，无短窗高度压缩。
- 额外40项合成风格：在540×460短窗中逐页编辑每项名称和提示词，保存后重新读取 AppSettings，40项内容逐一相符，未出现分页重绘吞编辑或误存其他记录。
- 复审指纹：settings_dialog.py `87A288D78D6A30C901E4DF846D74147D01A81DD57B7A996E76E8E448D2882F61`；ui_controls.py与首次审查一致；theme.py `8EF34B8732D02979E9F57055FB3C8C10F17B0F2683A445493B76DEAB115EFBA7`。

- 最终视觉复核：已读取14:34重拍的 `native-styles.png`、`master-styles.png`、`native-ai-popup.png`、`native-general-popup.png`，左标题与导航纵向位置、两列边缘、450px模板、底部动作均对齐本轮目标；两类下拉已展示展开内容，无额外底空白。原生程序顶栏窗口控件、文案标点、HTML文本框右下角resize手柄属于呈现方式差异，不影响本次确认的L5骨架和间距契约。


## 公共 Combo 弹层绘制增量复审

- 增量范围仅为 `ui_controls.py` 弹层shell：公共 QListView 承担1px hairline边框与圆角；Qt私有窗口透明、border0并启用StyledBackground，保留4px正文padding。未改变选择值、键盘语义、弹层定位与内容尺寸计算。
- 最新 `test_l5_contract` 3/3、compact 的鼠标/键盘弹层和跨屏定位2/2，均由本审查者实际运行通过。
- 额外在100%/150%/200% DPR分别执行20轮540×460命名下拉展开：Space、End、Enter、再次展开、Escape，选择与关闭正常且Escape不会退出设置；每轮测总高82px、宽260px、viewport相对弹层y5，顶边中点像素非透明。合计60轮通过。
- 同三种DPR分别执行10轮50项公共Combo，验证8行总高298px、屏幕可用区内定位、End滚入第50项并Enter选择、重开后Home选择首项；合计30轮通过。所有末行完整落在viewport内。
- 已实际查看14:41重拍的两个原生popup窗口及 `compare-ai-popup.png`、`compare-general-popup.png`：边框和圆角现已绘出，2/3项内容无底部额外空白，母版与运行展开内容并排可审阅。
- 当前 ui_controls.py SHA256 `C933D77E53F4EFE26895D1A7489685C031393A763343A06E1DFC7A030132A869`；本增量没有新增阻断发现，维持独立审查通过。
