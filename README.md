# 草稿箱

## 工作流 CLI 与全局 Skill（2026-12-23）

`build/cli_draftbox.py` 提供 `--list` 与 `--add-image --category ... --page ... --file ...`（走 `Storage.create_generated` 正规入库并同步到绑定 `草稿箱数据`，窗口运行时拒绝写入、不覆盖人工文件）。全局 Skill `~/.claude/skills/draft-workflow/`（`gen_img.py` + 空 `.env` 模板 + `SKILL.md`）打通「一句话生图入库」与「按页读取文字/素材生成大纲、HTML、PPT、Word 汇报到分类 `output/`」。详见[工作流记录](docs/draft-workflow-cli.md)。

## 主工作台卡片 UI 优化（2026-12-23）

文字区与素材区统一为相同网格列数（宽屏均 5 列、窄屏同步降列），文字卡与素材卡同宽同高、上下对齐；文字卡保留多行正文预览与放大按钮。工作区背景 `#F3F4F6`、内容卡片纯白 + `1px solid #D8DCE3` 边框（hover `#8C95A6`），图片预览区 `#F8F9FB` 并带 `#ECEEF2` 分割线，新建占位卡为 `1.5px dashed #C5CBD6` + `#F8FAFC`。配色全部登记为 `theme-override.css` Token。实现与验证见[卡片 UI 记录](docs/workbench-cards-ui.md)。

## 自定义文生图与通用文本 AI（2026-12-23）

数据保存目录已固定为 `E:\AI-Workspace\Projects\草稿箱\草稿箱数据`（旧目录保留作只读备份，`.gitignore` 已忽略）。图片处理面板新增「文生图」Tab 与素材区「AI 生图」入口，接入自定义 OpenAI 兼容文生图渠道（BASE_URL / 模型自填透传）；设置页新增通用「文本 AI / 提示词模型（OpenAI 兼容）」分组（允许 http 内网地址、API Key 可留空），面板「AI 生成提示词」按钮结合所选风格预设扩写提示词或提炼当前页 `文字.txt`。实现与验证见[文生图与文本 AI 记录](docs/text-to-image-text-ai.md)。

## 新版 UI 预览

新版四列文字／五列素材、收起展开、全文编辑及图片／设置全页已完成开发，2026-12-10已按用户授权同步正式原生安装版。图片风格文案、模型点击下拉、设置整行点击及分类中央小窗问题的验证见[本轮记录](docs/image-panel-feedback.md)。本机预览使用`output/ui-iteration-preview/草稿箱-新版预览.lnk`，独立数据保留；output不随Git上传。实施和测试见[新版UI记录](docs/ui-implementation.md)。

风格预设已改为一屏弹性布局：列表内部滚动，新增/危险删除固定等宽，提示词填满余高，540×460也可直接操作。全工具已统一悬停/按下/禁用反馈及150ms颜色过渡，短标题仅截断才提示全文。ego-browser经真实离屏Qt镜像验证悬停及桌面/短窗新增删除，独立复审通过；[查看仓库截图](design/ui-validation/README.md)与[实施验证记录](docs/interaction-feedback.md)。设置其余Tab沿用[L5骨架](docs/l5-remediation.md)。

## 统一设置与多平台参考生图

当前 `main` 已包含统一设置、火山方舟、MiniMax H3及硅基流动参考图功能，按用户授权完成合并与正式安装。项目仓库：[Draft-Management](https://github.com/cjs-linlin/Draft-Management)。四分区设置与紧凑AI面板的实现及验证见[迭代记录](docs/ai-layout-iteration.md)。新增多平台实现见[接入记录](docs/multi-provider-images.md)。

- 左下角直接打开设置；顶部仅保留打开文件夹、复制文件夹路径、复制说明文档。设置包括目录/导出/恢复/说明格式、AI凭据/模型/连接检测、独立风格管理、置顶/命名/安全清理。
- 图片预览右侧支持美化/参考生图、可新增/删除/改名/改模板的动态风格（固定“无”在末尾）、等大四格参考图（主图角标、多图翻页、悬浮删除）、提示词/模型/比例、异步生成和原图对比。粘贴图片只进参考槽，文字照常粘贴。两模式结果都提供次级“覆盖原图”和主“添加到画板”，显式保存后才入库，覆盖历史保留。
- 设置与AI面板无需滚动查找控件；模型/比例同排，提示词弹性伸缩，生成按钮完整可见。风格和参考图较多时使用紧凑翻页，长文本仍可在编辑器内滚动。全部下拉框使用显式箭头及统一弹出列表；模型ID闲置时从左显示、右侧省略，悬浮可见完整ID，编辑/提交始终保留完整值。
- 可选火山方舟、MiniMax、硅基流动；各平台独立加密Key/Endpoint/模型。模型ID可自由填写，预置项仅供选择，应用不设模型白名单；按平台现有协议发送完整ID与全部参考图，由平台判断是否支持并显示其返回。统一最多14张参考图，不自动丢图。智谱接入仍暂缓。
- 火山生图请求默认 `watermark: false`；MiniMax按官方默认关闭显式水印，硅基采用官方下游处理水印头；不承诺移除平台隐式水印。
- API Key使用当前用户Windows DPAPI，仅存独立配置；不进草稿备份/日志。连接检测仅GET对应平台模型列表，不进行出图；生图每次点击最多一次POST，取消不保证服务端撤销或免计费。
- “复制说明文档”现在复制Markdown正文，导出同一格式为.md；两项排版偏好共用，内部目录说明.json协议保留。
- 完整备份升级为v2，包含当前草稿与覆盖历史；恢复兼容旧v1，保留本机绑定与设置，恢复前另存完整备份。清理保护有效/历史/正在使用素材、未知文件和链接，不扫描绑定目录或用户导出；无法证明安全的staging残留保留。
- 隔离预览入口：[草稿箱-功能预览.lnk](output/ai-settings-preview/草稿箱-功能预览.lnk)或`build/run-ai-preview.pyw`，数据仅在`output/ai-settings-preview/data`，首次以合成示例初始化，已有预览草稿与绑定保留，不复制正式草稿或Key。独立AppID为DraftBox.Native.Preview。正式更新已按用户授权完成；后续更新模式为`build/install-native.py --update`，只更新程序并保留数据/设置/入口，不重跑旧迁移。

任务、接口与检查见[本轮任务](docs/ai-settings-task.md)、[实施契约](docs/ai-implementation-contract.md)、[审查](docs/reviews/ai-code-review.md)、[测试](docs/reviews/ai-test-report.md)。未配置真实Key，不将本地mock出图称为火山云端实际出图验收。

## 项目简介

本机离线草稿与素材收集工具。2026-12-08已从旧HTML应用迁为QtWidgets原生程序，日常运行不依赖Chrome、Edge或WebView2。

## 当前阶段

原生版已安装并打开，任务栏、桌面及开始菜单三个入口已更新。已完整迁入2分类、4页面、2条文字及7个素材，内容和逐素材哈希一致；正常关闭重开后数据与目录绑定保留。
当前工作台桌面每行4张文字＋5张素材，窄屏自动降列，无侧栏品牌标题，尽量不显示滚动条。“复制文件夹路径”位于“打开文件夹”右侧。

## 使用说明

点击原有任务栏、桌面或开始菜单的「草稿箱」。

- 程序目录：`%LOCALAPPDATA%\Programs\DraftBox\native`，已有官方pythonw.exe直接启动原生Qt窗口。
- 主数据：`%LOCALAPPDATA%\DraftBoxDesktop\Native`，包含SQLite和原始素材。保存目录为可浏览镜像，不是唯一主数据。
- 「保存目录」选一次目录即可，无需填写完整路径；「打开文件夹」直接定位当前分类、当前页，自动保存继续在后台进行。
- 桌面工作台每行 4 张文字＋5 张图片／视频／文档，素材粘贴入口排在已有素材之后；窄窗口自动降列。
- 「复制文件夹路径」复制当前分类、当前页的绝对路径；与打开目录一样不等待全量素材同步。
- 目录绑定由原生程序持久保存，不再需要浏览器授权。目录临时离线时继续本地保存，恢复后再同步。
- 用户本轮明确确认继续使用`D:\AAA-cjs\Obsidian\06-工具\草稿箱\草稿箱数据`，已恢复绑定、同步并验证重启保留。
- 设置中可导出完整备份；文档可预览支持的文本或用系统默认程序打开，视频使用Qt本地播放。
- 本机依赖Python3.14.2、PySide6/Qt6.12.0及pywin32，并非任意电脑免安装分发包；日常使用无需本地HTTP服务、浏览器协议或控制台。
- `build/migrate-native.py`、`build/install-native.py`和`build/rollback-native.py`提供有互斥、完整性及旧版冻结检查的初次迁移/安装/回滚。原生后续更新必须保留当前Native数据，不能以初始迁移报告替代后续编辑后的状态。
- `build/install.ps1`、旧HTML/文件夹协议及停用WebView2尝试仅作历史保留，不能再作为正式原生更新入口。

验证细节与边界见[原生交付记录](docs/native-delivery.md)。已核对真实窗口AppID、进程链和三个快捷方式；未接管桌面点击任务栏或观察Explorer。

完整迁移包：`D:\下载\draftbox-migration-6fcc0670-3a80-4514-80e4-19e584861752.zip`。迁移/重启报告：`%LOCALAPPDATA%\DraftBoxDesktop\NativeMigration\20261208-native-final-import`。旧入口备份：`%LOCALAPPDATA%\Programs\DraftBox\native-backups\20261208T064259Z-b09994c4`。

微信原HTML、旧ChromeProfile和原始HTML备份保留。旧安装HTML已设只读退休，避免旧版再次覆盖新目录。回滚保留原生最新数据与备份，不将新编辑反写旧IndexedDB。

## 目录说明

- `docs/` 存放需求分析、业务链路、技术架构、开发计划、重要决策和项目进度。
- `design/` 存放低保真 HTML 原型、高保真设计稿及项目设计资产。
- `src/` 存放源代码，可根据项目技术架构调整。
- `tests/` 存放功能测试、视觉检查和验收相关文件。
