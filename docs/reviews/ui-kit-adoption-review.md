# 草稿箱母版接入独立增量审查

- 日期：2026-12-10；任务：desktop-ui-002；审查角色未参与本轮实现。
- 结论：**通过本次 L2 增量代码审查**。发现的键盘焦点回归已由主控修复并完成独立复验；当前未发现需阻断的新增问题。此结论不替代主控完整回归、实体 Windows 缩放及用户人工验收，也不代表允许合并、推送或正式安装。

## 范围与基准

实际读取工作空间/项目规则、软件开发 Skill、独立 reviewer 与 review-rules、现行个人规范及待审核记忆、母版手册、`docs/ui-kit-adoption.md` 和既有 `docs/ui-detail-implementation.md`。旧 `ui-design/preferences/` 路径已迁移，依软件开发偏好中的链接读取 `01-个人规范/个人规范.md` 与 `05-记忆账本/待审核记忆.md`；未读取母版预览源码或 vendor。

以 `output/ui-kit-adoption/before/` 中的 theme、controls、settings、ui、ai、installer 六份备份识别本轮增量，未把此前已存在的未提交 UI/标题栏成果当作本轮新改动。审查涉及基线资源、Token 适配、公共控件、四 Tab 设置、全文弹窗、图片页共享样式及安装清单；未修改源码、接管鼠标键盘、打开真实数据或 Key、发出联网 AI 请求、安装或发布。

## 已修复问题

**R1 / 中：选中设置导航缺少可见键盘焦点。** 初版 `src/native/theme.py` 的 `QPushButton#settingsNav:focus` 与 checked 状态均为同一浅灰背景且 `border:0`，导致当前选中导航收到 Tab 焦点时没有视觉变化；本轮前备份有独立 focus 边框。使用临时合成库离屏运行，分别令保存按钮与选中“存储与导出”按钮获得 Tab 焦点，选中导航抓图 RGBA 完全相同，差异字节为 0。

主控已在公共样式为导航各状态保留透明 2px 左边线，并在 focus 时染为次要文字色，同时调整左 padding 保持几何。独立复验确认：焦点前后相差 308 字节，控件 geometry 与 sizeHint 均一致，消除了不可见焦点且未引入尺寸跳变。无需业务页覆盖基础样式。

## 代码核对

- `ui_baseline.py` 在运行时读取项目内实际 CSS Token，并校验清单中的 SHA-256；`theme.py` 与 `ui_controls.py` 依赖该适配层，非仅复制 CSS。入口、三份基础 CSS、覆盖文件、清单、字体及许可有明确随包路径。`node build/sync-ui-kit.mjs --check` 通过。
- `build/install-native.py` 将 `ui_baseline.py` 与完整基线文件纳入必备项、编译/摘要检查和复制列表；在 TemporaryDirectory 仅复制其 validate_source 返回的 53 项程序文件后，仍能读取 89 个 Token，标准高度为 36px。未执行系统安装入口。
- 设置业务页撤掉基础 QSS，改用公共角色、对象名和控件。四 Tab 图标、页头、输入、分段器与列表表单在公共层映射；图片页仅移出原有共享 QSS，未改请求、Key 或会话控制流程。
- 对照备份，设置 save、done、平台草稿、清 Key、探测与图片返回契约没有业务性变更。目录操作仍沿用既有即时执行路径，不把取消按钮解释为撤销已执行目录操作。
- 新 Checkbox/Radio 保留真实 Qt 控件语义。Checkbox 支持 Space，SegmentedChoice 支持方向键移动与选择，Radio 保持同父级互斥；输入标签中已有 `_field` 使用 buddy。

## 独立执行验证

使用官方 Python 3.14 绝对路径，`QT_QPA_PLATFORM=offscreen`，只用 TemporaryDirectory、合成图片/Key 和模拟客户端。

1. 契约回归 **6 项通过**：设置保存重开；跨平台 Key 草稿取消和原子多 Key 保存；单平台清 Key 与探测冻结平台；切平台保留图片及冻结凭据；设置取消返回原进行中图片会话；保存设置刷新配置但保留图片会话参数。
2. 新接入测试中 **3 项通过**：实际子进程消费改写 Token，未同步摘要则拒绝；安装清单含完整依赖且缺件拒绝；自定义 Checkbox/Segment 键盘和取消不提交、Radio 互斥。
3. 独立短窗探测：540×460 窗口中设置页逻辑大小为 540×408；存储正文 viewport 为 368×335、内容高 416，垂直滚动范围 81。底部 Checkbox 获得 Tab 焦点后滚动到值 33，控件全尺寸落在 viewport 内；其他三 Tab 的关键控件、页头及保存栏可达。被探测的单行输入、下拉、Checkbox 与分段器均高 36px。
4. 图片复核：查看本轮合成 `output/ui-kit-adoption/ai-540.png` 与 `styles-540.png`，图标、白底输入、浅灰导航选中、分段器及列表表单未见硬黑框、错位、重叠或基础控件裁切。主控负责其余尺寸、缩放与二级页截图。
5. R1 焦点复验通过，依据见上。

## 验证限制与交接

- 本角色未运行完整测试集；主控需记录其完整回归与各尺寸/缩放截图结果。以上 9 项测试及独立探测均实跑，未把静态代码检查写作操作测试。
- 离屏验证覆盖 Qt 逻辑尺寸和程序内键盘事件，不证明实体显示器 DPI、真实系统高对比度或读屏器最终体验。项目当前按已确认 S1 设计接入，未宣称已交付运行时 S2 主题切换。
- 提交用户前保留原有未提交成果、数据隔离和本轮不合并/推送/正式安装边界。独立审查仅写入本报告。

## 图片页短窗补充复审

主控完整回归发现图片页因下拉统一为 36px，在 540×460 时 `panel.height()` 为 462，超出窗口。后续增量仅在 `AIImageDialog.__init__` 从 `panel_layout` 移除未使用的 `Modal.footer` 布局，消除空布局占用的行间距；实际图片动作仍由 stage/tools 浮岛承载，不缩减控件高度，也未改生成、保存、Key 或会话代码。核对本类没有向该 footer 添加动作的其他引用；移除后 heading/content 顺序与 `setStretch(1, 1)` 仍匹配。

独立重跑 `test_ai_widgets.ImageWidgetsTest.test_desktop_and_narrow_screenshots_and_control_bounds`：**1 项通过**，覆盖 1000×720、700×540、540×460 的 panel 边界、模型/比例/生成入口及图片结果视图。测试截图临时改写至 TemporaryDirectory，测试完成即清理，未覆盖项目截图证据或修改测试源码。该修复复审通过；全套最终重跑由主控继续记录。
