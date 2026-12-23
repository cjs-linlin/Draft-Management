# 主工作台极简视觉精修与「刷新」性能优化（2026-12-23）

## 需求原话（留档）

> 请对草稿箱主工作台做一次最终的极简视觉精修（保持“全屏完整显示 3 行卡片”不变，严格遵守 `AGENTS.md`，同步更新相关布局/UI 测试断言并跑通全量 `pytest tests/native`）：
>
> 1. **顶栏拉出呼吸感 + 刷新上移 + 按钮文案精简**：
>    - `TitleBar` 高度从 `48px` 调为 **`56px`**，底边加 `1px solid #E5E7EB` 极浅分割线；
>    - 顶栏内的页码按钮（`1 2 3 + -`）与右侧操作按钮高度统一压为 **`32px`**（上下各留 `12px` 呼吸感）；
>    - 将「刷新」按钮移至顶栏，顶栏右侧 4 个按钮从左到右文案精简为：`刷新`（Tooltip：刷新当前页素材）、`目录`（Tooltip：打开当前页文件夹）、`路径`（Tooltip：复制文件夹路径）、`复制文档`（主按钮，深色实心胶囊，Tooltip：复制说明文档）；
>    - 前 3 个按钮加上轻微浅灰圆角边框（`1px solid #E5E7EB`，白底悬停浅灰）；窄屏（`<1000px`）仍自动切为纯图标按钮防重叠；
>    - 主工作区顶部内边距调为 **`16px`**，让「T 文字」不贴顶栏。
> 2. **清理素材区标题行冗余按钮**：
>    - 将「图片 / 视频 / 文档」标题行右侧的 **`选择文件`、`AI 生图`、`刷新`** 三个按钮**全部移除**（仅保留左侧标题，页面更干净；添加文件继续走「点击粘贴或拖入文件」卡片，已有图片仍可点击进入图片处理面板）。
> 3. **文字区与素材区之间加浅分割线**：
>    - 在「文字」卡片区底部与「图片 / 视频 / 文档」标题行之间，增加一条通栏的极浅水平分割线（`1px solid #E5E7EB`，上下留白各约 `10~12px`，不影响 3 行卡片完整落屏）。
>
> 刚才体验发现点击「刷新」加载太慢，请一并排查并优化「刷新」按钮的性能（可与上一轮顶栏精修合并验证，严格遵守 `AGENTS.md`，纯 Mock 测试、不操作桌面）：
>
> 1. **先定位慢点**：检查当前「刷新」按钮的回调与 `storage.py` 反向吸纳逻辑，确认是否存在：扫描范围过大（扫了非当前页）、对已入库文件重复读盘算 `sha256`、无新文件仍触发全量 `save_now()` / 目录同步、或在 GUI 主线程同步阻塞执行磁盘 IO。
> 2. **按以下 4 点优化为“秒级刷新”**：
>    - **仅扫当前页 + 元数据快速跳过**：只扫描当前激活页的 `素材/` 目录；先用已登记的文件名（及 `size` / `mtime_ns`）快速比对，已存在且未变化的文件直接跳过，**禁止对已入库文件重复读盘算哈希**。
>    - **无新增时 0 开销**：若扫描发现 **0 个新文件**，直接结束并给轻量提示（如状态/提示“已是最新”），不写 SQLite、不触发全量同步、不销毁重建卡片。
>    - **后台线程执行扫描与新文件入库**：将目录扫描、新文件读取/哈希与吸纳逻辑放到后台线程（复用 `QThreadPool` / `QRunnable`），期间「刷新」按钮短暂置灰/显示加载态防连点；完成后通过信号回主线程更新状态并刷新当前页（复用已有二级缩略图缓存，已有图片直接 0ms 命中）。
>    - **增量同步**：有新文件入库时，仅同步必要元数据，避免对全库所有分类和页面做全量磁盘重扫。

## 一、慢点定位（现状根因）

- `ui.py::refresh_media` 在 GUI 主线程同步调用 `save_now()` 与 `Storage.absorb_page_media()`，磁盘扫描、文件读取/哈希、SQLite 提交和目录同步全部阻塞消息循环。
- `absorb_page_media` Phase A 每次深拷贝整库 `state`，即使 0 个新文件也会走到写锁路径；已登记文件按 canonical 名称直接跳过但未核对大小；外部重复文件每次重新 `_ingest` 计算完整 SHA-256。
- 有新文件时无条件调用 `Storage.sync()`：`_disk_snapshot()` 遍历全部分类/页面，`_verify_assets()` 重新哈希全库有效素材并复制所有变更文件。
- `_ingest()` 对已存在于内容寻址仓库的目标即使未变化，也每次重新哈希以确认完整性。

## 二、实现摘要

### 1. 极简视觉精修

- `src/native/window_chrome.py`：`TitleBar.HEIGHT = 56`；新增 1px `titleBottomBorder`（`@line-soft`）贴底；顶栏上下各留 12px，页码按钮与 4 个操作按钮统一 32px 高；操作按钮从左到右：`刷新`、`目录`、`路径`（`toolbarAction`，1px `@line-soft` 圆角边框、白底、hover 浅灰）、`复制文档`（`primary` + `titlePill` 深色实心胶囊）；`<1000px` 自动切 32×32 纯图标并保留 tooltip/无障碍名称。
- `src/native/theme-override.css` / `theme.py` / `theme-spec.json`：新增 `--line-soft: #E5E7EB` Token 与对应 SHA-256 摘要；新增 `titleBottomBorder`、`sectionDivider` 样式与 `toolbarAction`、`titlePill`、`titleCompact` 规则；所有配色仍走 Token，无字面色值。
- `src/native/ui.py`：
  - 主工作区 `main` 边距改为 `(20,16,20,12)`；
  - 素材区标题行移除「选择文件」「AI 生图」「刷新」三个按钮，仅保留图标与标题（粘贴/拖入卡片与已有图片处理入口不变）；
  - 文字卡片区与素材标题行之间新增通栏 1px `sectionDivider`，上下各留 10px（文字区内部间距保持 8px、素材标题到网格保持 8px），三行卡片仍完整落屏；
  - 顶栏挂载 4 个操作按钮并保持既有窄屏适配与拖拽区。

### 2. 「刷新」性能优化

- `src/native/storage.py::absorb_page_media` 两阶段重构：
  - **仅扫当前页**：Phase A 仅读取目标页 `素材/` 直接普通文件，跳过隐藏文件、符号链接、非普通文件；不再深拷贝整库状态。
  - **元数据快速跳过**：已登记 canonical 文件先比较 `size`（不一致报 `StorageError` 不覆盖），一致直接跳过不读盘；外部文件按路径缓存 `(size, mtime_ns)`，未变化直接跳过；`_ingest` 对内容寻址仓库中已存在目标按 `(size, mtime_ns, ctime_ns, ino)` 缓存跳过重复哈希，仍保留签名/内容校验防损坏。
  - **无新增 0 开销**：候选列表为空立即返回 `added: []`，不进入 `_save_lock`、不写 SQLite、不触发同步。
  - **增量同步**：Phase B 仅合并目标页新增素材卡并校验目标页素材记录；Phase C 优先调用 `_sync_incremental_page()` 只镜像目标页新增文件、`文字.txt`、`目录说明.json` 与 manifest（manifest 修订号一致且提交后未被并发修改时生效，否则回退全量 `sync()` 保证一致性）；外部重复文件按哈希去重。
- `src/native/ui.py::refresh_media` 异步化：
  - 新增 `_RefreshSignals` + `_RefreshTask(QRunnable)`，扫描/哈希/入库在窗口级 `QThreadPool`（并发 1）后台执行，结果经信号回到主线程 `_refresh_finished`；
  - 刷新期间按钮置灰、tooltip 显示「正在刷新当前页素材…」，`_refreshing` 防重入；刷新期间普通保存延迟、新增素材操作拒绝，关闭窗口时提示等待刷新完成；
  - 无新增仅提示「没有发现新素材，已是最新。」，不调用 `render_cards()`、不启动同步；有新增时若本地状态未变直接采用入库状态，若本地有未保存编辑则只合并新增卡片并保存，再刷新当前页（缩略图继续复用既有磁盘/内存缓存）；刷新期间被推迟的同步或本地保存会自动续跑。
- 同步新增存储层与 UI 层 Mock 测试（`tests/native/test_refresh_media.py`）：无新文件不写盘/不同步/不哈希、已登记文件元数据跳过、仅扫描当前页、增量同步只复制新文件、后台刷新按钮禁用与防连点、有新文件后台吸纳后正常显示卡片。

## 三、三行高度验算（视觉精修后）

可用滚动区高度 = 窗口高度 − 116（标题栏 56 + 外层上下 32 + 工作区上下 28）。
三行内容总高 = `3 × 卡片高度 + 97`（两个 24px 标题 + 三个 8px 间距 + 分割线上下 20px + 分割线 1px + 素材区行距 12px）。

| 窗口 | 5 列单卡宽 | 单卡高 | 三行内容总高 | 可用高度 | 余量 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1280×800 | 184 | 148 | 541 | 684 | +143 |
| 1440×900 | 216 | 168 | 601 | 784 | +183 |
| 1920×900 | 312 | 227 | 778 | 784 | +6 |
| 1920×1080 | 312 | 227 | 778 | 964 | +186 |

## 四、验证与安装

- 定向测试：`QT_QPA_PLATFORM=offscreen python -m pytest tests/native/test_refresh_media.py tests/native/test_storage.py tests/native/test_title_bar.py tests/native/test_workbench_cards.py -q` → **35 passed, 1 skipped**。
- 全量 `QT_QPA_PLATFORM=offscreen python -m pytest tests/native -q` → **323 passed, 1 skipped, 141 subtests passed**（708.65s，EXIT:0；跳过项为既有环境项）。说明：全量曾出现 2 条既有计时/文件锁用例（`test_ai_integration` 绑定目录重命名与 `test_interaction_feedback` 动画采样）在并发负载下偶发失败，单独复跑均通过，最终无并发干扰的完整一轮全部通过。
- 离屏视觉自查：`output/titlebar-refined-preview.png`（1440×900，56px 顶栏、4 个操作按钮、通栏分割线、三行完整落屏）、`output/titlebar-refined-540-preview.png`（540 宽，纯图标按钮不重叠）。
- 安装更新：用户关闭窗口后执行 `python build/install-native.py --update --no-launch` → 状态 `updated`，`data_unchanged: true`，报告 `native-backups/20261223T072832Z-update-e27f38a4/update-report.json`（59 个文件；`ui.py`、`storage.py`、`window_chrome.py`、`theme.py`、`theme-override.css`、`theme-spec.json`、`icons/refresh.svg` 源码、报告、安装目录 SHA-256 一致）。
