# 素材文件夹反向吸纳（刷新按钮）与 Skill 简化（2026-12-23）

> 后续更新（2026-12-23）：「刷新」按钮已移入顶栏并改为后台异步 + 元数据快速跳过 + 无新增零开销 + 增量同步；视觉精修同步完成。以 [workbench-refined-refresh.md](workbench-refined-refresh.md) 为准。

## 需求原话（留档）

> 方案改得更简单直觉一点，不用搞复杂的 Inbox 或 CLI 抢锁：以后 AI（和我自己）直接把图片/文件放进草稿箱的 `素材/` 文件夹，我在草稿箱界面点一下「刷新」按钮，新文件就直接吸进数据库并显示出来。
>
> 1. 草稿箱增加「刷新」按钮，支持从 `素材/` 目录反向吸纳新文件：素材区标题行「选择文件」「AI 生图」旁增加「刷新」；点击时扫描当前页 `素材/` 下所有文件，尚未在 SQLite 登记的新图片/视频/文档按现有媒体卡机制入库并刷新当前页网格（已存在不重复导入）；确保日常自动保存/同步绝不删除 `素材/` 中外部新放入的未登记文件。
> 2. 简化 `draft-workflow` Skill：生图不再通过 CLI 写 SQLite/检查 `instance.lock`；`gen_img.py` 直接保存到 `草稿箱数据\草稿箱文件\<分类目录>\第N页\素材\`，告知路径，用户点「刷新」。
> 3. 当 `draft-workflow\.env` 为空时，`gen_img.py` 自动回退只读 `image-gen\.env`（不打印、不复制 Key）。

## 实现摘要

### 1. 刷新按钮与反向吸纳

- `src/native/storage.py::absorb_page_media(category_id, page_id)`：
  - 仅处理绑定目录中当前页 `素材/` 的直接普通文件（忽略隐藏临时文件、子目录、链接/重解析点）。
  - 跳过已登记文件（按当前媒体卡在磁盘映射出的 canonical 路径判断）与内容哈希重复的文件；新文件按现有媒体卡字段生成卡片（`name`=磁盘文件名、`title`=文件名去扩展名、kind 由 MIME 推断、ext/type/size/created），正常 `_ingest` 入库、`validate_state` 校验并事务提交。
  - 提交前预检目标 canonical 路径冲突；若被外部文件/同名目录占用则报错中止，不覆盖、不改 revision。
  - 提交后把当前页 `素材/` 目录加入 manifest 托管目录，调用 `Storage.sync()` 生成 canonical 镜像文件（如 `02-cover.png`），校验镜像 SHA-256 与入库字节一致后才删除外部原文件；重复刷新不会重复入库。同步失败时保留原外部文件。
  - 未绑定时返回明确错误「请先设置保存目录」。
- `src/native/ui.py`：素材区标题行新增「刷新」按钮（新图标 `src/native/icons/refresh.svg`）；点击时先提交输入法并 `save_now()`，调用 `absorb_page_media`，有新增则同步 UI 状态并刷新网格、提示「已导入 N 个新素材。」，无新增提示「没有发现新素材。」。
- **防误删核对**：`Storage.sync()` 的删除循环只删除 `old["files"]`（manifest 中已托管文件）且不再出现在当前状态的条目；外部新放入的未登记文件不在 manifest 中，目录清理也只删除空托管目录，因此日常自动保存/同步不会删除 `素材/` 中未登记文件。新增测试覆盖：无媒体页面的外部 `素材/` 目录+文件、已有 `素材/` 内的外部文件，经多次 `save()+sync()` 后字节与存在性不变，manifest 不收录。

### 2. Skill 简化

- 删除此前新增的 `build/cli_draftbox.py`、`tests/native/test_draft_cli.py` 及旧文档 `docs/draft-workflow-cli.md`（不再使用 CLI 入库 / 抢锁，不要求关闭草稿箱）。
- 全局 `C:\Users\Lenovo\.claude\skills\draft-workflow\SKILL.md` 更新：生图流程改为扩写提示词 → `gen_img.py --out "<分类目录>\第N页\素材\<文件名>"` → 自检 → 返回图片路径并提示用户在草稿箱点「刷新」；素材转汇报流程保留。

### 3. 生图配置自动回退

- `C:\Users\Lenovo\.claude\skills\draft-workflow\.env` 恢复为空模板（`BASE_URL=`、`API_KEY=`、`MODEL=`、`DEFAULT_SIZE=1536x1024`）。
- `gen_img.py::load_env(path, allow_fallback)`：使用默认同目录 `.env` 且其中 `BASE_URL/API_KEY/MODEL` 全为空时，在内存中只读回退 `../image-gen/.env` 补齐缺失项；不打印、不复制 Key；显式 `--env-file` 不触发回退；进程环境变量仍优先。

## 验证

- 新增 `tests/native/test_refresh_media.py`（6 个 offscreen 纯 Mock 测试）：自动同步不删外部文件、反向吸纳只导入新文件并保留已登记/手工文件与隐藏/子目录、二次刷新不重复、目标路径冲突中止不覆盖、未绑定报错、UI「刷新」按钮入库并刷新网格、无新文件提示。
- `gen_img.py` 回退验证：空模板 `.env` 时 `fallback_has_values=True`、解析 `https://othersapi.com/v1/images/generations` 正常（只输出布尔/端点，不输出 Key）。
- 全量（与顶部栏紧凑布局改动合并验证）：`python -m pytest tests/native` → **318 passed, 1 skipped, 141 subtests passed**（644.35s；跳过项为既有环境项）。

## 安装更新与封面验收

- 用户正常关闭草稿箱窗口后执行 `python build/install-native.py --update --no-launch`：状态 `updated`，`data_unchanged: true`，报告 `native-backups/20261223T063140Z-update-6fe6b259/update-report.json`（共 59 个文件，ui.py/window_chrome.py/theme.py/storage.py/icons/refresh.svg 摘要与源码一致）。
- 已把「无人机数字孪生」横版封面复制到 `E:\AI-Workspace\Projects\草稿箱\草稿箱数据\草稿箱文件\01-ppt\第1页\素材\01-无人机数字孪生封面.png`（3,185,411 字节，SHA-256 与生成文件一致），等待用户打开草稿箱点「刷新」验收。
