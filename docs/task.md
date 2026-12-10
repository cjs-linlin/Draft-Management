# 草稿箱本地封装

## desktop-ui-005：图片面板、侧栏浮窗与正式同步（2026-12-10）

- 用户明确「开始迭代」并提供四张问题截图，范围为风格文案、模型点击下拉、设置整行点击与分类点击中央空白小窗；接续此前正式更新、合并和上传授权。
- 风格名称与ToolTip解耦；图片模型为非编辑下拉，设置自填ID与会话保留不变；设置整行平面反馈。更多按钮先加入布局再显示，修复Windows居中独立按钮窗；ICO由已定稿标题栏标记生成9档尺寸。
- 最终完整232项231通过1跳过，stderr无AttributeError/RuntimeError；独立8项及真实NativeWindow逐用例强制GC的10项集成检查通过。旧实现变异反例准确失败；Windows隐藏后端24次带动画分类切换无独立按钮窗口、异常或局部色块。详情见[本轮验证](image-panel-feedback.md)与[独立复审](reviews/image-panel-feedback-review.md)。
- 正式程序与所有追加修复已通过原生--update更新，56文件匹配最终源码且数据字节保留；桌面入口已实际启动，正式PID64964，独立预览也正常重开并保留各自数据。完成记录见native-delivery.md。历史源码交付与旧正式版本边界记录保留，不作为当前版本说明。

## ui-source-release：同步、合并与GitHub上传（2026-12-10）

- 用户明确授权“同步代码、合并代码、上传GitHub”；覆盖此前UI记录中的未合并/未推送边界。本轮为源码交付，正式安装沿用现有版本。
- 已将ui-design V1.9最新tokens/components/loaders与字体许可实体同步到src/native/ui-kit，重新生成摘要；sync-ui-kit --check一致，源码内部临时库启动通过。
- 发布前42项相关原生回归全部通过，见本机output/interaction-feedback/publish-regression.log；母版19项落盘回归通过。此前完整224项文件访问错误及9项定向复测事实保留，不以此轮42项冒充全量重跑。
- 补入design/ui-validation的合成实测截图，GitHub可直接浏览；不提交output、用户草稿、Key、运行日志或临时测试目录。
- 已完成本地合并：功能提交4dec4b0，feature/ui-workspace-iteration → main的合并提交5e20399；origin为cjs-linlin/Draft-Management。合并后的功能树与已验证分支一致。
- 同步来源为ui-design功能提交0839100（其默认分支合并提交e20803e）。仓库新增.gitattributes保留摘要所需原始字节；两个提交在core.autocrlf=true的隔离重新检出中，三份CSS及字体/许可逐字节一致，草稿箱内部临时库启动通过，证据见本机output/interaction-feedback/git-checkout-verification.json。

## desktop-ui-004：风格一屏与全工具交互反馈（2026-12-10）

- 用户明确覆盖风格页原固定编辑器/分页布局：已改为剩余视口弹性双列，仅列表和长提示词内部滚动；底部只有等宽新增/危险删除，「无」不可删除。
- 新公共原生反馈覆盖按钮、分类、导航、页码、分段、卡片、下拉/预设行、菜单、视频滑块；150ms可打断颜色动画，危险红色与禁用态统一；短标题仅截断才提示全文。
- ego-browser通过真实离屏Qt镜像实测悬停/按下/禁用和桌面/540短窗两次新增删除；三尺寸外层scrollMax=0。[截图核对](../output/interaction-feedback/comparison.html)、[实施与验证](interaction-feedback.md)、[独立复审](reviews/interaction-feedback-review.md)。
- 首轮全量222项（221通过1跳过）；最终224项219通过1跳过4文件访问错误，失败4例+最终5状态定点复测9/9通过。UI/ego与独立复审完成，未宣称全量持续全绿。正式安装不改，待用户预览验收。
- 功能预览已正常重开至PID26368，同一data目录保留；源码内部临时库启动及基线摘要检查通过。

## desktop-ui-003：L5设置完整骨架整改（2026-12-10）

- 用户逐页审核后明确补齐母版骨架、间距与分段/下拉缺陷，再同步四Tab。已升级共享Token/components/手册及可操作参考页，实体ui-kit同步并校验。
- 四Tab固定标准页头与正文24/28、组间24、标签8；导航40/4与标题间18；状态胶囊、独立260px平台、等宽新增/32pxLucide操作、260px命名及紧凑弹层均落地。
- 最新相关回归23/23、共享测试19/19、独立复审通过；完整216项两轮均各有1次临时文件替换WinError5，其余214通过1跳过，失败模块/用例定点复测通过，未宣称全量全绿。详细证据及边界见[L5整改记录](l5-remediation.md)。
- [六组母版/原生并排截图](../output/l5-remediation/comparison.html)已实际核看，含四Tab和两类下拉展开；短窗/缩放、风格40项保存重开已验证。正式安装、正式数据保持原状，待用户视觉验收。
- 已正常关闭旧功能预览并以同一data目录重新打开L5新版，PID57880与窗口标题/句柄已确认；内部临时库启动检查通过，未重置预览数据。

## desktop-ui-002：设置与二级页母版接入（2026-12-10）

- 用户在共享母版和规则升级后明确「开始草稿箱开发」，按L2增量实施，保留desktop-ui-001的未提交成果；边界与映射见[ui-kit-adoption.md](ui-kit-adoption.md)。
- 完整ui-kit、字体与许可落盘到src/native，运行时检查来源摘要并生成原生公共样式；设置四Tab/控件/图标/返回页头/列表表单及弹窗统一，安装校验确保资源随包。
- 完整213项回归：212通过、1跳过；100%/125%/150% Qt离屏运行截图、真实入口隔离启动及独立复审通过。发现的已选导航焦点和图片短窗2px溢出已修复并复验。
- 正常关闭并重开现有功能预览以加载新代码，保留其data目录；正式程序/数据不用于测试，未合并/推送/正式安装。当前待用户视觉验收。

## desktop-ui-001：新版 UI 实施（2026-12-10）

- 用户在方案展示后回复“开始吧”，确认方案并启动开发；随后要求还原字号、图标、上下间距及加粗。正式依据为docs/development-plan.md，设计六画板及context为UI基线。
- U1—U6开发阶段完成，分支feature/ui-workspace-iteration，基准245e7a3。实现及证据见[ui-implementation.md](ui-implementation.md)。
- 完整原生回归206项：205通过、1跳过；视觉补充后的21项相关回归通过，启动及SVG源校验通过。独立代码审查和复核记录在docs/reviews/ui-iteration-code-review.md。
- 预览入口output/ui-iteration-preview/草稿箱-新版预览.lnk，使用新独立data，已向用户开放，后续视为用户数据不得重置；截图/回归继续使用新TemporaryDirectory。正式安装、正式数据、旧预览均保持原状态，未合并/推送。
- 当前进入用户预览验收；实体输入法、实际显示器和收费生成未代做。后续质量审查与正式发布由用户另行启动。
- 用户追加“顶部要对齐”，已按Pen还原52px白色应用栏、20px应用图标及14px/600标题和32px窗口按钮，复用Qt系统移动/缩放并保留关闭保存守卫。标题栏及受影响路径53项检查通过，100%/125%/150%离屏截图已查看；独立复核及最终状态见ui-implementation.md。

## native-001：不依赖浏览器的原生迁移（2026-12-07）

- 用户明确要求“改成本地应用，不依赖浏览器”。属于重大技术迁移L3，按软件开发技能转入开发规划；现有Chrome入口只是保留基线，不再作为拟采用的正式方案。
- 已读取工作空间、项目规则、开发/UI个人偏好、开发规划与独立审查流程。现有正式开发计划不存在，先建立待确认方案 docs/native-migration-proposal.md。
- 现场实测Python3.14.2、PySide6/Qt6.12.0及Widgets/Multimedia已安装并可导入，无需新增依赖。
- 独立分析A与B分别在无继承上下文中审查，完整报告在 docs/reviews/native-analysis-a.md、native-analysis-b.md。二者先完整提交，再启动独立裁决native_arbiter；没有将任一方结论传给尚在分析的另一方。
- 隔离验证：tests/native-poc/proof.py运行Qt原生控件，以真实编辑信号直接写SQLite及本地文件，另一进程重开后目录与文字仍保留、SHA-256一致。1280×820截图已实际查看，8张卡115/116px等宽、138px等高，无侧栏品牌标题。离屏字体发现为空，显式加载现有系统微软雅黑后中文正常。
- tests/native-poc/media_smoke.py实际解码合成MP4得到400×300帧，无WebEngine/WebView模块。
- tests/native-poc/migration_contract.py合成迁移包完整state与二进制一致；缺文件/哈希/大小/越界/重复ID/未登记条目6项异常拒绝。真实旧应用完整导出与正式导入器仍未实施。
- 数据迁移关键事实：真实管理清单11个登记文件均存在，但不能证明和旧IndexedDB最新状态相同；目录快照及现有ZIP不保留原ID、created、当前选择。方案必须先完整导出、暂存校验，再切换，不能把最近同步目录当成无损迁移。
- 正式src/build、安装入口、ChromeProfile和真实草稿均未改动；PoC只写tests/native-poc/fixture，不打开Explorer、不操作真实剪贴板、不接管桌面。
- 当前状态：原生可行性验证与独立裁决完成。docs/reviews/native-decision.md采用QtWidgets+QtMultimedia+SQLite+pythonw路线，允许进入方案人工确认，不批准正式切换。主控在对话展示 docs/native-migration-proposal.md v1，按开发规划技能等待具体方案确认及正式开发授权；不能报告原生应用已正式替换。
- 独立裁决已重跑桌面与重启测试；补充700px下受最小窗口773px限制、仍8列且卡不等宽。此项作为PoC明确限制登记，正式实现需补窄屏降列及工具栏换行并截图验证，不能把原生PoC当作完整响应式产品。
- 独立裁决发现迁移契约PoC未拒绝重复文字ID及当前选择失效，已补完整状态ID/引用校验并重跑，异常拒绝从6项增至9项。生产级ZIP流式/容量边界、真实导出与正式导入仍须正式实现及测试。
- 独立裁决在新进程复验状态修复，arbiter-contract-retest.json确认有效包接受、三类状态反例拒绝，问题关闭；剩余正式切换前置包括完整功能/窄屏、真实导出导入端到端、故障恢复及唯一写入者、任务栏与三入口实际体验。源码与已安装HTML哈希均保持既有0E3BFBC6...9BF3B364。

## desktop-006：移除侧栏标识、核查默认允许（2026-12-07）

- 用户截图要求移除左侧顶部的图标与“草稿箱”标题。L1局部精修，直接删除侧栏品牌标题DOM，分类自然上移；保留系统窗口标题、图标及8列素材布局。
- 用户随后要求目录授权“默认允许”。截图确认为Chrome浏览器权限框，仅有允许／不允许；与本应用自定义弹窗不同。当前file://入口及浏览器目录权限边界需如实说明，不能伪造granted、改写Chrome安全设置或承诺消除系统确认。
- 验证：隐藏IAB 1280×720实际截图确认侧栏标识为0，分类为侧栏首元素且y=24px，分类切换aria-current正确；根文档尺寸与视口相同，媒体仍6列，node --check通过。ego-browser执行仍报CreateProcess拒绝访问，已如实改用隐藏IAB，不操作用户桌面。
- 已安装：正式文件与源码SHA-256一致，0E3BFBC692C4FAE9AD5B5F17BE7D8937A9570CDAA70B007E13AA80FB9BF3B364；旧版保留output/releases/desktop-005.html。测试服务器已停止。本轮未重开用户窗口，避免打断截图中待处理的授权框；下次重开加载。
- 默认允许核查结论：当前是Chrome --app承载本地HTML，读写仍走File System Access权限。不能由HTML把系统授权框设成默认允许；Chrome是否支持持久授权由浏览器决定。用户截图确实只有允许／不允许，不能继续要求用户寻找不存在的永久允许按钮。完全免该类弹窗需后续增加本地文件读写层，当前尚未实施，不能报告已完成。
- 参考Chrome官方权限说明：https://developer.chrome.com/docs/capabilities/web-apis/file-system-access ；持久授权说明：https://developer.chrome.com/blog/persistent-permissions-for-the-file-system-access-api 。未改写浏览器Preferences、关闭权限保护或伪造granted。
- 状态：侧栏移除完成并安装；默认允许在现HTML方案下未实现，已向用户说明当前封装方式及本地读写层需求。

## desktop-005：每行八格与恢复绑定（2026-12-07）

- 用户要求：桌面一行容纳2张文字、6张图片／视频；每次启动默认使用上次绑定目录。
- 定级：已有项目局部迭代 L2，现有界面和用户截图为基线。主控负责实现、自检，`review_folder_bridge` 负责独立只读诊断与审查；无需新项目、技术迁移或整体视觉重设计。
- 写入范围：src/index.html、tests/v5及本项目交接文档；保留微信原文件、正式URL/profile、原生无控制台协议和真实用户草稿。
- 布局：桌面≥1150px用8个相同列宽，文字区占2列、素材区占6列；已有素材优先，加号放末尾。窄屏自动降列，根视口不溢出、保留容器滚动。
- 根因：旧版本已保存句柄，但打开/复制路径仅queryPermission，未接入已有恢复权限逻辑，导致用户反复去设置。新版本对原句柄请求恢复，不重新选择；boot只query，授权已有效时自动同步。
- 编辑仅在首次可信操作且原绑定待授权时尝试一次；打开、复制或目录按钮允许显式重试。权限请求共用单个Promise，切换目录后旧请求不更新新目录状态。拒绝后保留绑定，本地草稿继续保存。
- 验证：1280与1920宽首行2+6、真实MP4预览及重命名通过；1000/700/420宽无横向溢出。隔离OPFS/IndexedDB验证跨页重新打开恢复、prompt/granted/denied、并发、旧请求切换保护和不重复选择。完整证据在 tests/v5/results.md。
- 独立审查：首次发现自动与显式请求并发拒绝时反馈缺失P2，已修正并实测，最终复审通过。
- 权限边界：未读取真实Chrome数据库，也未接受真实授权提示。Chrome可能仍要求用户对原目录确认访问；其“每次访问时都允许”选项由用户决定，不能保证应用程序消除该系统确认。
- 已通过 build/install.ps1 更新正式程序，源码与安装文件 SHA-256 一致：6557064589704EE16FF0A78436618F59E6F4649DF136266E87AA438667D1FC55。旧版保留为 output/releases/desktop-004.html。
- 后台正常关闭并重开本应用，旧PID22796、新PID38656、窗口标题“草稿箱”；未接管桌面。任务栏、桌面、开始菜单入口仍指向原URL和ChromeProfile，无控制台协议仍为pythonw.exe。测试服务器已停止。
- 状态：本轮实现、自检、独立复审、正式安装及后台重开完成，等待用户实际体验。浏览器持久权限选择仍由用户完成。

- 编号：desktop-001；类型：已有 HTML 产品的桌面封装；复杂度：L1。
- 用户授权：将指定「草稿箱.html」做成本地应用，尽量固定在底部任务栏，点击即可使用。
- 范围：独立应用窗口、复用原图标、固定程序路径、桌面/开始菜单快捷方式、持久数据和任务栏固定。按用户指示维护现有界面与业务。
- 基线：用户提供的 `C:\Users\Lenovo\Documents\xwechat_files\wxid_k78ti8v0l7zj22_215c\msg\file\2026-12\草稿箱.html`，复制到 `src/index.html`，原件不修改。
- 初始化：复用 Software-Project 标准模板。本次是现有产品轻量封装，不新增需求或另做原型；无需重新发起全新产品的需求/视觉设计流程。
- 当前方案：已有 Chrome 的 --app=file:// 应用窗口；无付费服务、无正式常驻服务。初期 WebView2 未签名 EXE 被 Windows 安全软件拦截，已停用该入口，未更改安全设置。旧 C# 与构建文件仅保留历史，不参与正式交付。
- 数据：`%LOCALAPPDATA%\DraftBoxDesktop\ChromeProfile`，数据库 local-draft-box-v1；不从浏览器其他 profile 自动迁移；正式 HTML URL 与 profile 在更新中保持不变。
- 安装位置：`%LOCALAPPDATA%\Programs\DraftBox`；用户目录安装，不要求管理员。
- 验收：打开独立窗口；更新保留既有数据；任务栏固定项指向本应用。上轮最后的桌面重开检查因用户按 Esc 中止，未将其报为已完成。
- 角色：当前 Agent 分析、实现、自检、代码自审和桌面操作测试；L1 无独立 Agent。
- 回滚：关闭本次应用，取消固定并移除本次创建的快捷方式；应用和独立用户数据另行处理，原 HTML 与浏览器数据无需恢复。
- 状态：本地应用已配置；本轮局部迭代与验证见下文。项目初始无 Git 仓库。

## 参考

- https://learn.microsoft.com/en-us/microsoft-edge/webview2/get-started/winforms
- https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution
- https://learn.microsoft.com/en-us/dotnet/api/microsoft.web.webview2.core.corewebview2permissionkind

## desktop-002：隐藏滚动条与打开文件夹（2026-12-04）

- 用户确认：「开发记忆：尽量不出现滚动条」；消除右侧整页滚动条；将「复制路径」改为直接打开当前分类当前页的文件夹。
- 分类：局部 UI 修正与本机有界调用，L2。当前 Agent 实现、自检，独立 Agent review_folder_bridge 审查、复审；不重做整体设计。
- 按用户授权新增一条 Codex ad_hoc 记忆，未修改共享技能规范。
- 修正：根页面高度固定；隐藏文件输入 fixed 定位；scrollbar-width:none!important 覆盖原 thin；长内容仍保留工作区、文字框及详情的内部滚动。
- 行为：点击「打开文件夹」先同步，再请求 draftbox-folder URI；已有 Windows PowerShell 入口校验本机路径、管理根目录、页面目录、清单格式及 rootId 后调用 Explorer，不经过命令解释器，不引入新 EXE 或常驻服务。
- 更新入口 build/install.ps1 保持正式 HTML URL、ChromeProfile、桌面/任务栏/开始菜单入口及正式数据库不变；遇到其他程序占用协议名则停止，已安装 PS1 写 UTF-8 BOM 兼容 Windows PowerShell 5.1，不降低执行策略。
- 原微信目录 HTML 不修改；正式应用位于 `%LOCALAPPDATA%\Programs\DraftBox`。

### 已执行验证

- tests/v2/bridge-checks.ps1：中文、空格与 & 路径通过；错误ID、越界、穿越、UNC、引号注入、额外参数、HTTPS 共7项请求拒绝。见 tests/v2/bridge-results.json。
- tests/v2/native-check.ps1：已安装入口在 Windows PowerShell 5.1 ValidateOnly 通过；系统 URI 实际打开测试目录，CUA 观察 Explorer「第2页」及本轮目录地址。
- ego-browser nodejs 入口因进程启动访问拒绝无法执行，改用 IAB 隔离页；未修改安全设置。
- IAB 测量：视口1280×720，根文档1280×720；工作区及文字框 scrollbar-width 均 none。10条文字使内容高度1063、容器634、scrollTop264，证明长内容可滚动；刷新后10条文字保留。
- 未设置目录时按钮提示先设置目录。测试 OPFS 沿真实绑定、同步、点击流程运行，仅在浏览器至OS边界拦截URI；分类1第1页请求01-小标题 1\第1页，切换分类2第2页请求02-小标题 2\第2页，rootId均与实际写入清单一致。
- 测试页数据库为 local-draft-box-verify-v2-20261204，未操作正式草稿；fixture仅在测试副本中。
- 已查看空态、长内容、分类切换后的浏览器截图，滚动条消失且文案正确。截图在本次操作记录中；可复验材料见 tests/v2。
- 源码与正式 HTML SHA-256 相同：5755233DF7B1E5D11C4038864CD398729AAF6923E0A7F0E8EF7318E827AA6FC7。
- 独立初审的CSS优先级及协议冲突检查两项P2均修复，独立复审通过，无新阻断。

### 状态与边界

- 本轮实现、自检、独立复审已完成，正式文件已更新；待用户关闭重开并体验。
- 浏览器首次外部协议确认由用户操作，本轮未替用户接受；不能声称无提示全链路验收。
- 直接打开支持本机磁盘，UNC路径显示暂不支持；原有保存目录功能保留。
- 本轮未做新电脑安装、网络共享直接打开或原业务全量回归。未为验证而编辑正式草稿；测试服务在验证后停止。
- 回滚：从保留的原HTML恢复本应用副本，保留ChromeProfile；原文件与草稿无需迁移。解除协议须仅处理本应用归属的键。

## desktop-003：取消手填路径及打开体验优化（2026-12-04）

- 用户要求：不再填写完整路径，直接打开已选目录；点击时消除黑框，并加快打开速度。用户明确不希望控制桌面，整个修复仅用后台文件/进程操作及独立隐藏测试页验证。
- 已在后台发现真实已选目录 `D:\AAA-cjs\Obsidian\06-工具\草稿箱\草稿箱数据`，只读取管理清单确认其随机标识，不读取草稿正文、不迁移或修改真实草稿。
- 目录缓存记录 rootId `4ef5c8fc-2b06-4d50-a9dc-5051e0701fd8` 对应的真实「草稿箱文件」路径，位于 `%LOCALAPPDATA%\DraftBoxDesktop\folder-roots.json`。
- UI 删除完整路径输入框及 requireRoot 手填路径前置条件；已选目录直接保存。保留旧 absoluteRoot 数据兼容，但本地打开和复制说明不再依赖它。
- v3协议只传 rootId、所选目录名称、相对页面及随机token。本次token写入实际被授权目录的专用小标记中；本地缓存和自动发现均须匹配，避免不同名副本、同名同ID副本误打开。已有非本应用同名标记文件保留并提示，不覆盖。
- 缓存未命中时只按目录名称与标识查找，限制25秒/100000目录并跳过系统、缓存、依赖及重解析目录；正常已登记目录直接命中，无全盘查找。
- 黑框根因：PowerShell是控制台程序，即使传 Hidden 也可能先出现控制台。正式协议已改为本机已安装的官方 Python `pythonw.exe`，其PE子系统为GUI（2），用户点击时不经过PowerShell/cmd，不生成新EXE或更改安全设置。
- 快路径：已有目录读取管理标识、确认当前页目录、写入本次标记后立即发起打开；不等待全量素材同步，也不额外触发一次全量同步。首次未建立合法管理清单时才等待初始化。
- 保留原自动保存、目录同步及复制说明功能。复制路径使用本进程的消息窗口作为剪贴板owner，无可见窗口；本轮不读写用户真实剪贴板作测试。
- 安装仍保持原HTML URL、ChromeProfile、IndexedDB及任务栏入口。旧自有PowerShell协议可升级，其他程序占用协议名时停止。
- `build/restart-local.ps1` 只匹配草稿箱独立ChromeProfile，正常关闭旧窗口并重新打开；不强杀进程，不接管桌面。Chrome后台主进程可能保留同一PID，重新创建应用窗口加载新版。

### 本轮验证

- tests/v3/checks.ps1：自动发现、缓存定位、index路径以及9项异常请求拒绝通过；installed-check.ps1验证已安装PS兼容库可在Windows PowerShell5.1解析目录，未打开Explorer。
- v3隐藏IAB：无需手填任何路径，选目录保存后在第3页发出正确相对页请求，磁盘标识/token匹配；复制说明index通过；同名用户文件内容保留且不发出外部请求。
- tests/v4/test_bridge.py：Python入口v3/index/v2兼容通过，7项非法请求拒绝；同名同ID副本正确定位持有当前token的目标；复核pythonw PE Subsystem=2。冷启动含解释器/测试代码/校验的样本为432.9/608.8/559.1ms，中位559.1ms，非完整Explorer可见耗时。
- v4隐藏IAB用人为3秒延迟的后台同步验证：同步仍在进行时，点击至发出打开协议139.6ms，syncCalls保持2，未为打开新增/等待全量同步。视口及文档均720高，无手填路径框、无整页滚动条；截图在本次工具记录。
- 浏览器至OS边界在隔离页拦截，不替用户接受系统协议首次确认；本轮不通过桌面点击测试，不实际打开用户Explorer。
- 独立审查先后发现复制目录缓存误命中、标记同名文件覆盖、NULL剪贴板owner三项P2，均已修正；最终复审状态在收尾记录。
- 旧版desktop-002 HTML保留于 output/releases/desktop-002.html；新旧草稿DB不迁移。测试fixture只在 tests/v3、tests/v4 与各自隔离数据库中。

### 收尾

- 最终独立复审通过：消息窗口剪贴板owner、64位句柄及内存转移正确；模拟测试未触碰真实剪贴板。捕获chosen修复目录切换竞态。无剩余阻断。
- 正式协议注册值已核对为本机pythonw.exe + 已安装folder_bridge.pyw，用户点击不再启动控制台PowerShell。
- 正式HTML与源码SHA-256一致：D5438E5AF1A415906EBD9A656F1C4E330E219213B23C60ADD8DB25023D0B4BC2。
- 后台正常关闭旧应用窗口并重新发起草稿箱启动。启动检查曾遇到WMI瞬时空CommandLine，已加空值保护；不强制结束其他Chrome实例。
- 自动保存继续按原机制运行，快速打开时可能先看到旧文件内容，随后后台同步更新；第一次初始化及目录移动后的首次发现仍可能需要额外时间。
- 浏览器首次本地协议确认仍由用户操作，未绕过该保护；本轮只做隔离请求及无控制台子系统验证，未接管桌面来观察用户实际Explorer加载耗时。
- 状态：本轮修复、安装、后台验证及独立复审完成，等待用户实际点击体验。

## desktop-native-001：原生迁移与复制文件夹路径（2026-12-08）

后续2026-12-08的desktop-ai-001已在独立功能分支完成：统一三分区设置、火山图片AI、预览粘贴隔离、持久配置/DPAPI、恢复与安全清理、程序增量更新。代码eec02f0独立复审及13项操作验收通过，隔离原生预览已启动；main未合并、未推送、现用程序未替换。当前细节与验证边界见[ai-settings-task.md](ai-settings-task.md)。

- 用户“开始吧”已授权实施确认方案；本轮追加“打开旁边加一个复制文件夹路径按钮”。采用QtWidgets/QtMultimedia、SQLite/原始素材、现成官方pythonw，不承载浏览器。
- 原生功能、持久绑定、2文字+6素材等宽、窄屏、Modal/Toast、背景镜像与快路径、完整导出/迁移、安装/回滚已实现；按L3完成双分析、独立裁决、开发、独立代码审查和独立操作测试。
- 真实迁移包完整核对2分类/4页面/2文字/7素材，正式报告verified且cutover_ready=true。首次下载后窗口状态守卫拒绝关闭，已在精确确认仅本应用窗口后正常关闭并用原冻结凭据/原包恢复，没有强杀或恢复旧版可写。
- 用户明确确认继续使用原目录后恢复绑定并同步。真实三入口已切为原生；19文件哈希、真实Qt窗口/AppID、无浏览器/控制台子进程、正常关闭退出0、重开数据/媒体/目录绑定一致已核验。原生窗口已打开。
- 原微信HTML/旧ChromeProfile/原HTML备份保留，旧安装HTML只读退休。开发切换完成，用户实际任务栏点击、输入法和视频观感验收未代做。
- 当前交付与报告路径见[native-delivery.md](native-delivery.md)，历史Chrome操作条款不再代表当前正式入口。禁止旧安装脚本覆盖原生入口或重复导入覆盖后续编辑。
