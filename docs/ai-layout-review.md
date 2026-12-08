# AI 一屏布局迭代独立审查与实操报告

- 审查日期：2026-12-08。
- 审查目录：`E:\AI-Workspace\Projects\草稿箱`。
- 分支：`feature/volcengine-ai-settings`。
- 初审版本：`78d8080`，比较基线 `a9d4932`；最终复审版本：`8234c0fa1e84a74f312bb47135e5acc9e584935d`。
- 角色：未实现产品代码的独立审查 Agent；只写本报告与自己的隔离证据，未修改产品、切分支、提交或推送。
- 依据：项目 `AGENTS.md`、`docs/ai-layout-iteration.md`、软件开发 Skill 的审查/测试规则及当前个人偏好。

## 结论

**通过本轮 L2 独立代码审查与离屏实际操作验证。最终版本没有尚未关闭的 P0/P1/P2。** 初审发现两项新增 P2 及一项影响本轮目标的既有 P2，均由实施者修复，独立复测通过。四分区设置、AI 参数及底部生成按钮在 1280×704、1280×752、1920×1080、540×460 均无需滚动寻找控制。

本报告是开发阶段的独立检查；用户视觉验收及正式安装另行进行。

## 已关闭问题

| 编号 | 级别与位置 | 原可观察行为与复现 | 修复与最终复测 |
| --- | --- | --- | --- |
| R1 | P2，`src/native/ui_controls.py` 的 `ComboBox.showPopup` | 两块 800×800 虚拟屏分别位于 x=0、800；跨屏窗口内 Combo 中心 (976,217) 在右屏，但 `self.screen()` 属左屏，菜单实际 (646,237,150,126) 被钳回左屏。 | 优先 `QGuiApplication.screenAt` 控件全局中心。相同脚本现菜单 (902,237,150,126)，位于右屏。 |
| R2 | P2，`src/native/settings_dialog.py` 的风格名称编辑器 | 新增 Modal 接受 240 字风格名；右侧编辑器 `setMaxLength(200)` 截为 200，保存时 `_flush_style` 将完整原名覆盖成 200。合法已加载长名也受影响。 | 编辑器容量至少 32767，且不低于已加载合法名称的最大长度。240 字新增名完整保存；4 万字合法已有名打开、保存、完整重建窗口后均保持一致。 |
| R3 | P2，设置与 AI 弹窗的 owner 尺寸同步；既有缺陷 | 1280×752 打开设置后将 owner 调为 540×460，Overlay 仍为 1280×752，不能跟随当前窗口。 | 两个本轮弹窗监听 owner Resize/Move；设置侧导航同步窄宽，风格列表 viewport 改变时重算容量。实际反复缩放和移动后两种弹窗位置/大小匹配 owner，控件和全部列表项完整可见。 |

原失败证据保留在：

- [主操作初始结果与 owner 失败](../output/ai-layout-independent-review/results-before-fixes.json)、[运行日志](../output/ai-layout-independent-review/run-before-fixes.log)、[原设置截图](../output/ai-layout-independent-review/settings-owner-resized-before-fix.png)。
- [原双屏结果](../output/ai-layout-independent-review/multi-screen-result-before-fix.json)。
- [原长名截断结果](../output/ai-layout-independent-review/edge-results-before-name-fix.json)。

## 独立实际验证

环境为官方 Python 3.14、PySide6/Qt 6.12、Microsoft YaHei 字体、`QT_QPA_PLATFORM=offscreen`。从 `NativeWindow(Storage(TemporaryDirectory/...))` 启动真实 Qt 窗口，使用 QtTest 鼠标/键盘事件及真实 Qt 信号；生成接口替换为本地捕获参数的合成 Client。未接管桌面鼠标键盘，未访问用户预览 data、真实 APPDATA 草稿或 Key，未发起真实云生成。

| 实操范围 | 结果与证据 |
| --- | --- |
| 四分区×四种窗口尺寸；可见后代矩形完整包含、保存按钮在面板内 | 通过。[主专项 96/96](../output/ai-layout-independent-review/results-after-fixes.json)。 |
| 风格通过新增 Modal 新建、键盘编辑名称、编辑提示、鼠标换项、删除、取消、保存和重新读取 | 通过；取消后内存及磁盘结果等于操作前配置。 |
| 25 个自定义项及固定 none，共 26 项；列表与 AI 胶囊分页访问 | 通过；设置列表每页垂直/水平滚动范围为 0；none 在列表末尾，AI 每页末尾固定 none；不可编辑、不可删除。 |
| 自定义风格与用户提示进入真实 UI generate 的捕获请求 | 通过；包含 `CUSTOM STYLE TOKEN 2134` 与 `USER PROMPT TOKEN`，没有通过修改业务函数伪造结果。 |
| 真实 Ctrl+V 添加 13 个不同合成参考图、7 页访问、悬浮删除 | 通过；13 项均可访问，删除后为 12。 |
| AI 初始、busy、长错误、13 references 状态×四尺寸 | 通过；模型/比例同排、提示编辑器弹性、生成按钮及参考添加入口完整可见，未使用 QScrollArea 规避布局。 |
| Combo 箭头鼠标打开、鼠标选择、弹出列表 Down/Enter、Esc 取消、右下屏边缘钳制 | 通过；弹出列表关闭后选择值正确，Esc 不改变值。已实际查看箭头及白底圆角菜单截图。 |
| 双 800×800 虚拟屏跨屏定位 | 通过。[最终结果](../output/ai-layout-independent-review/multi-screen-result.json)、[可复现脚本](../output/ai-layout-independent-review/multi_screen_review.py)。 |
| 两种弹窗跟随 owner Resize/Move、窄导航、列表重排；4 万字合法名称和完整窗口重启 | 11 项全通过。[补充结果](../output/ai-layout-independent-review/supplement-after-fixes.json)。 |
| 空名称/8001 字提示拒绝且配置保持；实际连续点击删除所有 5 项、保存、重建窗口只余 none | 6 项全通过。[结果](../output/ai-layout-independent-review/delete-invalid-results.json)。 |
| 240 字新增名称；大到小直接调整设置弹窗；列表全部可见且 range=0 | 通过。[最终结果](../output/ai-layout-independent-review/edge-results-after-fix.json)。 |

主要独立脚本与最终日志：[independent_review.py](../output/ai-layout-independent-review/independent_review.py)、[run-after-fixes.log](../output/ai-layout-independent-review/run-after-fixes.log)。96 是该脚本的检查点数量，不等同于 unittest 用例数量。其他主控执行的单测结果由本轮交付记录单独报告，本报告不冒充独立重跑整套。

## 代码与测试审查

- `watermark=False` 位于所有生成请求共用的 payload，已知、自定义及精修模型均经过该路径；未发现改写 TLS、异步、取消、探测 GET 或凭据排除边界。
- 配置 schema v2 以数据列表保存；v1 原中文名和修改模板可迁移，none 为运行时追加，snapshot 返回脱离内部状态的列表和兼容映射。验证、坏文件原件保护、文件上限、原子替换与并发冲突检查仍保留。
- 新增配置模块和共享控件已加入安装资源清单。
- 原 UI 测试从 `ensureWidgetVisible` 改成当前可见与完整 containment，没有用隐藏滚动条或 `intersects` 替代完整可访问。悬浮删除先发 Enter 再点击，符合新交互。
- 新布局测试覆盖 busy/长状态/多参考/动态样式/Combo 操作；部分测试直接设置内部列表，因此独立验证另用真实新增、删除按钮和完整重建窗口补足。永久回归还补入长名、owner 反复缩放及双屏场景。
- 最终复审差异限于三项修复及对应测试；未发现仍需阻断交付的代码问题。

## 已实际查看的截图

- [540×460 API 设置](../output/ai-layout-independent-review/settings-ai-540x460.png)、[风格设置](../output/ai-layout-independent-review/settings-styles-540x460.png)、[存储设置](../output/ai-layout-independent-review/settings-storage-540x460.png)。
- [1280×752 API 设置](../output/ai-layout-independent-review/settings-ai-1280x752.png)、[1280×704 图片面板](../output/ai-layout-independent-review/ai-initial-1280x704.png)。
- [540×460 busy＋长错误＋参考](../output/ai-layout-independent-review/ai-busy-error-refs-540x460.png)、[1920×1080 对应状态](../output/ai-layout-independent-review/ai-busy-error-refs-1920x1080.png)。
- [修复后 owner 缩小设置](../output/ai-layout-independent-review/settings-owner-shrink-after-fix.png)、[AI 弹窗](../output/ai-layout-independent-review/ai-owner-resized-after-fix.png)、[比例菜单](../output/ai-layout-independent-review/combo-edge-popup.png)。

这些截图中核心控制均完整呈现，未见基础对齐、间距、重叠或裁切问题。长名称以列表省略及可编辑输入框承载；长状态截断显示、保留提示信息；长提示只允许编辑器内部滚动。

## 验证限制

- 未进行物理桌面接管、真实多显示器硬件/DPI/窗口管理器测试；双屏结论来自 Qt offscreen 的真实两块虚拟 QScreen，未 mock `screenAt` 或菜单定位。
- 未调用真实云服务、真实用户密钥或付费生成；自定义风格进请求使用真实 UI 请求组装与本地参数捕获。HTTP watermark 的完整 QtNetwork loopback 回归由主控执行，本报告另作代码核对。
- 本次不会替换正式安装、启动用户预览、合并 main 或推送。

---

# desktop-ai-003 三项 UI 收尾微调独立审查（2026-12-08）

本节独立于前述 desktop-ai-002 历史，不用上一轮结果代替本轮验证。

- 基线：`de1d415`；初审实现：`ab0b2ba`；最终复审：`919789b6562c203977960ae47a363bfc7c69e811`，位于 `feature/volcengine-ai-settings`。
- 本轮产品差异仅 `src/native/ai_widgets.py`；网络、设置 schema、Storage 和 owner 保存实现未修改。独立审查者未参与本轮产品实施，仅追加本节并写隔离证据，未提交、推送或切分支。
- 最终 `ai_widgets.py` SHA256：`C16461CE4C658EDCC41003E0F44CCE9BCB7806F2788759AB788CFA44EF01157B`。

## 003 结论与发现闭环

**通过本轮 L2 独立代码审查和实际离屏操作。最终版本无开放 P0/P1/P2/P3。** 初审主操作 119 个检查点全部通过；另发现一项 P3 隐藏添加按钮生命周期问题，由实施者在 `d0b7518` 修复，随后在 `919789b` 显式显示新主图和页按钮。最终独立重跑 119 个检查点全部通过，并以 16 次无等待短事件步进复测按钮即时可见和原泄漏路径。

P3：`_render_references` 在满页时创建一个未加入 layout 的隐藏添加按钮；原清理只遍历 layout，反复翻页会留下旧按钮。独立脚本在 3 张额外参考图下真实点击左右翻页 12 次、每次处理 DeferredDelete，`referencePicker` 子控件数量由 1 增至 7。修复对不在 layout 中的旧 picker 单独 `deleteLater`；最终加强脚本到 16 次短事件步进，按钮点击后立即检查新主图与两个页按钮可见，再处理 DeferredDelete，控件数量全部为 1，即时可见检查全部为 true。

主控新增组合回归还发现新主图及页按钮依赖后续父控件显示/布局时序，某次快速翻页按钮暂时不可见，原失败日志保留在 [ai-polish-final-ui-tests.log](../output/ai-polish-final-ui-tests.log)。`919789b` 显式 show 后，独立上述即时可见性验证通过；119 项主操作也已加强为点击前检查可见、收起 AI 工具时先通过切换按钮展开，避免向隐藏控件直接发送测试点击。

- [修复前计数](../output/ai-polish-independent-review/reference-lifecycle-before-fix.json)、[修复后计数](../output/ai-polish-independent-review/reference-lifecycle.json)、[同一复现脚本](../output/ai-polish-independent-review/lifecycle_review.py)。
- [最终 119/119 结果](../output/ai-polish-independent-review/results.json)、[最终运行日志](../output/ai-polish-independent-review/run.log)、[独立实操脚本](../output/ai-polish-independent-review/independent_review.py)。119 是该脚本的检查点数量，并非 unittest 用例数量。

## 003 实际验证范围

使用真实 `NativeWindow`、`Storage(TemporaryDirectory/.../data)`、QtTest 鼠标/键盘、Qt 信号及生成结果；接口替换为仅捕获参数的合成本地 Client。测试数据、原图、额外参考和生成结果均为合成图片，没有访问用户使用过的 preview/data、真实 APPDATA 草稿或密钥；没有接管桌面或调用付费云生成。

| 范围 | 实测结果 |
| --- | --- |
| 0/1/2/3 张参考、13 张参考的 5 页 | 主图固定第 1 格，仅角标“主”，无下方原图文字。各页最多 4 个控制，等高、宽度相差至多 1 像素，完整包含于参考条。 |
| 4 格满页时继续添加 | 满页下一组箭头可见、可点击；下一页的同尺寸添加格可达，并通过真实按钮＋隔离文件选择结果成功添加第 4 张图。 |
| 13 张参考管理及输入隔离 | 所有 13 个真实引用对象都经页按钮访问；第 14 张粘贴被消费并显示上限，画板状态未改变；悬浮 × 出现并能删除。 |
| 默认与小窗视觉 | 验证 1280×704、1280×752、1920×1080、540×460；初始、busy＋长错误状态下模型、比例、提示、参考条、生成按钮完整可见，无滚动找控制。 |
| 模型鼠标、键盘、弹出列表与缩放 | 鼠标聚焦后键盘输入完整长 ID；失焦从左显示、右省略；真实 ToolTip 事件弹出的文本和两个 tooltip 属性均保留完整 ID；列表鼠标移动后点击选择得到完整值；Tab 失焦、四种尺寸缩放后原值不变。 |
| API 参数捕获 | UI 真实点击生成后捕获的 `model` 精确等于完整输入 ID，不含展示用省略符；生成失败后生成按钮恢复可用。 |
| 两模式生成结果 | 美化与参考两模式均只有 2 个结果按钮：左侧次级“覆盖原图”，右侧主按钮“添加到画板”；桌面与 540×460 结果视图均完整。`new_button` 为同一个 `add_button` 的兼容别名，无第三个隐藏结果动作。 |
| 参考模式新增与防重复 | 实际点击“添加到画板”，素材数量增加 1、字节等于生成结果；重复点击不增加 revision，两保存按钮均禁用。 |
| 参考模式覆盖、失败回滚、重试 | 在真实隔离 SQLite 中添加历史表 INSERT 失败触发器。点击覆盖后 state、原图字节、history 与操作前一致，两动作恢复可用；移除触发器后点击重试成功，当前素材字节更新、数量不变。 |
| 原图历史、备份与重启 | 成功覆盖保留完整旧 card、旧图 SHA256、旧原图字节；导出 ZIP 的 history 文件字节等于原图；关闭并重新打开 Storage 后新图和历史保持一致；重复覆盖不增加 revision。 |

截图已实际查看：默认参考卡约 77–80×77，为正方形视觉；540×460 低高度下约 111×76，作为已说明的近正方形压缩形式可接受，保持同排等大且生成按钮完整。主图底部白底翻页箭头与图片有区分，满页时可发现，并已实际通过下一页找到添加入口。

- [默认 0 参考](../output/ai-polish-independent-review/refs-0-desktop.png)、[满 4 格](../output/ai-polish-independent-review/refs-3-desktop.png)、[满页后的添加入口](../output/ai-polish-independent-review/refs-3-next-add.png)。
- [主角标与页箭头](../output/ai-polish-independent-review/main-badge-pager-full.png)、[悬浮 ×](../output/ai-polish-independent-review/hover-remove-x.png)、[13 参考第 1 页](../output/ai-polish-independent-review/refs-13-page-0.png)。
- [540×460 busy＋长错误](../output/ai-polish-independent-review/busy-error-540x460.png)、[默认长模型 ID](../output/ai-polish-independent-review/model-idle-1280x752.png)。
- [参考模式桌面结果](../output/ai-polish-independent-review/reference-result-desktop.png)、[540×460 结果](../output/ai-polish-independent-review/reference-result-540.png)、[覆盖失败后可重试](../output/ai-polish-independent-review/reference-overwrite-failure.png)。

## 003 代码核对与限制

- 卡片共用一个绘制实现，圆角裁剪、边框和自适应图像比例一致；主图角标和额外图删除覆盖层不占行宽。主图固定，额外图加添加 sentinel 按后续 3 个位置分页，保留全部参考数据及 13 张上限。
- `_request_save` 仍只接受 `new/overwrite`，仍受 session、busy、candidate、重复提交和待提交守卫保护；两模式复用 owner 的原事务保存路径，没有在 UI 层复制存储逻辑。
- 模型编辑器的省略只发生于失焦绘制，底层 `text/currentText` 未被写成省略值，生成仍读取完整值。聚焦时使用原生 QLineEdit 编辑。
- 初次独立脚本的列表选择没有先移动 Qt 鼠标，造成 1 个自动化选择失败；补为实际 mouseMove→click 后，同一实现通过。原 [初次日志](../output/ai-polish-independent-review/run-initial.log) 保留；未将其伪装成产品缺陷或删除失败轨迹。
- 本轮最终只重跑独立相关场景；主控执行的完整 unittest 与最终 UI 组合回归另见交付记录，本节不冒充独立重复执行全套。
- 物理桌面、硬件 DPI、多显示器和真实云端输出未验证，符合本轮仅 offscreen／合成数据边界；无产品安装、正式入口替换、合并或推送操作。
