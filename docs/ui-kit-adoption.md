# 草稿箱母版基线接入

2026-12-10后续审核纠正：本轮接入曾只统一资源与控件，L5独立页头和完整间距仍不达标。该部分现由desktop-ui-003补齐并重新截图复审；当前设置页结论及全量检查限制以[L5整改记录](l5-remediation.md)为准。

2026-12-10；任务 desktop-ui-002；已有 UI 的 L2 增量开发。

用户在共享母版、整套落盘机制及规则升级完成后明确“开始草稿箱开发”，授权将基线接回本项目，一次性统一设置四个 Tab 与相关二级页。继续保留已确认 Pen、现有原生技术路线及未提交的 UI/标题栏成果。

## 实施边界

- 本地保存完整 `src/native/ui-kit/` 和来源清单，由公共原生适配层实际读取 Token；Qt 外观统一在 `theme.py`、`ui_controls.py`，业务页只组织布局和事件。
- 修复原生默认色 Checkbox、无图标导航/硬黑框、灰底输入及零散按钮；页头、字号字重、36px控件、图标与表单对齐一致。风格预设采用列表—表单骨架。
- 短窗正文使用唯一局部滚动容器，页头/保存栏固定，保留全部内容和键盘访问，不缩扁或裁切控件。
- 保留设置保存/取消、各平台内存 Key 草稿、风格 CRUD/分页和图片会话返回契约；不改存储格式、AI协议或真实数据。
- 测试只用临时合成库和模拟客户端，不接管鼠标键盘，不使用正式或已开放预览库作测试。本轮不合并、推送或更新正式安装。

## 分工与验收

主控负责基线落盘、Token映射/公共控件、打包校验、回归与截图。`settings_baseline` 只实现设置页。完成后由未参与实现的 Agent 独立审查。

验收：基线文件/摘要与依赖完整；Qt真实运行控件外观和交互正确；四Tab、风格新增弹窗、全文弹窗、图片处理及原工作台回归；代表宽窄窗口和Qt进程缩放截图；设置草稿、持久保存重开与返回会话通过。安装验证只在临时目录验证资源随包分发。

状态：开发、自检、完整回归及独立复审通过，功能预览已重开，待用户视觉验收；未正式发布。

## 物理基线与原生映射

`src/native/ui-kit/` 保存母版三份 CSS、字体及许可；`ui-kit.css` 保留标准引入顺序，`theme-override.css` 记录本项目已确认的字体回退，`theme-spec.json` 记录来源和 SHA-256。直接沿用已确认 Pen/S1，不重新拉起风格选择器。

`ui_baseline.py` 运行时检查摘要并读取项目 Token，`theme.py` 生成 QSS，`ui_controls.py` 保留 Qt 原生输入、焦点、互斥和表单语义，提供统一外观。没有 WebView 或运行服务；复制 CSS 本身不被当作原生样式已生效的证据。

| 母版组件 | 原生公共对应 |
| --- | --- |
| input / textarea | field 角色；白底、13px、36px单行输入及标准焦点 |
| checkbox / radio | CheckBox / RadioButton；项目色绘制勾选、半选、禁用及焦点 |
| sidebar-nav-item | settingsNav；16px本地Lucide、柔灰选中、键盘焦点左侧细标记 |
| page-back-header | pageBack + settingsPageTitle；本地arrow-left、14px/600标题 |
| segmented / seg-tab | SegmentedChoice；36px容器、互斥、方向键切换 |
| list-editor | 风格预设左右列表/表单；整体820px、表单≤600px、列表36px分页 |
| L5 settings-content | settingsContent 唯一正文滚动；返回/导航/保存栏固定 |

业务设置页不再持有基础 QSS；图片控件的外观也集中到 theme.py，全文编辑复用 field。安装源校验要求完整基线/依赖并核对摘要，安装/更新会随程序复制，缺件或漂移直接拒绝。

同步与检查（均不接触用户数据）：

```powershell
node build/sync-ui-kit.mjs
node build/sync-ui-kit.mjs --check
python -X utf8 -m unittest discover -s tests/native -p "test_ui_kit_adoption.py"
```

同步脚本用于本项目既定S1基线，不是运行时换肤入口；更新已确认的主题覆盖时需同步维护来源/摘要并重新截图验收。

## 实测与修复

- 完整原生回归213项：212通过、1项环境条件跳过。最终命令 `python -X utf8 -m unittest discover -s tests/native -p "test_*.py" -v`，耗时271.33秒、退出0；日志 `output/ui-kit-adoption/full-native-tests-final.log`。
- 新增4项接入检查：在临时副本改 Token 并更新摘要后，由独立 Python 进程证明 QSS 实际消费新值；摘要漂移拒绝；安装清单含全部资源且缺CSS拒绝；四Tab宽窄窗口的36px/可达性、自定义选择/分段键盘、取消不提交及Radio互斥通过。
- 第一轮完整回归发现图片页540×460高出2px，已移除未使用的基类空footer布局，保留36px控件；原失败用例及独立补充复审通过。首轮另遇一次临时目录更新rename的WinError5，单项重试及最终完整回归均通过；未降低权限保护或修改更新事务。
- 独立审查发现导航已选中时键盘焦点不可区分，已在公共主题加入预留的2px柔灰左标记；独立像素对比确认有差异且geometry/sizeHint不变，没有恢复整圈硬框。报告见 [独立审查](reviews/ui-kit-adoption-review.md)。
- 1440×900、540×460的四Tab均实际运行、逐项滚动访问并截图；原生字段、下拉、Checkbox、分段器和导航均36px，导航图标16px。100%/125%/150% Qt进程缩放下，四Tab页头均14px、600字重；另实看工作台、图片页、新增风格与全文弹窗截图。
- `app.pyw --verify-install --output output/ui-kit-adoption/runtime.json`隔离入口验证通过，Qt6.12.0、无浏览器模块；安装/更新及数据保留在原213项临时目录回归中验证，未写正式程序。
- `node build/sync-ui-kit.mjs --check`、`git diff --check`通过。基线/字段/字体的截图与测量在 `output/ui-kit-adoption/`，缩放截图在各 `scale-*` 目录；截图只来自新TemporaryDirectory及合成素材。

## 预览与接续

完成后通过本应用`--quit`协议正常关闭旧预览，再以相同预览目录`output/ui-iteration-preview/data`重开最新源码，未重跑初始化。旧PID14460已退出，新PID3856，窗口标题「草稿箱 · 功能预览 - 草稿箱」，后台窗口句柄核对已就绪，见`output/ui-kit-adoption/preview-process.json`。未操作鼠标键盘、未强杀其他进程。

入口仍为 [草稿箱-新版预览](../output/ui-iteration-preview/草稿箱-新版预览.lnk)。该目录已向用户开放，继续视为用户数据，后续测试不得使用它。

真实收费生成、实体Windows显示缩放/输入法/鼠标体验未代做；缩放证据是Qt离屏进程渲染，不冒称完成实体桌面验收。正式安装、合并、推送和发布由用户另行启动。回滚时参考`output/ui-kit-adoption/before/`的本轮前源码快照，保留本轮前已存在的UI/标题栏成果及所有用户数据，不能整仓reset或清空预览。
