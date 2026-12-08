# desktop-ai-001 独立裁决

日期：2026-12-08；角色：第三方裁决；基线：`feature/volcengine-ai-settings@306d137`。
输入：`docs/ai-settings-task.md`、已完整提交的 `ai-analysis-a.md` / `ai-analysis-b.md`、工作空间/项目规则、软件开发裁决手册及个人偏好；复核 `storage.py`、`ui.py` 和安装器相关实现。未改产品代码，未读真实库/Key，未操作桌面或付费API。

## 结论与取舍

- **可以立即进入开发**。采用A/B组合方案；用户已批准实施，不新增整版确认。以下是共享契约和实现门槛，危险数据按钮必须待相应故障测试通过后接通。
- 两份分析的共同根因经源码复核成立：`_commit`仅upsert导致assets旧行残留；覆盖只留下blob没有历史登记；导出快照后仍读blob；`import_package`限制空库；复制说明实际复制JSON路径；旧安装器依赖一次性迁移报告。
- 选择明确正文语义、持久history、严格非空恢复、读保护及显式pin。放弃取消空库守卫、旧state闭包保存、仅按state删素材、全目录打包、重复迁移安装；这些捷径不能覆盖数据丢失/并发风险。
- 实施文件唯一所有者：存储组 `storage.py`及存储测试；配置网络组 `app_settings.py/volcengine_images.py`及相应测试；图片组 `ai_widgets.py`及局部测试；主控 `settings_dialog.py/ui.py/app.pyw`、安装更新、集成测试和文档。共享API变更先告知主控，由主控统一集成。

## 说明文档与旧协议

- “复制说明文档”固定复制 **Markdown正文**，新说明导出为 `.md`；两者调用同一renderer、同一两项偏好。包括文字原文、素材相对路径和所属分类/页；绝对路径仅在启用且已绑定时添加。分组开关改变排版，不丢归属。
- `目录说明.json`、`draftbox-ai-index`、`_disk_snapshot`、`index_path/export_index`及镜像路径协议保持兼容，不受正文排版选项影响。
- 采用A的绑定后一致性语义：先flush编辑，再等待对应最新revision完成同步；渲染时验证snapshot revision与同步结果匹配，变化则重排一次同步，不能混用旧镜像与新state。失败不动剪贴板/已有文件。无绑定允许相对路径正文，不强制绑定。B的“不等镜像”会把未发布路径当可读文件，不采用。

## 并行模块API契约

以下固定跨模块语义；具体参数与返回类型由主控紧接本裁决写精确接口contract统一，三个工作树遵循该contract，不各自推断。对象快照均为独立副本，不携带明文Key；存储不依赖Qt/网络，UI不直接操作SQLite或资产文件。

```python
# app_settings.py：AppSettings平面字段，快照不含密钥
settings.snapshot() -> dict
settings.update(updated, api_key=None)  # None=保持；替换与明确清除须有不同语义
settings.has_api_key() -> bool
settings.get_api_key() -> str  # 仅检测/生成发送前局部使用，不回填控件
# volcengine_images.py：以下数据类由该模块定义并导出
GenerationRequest(mode, model, prompt, ratio, images)  # images有界bytes序列，原图第1
GeneratedImage(data, mime_type, extension, width, height, request_id)
ImageClient(settings_store, parent=None, *, allow_loopback_http=False)
client.probe(config, transient_key=None) -> Operation
client.generate(request, config, transient_key=None) -> Operation
# Operation: cancel(); succeeded(object)/failed(SafeApiError)/finished()；终态只发一次
# storage.py：target为普通dict，category_id/page_id/media_id/source_sha256/storage_epoch
store.capture_target(category_id, page_id, media_id) -> dict
store.pin_asset(media_id) -> lease  # lease.path / lease.release()；获取同时校验活引用
store.replace_asset(target, data, metadata, action) -> dict  # 具体新图路径由contract收口
# metadata: mime_type/extension/width/height；action: overwrite/new；返回已提交state/revision/media_id
store.description_text(include_absolute_paths=False, group_by_category=True) -> str
store.export_description(path, include_absolute_paths=False, group_by_category=True)
store.restore_backup(path, expected_revision: int, cancel_token=None) -> dict
store.cleanup_preview() -> dict  # 候选与revision，仅展示，不授予删除权限
store.cleanup(expected_revision) -> dict  # 执行时重新扫描/验引用，不照旧列表删
# ai_widgets.py：构造时只读目标/原图；提交信号由主控转Storage，面板不写库
AIImageDialog(owner, target, original_bytes, settings, client, submit_callback)
dialog.save_requested(action: str, image: GeneratedImage, target: dict)
dialog.settings_requested(section: str)  # 缺Key发'ai'，不自动续发生成
```

- 设置平面字段覆盖任务中的存储/说明/AI/常规偏好；保留批准的Endpoint/模型默认值、refine_model空、default_ratio=`original`、beautify_save_mode=`new`、固定六模板ID。序号命名只影响新粘贴图片；模板不反复追加到用户输入。
- 原图、目标、模式、模型、提示、比例与refs在发送时冻结。精修模型为空用主模型；原比例换算为模型允许的明确WxH。未知模型采用最少通用字段/明确安全失败，不推断ep模型家族，不隐式换模型或重试。
- 图片预览持有lease直到关闭；生成候选只在内存，显式保存才入库。两模式分别“覆盖/存新图”和“添加到画板”；action=new仍落原目标页。保存前主控flush，Storage按稳定ID/SHA/epoch做最终校验，删除/换源/恢复后拒绝陈旧提交。保存成功后禁重复提交同一结果。
- Scoped MIME/ShortcutOverride/KeyPress及prompt.insertFromMimeData共同路由图片粘贴，主窗paste/drop/快捷键有活动预览guard；纯文本正常进入文本控件，无效图片不穿透画板。关闭使session失效并abort，晚到reply不接触控件，不占用本地文件Job。

## 存储事务、恢复、清理与并发

- 覆盖先完成新blob校验；一个SQLite事务同时登记 `asset_history` 和新state/当前映射，history含旧卡片完整元数据、分类/页ID、旧SHA/size、时间/历史ID。保留卡片ID/created/标题，更新真实格式/大小；history或commit失败全部保旧，未引用新blob留给保守清理。普通save不得把陈旧assets行当活引用。
- 完整备份包含当前草稿与持久history及相应blob，使用显式版本化格式；恢复同时兼容既有 `draftbox-migration-v1`。复用旧包的ID/路径/重复项/大小/哈希严格校验，新增history也等价校验；不得打包settings/Key/log/cache。旧 `import_package` 保留空库契约，不用它冒充非空恢复。
- 非空恢复：隔离校验暂存→自定义二次替换确认→flush/捕获revision→维护屏障→当前库完整恢复前备份并fsync/验证→发布blob→单事务替换当前引用/state并revision递增。保留本机绑定和本机history，导入history按独立ID合并，不采用包内revision/rootId重绑；成功递增epoch，再开始一次新同步。确认文案明确当前绑定目录随后更新。
- 校验/取消/备份/提交失败不改变旧state/绑定/镜像；不得拷ZIP数据库覆盖已打开库。恢复前包仅写私有受管recovery目录，保留公开export禁止写data_dir的守卫；恢复前/覆盖前备份不参与清理。提交后不能再报告“已取消”。
- 锁顺序固定 `_save_lock → _sync_lock → _asset_io_lock(RLock) → _folder_lock → _lock`。sync取sync→asset_io；export/describe/materialize/有界读取从取快照到读完持asset_io，仅再取state锁，不逆向取save/sync。普通save仍不持asset_io，保持慢sync期间普通save/当前页目录不被长复制阻塞。
- pin注册表由state锁保护，获取时按asset_io→state顺序取得并校验当前SHA；跨调用返回的path需显式lease。清理保护最新state、history、活动SHA/cache/staging pin；sync/export读到完成由asset_io保护。release幂等，close等本地Job退出后再关闭Storage，不以UI禁用代替锁。
- 维护pending先阻止新任务，等当前文件Job结束，再冻结编辑/AI提交/绑定，停save/sync timers；后台维护后统一重读state、重置dirty/hash/synced revision及旧_after_sync/_sync_again。旧回调必须核epoch。设置关闭不销毁未结束任务owner。
- 清理只处理受管assets精确 `前2位/64hex.bin` 与明确缓存/暂存结构；不扫绑定根/用户导出，未知命名、多硬链接、软链接/junction/reparse、在用/变化文件跳过。确认后锁内重新取引用并核父链/归属/lstat身份，不递归删data_dir，不按mtime猜活动暂存。

## 凭据、网络与连接检测

- DPAPI使用当前用户范围+UI_FORBIDDEN，禁止LOCAL_MACHINE/明文回退；独立设置原子写入，空输入保持、明确清除、替换三态。已存Key只显示占位；配置损坏/解密/写失败保留原件。Key不进state/备份/日志/repr/截图；未保存Key检测使用transient_key，不为检测偷偷保存。
- QtNetwork在事件循环所属线程创建/使用；无阻塞等待。生产Endpoint仅HTTPS、拒绝userinfo/fragment/控制字符；带Bearer请求显式ManualRedirectPolicy，3xx安全失败；保留TLS校验。闲置与整体超时、readyRead累计响应上限、解码前像素/字节上限及单终态门闩必须具备。
- 检测只GET同origin、canonical `/images/generations`同根 `/models`；非canonical不猜鉴权接口，明确“鉴权未确认”。合法模型列表2xx才称鉴权可达；401/403失败，404/405不支持检测；不POST生成、不降级收费测试，不承诺模型权限/余额/出图。
- 生成单次单图，优先b64_json；已知Seedream适配单图参数，返回真实MIME/ext。仅URL返回可安全拒绝并注明支持范围；若实现下载必须独立无Bearer HTTPS并限流。错误只用固定类别/HTTP/code/安全request_id，不回显服务正文；每点击最多一次POST，取消不声称服务端撤销或免计费。

## 交付、验证与回滚门槛

- 先交分支与显式 `--data-dir <隔离合成目录>` 的可启动预览入口、空Key及截图，不合并/推送，不关闭或替换正式应用。主控修统一设置和顶部三个按钮的创建/reflow/update_binding全部引用；冷灰Modal/Toast、局部滚动、置顶生效和540×460可操作必须离屏实跑。
- 增量更新新增明确模式，旧迁移安装校验不动；只更新程序，不读profile/不重迁移/不依赖旧迁移统计。使用同data-dir实例锁、同盘staging/哈希/编译/隔离verify-install，补新增模块/QtNetwork/win32crypt依赖和UI图标检查；备份旧程序后切换，失败还旧程序，数据/settings/绑定/入口保持。仅合成安装演练，正式更新等待验收边界。
- 必测：真实DPAPI合成Key及写坏/解密失败/恶意错误回显；真实QtNetwork本地mock证明检测POST=0，覆盖3xx/401/403/404/超时/TLS/坏JSON/Base64/大流/取消晚到且生成不重试。mock不等于云鉴权/出图通过。
- 必测：各焦点Ctrl+V/右键Paste/Shift+Insert/拖图隔离，纯文本正常，生成未保存state/revision不变；两模式/对比/偏好；切页/删源/换源/恢复epoch/关闭晚到/双击保存竞态。
- 必测：覆盖history/ingest/commit注错保旧，重启+清理后history仍可定位；非空恢复取消/坏包/备份失败/commit失败保旧，恢复前包可恢复；有效/共享SHA/history/pin/未知/链接/活动staging不误删。
- 必测屏障：慢sync+save/page_directory、旧export快照+替换+清理、恢复+旧同步/旧UI保存、维护+pin/materialize、关闭+本地Job；无死锁/丢字节/悬挂线程。四种正文偏好与旧JSON兼容、未绑定、同步失败原输出不变；增量更新缺模块/哈希错/锁占用/切换失败回滚且数据逐字节不动。
- 实现后依次独立审查、独立测试并修复复验；云真实效果/账号权限/桌面置顶视觉仍是用户环境验收项，不虚报。代码回滚不能覆盖用户新草稿；数据失败只回滚本事务，正式程序回滚不自动回放旧迁移包。
