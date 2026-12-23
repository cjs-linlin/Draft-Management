# 主工作台卡片 UI 统一与层次优化（2026-12-23）

## 需求原话（留档）

> 请帮我优化草稿箱主工作台的卡片 UI（先给我简短改动确认，严格遵守 `AGENTS.md`，改完补/跑纯 Mock 测试，等我关窗口后走 `build/install-native.py --update`）：
>
> 1. 统一文字卡片与图片卡片的尺寸和网格：文字区与素材区统一列数（宽屏均 5 列，窄屏同步降列），文字卡片与图片/素材卡片宽度、高度完全一致、上下列对齐；文字卡内部保留正文预览（多行自动换行/合理留白）与放大按钮，视觉比例与下方素材卡协调。
> 2. 增强卡片边界与视觉层次：主工作区背景浅灰 `#F3F4F6`，内容卡片纯白 `#FFFFFF`；内容卡片常态边框 `1px solid #D8DCE3`，悬停边框加深为 `#8C95A6`；图片预览区底色 `#F8F9FB`，与底部文件名栏之间 `1px solid #ECEEF2` 分割线；新建占位卡「输入或粘贴文字…」「点击粘贴或拖入文件」改为 `1.5px dashed #C5CBD6` 虚线边框 + `#F8FAFC` 浅底，与实线白底内容卡区分。

## 实现摘要

- **布局（`src/native/ui.py::reflow` / `_place_grid`）**：
  - 统一列数：`grid_columns = text_columns = media_columns = max(1, min(5, (available + 16) // 186))`（最小卡宽约 170px + 间距 16px）；同一宽度下文字区与素材区完全一致。
  - 统一间距 16px；卡片高度统一 `round(unit * 3 / 4) + 46`（预览区 `round(unit*3/4)` + 底部栏 44 + 上下边框/布局 2），文字卡与素材卡同宽同高。
  - `_place_grid` 设置固定列宽、列 stretch 0、`AlignLeft|AlignTop`，并把列表面板宽度固定为 `columns*unit + (columns-1)*gap`，消除 QGridLayout 把余量分给已占用列造成的列偏移，保证文字/素材上下列对齐。
  - `TextCard` 内边距 12/12/12/10，保留 `QTextEdit` 多行自动换行预览与右下角放大按钮；折叠阈值仍为 `2*columns-1`（5 列时 9 张）。
- **Token / QSS**：
  - `src/native/theme-override.css` 新增项目 Token：`--workbench-bg #F3F4F6`、`--card-border #D8DCE3`、`--card-border-hover #8C95A6`、`--preview-bg #F8F9FB`、`--card-divider #ECEEF2`、`--placeholder-bg #F8FAFC`、`--placeholder-border #C5CBD6`；同步更新 `theme-spec.json` 中该文件 sha256。
  - `src/native/theme.py`：`QMainWindow/#main/#pageView/#workspace` 使用 `@workbench-bg`（侧栏保持白色圆角）；`QFrame#textCard,#mediaCard` 常态 `1px solid @card-border` + `:hover` `@card-border-hover`；`QPushButton#preview` 背景 `@preview-bg`；`QWidget#assetFooter` 顶部分割线 `@card-divider`；`QFrame#textEmpty` 与 `QPushButton#paste` 背景 `@placeholder-bg`。
  - `TextCard.paintEvent` 与 `MediaAddButton.paintEvent` 用 `QPen(@placeholder-border, 1.5, DashLine)` 自绘圆角虚线边框（Qt QSS 宽度按整数绘制，自绘确保 1.5px）。
- **测试**：
  - 新增 `tests/native/test_workbench_cards.py`（5 个 offscreen 纯 Mock 测试）：各宽度统一列数/同宽同高/列对齐；文字卡多行预览、内边距与放大按钮；工作区/卡片/边框/预览底/分割线/占位底色与虚线渲染像素校验；悬停边框变色及恢复；Token 与 theme-spec 摘要校验。
  - 适配既有断言：`tests/native/test_workbench_iteration.py`（文字列数 4→5、折叠样例 8→11 条与 7/8→10/11、卡片高度改为与素材卡一致）、`tests/native/test_ui_flow.py`（文字列数 4→5）。
- **视觉自查**：offscreen 1440×900 截图（文本卡 + 白底图片 + 灰底图片 + 两个虚线占位卡）确认文字/素材同宽同高、上下列对齐、白底图不融于卡片边界、占位卡与内容卡区分明确；截图 `output/workbench-cards-preview.png`。

## 验证

- `python -m pytest tests/native` → **310 passed, 1 skipped, 141 subtests passed**（343.41s；跳过项为既有环境项）。

## 安装更新

- 用户正常关闭草稿箱窗口后执行 `python build/install-native.py --update --no-launch`：状态 `updated`，`data_unchanged: true`；报告 `native-backups/20261223T044934Z-update-fffbb03e/update-report.json`；安装目录共 58 个文件，`ui.py`、`theme.py`、`theme-override.css`、`theme-spec.json` 与源码 SHA-256 一致；绑定仍为 `E:\AI-Workspace\Projects\草稿箱\草稿箱数据`，revision 122。
