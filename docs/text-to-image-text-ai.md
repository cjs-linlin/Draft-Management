# 自定义 OpenAI 兼容文生图与通用文本 AI 提示词（2026-12-23）

## 需求原话（留档）

> 明确本轮目标：先固定草稿箱数据目录到本项目下，再顺手补齐“自定义 OpenAI 兼容文生图（0.01元通道）+ DeepSeek 轻量辅助”能力。全程严格遵守 `AGENTS.md` 约束（测试不用真实草稿/Key、不调付费接口、不操作桌面，凭据走现有 Windows DPAPI 加密）。
>
> 目标 1：把数据保存目录固定挂在本项目下（无需手动选择）：`.gitignore` 加 `草稿箱数据/`；默认/绑定目录改为 `E:\AI-Workspace\Projects\草稿箱\草稿箱数据`（原 `D:\AAA-cjs\Obsidian\06-工具\草稿箱\草稿箱数据` 只读复制并校验文件数，保留原目录作备份）；`AGENTS.md` 注明固定目录。
>
> 目标 2：新增“自定义 OpenAI 兼容（文生图）”渠道（`BASE_URL`、`API_KEY`、`MODEL`）；图片处理面板顶部增加「文生图」Tab（与「美化」「参考生图」并列），生成后自动落盘当前页 `素材/` 并刷新列表；新增文本辅助配置（DPAPI 加密），提示词框旁按钮：空提示词时读取当前页 `文字.txt`（缺则回退文字卡片）结合所选风格模板提炼提示词，已有简短输入则原地扩写，填回提示词框，确认后再点生成。
>
> 追加调整：文本辅助改为**通用 OpenAI 兼容文本接口**——设置页分组名「文本 AI / 提示词模型（OpenAI 兼容）」，面板按钮「AI 生成提示词」，Endpoint/模型默认占位仍可用 DeepSeek 作示例但完全可自填透传；Endpoint 校验放宽允许 `http://`（内网 IP/域名/端口）；路径以 `/chat/completions` 结尾原样使用，否则自动拼接；API Key 可留空，留空时不带 `Authorization` 请求头。

## 实现摘要

- **数据目录**：`.gitignore` 忽略 `草稿箱数据/`；`AGENTS.md` 记录固定目录；`build/bind-project-data.py` 只读复制旧目录 → 哈希/文件清单校验 → `Storage.bind(新路径, 原 rootId)` → `sync()`；原目录保留作备份。
- **自定义 OpenAI 兼容渠道** `openai_compat`（`image_platforms.py`）：默认 `https://api.openai.com/v1` / `gpt-image-2`，模型可自填透传；「美化 / 参考生图」与设置页均显示该平台。`volcengine_images.py`：文生图 POST `{base}/images/generations`（JSON `{model, prompt, n:1, size}`）；美化/参考生图 POST `{base}/images/edits`（multipart：`model`、`prompt`、`n=1`、`size`，单图字段 `image`、多图字段 `image[]`，仅 PNG/JPEG/WEBP），BASE_URL 自动补 `/v1`，显式 `/images/generations` 或 `/images/edits` 结尾自动换算对应端点；比例映射 `1:1→1024x1024`、`4:3/16:9→1536x1024`、`3:4/9:16→1024x1536`、`跟随原图` 按主图比例就近取上述尺寸；响应兼容 `data[0].b64_json` 与 url；探针 GET `{base}/models`。
- **通用文本 AI**：`app_settings.py` 升至 v4（v1–v3 自动迁移、加载不写盘），配置键 `text_ai`（默认占位 `https://api.deepseek.com` / `deepseek-chat`），凭据走 DPAPI（独立熵 `…:text_ai`），可留空；Endpoint 允许 http/https（禁止账号密码、片段、空白、反斜杠）。
- **文本 AI 客户端** `src/native/openai_text.py`：POST `{base}/chat/completions`（`/chat/completions` 结尾原样）；`api_key` 为空时不发送 `Authorization`；探针 GET `{base}/models`；超时、响应大小、脱敏、无重试规则沿用现有网络层。
- **UI**：图片处理面板顶部三 Tab「美化｜参考生图｜文生图」；文生图保留风格预设、隐藏参考图区与对比按钮，提示词行含「AI 生成提示词」按钮；生成完成后自动 `create_generated` 入库为新卡「AI 生图 N」并触发同步到当前页 `素材/`。素材区标题行「选择文件」旁新增「AI 生图」入口（无需先有图片）。提示词生成逻辑：提示词框非空 → 结合所选风格预设模板扩写；为空 → 读当前页 `文字.txt`（缺/空则回退内存文字卡片）→ 结合风格模板提炼；回填提示词框，不自动出图。
- **设置页**（AI 接口设置）：平台下拉含「自定义 OpenAI 兼容」；新增「文本 AI / 提示词模型（OpenAI 兼容）」分组（Endpoint、模型、API Key 可留空、测试连接）。
- **存储** `storage.py::create_generated`：校验图片元数据 → 入库 → 追加新媒体卡 → 事务提交；同步时写入 `{分类}/第N页/素材/`。
- 安装清单 `build/install-native.py` 已登记 `openai_text.py`。

## 验证

- 新增 `tests/native/test_text_to_image.py`（22 个测试方法，纯 Mock 与 127.0.0.1 loopback，不读真实 Key、不调付费接口、不碰真实草稿）。
- 全量原生测试：`python -m pytest tests/native` → **290 passed, 1 skipped**（既有环境权限跳过项），耗时约 7 分钟；日志 `output/text2img-full-tests.log`。

## 数据目录迁移与原生更新记录（2026-12-23）

- 迁移前已确认草稿箱窗口正常关闭（无 pythonw 进程）。
- `python build/bind-project-data.py`：从 `D:\AAA-cjs\Obsidian\06-工具\草稿箱\草稿箱数据` 只读复制 **32 个文件** 到 `E:\AI-Workspace\Projects\草稿箱\草稿箱数据`，**32/32 文件清单与哈希一致**；绑定更新为 `E:\AI-Workspace\Projects\草稿箱\草稿箱数据`（rootId 仍为 `4ef5c8fc-2b06-4d50-a9dc-5051e0701fd8`），同步完成，原目录保留未删除。
- 迁移后核对：新旧目录文件数相同（32 vs 32）、文件名集合一致；仅 `草稿箱文件/草稿箱目录.json` 与 `草稿箱文件/目录说明.json` 因同步修订号与绝对路径指向新目录而变化，其余 30 个文件哈希一致；数据库 revision=102，assets 表 22 行。
- `python build/install-native.py --update --no-launch`：状态 `updated`，`data_unchanged: true`；安装目录 `%LOCALAPPDATA%\Programs\DraftBox\native` 下 57 个程序/资源文件与 `src/native` 逐文件哈希一致（含新增 `openai_text.py`）；备份报告 `%LOCALAPPDATA%\Programs\DraftBox\native-backups\20261223T025244Z-update-530bcbfe\update-report.json`；更新前后主数据目录 6 个文件哈希完全一致。
- 未代做桌面启动与人工验收，由用户重新打开草稿箱检查。

## 修复轮（2026-12-23，用户首次设置时发现）

- **v3 设置无法加载**：真实 v3 文件没有 `openai_compat` 平台配置，v4 校验要求完整平台集，导致「设置文件无法读取」且禁止保存。修复：v<4 迁移时为缺失平台补齐默认配置；用真实 `app-settings.json` 副本验证可正常加载为 v4（`load_error` 为空，旧 Key/模型保留）。
- **裸域名 Endpoint 路由错误**：`https://othersapi.com` 未带 `/v1` 时探针/生成发到 `/models`、`/images/generations` 得到非 JSON 网页。修复：图片与文本接口在路径为空时自动补 `/v1`；显式 `/images/generations`、`/chat/completions` 结尾原样使用。
- **两条探针结果区分**：状态前缀改为「平台：」与「文本 AI：」。

## 修复轮（2026-12-23，自定义平台在参考生图缺失）

- **现象**：设置在「AI 接口设置」选择「自定义 OpenAI 兼容」并保存 `tt-image-2.6` 后，打开已有图片的「参考生图 / 美化」平台下拉只列出火山方舟、MiniMax、硅基流动。
- **根因**：自定义渠道最初被硬编码为仅文生图（`PROVIDER_CHOICES` 不含 `openai_compat`，`reference_limits` 直接抛错），面板按模式过滤下拉。
- **修复**：美化/参考生图平台选择器加入「自定义 OpenAI 兼容」（面板下拉因宽度显示为「OpenAI」，Tooltip 为「自定义 OpenAI 兼容」），文生图仍仅显示该渠道；客户端新增 OpenAI 兼容 `/images/edits` multipart 上传（单图 `image` / 多图 `image[]`，PNG/JPEG/WEBP，最多 14 张，`跟随原图` 按主图比例选择 1024×1024 / 1536×1024 / 1024×1536），文生图继续走 JSON `/images/generations`；修正从文生图切回美化时下拉列表未重建。测试覆盖 multipart 结构、loopback `/images/edits` 请求、错误脱敏、配置平台在美化/参考生图的可见性与生成参数。
- **验证**：`test_text_to_image.py` + `test_volcengine_images.py` + `test_multi_provider_ui.py` + `test_detail_pages.py` → 55 passed, 26 subtests passed；全量 `QT_QPA_PLATFORM=offscreen python -m pytest tests/native -q` → **325 passed, 1 skipped, 146 subtests passed**（509.70s，EXIT:0）。离屏视觉自查 `output/image-panel-custom-reference-preview.png`（1280×800，参考生图选中「OpenAI」与 `tt-image-2.6`）。
- **安装更新**：用户关闭窗口后执行 `python build/install-native.py --update --no-launch` → `status: updated`，`data_unchanged: true`，报告 `native-backups/20261223T083140Z-update-38cc479f/update-report.json`；`ai_widgets.py`、`image_platforms.py`、`volcengine_images.py` 源码、报告与安装目录 SHA-256 一致。
- **复测**：`python -m pytest tests/native` → **290 passed, 1 skipped**；`build/install-native.py --update --no-launch` 再次更新，报告 `native-backups/20261223T032028Z-update-ca714647/update-report.json`；57 个程序文件与源码哈希一致，更新前后数据文件哈希一致，绑定路径不变，revision 102。

## 修复轮（2026-12-23，2K 尺寸与模型列表探针兼容）

- **2K 尺寸映射**：`image_platforms.py::TEXT_IMAGE_SIZES` 调整为 `original/1:1→2048x2048`、`4:3→2048x1536`、`16:9→2560x1440`、`3:4→1536x2048`、`9:16→1440x2560`；`volcengine_images.py::_openai_edit_size` 的 `original` 按主图比例选择 `2048x2048 / 2048x1536 / 1536x2048`（平台接受 16 的倍数、总像素 65 万~830 万的自定义尺寸）。界面设置无需变更。
- **测试连接兼容**：自定义 OpenAI 兼容渠道探针仍优先 GET `{base}/models`；若平台返回 404/405、无效 JSON 或缺失模型列表（例如仅提供 `/v1/images/generations` 的网关），不再显示“失败”，返回“服务可达，该平台未提供模型列表接口，鉴权未确认。”；401/403 仍按鉴权失败处理，不误报成功。设置页展示探针返回的具体提示。
- **生成超时修复**：此前所有请求复用 30s 空闲传输超时（`IDLE_TIMEOUT_MS`），2K 生图/精修服务端耗时超过 30s 时会被 Qt 提前中止并误报“网络连接失败”。现认证 POST 的传输超时与总超时一致（普通平台 180s、MiniMax 600s），GET/探针保持 30s；中止/超时/域名解析失败/拒绝连接/服务提前断开分别给出明确提示。
- **验证**：`test_text_to_image.py` + `test_volcengine_images.py` + `test_multi_provider_ui.py` → 53 passed, 30 subtests passed（含慢生成 > 原空闲超时的 loopback 用例）；全量 `QT_QPA_PLATFORM=offscreen python -m pytest tests/native -q` → **327 passed, 1 skipped, 150 subtests passed**（472.78s，EXIT:0）。
- **安装更新**：用户关闭窗口后执行 `python build/install-native.py --update --no-launch` → `status: updated`，`data_unchanged: true`，报告 `native-backups/20261223T090858Z-update-39af28fe/update-report.json`；`ai_widgets.py`、`image_platforms.py`、`volcengine_images.py`、`settings_dialog.py`、`storage.py` 源码/报告/安装目录 SHA-256 一致。
- **稳定性补充**：`storage.py` 的 Windows 原子替换（`os.replace`/独占 `os.rename`）增加最多 6 次、20ms 递增等待的 PermissionError 重试，解决索引器/杀软短暂占用临时文件导致的全量测试偶发失败。
