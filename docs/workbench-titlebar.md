# 顶部栏合并与三行卡片紧凑布局（2026-12-23）

> 后续更新（2026-12-23）：标题栏已精修为 56px、按钮 32px，主操作按钮移入顶栏并精简为「刷新/目录/路径/复制文档」，素材标题行按钮移除，文字/素材区之间新增分割线。以 [workbench-refined-refresh.md](workbench-refined-refresh.md) 为准。

## 需求原话（留档）

> 请帮我做一次顶部栏合并与紧凑度优化，把原本在工作区顶部的页码栏和操作按钮直接搬到最顶部的自定义标题栏里，腾出垂直空间，让全屏时不用滚动就能完整看到 3 行卡片（1 行文字 + 2 行素材）。全程严格遵守 AGENTS.md 约束（纯 Mock 测试、不操作桌面，更新相关布局测试断言，改完跑通全量 pytest tests/native，等准备 --update 时喊我关窗口）。
>
> ### 1. 合并顶部标题栏与工具栏（单行融合）
> 整体布局高度约 44~48px：最左（与左侧栏对齐）应用图标 + 草稿箱标题；中左（与右侧主工作区左边缘对齐）页码切换区（1 2 3 + -）；中右 操作按钮组（打开文件夹、复制文件夹路径、复制说明文档）；最右 窗口控制按钮（最小化、最大化、关闭），与左侧操作按钮组保持清晰间距（或加一条极浅的竖向分割线区分）。必须保留窗口拖拽体验：标题栏中页码区与操作按钮组之间的空白区域，以及标题栏非按钮区，必须保持可按住拖拽移动窗口、双击最大化/还原；窄屏宽度不够时优先压缩空白区，防止按钮与窗口控制键重叠。搬上去后，原主工作区顶部的页码工具栏整行移除，工作区顶部直接从「T 文字」标题开始（顶部留白压到 10~12px）。
>
> ### 2. 压缩卡片行高与间距（确保全屏完整落屏 3 行）
> 保持“文字卡与素材卡同宽同高、5 列对齐”不变；「文字」与「图片 / 视频 / 文档」两个分区标题行的上下间距压到 6~8px，卡片网格垂直行距压到 10~12px；卡片底部文件名栏高度压到 32~34px，卡片预览区纵横比微调为更贴合横图的 16:10（约 0.62，即 height = round(unit * 0.62) + 34），确保常见全屏逻辑高度（约 800~900px）下，3 行完整卡片（含底部边框）不被裁切。

## 确认后的改动清单

- 标题栏高度 48px，左右边距 16px；品牌区宽度随侧栏 208/164/144 同步为 240/196/176，页码区左缘对齐工作区内容左缘（`T 文字` 行），宽屏 x=256。
- 标题栏顺序：品牌 → 页码区 → 可拖拽空白 → 操作按钮组 → 1×20 浅色分割线 → 窗口控制。
- 操作按钮高度 36px；窗口宽度 `<1000px` 切换为 36×36 纯图标（保留 tooltip 与无障碍名称）。
- 拖拽/双击：`TitleBar` 背景和布局 stretch 空白区处理；品牌区、Logo/标题、分割线容器鼠标穿透；页码、操作按钮、窗口控制各自消费点击；`WindowResizeFilter` 不变。
- 移除 `self.toolbar` / `toolbar_layout` 及旧响应式换行；工作区 `main` 边距 `(20,12,20,12)`，`spacing=0`。
- 卡片：标题行高 24px；标题与内容/两分区间距 8px；横向列距 16px、纵向行距 12px；底栏 32px（卡片上下布局边距 2px，合计 34px）；卡片高度 `round(unit * 0.62) + 34`。
- 主题：`QFrame#titleDivider {background:@card-divider}`；紧凑按钮 `[titleCompact="true"] {padding:0}`；未新增字面配色。

## 三行高度验算

可用滚动区高度 = 窗口高度 − 104（标题栏 48 + 外层上下 32 + 工作区上下 24）。
三行内容总高 = `3 × 卡片高度 + 84`（两个 24px 标题 + 三个 8px 间距 + 素材区两行间 12px）。

| 窗口 | 5 列单卡宽 | 单卡高 | 三行内容总高 | 可用高度 | 余量 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1280×800 | 184 | 148 | 528 | 696 | +168 |
| 1440×900 | 216 | 168 | 588 | 796 | +208 |
| 1920×900 | 312 | 227 | 765 | 796 | +31 |
| 1920×1080 | 312 | 227 | 765 | 976 | +211 |

## 实现摘要

- `src/native/window_chrome.py::TitleBar`：改为 48px 单行融合栏，增加品牌固定对齐区、页码宿主、stretch 拖拽留白、操作宿主、浅色分割线、窗口控制宿主；`attach_workbench` / `set_sidebar_width` / `set_actions_compact` / `refresh_layout` 管理响应式；空白区继续由 `mousePressEvent` / `mouseDoubleClickEvent` 调用 `startSystemMove` / `toggle_maximized`。
- `src/native/ui.py`：新增 `PageTabsScroll`（`sizeHint` 跟随页码按钮内容、`minimumSizeHint` 可收缩并横向滚动）；标题栏在 `_build` 末尾挂载页码区与操作按钮；`reflow` 同步侧栏宽度与紧凑按钮状态，不再切换工具栏方向或重排按钮；`_place_grid` 拆分 16/12 间距与 `0.62` 卡片高度；`MediaCard` 底栏 44→32。
- `src/native/theme.py`：标题栏背景使用 `@bg-island`，新增 `#titleDivider` 与紧凑按钮 padding 规则。
- 测试：更新 `tests/native/test_title_bar.py`（高度/对齐/空白区拖拽/双击/按钮不消费拖拽/窄屏压缩不重叠/图标模式/横向滚动）、`tests/native/test_workbench_iteration.py`（移除工具栏断言，改标题栏固定）、`tests/native/test_workbench_cards.py`（新高度公式、底栏 32px、新增 1280×800/1440×900/1920×900 三行完整落屏与 8/12 间距断言）。

## 验证

- 全量 `QT_QPA_PLATFORM=offscreen python -m pytest tests/native` → **318 passed, 1 skipped, 141 subtests passed**（644.35s；跳过项为既有环境项）。
- 离屏视觉自查：`output/titlebar-compact-preview.png`（1440×900，三行完整落屏）、`output/titlebar-compact-540-preview.png`（540 宽，图标模式与无重叠）。

## 安装更新

- 用户关闭窗口后与「素材文件夹刷新吸纳」改动一并执行 `python build/install-native.py --update --no-launch`：状态 `updated`，`data_unchanged: true`，报告 `native-backups/20261223T063140Z-update-6fe6b259/update-report.json`（59 个文件；`ui.py`、`window_chrome.py`、`theme.py` 源码摘要一致）。
