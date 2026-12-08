# desktop-ai-001 精确实施契约

> desktop-ai-002 的 schema v2 / 四分区 / 动态风格 / 无滚动面板 / watermark=false 以 [ai-layout-iteration.md](ai-layout-iteration.md) 为准，覆盖本文相关历史契约。

依据已确认任务及独立裁决ai-decision.md。本文将裁决中的示意签名收敛为并行实现必须一致的API；若有冲突，及时找root统一，不能各自改名。root负责ui.py/app.pyw/settings_dialog.py/安装更新及集成；各实施者仅在各自worktree写分配文件并提交，不合并main、不推送。

## 配置与网络（网络组）

新增app_settings.py、volcengine_images.py及tests/native/test_ai_config.py/test_volcengine_images.py。

AppSettings(data_dir:Path)，配置文件app-settings.json，当前用户DPAPI(UI_FORBIDDEN)；snapshot()返回下列平面深拷贝，**不含明文Key或受保护密文**：

```python
{'version':1, 'export_directory':'',
 'description_include_absolute_paths':True, 'description_grouped':True,
 'always_on_top':False, 'paste_image_naming':'sequence',
 'api_endpoint':'https://ark.cn-beijing.volces.com/api/v3/images/generations',
 'generation_model':'doubao-seedream-4-0-20260415', 'refinement_model':'',
 'default_ratio':'original', 'default_beautify_save':'new',
 'style_prompts': {'enhance':str,'minimal':str,'soft_light':str,'commercial':str,'illustration':str,'none':''}}
```

- get_api_key()->str，仅发送请求时解密；has_api_key()->bool。
- update(changes:dict, api_key=None)->dict：changes合并并校验，返回snapshot；None=保留密钥，空字符串=明确清除，其他str=替换。原子持久化失败/坏文件/解密失败不得回退明文或覆盖原件。配置不进入Storage.state/备份。
- STYLE_PRESETS=[(id,label,default_prompt), ...]，固定依次enhance高清增强、minimal极简高级、soft_light柔和光影、commercial商业质感、illustration插画风、none无。
- RATIO_CHOICES=[('original','跟随原图'),('1:1','1:1'),('4:3','4:3'),('3:4','3:4'),('16:9','16:9'),('9:16','9:16')]。

ImageClient(parent=None, *, allow_loopback_http=False): QObject，真实QtNetwork异步，纯生产HTTPS与ManualRedirectPolicy/TLS/有界响应及整体超时/取消，禁止错误正文/凭据日志。精修仅单次可选调用，不自动二次付费。不持有settings对象。

- generate(*, endpoint:str, api_key:str, model:str, prompt:str, images:list[bytes|Path], ratio='original')->Operation。原图第一，冻结参数。准备图像/编码不得明显阻塞关闭；已知Seedream4使用单图字段和合法WxH，SeedEdit单图保守适配，未知模型不虚构能力、不静默丢参考或换模型。
- probe(*,endpoint:str,api_key:str)->Operation，只GET同origin的/models（canonical images/generations同根）。合法模型列表2xx -> {'authenticated':True,'models':[str,...]}；401/403/404/405等用安全中文失败，不生成补证。
- shutdown()：取消所有操作并安全收尾，不产生悬挂线程。
- Operation QObject：succeeded(object)、failed(str)、finished()信号，cancel()幂等、终态仅一次；返回后才异步启动，保证调用方来得及连接信号。关闭/取消晚到结果不能再次回调。
- GeneratedImage数据类：data:bytes、mime_type:str、extension:str、width:int、height:int。真实图像验证；优先b64_json，兼容URL时用无Bearer独立HTTPS下载且限量。
- build_prompt(mode:str,user_prompt:str,style_prompt:str)->str；mode='beautify'/'reference'。模板仅组装本次payload，不反复回填输入框。Key不进入repr/错误对象或业务结果。

## 存储（存储组）

只改storage.py及tests/native/test_ai_storage.py，可扩展原存储测试；不改UI/配置/网络/安装。

- capture_target(category_id,page_id,media_id)->dict：category_id/page_id/media_id/source_sha256/storage_epoch。只允许当前活图片，epoch恢复后递增，state仍保留既有v1模型兼容。
- pin_asset(media_id)->lease，lease.path:Path、lease.release()幂等。跨调用保护原图SHA；内部export/sync/describe/materialize/restore/cleanup按裁决asset_io屏障与lock顺序保护读者，普通save/当前页快路径不被慢复制长时间阻塞。
- apply_generated(target:dict,data:bytes,metadata:dict,action:str)->dict。metadata包含mime_type/extension/width/height，action='overwrite'/'new'；最终检查目标活引用/原SHA/epoch。返回{'state':dict,'revision':int,'media_id':str,...}。overwrite保留ID/created/title，并同一事务登记持久history与旧元数据/SHA，文件完整后再提交；new仅增加原目标页图片卡片，原图不变。失败旧state/引用/镜像不变。
- description_text(include_absolute_paths=False,group_by_category=True)->str，Markdown正文；export_description(path,...)->Path。旧export_index/_disk_snapshot机器JSON保持不变；无绑定只相对路径，绝不伪造绝对路径。UI在已绑定时保证flush+同步最新revision后调用。
- export_backup现入口升级为显式版本化完整原生包，含当前state、history及对应素材，绝不含settings/Key/cache/log。保持既有import_package只限空库且支持旧v1；新完整包可restore（如使import_package支持新包，不放宽其空库守卫）。
- restore_backup(path,expected_revision:int,cancel_token=None)->dict：隔离完整校验→维护屏障→私有recovery完整恢复前备份→发布blob→单事务提交；保留本机绑定与本机history，合并包内history；成功递增epoch，返回state/revision/backup_path。失败无部分切换；不覆盖数据库文件；同包取消/提交时序有门闩。
- cleanup_preview()->dict，至少count:int、bytes:int、revision:int；只扫有归属的CAS/可安全释放缓存，不授权删除。cleanup_orphans(expected_revision:int)->dict，执行重新扫描/验证保护集（live/history/pin/活staging/缓存/外部进程读）；至少count/bytes，stale revision安全失败。不扫绑定目录、用户导出、recovery、未知/多硬链接/软链接/junction；不递归删除主数据。
- 如需要UI维护开关/description snapshot等额外接口，先告知root再统一。SQL兼容升级保留已有库可读，清理与restore并发必须实测。

## 图片控件（图片组）

新增ai_widgets.py及tests/native/test_ai_widgets.py；不写ui.py/settings_dialog.py/网络/存储。模块可在构造时复用ui.Modal/button/STYLE；主窗口使用lazy import避免循环依赖。

AIImageDialog(owner,target:dict,original_bytes:bytes,settings_store:AppSettings,client:ImageClient)继承现有Modal，右栏约340px可收起，窄窗仍完整可操作（局部滚动/隐藏条）。

- save_requested(action:str,image:GeneratedImage,target:dict)信号；settings_requested(section:str)信号（缺Key发'ai'，不自动续发生成）。面板绝不直接写Storage/画板。
- commit_succeeded()：当前候选已保存，禁重复提交该候选；save_failed(message:str)：保留候选可重试、显示短错误。reload_settings()：保存设置后刷新默认值/模板。
- self.busy为当前生成操作状态；self.session_active在打开有效、关闭即false。关闭取消operation、移除全局事件过滤器、忽略晚到结果；不阻塞预览关闭。
- 原图在两模式都作为第一参考；reference明确“主参考图”；额外图缩略图/选择/拖入/剪贴板/移除。固定6风格单选，提示多行，模型下拉自定义、比例默认原图、生成加载。样式取配置。
- 结果先预览再保存，按住/点击对比原图；beautify提供覆盖/存新图，reference提供添加到画板。default_beautify_save只决定默认按钮强调，绝不自动覆盖或自动保存。
- 预览内图片Ctrl+V/ShortcutOverride/文本控件insertFromMimeData/Shift+Insert/右键粘贴/拖图只进参考槽（收起时展开）；文字粘贴保留文本编辑默认行为。不允许事件落底层MainWindow.paste_media。root另有活动预览guard。
- 复用原Modal.footer以便root追加既有删除/替换/打开原文件动作；AI保存操作可在左侧结果区底部单独布局，不挤掉既有操作。目标不随用户后来切换分类/页而改变；生成参数在发送时冻结。

## 主控集成

root维护settings_dialog.py（三分区），ui.py/app.pyw，增量更新及其测试、隔离预览启动器、文档。统一设置取消不写配置；目录动作/恢复/清理为独立显式动作，后两者需自定义确认。维护先拒新本地任务、等待旧Job、禁编辑/AI保存/目录更改、停timer，结束重读库并丢弃旧同步回调/恢复epoch。

覆盖、新增、恢复、清理成功后更新UI快照与dirty hash、synced revision，再触发镜像同步。settings下配置默认导出目录，用于原生保存对话框初始位置，不静默覆盖文件。置顶/粘贴命名重启生效。正式应用不替换；交付隔离合成data-dir预览与功能分支，验收前不合并/推送。
