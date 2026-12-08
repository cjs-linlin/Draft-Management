# desktop-ai-004 多平台参考图生成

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
