# 项目专属规则

## 通用研发规则

执行本项目的研发任务前，先读取并遵循工作空间通用研发规则 `D:\AI-Workspace\AGENTS.md`。

## 项目约定

- ai-image-012（2026-12-23）：自定义 OpenAI 兼容渠道默认输出 2K 尺寸：`TEXT_IMAGE_SIZES` 为 `original/1:1→2048x2048`、`4:3→2048x1536`、`16:9→2560x1440`、`3:4→1536x2048`、`9:16→1440x2560`；`_openai_edit_size` 的 `original` 按主图比例取 `2048x2048 / 2048x1536 / 1536x2048`。自定义渠道探针 GET `/models` 返回 404/405 或无效/缺失列表时降级为 `authenticated: False` + 服务可达提示，不报失败；401/403 仍失败。认证 POST 的 Qt 传输超时使用总超时（180s，MiniMax 600s），不得复用 30s 空闲超时，避免慢生图误报“网络连接失败”。证据 docs/text-to-image-text-ai.md。

- ai-image-011（2026-12-23）：自定义 OpenAI 兼容渠道支持美化/参考生图：`/images/edits` multipart（单图 `image`、多图 `image[]`，PNG/JPEG/WEBP ≤14 张），文生图仍走 `/images/generations` JSON；`openai_base_endpoint` 兼容 `/images/generations` 与 `/images/edits` 后缀并自动补 `/v1`；`reference_limits('openai_compat')` 返回 `max_images=14`；图片面板美化/参考生图下拉包含全部 4 个平台（文生图仅自定义渠道），模式切换必须重建下拉列表。证据 docs/text-to-image-text-ai.md。

- desktop-ui-010（2026-12-23）：主工作台最终极简精修 + 刷新性能优化。标题栏 56px，底边 1px `@line-soft`（#E5E7EB）；页码与右侧四按钮统一 32px（上下 12px 留白），右侧从左到右「刷新」「目录」「路径」（`toolbarAction` 浅灰圆角边框白底）与「复制文档」（深色实心胶囊 `primary`+`titlePill`），`<1000px` 切 32×32 纯图标；工作区顶部边距 16px；素材标题行移除「选择文件」「AI 生图」「刷新」按钮，文字区与素材区间加通栏 1px `sectionDivider`（上下 10px）；新增 Token `--line-soft`（同步 `theme-spec.json`），禁止字面色值。刷新改为后台 `_RefreshTask`（窗口级 QThreadPool 并发 1）+ 信号回主线程：只扫当前页、已登记文件按 size 跳过不哈希、外部重复按路径 `(size,mtime_ns)` 缓存、无新增 0 写入/0 同步/不重绘并提示「没有发现新素材，已是最新。」、刷新期间按钮禁用防重入；有新文件走 `_sync_incremental_page` 仅镜像目标页与说明文件（修订号不符自动回退全量同步）。证据 docs/workbench-refined-refresh.md。

- desktop-ui-009（2026-12-23）：自定义标题栏合并为单行 48px：品牌 + 页码切换 + 可拖拽空白 + 操作按钮组 + 1×20 `@card-divider` 竖线 + 窗口控制；页码区左缘对齐工作区内容左缘（随侧栏 208/164/144 同步缩进）；操作按钮高度 36，宽度 `<1000px` 只显示图标（36×36，保留 tooltip/无障碍名）；标题栏空白区与品牌区保持拖拽/双击，交互控件消费自身点击。工作区移除旧 `toolbar`，main 边距 `(20,12,20,12)`；分区标题上下间距 8px，卡片行距 12px、列距 16px，底栏 32px，卡片高度 `round(unit*0.62)+34`（保证 1280×800/1440×900/1920×900 三行完整落屏）。证据 docs/workbench-titlebar.md。

- desktop-ui-008（2026-12-23，覆盖 draft-workflow-001）：素材区标题行新增「刷新」按钮，`Storage.absorb_page_media(category, page)` 扫描当前页绑定目录 `素材/`，跳过已登记/重复内容，仅导入新文件，预检 canonical 路径冲突不覆盖，提交 sync 校验后再清理外部原文件；`Storage.sync()` 不得删除 `素材/` 中未登记外部文件（有测试）。Skill `draft-workflow` 不再使用 CLI 写入或检查锁，生图直接保存到 `草稿箱数据\草稿箱文件\<分类>\第N页\素材\`，用户点「刷新」吸纳；`gen_img.py` 在同目录 `.env` 为空时只读回退 `image-gen\.env`（不打印/不复制 Key）。旧 `cli_draftbox.py` 已移除。证据 docs/refresh-from-materials.md。

- desktop-ui-007（2026-12-23）：主工作台文字/素材统一 5 列网格（窄屏同步降列），同宽同高（`round(unit*3/4)+46`）、上下列对齐；工作区底色 #F3F4F6，卡片纯白 + `1px #D8DCE3` 边框、hover `#8C95A6`，图片预览底 `#F8F9FB`、底栏分割线 `#ECEEF2`，占位新建卡 `1.5px dashed #C5CBD6` + `#F8FAFC`。配色必须走 `theme-override.css` Token（新增后同步 `theme-spec.json` 摘要），禁止硬编码；1.5px 虚线由 `TextCard`/`MediaAddButton` 自绘。证据 docs/workbench-cards-ui.md。

- desktop-ui-006（2026-12-23）：图片缩略图异步化，切页秒出占位。禁止在 GUI 线程同步解码原图；`thumbnails.py::ThumbnailManager` 用独立 QThreadPool 按桶尺寸后台缩放解码，内存 LRU（180 张/64MB）+ 磁盘缓存 `<data_dir>/thumbs/`（不入 `草稿箱数据/`），代次号取消防串图；`MediaCard` 构造零 IO；`select_page()` 单次保存且同页零写入。新增模块需在 `build/install-native.py` REQUIRED 登记；证据 docs/page-switch-thumbnails.md。

- desktop-text-ai-001（2026-12-23）：图片处理面板新增「文生图」Tab 与素材区「AI 生图」入口，接入自定义 OpenAI 兼容渠道 `openai_compat`（BASE_URL 自动补 `/images/generations`，模型自填透传，比例映射固定尺寸，生成后自动入库并同步到当前页 `素材/`）。文本辅助为通用 OpenAI 兼容 `text_ai` 配置（v4；DPAPI 独立熵；URL 允许 http/https；`/chat/completions` 自动归一；Key 可留空且留空不带 `Authorization`）；提示词按钮与所选风格预设联动，空提示词读当前页 `文字.txt`（缺则回退文字卡片），不自动出图。测试禁止真实 Key/付费接口；证据 docs/text-to-image-text-ai.md。

- 本机草稿箱固定数据目录（2026-12-23）：`E:\AI-Workspace\Projects\草稿箱\草稿箱数据`。绑定指向该目录，目录下 `草稿箱文件/{NN-分类}/第N页/{文字.txt, 素材/}` 是同步镜像；查找素材或页面文字直接读这里（个人数据不入 Git，`.gitignore` 已忽略 `草稿箱数据/`）。旧目录 `D:\AAA-cjs\Obsidian\06-工具\草稿箱\草稿箱数据` 仅保留作只读备份，不再绑定。

- desktop-ui-005（2026-12-10）：图片模型仅点击下拉选择，自填ID继续在设置填写并完整透传；覆盖旧面板输入交互。风格名称不得依赖ToolTip。设置整行平面按钮，分类整行统一反馈，禁止子按钮叠加灰块；更多按钮先挂布局再显隐，禁止独立居中小窗。动画用显式Qt槽，销毁时停止/断开并保护已被GC清空的Python包装，晚到回调不得访问已删控件。沿用合并/推送/原生update授权，保护数据/回滚；证据docs/image-panel-feedback.md。

- desktop-ai-005（最新，覆盖004模型白名单约定）：用户明确“模型id这种我自己填，平台做返回就好”。模型候选仅作建议；全部平台允许自填ID并原样提交，不按名称推断支持性、限制参考图数或强制比例，保留全局14张/大小/格式及平台协议安全边界。平台结构化错误脱敏后展示，不自动重试、不忽略参考图。修复分支fix/custom-model-pass-through，产品75a578b已合并main=1b444b8并推送；193项完整回归192通过1跳过、独立审查通过，已原生更新并重开正式程序，26程序文件匹配源码，草稿/绑定/加密设置字节保留。发布与回滚证据见multi-provider-images.md和native-delivery.md；用户原合并/推送/更新授权仍适用。

- desktop-ai-004：多平台仅接参考图模型，MiniMax H3、硅基Qwen Image Edit接入；智谱官方当前仅文本，暂缓，不增加文字模式或忽略参考图。基线main=8005513，研发分支feature/multi-provider-images已通过完整回归与独立复审并合并main，正式程序已更新；契约与发布记录docs/multi-provider-images.md。用户最新明确开发完合并上传重新安装，允许验证/独立复审通过后直接合并main、push并原生update，不另索确认；开发测试仍不得使用真实草稿/Key或收费调用。

- 2026-12-08发布授权：用户已明确验收“没什么问题，合并推送，重新安装”，允许合并feature/volcengine-ai-settings至main、推送https://github.com/cjs-linlin/Draft-Management，并用原生--update更新正式程序。下方“禁止合并/推送/安装”是验收前历史约束，已由本次明确授权解除；仍须保护数据、密钥和回滚备份。

- desktop-ai-003：图片预览参考条为单行最多四个等大圆角格，主图角标“主”，不再有下方文字；多图用后三格翻页、保留13额外图上限与添加入口。两模式都允许覆盖并统一次级覆盖/主添加；不要恢复旧reference禁止overwrite守卫。模型完整值与右省略显示分离。实现/验证记录追加于docs/ai-layout-iteration.md。

- desktop-ai-002 最新迭代以 docs/ai-layout-iteration.md 为准，覆盖下述历史三分区/固定六风格描述：当前为四分区、动态风格 CRUD、默认 watermark=false、真实无滚动容器布局。仍在 feature/volcengine-ai-settings；正式安装/真实草稿不得用于测试，不合并或推送。

- desktop-ai-001：统一三分区设置与火山方舟图片功能在feature/volcengine-ai-settings开发。main固定c53064d，未获用户验收前不合并、不推送、不关闭/替换现用正式窗口或程序；只使用合成隔离data-dir的功能预览。依据docs/ai-settings-task.md及ai-implementation-contract.md，当前验证见独立审查/测试报告。
- 新设置为独立app-settings.json，DPAPI Key不得写state/日志/草稿备份或被提交Git。复制说明为Markdown正文，与.md导出共格式规则；旧镜像JSON兼容。备份v2含覆盖history并读旧v1；不得放宽空库import守卫冒充非空恢复，不得以清理名义删除有效/history/pin或未知文件。
- 本轮开发检查完成：代码eec02f0经独立复审与13项独立操作验收通过；现为用户验收阶段。预览目录output/ai-settings-preview/data后续由用户使用即视为用户数据，不得清空/重置或读取密钥；回归继续用独立TemporaryDirectory。GUI预览AppID为DraftBox.Native.Preview，旧正式AppID不改。
- 2026-12-08正式切换完成：当前入口是`%LOCALAPPDATA%\Programs\DraftBox\native\app.pyw`＋本机官方pythonw.exe，主数据是`%LOCALAPPDATA%\DraftBoxDesktop\Native`。以下旧Chrome入口条款仅用于保护历史数据/回滚基线，不再表示当前运行方式；禁止用旧build/install.ps1覆盖原生入口。
- 真实迁移/安装/正常重启已验证：2分类、4页面、2文字、7素材，完整state与字节哈希一致。用户确认继续使用原保存目录，已绑定并同步，重启保持。见docs/native-delivery.md；不得重复迁移覆盖原生库或以初始状态替代用户后续编辑。
- 新增“复制文件夹路径”位于“打开文件夹”右侧，复制当前分类/当前页的绝对目录，不等待全量素材同步；打开行为仍为直接打开目录。
- 2026-12-08：用户明确“开始吧”，已确认原生迁移方案并启动开发，正式依据为 docs/development-plan.md。以下Chrome入口约束用于保护旧版及迁移基线；本次允许新增 src/native、本地原生安装/迁移脚本、应用级完整导出和正式入口切换，不能继续把Chrome方案当作目标产品。
- 正式迁移只通过旧应用自己的完整导出，不直接解析、复制或修改ChromeProfile。导入完成并核对前不启用真实目录同步；数据有缺口时停止切换，不用旧磁盘快照替代最新数据。
- 本轮原生开发仍禁止接管用户鼠标键盘；使用离屏Qt验证、后台进程/文件核验。禁止重新生成旧WebView2 EXE、绕过系统保护或修改其他应用。

- 本项目将用户提供的现成「草稿箱.html」封装为本机 Windows 应用；HTML 是现有产品基线，按用户指示进行局部修改。
- 保留原 HTML 文件，不读取或修改用户浏览器的数据；应用用户数据与程序目录分离。
- 当前正式入口使用已安装的 Chrome 应用窗口，用户数据目录是 `%LOCALAPPDATA%\DraftBoxDesktop\ChromeProfile`。不要改变正式 HTML URL 或 profile，否则 IndexedDB 数据会隔离。
- Windows 安全软件曾拦截未签名 WebView2 EXE；该尝试已停用，不重新生成 EXE 绕过拦截，不修改安全设置。
- 当前更新入口为 `build/install.ps1`；只修改本应用 HTML、本应用脚本和所属的 `draftbox-folder` 用户级协议。保留任务栏、桌面和开始菜单入口。
- 已确认开发偏好：尽量不出现可见滚动条；优先修复整页溢出，长内容保留原容器内的滚动和键盘访问。
- 2026-12-07 布局：桌面宽度 ≥1150px 为 2 列文字＋6 列素材，同排等宽；素材粘贴卡位于末尾，窄屏降列。
- 默认恢复已持久保存的目录句柄，权限待确认或被拒绝时不得清空绑定、自动弹目录选择器。只在可信用户操作中恢复原句柄权限；启动及后台同步不弹权限请求，不能承诺浏览器无条件永久授权。
- 「打开文件夹」应同步并打开当前分类、当前页对应的目录，不能退回复制路径行为。
- 当前「打开文件夹」不等待全量素材同步：已有目录只确认页面目录及请求标识，自动保存继续按原机制进行。首次初始化目录仍须建立合法的管理清单。
- 不要求用户手填完整路径；使用所选目录名称、磁盘rootId及本次请求token定位。目录副本不可误命中，非本应用同名文件不可覆盖。
- 当前用户操作入口为本机 `pythonw.exe` + `folder_bridge.pyw`，禁止恢复会弹控制台的 PowerShell 协议入口。PS库仅用于安装/旧版本测试。
- 用户不希望Agent操作桌面；本轮后续使用后台文件、进程和独立隐藏测试页处理。重开仅定位草稿箱独立ChromeProfile，正常关闭应用，不强制结束其他浏览器进程。
- 测试数据使用 `tests/v2` 隔离目录及独立测试 IndexedDB。浏览器外部协议首次确认由用户操作，不替用户接受或关闭安全保护。

## 本机项目统一

- 固定三字简称：草稿箱；唯一研发目录：D:\AI-Workspace\Projects\草稿箱。
- 本机应用和真实数据独立存放，目录整理不得覆盖草稿、设置或绑定。
- 本机个人偏好文件 D:\AI-Workspace\Skills\ui-design\preferences\preferences.md 当前缺失，后续研发前需恢复读取。
