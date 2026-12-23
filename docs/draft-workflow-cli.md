# 草稿箱轻量 CLI 与全局工作流 Skill（2026-12-23）

## 需求原话（留档）

> 1. 本地存档：把这两轮改动（秒切页优化 + 统一卡片网格与配色）做一次本地 `git commit`（确认 `草稿箱数据/` 未被追踪，暂不 push）。
> 2. 搭建全局工作流 Skill（`~/.claude/skills/draft-workflow/`），打通“VS Code 一句话生图入库 + 草稿箱素材编译汇报”：
>    - 本项目新增轻量 CLI `build/cli_draftbox.py`：`--list` 列出所有分类与页码；`--add-image --category <分类> --page <页码> --file <图片路径>` 走现有 `Storage.create_generated` 正规入库并同步到 `E:\AI-Workspace\Projects\草稿箱\草稿箱数据\草稿箱文件\...`（确保 SQLite 与磁盘双向一致，不覆盖人工数据）。
>    - `~/.claude/skills/draft-workflow/` 下新建纯标准库生图脚本 `gen_img.py`（读取同目录 `.env` 的 `BASE_URL`、`API_KEY`、`MODEL`，先留空 `.env` 模板）。
>    - 编写 `SKILL.md` 明确两类快捷指令：生图入库、素材转汇报（按页序生成大纲、HTML 演示稿、PPT 或 Word，输出到分类下 `output/`，不污染原素材）。

## 本地存档（commit）

- `草稿箱数据/` 由 `.gitignore` 忽略，`git ls-files 草稿箱数据` = 0；分支 `feature/text-to-image-text-ai`。
- 本地提交：`ce967f2 feat: async page-switch thumbnails and unified workbench card UI`（未 push）。

## 轻量 CLI：`build/cli_draftbox.py`

- 纯标准库，默认数据目录 `%LOCALAPPDATA%\DraftBoxDesktop\Native`，可用 `--data-dir` 指向隔离目录。
- `--list`：只读 SQLite 打开，列出数据目录、保存目录、修订号、分类（编号+名称）与每页文字/素材数量，不触碰运行中的应用。
- `--add-image`：
  - 用 `instance.lock` 的 `msvcrt` 占用检测草稿箱窗口是否运行；运行中拒绝写入，避免界面内存状态覆盖。
  - 纯标准库解析 PNG / JPEG / GIF / BMP 尺寸与 MIME/扩展名。
  - 校验分类（精确名、大小写、`NN-分类` 前缀）、页码（1 起 / `第N页` / 页面 id）与绑定保存目录；先 `store.sync()` 确认镜像可用且不冲突，再检查目标素材文件名是否已被人工文件占用（占用即拒绝，不覆盖）。
  - 调用 `Storage.create_generated` 追加新卡（`AI 生图 N`）并 `store.sync()` 同步到绑定目录；随后校验镜像文件存在且 SHA-256 与入库字节一致，输出 JSON（`media_id`、`title`、`revision`、`source_file`、`mirrored_path` 等）。
- 测试：`tests/native/test_draft_cli.py`（4 个隔离临时目录测试：列表、正规入库与同步、人工文字/未托管文件保留、同名人工文件阻断不覆盖、非法输入与运行锁拒绝）。

## 全局工作流 Skill：`C:\Users\Lenovo\.claude\skills\draft-workflow\`

- `gen_img.py`：纯标准库（`urllib`/`json`/`base64`），读取同目录 `.env` 的 `BASE_URL`、`API_KEY`、`MODEL`、`DEFAULT_SIZE`；支持裸域名自动补 `/v1`、基础地址补 `/images/generations`、完整端点原样使用；兼容 `b64_json` 与 `url` 返回；错误信息脱敏（不输出 Key）；支持 `--prompt-file` 与 `--env-file`。已用本地 127.0.0.1 loopback Mock 验证出图保存、端点归一、错误脱敏与空配置报错（不调用真实付费接口）。
- `.env`：空模板（`BASE_URL=`、`API_KEY=`、`MODEL=`、`DEFAULT_SIZE=1536x1024`），由用户自行填写 0.01 元通道 Key；未复用其他 skill 的密钥。
- `SKILL.md`：定义「生图入库」（扩写提示词 → `gen_img.py` → 自检 → `cli_draftbox.py --add-image` → 返回可预览的源图与镜像路径）与「素材转汇报」（读取 `草稿箱数据\草稿箱文件\<分类>\第N页\文字.txt` 与 `素材/`，按页序输出大纲/自包含 HTML 演示稿/PPT/Word 到 `<分类>\output\`，不修改原素材）。

## 验证

- `python -m pytest tests/native/test_draft_cli.py` → 4 passed。
- gen_img.py 本地 loopback 验证：b64_json 出图落盘、完整端点原样使用、401 错误脱敏、空配置报错。
- 全量：`python -m pytest tests/native` → **314 passed, 1 skipped, 141 subtests passed**（628.82s；跳过项为既有环境项）。
