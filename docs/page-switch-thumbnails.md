# 秒切页：图片异步缩略图与切页冗余保存优化（2026-12-23）

## 需求原话（留档）

> 本轮专注解决一个核心体验问题：图片较多时，在草稿箱里切换页面（1、2、3...）明显卡顿。
>
> 切页秒出框架：主线程只渲染文字卡与图片占位，绝不同步解码原图；后台异步按需缩放解码：`QThreadPool` + `QRunnable` + `QImageReader.setScaledSize()` 按卡片显示尺寸后台缩放，切页版本号/取消防止串图与队列堆积；二级缩略图缓存：一级内存 LRU（150~200 张 `QPixmap`），二级本地磁盘缩略图缓存（`%LOCALAPPDATA%\DraftBoxDesktop\Native\thumbs\`，不污染 `草稿箱数据/`），按文件标识与 `mtime/size` 缓存，重启无需重新解码。
>
> 顺手补齐 1 个小优化：去掉 `select_page()` 切页时的冗余保存（仅在有未保存改动时才落盘）。

## 根因定位

- `ui.py::MediaCard.__init__` 对每张图片在主线程同步执行 `store.asset_path()` + `QImageReader.read()`（700×700 解码），切页重建全部卡片时形成主线程阻塞；`PreviewButton.paintEvent` 每次重绘都 `SmoothTransformation` 缩放。
- `ui.py::select_page()` 连续调用两次 `save_now()`（每次全量 JSON 序列化算 SHA-256），并始终写入。

## 实现摘要

- **新增 `src/native/thumbnails.py`**：
  - `ThumbnailManager`（GUI 线程协调）+ `_ThumbnailJob(QRunnable)`：独立 `QThreadPool`（最多 2 线程），`QImageReader.setAutoTransform(True)` + `setScaledSize` 按桶尺寸（240/360/540/720，由卡片宽度 × 设备像素比向上取桶）后台解码。
  - 生成号 `generation`：`render_cards()` 每次递增并调用 `begin_generation()`，作废旧任务（`threading.Event` 取消）并清空监听；迟到的旧结果直接丢弃，不会串到新页面卡片。
  - 一级缓存 `MemoryThumbnailCache`：LRU，上限 180 张且 64MB；命中时同步回调，1→2→1 切页 0 等待。
  - 二级磁盘缓存：`<data_dir>/thumbs/<sha256>-<mtime_ns>-<size>-<bucket>.png`（data_dir 为 `%LOCALAPPDATA%\DraftBoxDesktop\Native`，不进入用户草稿目录）；临时文件原子替换写入；按数量 2000 / 200MB 裁剪最旧文件；签名（sha + mtime_ns + size）变化即视为新键重新解码。损坏/非法源文件静默跳过，不崩溃。
  - `shutdown()`：窗口关闭时取消在途任务、清空队列并等待线程退出。
- **`storage.py`**：新增 `thumbnail_cache_dir` 属性与批量只读 `thumbnail_sources(media_ids)`（一条 SQL 取 sha/size + stat 校验，返回 `{sha256, size, mtime_ns, path}`，忽略缺失/不一致素材）；既有清理逻辑只扫描 `open-cache/` 与 `assets/`，不会删除 `thumbs/`。
- **`ui.py`**：
  - `MediaCard` 构造零 IO：图片卡先显示占位图标（`PreviewButton` 新增 `set_image()` 与按 `(cacheKey, w, h)` 缓存的缩放结果）；视频缩略图逻辑保持原样。
  - `render_cards()` 递增代次、批量取素材源；`reflow()` 末尾 `_request_media_thumbnails()` 按当前列宽 × DPR 计算桶并请求，回调以弱引用保护卡片，并校验代次。
  - `select_page()`：同页直接返回；仅一次 `save_now()`（待落盘编辑与 activePage 同一次写入），失败回滚 `activePage`。
  - `closeEvent()` 调用 `image_thumbs.shutdown()`。
- **`build/install-native.py`**：`REQUIRED` 登记 `thumbnails.py`。

## 验证

- 新增 `tests/native/test_thumbnails.py`（15 个测试方法，纯 offscreen/Mock，不读真实草稿/Key）：桶尺寸与 LRU、后台缩放解码、内存命中、磁盘缓存跨实例复用与签名失效、代次切换丢弃旧解码防串图、损坏源容错、裁剪、`thumbnail_sources` 批量查询与缓存目录不进入绑定镜像、占位即时渲染、快速切页不串图、切页单次落盘与同页零写入、保存失败回滚、关闭取消。
- 适配 `tests/native/test_workbench_iteration.py::test_navigation_failed_active_selection_keeps_current_view`：`select_page` 现为单次 `save_now`，mock 改为 `side_effect=[False]`（断言不变：失败保持当前视图与状态）。`select_category` 仍为两次保存，未改。
- 全量原生测试：`python -m pytest tests/native` → **305 passed, 1 skipped, 141 subtests passed**（既有跳过项），耗时 447.48s。

## 安装更新

- 用户正常关闭草稿箱窗口后执行 `python build/install-native.py --update --no-launch`：状态 `updated`，`data_unchanged: true`；报告 `native-backups/20261223T034438Z-update-b255f451/update-report.json`；安装目录共 58 个文件，`thumbnails.py`、`openai_text.py`、`ui.py`、`storage.py` 与源码 SHA-256 逐一一致。
- 核对主数据：绑定仍为 `E:\AI-Workspace\Projects\草稿箱\草稿箱数据`，revision 114；`thumbs/` 目录将在重新打开程序后由 Storage 首次创建。
