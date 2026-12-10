# 全工具交互反馈与风格预设自适应独立审查

- 任务：草稿箱 desktop UI，本轮风格设置单屏适配与全工具状态反馈，L2 独立审查。
- 审查者：review_interaction_feedback；未参与本轮源码、测试实现。仅写本报告，保留此前未提交成果。
- 基线：分支 `feature/ui-workspace-iteration`，HEAD `245e7a392c30c42a19cd67415646cae00342e251`；审查对象包含当前尚未提交的本轮相关实现，不能仅凭 HEAD 复现。
- 时间：2026-12-10T15:04:10。
- 规则：已实际读取工作空间与项目 AGENTS、software-development SKILL / preferences / reviewer / review-rules / code-review、UI 现行个人规范及待审核记忆。旧 UI preferences 三文件路径不存在，按当前入口读取 `01-个人规范/个人规范.md` 与 `05-记忆账本/待审核记忆.md`。

## 结论

**实现、隔离 Qt 交互与 ego 原生镜像证据审阅通过，无实现阻断项。** 最新全量结果是 224 项中 219 通过、1 跳过、4 项文件访问错误；随后主控 9 项定向复测全部通过，独立审查者也分别复测 5 项状态与 4 项文件错误用例全部通过。该结论不代表全量持续全绿，不对未确定的占用者或具体环境原因作归因。ego 操作由主控执行，独立审查者已实际检查 receipts、真实截图及镜像实现；未冒充亲自执行浏览器步骤。未安装、发布或操作正式窗口，未读取真实草稿、预览用户数据或 Key，未接管系统鼠标键盘。

## 需求核对

- 风格设置使用一屏自适应布局；列表独立内部滚动，外区无滚动；设置页原翻页按钮不存在。新增与删除同排等宽，删除为危险角色；“无”及无选中项时禁用删除。
- 右侧名称及提示词随窗口适配，提示词占据余高；40 条风格的逐项切换、修改、保存、重新加载及取消事务均通过，长名称保存未截短。
- 分类、导航、页码、工具操作、风格按钮及弹出列表复用共享反馈；状态可中途打断，150ms；禁用按钮不产生 hover/pressed 反馈，指针为 ForbiddenCursor。
- 危险删除 hover 为浅红 `#FEF2F2`，按钮 pressed 中间色为 `#FADADA`，文案红色。短分类标题不显示 tooltip；长列表标题按宽度决定 tooltip，图标提示保留。
- 1440×900 与 540×460 真实 Qt 截图已查看，按钮、名称、提示词与页脚均可见，没有明显重叠、裁切或外区滚动。最窄最矮窗口下提示词区域较小但可内部编辑与滚动。

## 发现与修复复审

| 编号 | 初审事实与影响 | 修复后独立复验 | 状态 |
| --- | --- | --- | --- |
| IF-01 | 风格列表清除 State_HasFocus 且未替代，Tab 聚焦前后截图像素相同，键盘位置不可见。 | 当前项绘制中性 2px 标记；hasFocus 为真时截图像素与失焦图不同。 | 关闭 |
| IF-02 | 禁用列表 viewport 仍为 PointingHandCursor，与禁用状态不符。 | EnabledChange 后指针 ForbiddenCursor，动画清零；重新启用恢复。 | 关闭 |
| IF-03 | 菜单共用单一动画，跨项目时第二行立即为 1，缺少逐项过渡。 | QAction 独立动画；换行立即新行 0/旧行 1，40ms 约 .34/.66，再到 1/0。 | 关闭 |
| IF-04 | 反复重建风格列表留下失效 persistent index 和动画（8 次重建遗留 8 个）。 | modelReset / rowsRemoved 清理；8 次重建后 rows 与动画子对象均为 0，无 Python 异常。 | 关闭 |
| IF-05 | AI 图片工具粘贴上下文菜单仍为普通 QMenu，未接共享反馈。 | 实际调用 _paste_menu，返回 FeedbackMenu，动作仍为剪切/复制/粘贴/全选。 | 关闭 |
| IF-06 | 菜单移到分隔线后 activeAction=None，上一行红底 amount 仍 1；pressed 用布尔值直接变色。 | Leave、分隔线、禁用行均淡出至 0；按下立即仍 amount=1 且像素与 hover 相同，40ms 约 1.37、结束 2；hide 后 _rows 为 0。 | 关闭 |

所有修复由主控实现，独立审查者仅提供复现和复审。现项目菜单动作未设置 shortcut / checkable / icon / submenu，因此当前手绘文字没有丢失现用菜单功能；未来扩展上述 QAction 能力时需同步绘制支持。

## 实际执行

- `python -X utf8 -m unittest discover -s tests/native -p 'test_style_fit_layout.py' -v`：3/3 通过。
- `python -X utf8 -m unittest discover -s tests/native -p 'test_compact_layout.py' -v`：7/7 通过。
- `python -X utf8 -m unittest discover -s tests/native -p 'test_interaction_feedback.py' -v`：最终滑块增量后独立重跑 5/5 通过（含文字/素材卡、菜单逐行过渡与滑块）。
- 独立临时合成 fixture：复用 AIIntegration 创建 TemporaryDirectory / Storage / NativeWindow(test_mode=True) / FakeClient，仅 Qt 离屏发送局部事件，不调用真实接口。
- 独立像素验证：标准按钮 rest `#FFFFFF` → hover 40ms `#FCFCFD` → 200ms `#EBEDF0`；离开后 40ms `#F2F3F5` → 200ms `#FFFFFF`，证明实际绘制平滑变化，非只更新状态数值。
- 定点文件用例：独立运行 `test_storage.py -k mirror_compatibility_and_fast_current_page` 1/1 通过；独立运行 `test_install_native.py` 的 atomic_replace_does_not_hide_permanent_windows_failure、full_installed_ui_icons_and_entry_smoke、install_and_read_only_rollback_preserves_new_edit 三项 3/3 通过。
- 独立生命周期验证：列表重建、清空、聚焦、禁用、菜单移动/按下/离开/隐藏及对话框关闭，未捕获 Python 异常。
- 查看真实截图：`output/interaction-feedback/layout-agent/styles-fit-1440x900.png`、`styles-fit-540x460.png`。3 项布局测试同时覆盖 900×580 及 40 条风格。
- 未覆盖：真实桌面输入法/多显示器实机观感；正式库与真实收费生成。ego-browser 操作见下文，证据来源与独立 Qt 测试分别记录。

## 最后增量与 ego-browser 证据复核

- 视频进度滑块增量：`FeedbackSlider` 保留 QSlider 的 `CC_Slider`、原生手柄几何、尺寸与信号，只以 Motion 颜色覆盖手柄；ui.py 仅替换单处视频进度构造及 import。独立重跑状态测试 5/5 通过；额外离屏标准 drag 由 50 到 73，sliderMoved 实际收到 [73]、释放后 isSliderDown=false；箭头 50→51、禁用像素不变与 ForbiddenCursor 通过。在 150ms 动画进行中销毁父窗口，等待后捕获异常列表为空。该增量无阻断项。

- 最后一轮复核：已选中分类以父级 `categoryActive` 识别 selected，hover 在浅灰底上再混合 6% text-primary；针对真实类别背景像素 `(6, height/2)` 的断言证明 hover 有可见变化。button 工厂将“清除 / 解除”与删除、清理统一为危险角色，覆盖清除 Key、解除绑定的既有按钮；只改变视觉角色，回调和数据流程未变。上述变更后再次独立重跑交互 4/4 通过。

- `FeedbackButton.paint_button` 在调用 `CE_PushButtonLabel` 前复制 option，并使用 `SE_PushButtonContents` 得到 label.rect。复核 Qt 绘制调用与 ego 导航截图，图标与文字恢复内边距，未再出现图标贴左；危险字色设置到 label.palette 保持有效。最后增量后重新独立运行交互测试 4/4 通过。
- 已读取 `tests/native/run_interaction_mirror.py`：HTML 仅呈现 Qt `window.grab()` 图像和透明语义坐标，不另画业务界面；浏览器 pointer/input 经队列转 QtTest / QInputMethodEvent，数据由 TemporaryDirectory / FakeClient 提供，HTTP 仅绑定 127.0.0.1，无桌面输入控制。
- 已逐条检查 `output/interaction-feedback/ego-receipts-01.json` 与 `02.json`。分类、导航、风格列表、删除 hover 的真实 native motion 分别约为 1 / 1 / 1 / 1；delete-pressed 为 2；“无”选中后 deleteEnabled=false、motion=0。
- 桌面新增“浏览器交互验收”后 styleCount 6→7，删除后回到 6；540×460 新增“短窗新增”后 6→7，删除后回到 6；900×580、540×460 及两次短窗操作的外区 scrollMax 均为 0。540×460 列表内部 scrollMax 118→158→118，新增/删除始终可见。
- 已独立查看 `ego-category-hover.png`、`ego-navigation-hover.png`、`ego-style-hover.png`、`ego-delete-hover.png`、`ego-delete-pressed.png`、`ego-delete-disabled.png`、`ego-short-crud-complete.png`：实际状态变化、危险浅红/红字、禁用灰态、短窗按钮及提示词均与 receipts 相符。
- `comparison.html` 引用 12 张图，独立文件检查缺失 0；主控 ego 页面加载检查为 12 图 / 损坏 0。全量回归最终日志已完成：223 项、1 个 failure、1 个 skipped；failure 为过渡中断测试比较 mouseMove 前缓存值与事件处理后 startValue 的计时断言（.1653 对 .4158，delta .1）。该旧日志保留为失败证据。修正后不再比较事件处理前的过时采样，而在 Motion.target 的同一事件调用入口记录 before=value、调用真实 target 后的 animation.startValue，Leave 每次需精确到 7 位相等，首值>0且最终回0，没有放宽容差或替代真实绘制；独立审阅该测试修正并重新运行 5/5 通过。新的 `native-regression-confirmed.log` 已完成 224 项，结果 errors=4 / skipped=1；交互状态测试通过。三项 install_native 错误发生在 TemporaryDirectory.cleanup 删除 .lnk 时 WinError32 占用，一项 storage mirror compatibility 在 sync 原子替换目录清单时 WinError5。错误路径均为合成 fixture，主控后续 `final-isolated-retest.log` 中 4 个文件错误用例 + 5 个最终状态用例共 9 项全部通过（32.310s），独立审查已实际核查日志。独立审查者另外逐项重跑 storage 单项 1/1（1.633s）与 install_native 三项 3/3（16.558s）通过，连同独立最终 5/5 状态测试，共同确认这些用例目前通过。不能将这两份全量日志报告为全绿，也不对未确定的占用者或具体环境原因作归因。

## 文件指纹

指纹绑定本报告源码复审；后续变动应检查是否影响上述结论。

| 文件 | SHA-256 |
| --- | --- |
| `src/native/interaction_feedback.py` | `6178ee3852609fb3614cedbf7f6e743e08a5fccf2e60e6a93c6ca94bfe185a03` |
| `src/native/ui_controls.py` | `905390e1841d553650e98d19b2d57a2f753ba6d140c872a156d347ad5345a4f1` |
| `src/native/theme.py` | `63ccd6d35b8f5b9ba2a63dc2e99844dc6a652fd25976bf870be8ff91c51ad372` |
| `src/native/settings_dialog.py` | `d95d86c9d6f1500232a5886d98f55e15693d224f6919a3f1bd88da5b38c711f0` |
| `src/native/ui.py` | `5b0e41952a8ce5c95a8ddf3b2a1dcb46af874f1dfb95d11faf25bb233f7c2ce9` |
| `src/native/ai_widgets.py` | `d2d7cf2939a91ed741e3cec0bafaf71a6d61e5677f6614154f2fcc3291c86500` |
| `src/native/window_chrome.py` | `0ee4d0f38c0a008ab6e04767c8155570f20b843fe1addab0061f911c3f409a48` |
| `build/install-native.py` | `2115bf47bc0e63d1bcd1b02bac8aa4895f0bc73b9aec31e575bdb9ff7697c54e` |
| `tests/native/test_interaction_feedback.py` | `436d0581d3c6958af0f4b65922068f6cd1db039b9c8601bd0b0202361b3952b6` |
| `tests/native/test_style_fit_layout.py` | `c2beaab4faba145f61608ba0751a0792a2470adbb72d4654130838ca5bc918aa` |
| `tests/native/test_compact_layout.py` | `34851b3870c854324924a2de9ce32c74d6b61b506a252f23a356fb0f2b7efaf9` |
| `tests/native/run_interaction_mirror.py` | `aed893b0fb24bfbca85bf876e50f025f3865e00f9f1ceb7cc18c9711817d8b6f` |
| `output/interaction-feedback/ego-receipts-01.json` | `3bf7e2b8cd0a001fac8b9eb95f2619003abebe245d1594b9f60d8a707d4bfe72` |
| `output/interaction-feedback/ego-receipts-02.json` | `c760cce13220bbf44458aa6b1f8d723a1ed1b704dd221039a5bcd913069b2045` |
| `output/interaction-feedback/native-regression-confirmed.log` | `c10fd2e14adc42cf1c5689a53a1f277aa8dc7c49ebb1180a8ebf8f096551e627` |
| `output/interaction-feedback/final-isolated-retest.log` | `7c759a0027141fe9dcb3d61daee31a11626cb3a4332a6a70d48a737387d2609e` |
