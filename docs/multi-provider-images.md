# desktop-ai-004 多平台参考图生成

## desktop-ai-005 自定义模型透传修复（2026-12-09，当前任务）

- 背景与基线：用户反馈MiniMax自填image-01-live被本地白名单禁止，随后明确不是单个模型特例，而是“模型id这种我自己填，平台做返回就好”。本节覆盖下方004历史的未知模型拒绝及按模型推断限制。基线main=f12d21b，修复分支fix/custom-model-pass-through，L2局部迭代。
- 范围：image_platforms.py取消模型白名单/能力推断，保留应用总14张输入边界；ai_widgets.py不再因自填ID禁止生成、强制比例或丢图；volcengine_images.py按现有平台协议原样传model与全部参考图，显式硅基比例传image_size，由平台验证支持性。平台候选列表仅建议。默认Endpoint、凭据格式、草稿结构、事务保存和UI布局不变；不增加智谱或其他协议路由。
- 错误展示：提取平台JSON的error.message/code、message/code、base_resp及单项error；同时覆盖HTTP错误和200业务失败。限制错误详情大小，密钥及其URL/Base64表示在截断前替换，控制字符/HTML标记按纯文本处理。原来的TLS、无凭据下载、禁重定向、取消和收费请求不自动重试继续保留。
- 验收：合成数据/Key、真实QtNetwork loopback验证任意ID及全部参考图确实POST、比例参数及平台错误回显、脱敏与取消；UI实际键入ID/点击生成/切平台/状态回显及多尺寸截图；完整回归和独立审查。禁止使用真实Key和收费云出图，禁止接管桌面。验证通过后依据用户既有授权合并、推送、原生更新安装并保留数据/配置字节。
- 复现：新增两项loopback回归在修改前均失败，实际收到本地“仅接入已确认支持参考图的模型”而非POST/服务错误。产品修改后24项平台网络测试已通过；后续完整验证与独立审查记录另行追加。

### 005 最终开发验证

- 最终产品三文件与[独立审查](multi-provider-review.md)记录的SHA256逐一相符，无开放阻断项。193项完整unittest发现并执行，192通过、1跳过，退出0，249.155秒；日志output/custom-model-full-tests.log。网络专项27/27、三平台UI5/5、独立正常app.pyw隔离smoke退出0。
- 独立审查发现的编码脱敏、HTTP200空结果错误详情和探测误报鉴权已全部修复并复测。最终全量在这些产品修复及测试夹具修正后启动。先前190项通过记录保存在custom-model-prefinal-tests.log；192项中整段lower错误改变合成Key大小写的夹具误报保存在custom-model-intermediate-tests.log，未隐去或算作最终通过。
- 已实际查看output/custom-model-ui/minimax-custom-ready.png与siliconflow-platform-error.png：自填ID正常、生成启用、参考槽保留、错误回显，底栏完整且没有滚动条；多尺寸及全部平台包含检查由UI回归与独立12组操作共同覆盖。所有图证及云响应为合成数据，不等同真实云端生图。
- 已按既有授权完成发布：产品提交75a578b，通过1b444b8合并main并推送，远端refs/heads/main与本机合并提交一致。原生--update --no-launch更新后26程序文件全部与合并源码SHA256相符，安装器data_unchanged=true；从原桌面入口正常启动PID42448，草稿箱Qt窗口/AppID正确、无子进程；启动前后数据库完整性ok、state/binding/assets只读签名及app-settings.json加密字节不变，三个既有快捷入口均通过核对。
- 回滚数据备份：%LOCALAPPDATA%/DraftBoxDesktop/Backups/pre-custom-model-update-20261209-101229（10文件逐字节核对）。旧程序/报告：%LOCALAPPDATA%/Programs/DraftBox/native-backups/20261209T021231Z-update-4a4c88c0。证据：output/custom-model-install-before.json、custom-model-install-result.log、custom-model-install-verification.json、custom-model-startup.json。未复制用户预览配置，未将草稿、配置、密钥、日志或备份加入Git。

以下为004历史实现与发布记录，其白名单与按模型限制的约定已被上述005覆盖。

2026-12-08：新增MiniMax、智谱AI、硅基流动。用户明确选择“只接入支持参考图的模型”。不添加文字生图模式，不忽略或截断已选参考图。用户随后明确“开发完合并上传，重新安装”：本轮开发、测试与独立复审完成后，允许合并main、推送GitHub并用原生--update重新安装，不再等待额外人工验收；早先“暂时不打包/不安装”已被此更新覆盖。前轮main=8005513已推送，原生更新与数据保留完成。分支feature/multi-provider-images。

## 已核实的官方能力

- MiniMax官方 https://platform.minimax.cn/docs/guides/image-generation.md ：MiniMax-H3-Image / MiniMax-H3-Image-Highspeed支持编辑；POST https://api.minimax.cn/v1/images/edits ，images=[{image_url:data URI},...]。原图128..8192px、长宽比不超过4:1；服务1..16图/请求体64MiB。本应用保留总14张、单图30MiB更严上限；整请求按64MiB控制。输出比例1:3..3:1，单张URL返回，无Key独立下载，不自动重试收费POST。
- 硅基流动 https://api-docs.siliconflow.cn/docs/api/images-generations-post ：Qwen/Qwen-Image-Edit-2509支持image/image2/image3共3图，Qwen/Qwen-Image-Edit为单图。两者不接受image_size，跟随原图。POST https://api.siliconflow.cn/v1/images/generations ，返回images[].url。未知新平台模型拒绝，不能丢弃参考图伪装成功。
- 智谱 https://docs.bigmodel.cn/cn/guide/models/image-generation/glm-image 及 https://docs.bigmodel.cn/api-reference/模型-api/图像生成 ：当前官方生成API仅接文本，已核对目录及正文无参考图片输入。按用户限定暂不接入生成或Key入口，记录等待官方参考图API。不增加文字模式，不用视觉理解替代图生图。

## 设计与兼容约定

L2普通功能扩展，复用QtNetwork/取消/凭据安全/事务存储，独立审查。不修改草稿SQLite或保存接口。仅合成TemporaryDirectory测试；不读现用正式或用户预览data/Key，不发起真实付费请求，不接管桌面。

- image_platforms.py纯元数据，IDs为volcengine/minimax/siliconflow；PROVIDER_CHOICES、PROVIDER_DEFAULTS、PROVIDER_MODELS、default_profiles()、reference_limits(provider,model)接口已落盘，root独占。
- app-settings schema3：canonical profiles={provider:{api_endpoint,generation_model,refinement_model}}与selected_provider；通用偏好/全局styles保留，canonical根层不再保存3个API字段。凭据独立protected_api_keys={provider:ciphertext}，不进snapshot。v1/v2加载仅内存升级，火山原密文不重加密，显式保存才升级；保留旧_ENTROPY解密火山，新平台用provider后缀绑定。snapshot返回profiles与selected_provider，并派生当前平台旧平铺API字段、旧style_prompts作兼容；DEFAULTS同样保留兼容出口。
- has_api_key(provider=None)、get_api_key(provider=None)默认selected_provider；update(changes,api_key=None,api_keys=None)：旧api_key三态作用于本次选中的provider，api_keys是provider到None保留/空清除/新明文的原子map，与非None api_key互斥。旧平铺API字段update作用于选中的平台；若同时给profiles则拒绝歧义。profiles必须完整固定3项及各自固定3字段。坏文件、大小限制、DPAPI失败保旧、并发冲突/原子替换继续保留。
- ImageClient.generate(...,provider='volcengine') / probe(...,provider='volcengine')兼容旧调用，默认火山行为完整保留。新平台按reference_limits和官方限制组装/归一化；未确认新平台模型在POST前失败。probe仅GET同origin /models，绝不生成。MiniMax默认endpoint为/images/edits，不涉及文生图路由；支持HTTPS、禁止重定向及下载携Key。MiniMax超时可600秒，关闭取消立即返回且不承诺撤销计费，其他安全边界不放宽。
- 设置API页增加紧凑平台选择，各家分别编辑Key/Endpoint/默认与精修模型；切平台暂存未保存输入，统一保存原子、取消全丢弃。测试连接只作用当前平台，取消/晚回调不得串平台；Key仅弹窗瞬时内存，关闭清理。
- AI面板仍两模式、四格和覆盖/添加。用原底栏位置容纳平台下拉、轻量接口设置及生成，避免加垂直行；模型/比例同排。切平台/模型更新参考上限与比例支持；已选图不能静默丢弃，超限明确移除后才能请求。智谱不列可用。未知火山custom保持旧兼容，新平台未知custom拒绝。

## 并行范围与验证

- 配置Agent只写app_settings.py、test_ai_config.py。
- 网络Agent只写volcengine_images.py、新provider_payloads.py、test_volcengine_images.py及专属新网络测试。
- root写image_platforms.py、settings_dialog.py、ai_widgets.py、安装资源清单、UI/集成测试及文档。各worktree同基准契约，commit后root cherry-pick，最终非实现者实际审查/测试。

验证v1/v2合成DPAPI完整迁移，多平台Key独立保留/清除/替换/取消/原子失败与并发；火山不回归；真实QtNetwork loopback三家请求/响应/鉴权失败/重定向/TLS/取消/密钥反射/下载无Key/大小及图数限制/未知模型零POST；UI切平台、未保存输入、参考上限/比例、主图必传、保存目标冻结、540×460与默认窗口无裁切；最终全回归。真实Key与云效果不代测。


## 开发与验证完成（2026-12-08）

- 当前feature/multi-provider-images由main8005513开始；配置5c9d116、网络d7f3b5f、UI/资源cce7fe0、平台名称完整显示d799aaf、仅测试夹具修复a8b448d。产品源以d799aaf为最终审查版本，后续未改。
- 配置schema3、多平台暂存/保存/清除/取消、原火山密文延续已完成；新平台只接已确认参考模型。Minimax默认H3 / images/edits；硅基默认Qwen Edit 2509，主+2额外图，跟随原图，单图旧Edit亦可选；未知模型拒绝。智谱按限定暂缓，不增加文字模式。
- 最终完整unittest：186项，185通过、1项Windows symlink权限跳过，退出0，275.891秒。[最终日志](../output/multi-provider-final-full-tests.log)。包括旧草稿/迁移/备份/恢复/安装/视频UI、配置36、网络新增20/火山22、原UI36及新平台UI5等，不能与子集合计重复计数。
- 初次186项中有1条测试因count==2而实际3误报，其余184通过、1skip；已区分注入和真实WinError5/32，维持最多4次、真实退避、原子结果/密文/并发保护后，整个186重跑通过。产品定点0.17秒文件原子替换退避与每次冲突重检保留。原失败日志仍在multi-provider-full-tests.log。
- 非实现者独立配置/UI61、真实QtNetwork loopback50、原子重试7检查点均通过，独立正常app.pyw smoke退出0；主控与独立者实际查看三平台默认/窄屏截图。见 [独立审查](multi-provider-review.md)。只使用合成数据/Key及loopback，未调用真实付费云端。
- 网络保留TLS、重定向禁止、无Key独立下载、敏感值反射拒绝、取消和无收费重试；MiniMax仅收费POST超时扩为600秒，检测/下载仍30秒，取消立即返回。没有改Storage/草稿结构/保存事务。
- 按用户最新授权，下一步直接合并、推送、原生更新安装；真实账户模型权限/云端画面效果未代测，不能将本地mock通过称为真实云出图通过。


## 合并、推送与正式安装

按用户最后明确授权，已将feature/multi-provider-images通过非快进提交84f2e6b合并main。使用已有原生更新器--update --no-launch重新安装，未重新导入或覆盖真实草稿。26个程序/资源文件逐一与合并后源码SHA256相符；安装器data_unchanged=true，正式state/binding/revision及assets表在启动后仍与关闭前只读快照相符；数据库完整性ok，原app-settings.json加密字节不变，v1/v2配置仅内存兼容升级。

数据备份：%LOCALAPPDATA%/DraftBoxDesktop/Backups/pre-multi-provider-update-20261208-183624；旧程序与安装报告：%LOCALAPPDATA%/Programs/DraftBox/native-backups/20261208T103624Z-update-a9c31c67。均为本机私有目录，未加入Git。桌面/开始菜单/任务栏三个入口的路径、参数与AppID均通过核对，无需重建；从桌面lnk实际启动PID50132，标题草稿箱，Qt窗口、AppID DraftBox.Native.Desktop，无浏览器或其他子进程。未代做任务栏人工点击与真实云收费验收。

本机证据：output/multi-provider-install-before.json、multi-provider-install-result.log、multi-provider-install-verification.json、multi-provider-startup.json。GitHub主线仓库：https://github.com/cjs-linlin/Draft-Management 。正式安装保持原程序/数据位置，MiniMax与硅基API Key由用户日后在对应平台配置；原火山Key未读取为日志或上传。智谱因仅文生图仍按范围暂缓。
