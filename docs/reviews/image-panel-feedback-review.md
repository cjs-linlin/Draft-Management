# 图片面板反馈独立审查

- 日期：2026-12-10；角色：独立审查 Agent，未参与产品实现。
- 范围：分支 `fix/image-panel-feedback`，基线／HEAD `5be85326983596eb5f6bb644f70845154a6f72a8` 加本轮未提交差异；检查 `ai_widgets.py`、`ui.py`、`theme.py`、`ui_controls.py`、`app.ico`、图标生成脚本与相关测试、任务说明。
- 结论：**通过，未发现需要修复的阻断问题。** 本结论覆盖源码与隔离合成运行；正式更新和 Windows 任务栏缓存刷新由主控另外验证。

## 核对结果

- 风格名称保存为独立 `styleName`，同时设置无障碍名称；布局不再依赖可被清空的 ToolTip。短风格按钮有字且无多余提示，缩放、分页、重新加载正常。
- 图片面板模型为非编辑下拉，主体点击可打开；设置页继续使用文本框。生成读取完整 `currentText()`；省略只发生在公共控件绘制阶段，不改实际模型值。
- 暂存会话返回设置时，已从配置移除的当前模型仍被加入候选并保留；新配置模型同时可选。平台切换、设置往返、比例／提示词／参考图／结果保留及忙时冻结均通过定向回归。
- 键盘上箭头、Alt+下箭头打开、Esc 关闭可用；图片 Ctrl+V／Shift+Insert 和右键粘贴未回流到画板；提示词文本粘贴保持正常。
- 侧栏设置按钮铺满可用行宽，平面透明底，无图形阴影；远端点击能进入设置，悬停有公共反馈。已查看合成截图确认。
- ICO 为 20,175 字节，目录包含 16／20／24／32／40／48／64／128／256px，条目边界有效；来源复用现有 `icons/app-panel.svg`。生成脚本在独立临时目录重建后与提交图标逐字节一致，Pillow 仅用于构建。

## 实际验证

在 `tests/native` 执行：

```text
python -m unittest -v test_image_panel_feedback test_detail_pages test_multi_provider_ui test_ai_widgets
Ran 32 tests in 36.802s — OK
```

另运行只读内存探针，验证配置更换后的会话保留、新旧 ID 可选、上述键盘行为、显式清空风格 ToolTip 后文字仍存在、长短模型提示规则、ICO 目录及隔离重建一致性，均通过。内存中恢复旧版“以 ToolTip 作为按钮文案”逻辑后，新风格回归用例按预期失败，说明该测试能捕获原缺陷；未改动产品文件。

已查看 `output/image-panel-feedback/` 下图片面板、模型菜单、设置行悬停及图标截图。测试仅使用临时合成库和虚拟生成客户端，没有真实 Key／草稿读取、收费请求、桌面接管、安装、合并或推送；未并发执行安装器测试；未读取 `03-设计母版/母版预览.html`。

## 版本指纹

以下 SHA-256 绑定被审查的工作区产品快照：

| 文件 | SHA-256 |
| --- | --- |
| `src/native/ai_widgets.py` | `49ed6dded7bde08ed1a2dc526ff63e2788471e396db4935374fe7b0391bf5232` |
| `src/native/ui_controls.py` | `bf1bbc5a13e874e174867f1390c2d45143e0fd06c40f8cb190b5212194531235` |
| `src/native/ui.py` | `e2aae7952072a8be9ce60a0ac9603a17df971a4ca957683aa906bc87cbf996e4` |
| `src/native/theme.py` | `e344eb99b8a23cb5a24cb5d39ce941e16ab4771fc10d646d0895d34576ade599` |
| `src/native/app.ico` | `1e78dbe1aec4e98bc5cf1469105fb91207f35e9a8677ede07f3c2269fee1881a` |
| `build/generate-native-icon.py` | `9d834b4ec1bc6b9280e3f38cf4b3d625ff9bc237116ac7975401a04e57fc8bda` |

产品文件继续变化时，应对受影响差异补充复审。本报告不代替正式程序更新核验或用户人工验收。

## 分类切换空白小窗增量复审

2026-12-10，用户追加反馈“每次点击分类时屏幕中央出现空白小窗”。独立核对 `render_categories()` 增量：原先 `more` 尚无父控件便调用 `setVisible(True)`，Qt 会将该按钮短暂作为独立顶层窗口显示；现在先 `line.addWidget(more)` 建立父子关系，再设置可见状态。该调整保留原有的“仅活动分类显示更多按钮”规则与菜单绑定。

- **结论：增量通过，无阻断项。** 修改覆盖明确根因，未引入额外窗口或数据路径。
- 独立执行 `python -m unittest -v test_image_panel_feedback test_ui_flow`：**7 项全部通过，15.794 秒**，包括连续 12 次分类点击不出现独立按钮窗，以及页面布局、复制目录、编辑／预览／重命名／删除／重开回归。
- 独立只在进程内恢复旧版调用顺序，再执行新增回归：测试按预期失败，捕获 **12 个** `iconButton` 顶层 Show 事件（离屏后端坐标为 `(0,0,24,24)`）。恢复仅发生在内存中，产品源文件未修改。这证明新增用例确实覆盖了瞬时窗口根因，而非仅检查最终截图。
- 已查看 `output/image-panel-feedback/sidebar-no-floating-window.png`，活动分类和更多入口正常、无悬浮小窗。独立运行使用 Qt 离屏后端和合成临时库；没有接管用户鼠标键盘。主控提供的 Windows 隐藏窗口探针用于定位原生居中表现，未冒充本 Agent 的独立实测。
- 此次审查源码指纹：`src/native/ui.py` SHA-256 为 `d210021e5d25277125f9ef6bb3cf0525e15367042d74eacaf92f715f3d4350dd`；新增回归文件 `tests/native/test_image_panel_feedback.py` 为 `2e163b39d61494feef389588b21bf87a210c4f99c381acc455ed1a70b40c43d3`。以上更新前表中 `ui.py` 的适用快照，其余源码指纹继续适用。

主控报告的 228 项完整回归（227 通过、1 跳过）发生在此增量之前；本节不将该结果记为增量后的完整回归。正式程序更新后的原生窗口表现仍由主控完成核验。

## 分类整行反馈与动画生命周期增量复审

2026-12-10，继续复核“选中分类出现局部深灰色块及异常提示”的修复。检查 `ui.py`、`interaction_feedback.py` 及新增／调整的交互回归；**最终增量通过，无遗留阻断项**。

- 分类反馈由 `FeedbackFrame` 统一绘制整行，`CategoryButton` 保留图标、名称和键盘焦点框，停止单独绘制局部反馈；分类名称和更多按钮的鼠标按压事件传到行。选中态采用同一行背景和圆角，已查看按压截图，左右背景一致。
- 动画在 owner 的 DeferredDelete 或 destroyed 时幂等清理：停止并断开动画、清除 owner、hovered 和 pressed；晚到动画 tick 仅更新有效 owner。`press()` 同样在 disposed、空 owner 或无效 owner 时直接返回。共享控件的关闭、重建路径未出现异常。
- 行同步接收 Space／Return／Enter 的按下和释放反馈。独立像素探针验证三种按键按住时整行动画值为 2，背景确实变化；Space 释放后分类切换正常，可见焦点保留。
- 旧导航回归从抓取名称子按钮改为抓取整行，并继续断言悬停确实改变像素与边缘背景；其断言目标与新的反馈归属一致，没有删去交互验证。

独立验证记录：

1. 本增量首版执行 `test_image_panel_feedback test_interaction_feedback test_ui_flow`：**14 项全部通过，56.745 秒**。
2. 销毁守卫和键盘转发补齐后，对最终版本执行两项新增整行／生命周期回归及全部 `test_interaction_feedback`：**7 项全部通过，16.895 秒**。
3. 30 次带鼠标悬停、焦点和活动动画的鼠标／Space 分类重建均无异常；DeferredDelete 后动画销毁，晚到 tick、target、cursor 更新安全。另 20 次直接 C++ 删除父子控件验证 destroyed 清理路径，均通过。
4. 最终版本再执行 20 次直接 C++ 删除，销毁后调用 `press(True)`、`press(False)`、`_changed()`、`target()`、`dispose()` 和 `update_cursor()`，均无异常。审查时提出的晚到 press 守卫及键盘反馈建议已落实并通过复核，不列为遗留问题。
5. 只在内存恢复旧“静态分类行＋子按钮独画反馈”后，新增整行像素回归按预期失败；去掉晚到 tick 的 owner 有效性守卫也被生命周期回归捕获。未改写产品源码。

最终复审快照指纹：

| 文件 | SHA-256 |
| --- | --- |
| `src/native/ui.py` | `200ae0f9d1c0b2d36953c38f7230c8260ed89020a2fc4b3b2ed11944267e74af` |
| `src/native/interaction_feedback.py` | `e953b35d905ac9170d93141222b56275e8e95ce3fa4b6ae57a02db744a228df6` |
| `tests/native/test_image_panel_feedback.py` | `492294b4907c0d2bf716d8a8ccea0410bc5059c1fe7a1c0791d1478f0ed0f4c4` |
| `tests/native/test_interaction_feedback.py` | `995e21d7158aa57632344a677b143131ede1c5c76e00873e662f7452615d61f6` |

本节覆盖以上最终版本并更新此前 `ui.py` 指纹。所有独立检查继续使用离屏 Qt 与合成临时库，未读取真实草稿／Key、未接管桌面、未安装或发布。主控正在执行的完整回归和正式程序核验仍由主控记录，本报告不冒充其执行结果。

## 完整回归 stderr 异常复查（历史失败快照，已由下节修复复核）

随后主控完整发现回归虽然报告 231 项、230 通过、1 跳过，`output/image-panel-feedback-full-final.log` 实际含 **65 次** `AttributeError: Slot 'Motion::' not found.`。该结果不能作为无异常交付证据，并且覆盖此前仅依据定向测试作出的总体通过状态。

独立建立了稳定复现：在隔离子进程加载全部 10 项 `AIIntegration` 测试，自定义 `TextTestResult.stopTest()` 在每项结束执行 `gc.collect()`、Qt 事件处理、DeferredDelete 处理及再次 GC，全程收集 `sys.excepthook` 并检查进程 stderr。

| 内存加载版本 | unittest 结果 | 额外捕获的 Qt/Python 异常 |
| --- | --- | --- |
| 未声明 Slot 的动态连接版本 | 10 项通过，9.076 秒 | 8 次 `Slot 'Motion::' not found.` |
| `dispose` 显式 `@QtCore.Slot()`、`_changed` 显式 `@QtCore.Slot(object)` | 10 项通过，9.526 秒 | 8 次 `Motion object has no attribute disposed`，栈均指向 `dispose()` 首行 |
| 上述显式 Slot 加 `dispose` 首行 `if getattr(self, 'disposed', True): return` 的内存候选 | 10 项通过，9.899 秒 | **0**，stderr 空 |

证据说明 Python 属性被 GC 清理后，owner 的 destroyed 仍可能回调 Motion。显式 Slot 让该调用能找到方法，但单独使用仍会访问已清空的属性。该显式 Slot 历史初版（`interaction_feedback.py` SHA-256 `41ba2d6cdd630cc635e0d3ff5e150f76caabc0b6ebbfc3dedeffba2438e6d7d8`）存在需修复项；当时推荐守卫候选仅在独立内存模块中验证，没有改动产品文件。产品后续正式修复及最终验证见下节。

普通 QWidget 父容器加按钮 show／close、50 轮强制 GC 为 0 异常且最后 0 存活控件，说明简单按钮测试不足以替代项目真实窗口／对话框引用环的复现。此处要求对最终产品修复重跑上述项目 GC 探针，并同时检查完整回归的异常输出；不能仅依赖 unittest 的 `OK`。

## 显式 Slot 与 GC 守卫最终复审

主控已将 `dispose()` 声明为无参 Slot、`_changed()` 声明为 object Slot，并正式加入 `getattr(self, 'disposed', True)` 析构守卫与 GC 时序注释。**独立复审通过，前节异常已解决，无遗留阻断项。**

- 对当前产品执行 `python -m unittest -v test_image_panel_feedback`：**8 项全部通过，15.396 秒**。新增子进程回归执行真实 `AIIntegration`，逐项强制 GC 和 Qt 事件回收，并同时断言测试成功、Qt/Python 异常列表为空、stderr 无 AttributeError／RuntimeError。
- 再由审查 Agent 单独启动子进程，直接导入当前产品文件，执行全部 **10 项 AIIntegration**，逐项及结束后执行强制 GC／事件回收：测试成功，`sys.excepthook` 捕获 **0** 异常，**stderr 完全为空**，约 9.65 秒。此次未内存替换产品方法或加载候选版本。
- 正常 owner 清理继续停止并断开动画；仅当 Python 包装对象属性已被 GC 清空时，守卫跳过重复清理，C++ 子对象仍按原有父子销毁关系释放。无数据、平台请求或安装路径变更。

最终产品 `src/native/interaction_feedback.py` SHA-256：`338b9fbe1fa561ae9e0690213b2ecc21a8ead131b6dd5b5a84e84118a558228f`；最终 `tests/native/test_image_panel_feedback.py`：`2758340ab3aa9f91aaa40e9289332d2811d1831cb35ea60193acf3f98c663e01`。其余产品指纹沿用前节。

本次定向与独立 GC 验证已无原异常。全量发现回归及正式程序更新结果由主控以最终版本另行核验记录，不复用此前含 65 次异常的日志作完成证据。独立审查期间仍未修改产品、真实用户数据或桌面状态。
