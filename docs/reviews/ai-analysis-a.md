# desktop-ai-001 独立分析 A

日期：2026-12-08。角色：开发前独立分析 A。结论：在现原生架构增量实施，先固定存储维护与预览会话契约；不能删除空库导入守卫、直接扫描删除 assets，或重跑旧迁移安装器完成更新。

## 基线与实查边界

- 分支 feature/volcengine-ai-settings；分析时 HEAD 306d13718dd73d5c1f72cf9d415375acaf78f3b1。完整读已确认且授权的 docs/ai-settings-task.md；无新增用户审批要求。
- 实际读工作空间/项目 AGENTS、软件开发技能及偏好、协作/分类/分析手册、UI 三份个人偏好，现 src/native/storage.py、ui.py、app.pyw、build/install-native.py 及相关契约、计划、交付和测试。
- 未看分析 B，未改正式代码、提交 Git、访问真实库/Key/浏览器数据、操作桌面或调用付费API；本报告是唯一持久写入。工作区既有未跟踪历史 Web 文件不属于本任务。
- 一个临时合成探针已自动清理：Python3.14.2、PySide6/Qt6.12.0；同ID替换后旧blob留存；删除唯一卡片后当前media_count=0而assets表仍有1行；非空import被原守卫拒绝；合成DPAPI加解密往返成功且密文不含原明文；Qt支持ManualRedirectPolicy和30000ms传输超时。未测真实云端鉴权/出图。

## 真实代码证据

| 位置 | 事实与影响 |
| --- | --- |
| ui.py:499、529-534、895-906、1281-1285 | 设置仍QMenu，顶部四按钮及reflow均硬编码；需统一三分区Modal并同步删顶部保存目录布局。 |
| ui.py:1256-1266 | copy_index等sync后复制index_path字符串；仅改导出格式不会让复制正文受设置控制。 |
| ui.py:239-254、994-1048、1088-1138 | CardEditor/主窗口均可把粘贴素材加到画板；图片预览无局部路由/AI会话，普通替换只是修改model后save。 |
| storage.py:383-414、701-784 | _commit仅upsert旧assets不删行；save与sync锁分离，慢镜像不阻塞正常保存，需保留。 |
| storage.py:820-975 | export只取当前state引用素材；import有完整ZIP/ID/哈希/路径验证但只允许revision0无绑定空库。 |
| app.pyw:106-118、146-158 | 只有窗口几何配置，全局异常原样记日志；网络错误必须在进入异常/Toast前脱敏。 |
| install-native.py:281-301、378、503-506 | 必需旧迁移报告、冻结HTML且当前describe等于迁移报告；用户后续正常编辑后不能拿它直接更新。 |

## 推荐接口与模块

- **app_settings.py**：独立版本化 app-settings.json，原子写入并拒绝链接；普通设置与DPAPI密文同文件，完全排除state/草稿ZIP。load()->不含明文Key的快照；save(settings,key_change=UNCHANGED)；has_api_key/read_api_key。包括导出目录/说明两选项、endpoint/主模型/可空精修模型/原图比例/美化保存偏好/六模板、置顶/粘贴命名。已存Key不解密回填，空输入保留、明确清除，保存失败旧文件不变；损坏配置保留原件，不降级明文。使用win32crypt+CRYPTPROTECT_UI_FORBIDDEN，不设LOCAL_MACHINE；默认绑定当前登录用户，通常还需同机，见[微软DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)。
- **settings_dialog.py**：复用现Modal/STYLE/Toast，左侧存储与导出/AI生图/常规与效率，右侧局部滚动；导航选中后不重复同名大标题。统一show_settings(section)，缺Key/无绑定都引导对应分区；正常保存/取消。目录绑定仍用现rootId确认，导出目录仅作对话框起点；恢复/清理单独二次确认。置顶持久化且切flag后恢复几何/显示；命名helper只影响新粘贴图，时间戳处理同毫秒碰撞。
- **volcengine_images.py**：同事件循环线程创建/使用QNetworkAccessManager，check_connection(config,key?)/generate(request,key?)->可cancel句柄；succeeded(bytes,实际MIME/尺寸/token)、failed(安全错误分类)、finished终态最多一次。QtNetwork异步，不使用waitForFinished或阻塞请求；大图准备/解码可用后台任务。
- **ai_widgets.py**：ImagePreviewDialog与视频/文档分开；左侧source/result及按住/点击对比，右侧约340px可收起面板，窄屏局部滚动/上下排，关闭与保存可达。PreviewTarget冻结category_id/page_id/media_id/source_sha/storage_epoch；请求token防旧回调。idle/generating/ready/failed/closed明确；关闭abort且不等网络。美化覆盖/存新图，参考新图仅添加画板；结果未点保存前不入正式store/sync。

## 网络、鉴权与模型

- 生产Endpoint仅HTTPS，拒绝userinfo/fragment/嵌入凭据；loopback HTTP仅通过显式测试注入开放。Bearer请求设ManualRedirectPolicy，3xx拒绝、TLS证书正常校验，不能ignoreSslErrors；Qt6默认自动重定向，见[Qt请求文档](https://doc.qt.io/qt-6/qnetworkrequest.html)。设置无数据超时+总时限；按实际累计字节限制响应/JSON/Base64/解码像素，不能无上限readAll。
- 无生成检测只GET同origin同API根/models，不POST空prompt。官方[Models API](https://docs.volcengine.com/docs/ark/models-api?lang=en)当前明确GET /api/v3/models和API Key鉴权。200合法模型列表=鉴权可达；401/403=鉴权/权限失败；404/405=可达但鉴权未确认。canonical代理URL可同根推导；非标准路径不猜其他host，不退回生成请求。成功不保证指定模型已开通或能出图。
- 每次明确点击最多一次POST；429/5xx/断线不自动重试、换模型或回退。cancel只停止等待，不能声称服务端一定取消。请求单张、stream=false；已知Seedream适配器sequential_image_generation=disabled、response_format=b64_json；原图第一、附图随后。返回URL如支持，另用无Bearer请求下载并验HTTPS/跳转/大小；不能把Key带给CDN。
- 错误只放白名单HTTP状态、错误code和安全request_id；服务message/请求响应正文/Base64/URL query不可直接进Toast/日志。恶意mock回显Key也需屏蔽；全局日志脱敏作补防线。不自动读取环境Key。
- 当前官方[图片生成教程](https://docs.volcengine.com/docs/ark/image-generation-tutorial?lang=zh&redirect=1)确认用户默认20260415为260415合法别名；4.0最多14输入（含原图）、固定JPEG；当前输入30MB/图、36M像素、宽高>14、比例1/16–16，Base64用data:image/<小写格式>;base64,...。不要把旧社区10图/10MB当当前限制。
- 跟随原图按EXIF归正后的宽高算合法明确WxH，约2K面积并复验范围；不能把original直接发API或仅传2K声称比例保证。4.0按当前生成面积1280×720至4096×4096适配；其他模型各自能力表，未知ep-*不猜家族/不强加专属字段。检测实际内容格式/尺寸再上传；返回JPEG保存jpg，不伪装png。
- 美化精修模型为空用主模型，非空用精修；参考新图用主模型。六模板固定ID enhance/minimal/soft/commercial/illustration/none，默认none空，其余中文可编辑；胶囊选择不重复拼接提示。请求冻结设置，设置中途变化不改已发请求。

## 复制/导出说明的语义裁决建议

**推荐改为复制说明正文，与导出.md/.txt共用renderer；保留旧镜像目录说明.json机器契约。** 新增description_text(include_absolute_paths,group_by_category)与export_description；分组为分类下页面，关闭分组按“分类/第N页”平列；相对路径始终有、绝对路径仅依选项添加，无绑定不伪造路径。复制仍只给index_path会让格式选项对剪贴板不可见，不推荐。

_disk_snapshot、draftbox-ai-index及旧export_index兼容接口保留。UI先flush，绑定时等对应revision同步后从一致快照渲染/复制，防旧sync搭配新state；失败不动原剪贴板/既有输出。无绑定可复制/导出相对路径正文。若裁决坚持复制路径，须另生成格式化.md再复制其路径，不能覆盖旧JSON；这属于备选解释。

## 预览粘贴与保存竞态

- 预览子树处理ShortcutOverride/KeyPress，图片paste消费后仅进入参考槽；提示词控件重写insertFromMimeData处理图片，纯文本仍正常。主窗口keyPressEvent/paste_media/dropEvent增加活跃图片预览归属guard作为兜底。仅面板QShortcut不能覆盖文本控件右键Paste，需实测Ctrl+V/Shift+Insert/上下文Paste。非图片不穿透画板；附图只收可解码本地图片，不自动下载剪贴板网络URL。
- Storage新增apply_generated(target,bytes,metadata,action,expected_source_sha)。UI先flush；存储从最新state按稳定ID定位，不save预览时捕获的整个旧state；切页仍落原目标页，页删除/源图替换/SHA变化/恢复epoch变化安全拒绝。
- 新图插入新ID，覆盖保留ID/created/标题等用户信息。新bytes先完整ingest，再事务写新state/映射与旧素材持久history（旧元数据、SHA/size、页ID、时间/历史ID）；旧不可变blob由history保护。备份失败禁止覆盖，提交失败旧revision/映射/图不变，新未引用blob可留待清理。当前“旧blob碰巧留存”不足以对抗新增清理。
- 完整包宜增加可选history清单/受控资产并验证，保持旧包可读；若裁决只导当前草稿，至少history本机受保护且恢复不清空，绝不能打包整个data_dir。所有callback先验证token/对象存活；关闭/重开预览后晚到reply不得操作销毁控件。

## 非空恢复与清理并发

- 保留import_package空库迁移守卫，抽共享严格ZIP校验器，新增restore_backup(path,expected_revision,cancel_token)。UI停定时器/flush/二次确认，等待现job完成后进入维护态，禁画板/AI提交/绑定写入；工作线程不被强杀。
- 完整验证/解压到专有staging，取消/损坏不改DB/绑定/镜像；提交前自动做当前非空草稿完整恢复前备份并fsync，内部仅允许受管recovery-backups，公开export禁止写data_dir守卫保留。备份失败即停止。
- 新blob发布后单SQLite事务替换state/当前assets映射并revision+1，历史按明确规则保留；失败旧权威状态/恢复前备份仍在。推荐保留当前本机binding，绝不从包中name/rootId猜物理路径；确认中说明将更新当前保存目录，成功后才允许sync。裁决需固定该策略。
- 恢复后UI只重读提交state，重置hash/dirty/synced_revision/旧回调，并递增storage_epoch使旧AI保存失效。不复制SQLite覆盖打开的库，不删data_dir再导入；提交后不能再宣称取消。
- 清理仅本应用内部明确结构的assets、遗留staging、open-cache/AI临时结果；不扫描绑定根、不删导出或恢复/覆盖备份、不处理未知命名。先候选/确认，再锁内新鲜核对；保护最新state SHA、history SHA、sync/export快照、活动预览/AI输入结果、活跃staging。assets表全行不能当唯一有效引用集，也不能只看state漏掉history。
- 建议固定维护锁顺序_save_lock→_sync_lock→_asset_io_lock→_folder_lock→_lock；sync用_sync_lock→_asset_io_lock，export/materialize用_asset_io_lock，不逆向取save；普通save不取asset_io，保留慢sync不阻塞save。另以活动SHA pin保护asset_path返回后才读取的预览；备选使用统一快照租约表。最低保守实现可以只在所有读写/预览/AI任务完全空闲时维护，必须有测试。
- 只识别assets/<前2位>/<64hex>.bin及明确缓存结构，lstat拒绝软链接/junction/重解析点，父链与绝对目标限界；删除前复验stat/引用/必要哈希。未知、占用、变化文件跳过；禁止rmtree(data_dir)或跟随链接。清理不删除受保护history/恢复前备份。

## 原生增量更新与回滚

- 本轮仅分支与隔离入口，真实正式入口验收前不替换。安装器新增明确--update-native或update子命令；初次迁移模式全部旧守卫保留，更新不要求旧migration_report、不读旧HTML/Profile、不比较历史迁移describe。
- 仍用相同data_dir的QLockFile且拒绝运行实例；依赖校验补QtNetwork/win32crypt，REQUIRED补新模块，图标引用扫描所有UI模块。同盘stage逐文件哈希，并用独立临时库运行stage --verify-install，确认无自动网络；通过后才原子替程序目录。
- 数据目录、settings/Key、绑定、window.ini与素材不动；固定路径/AppID不变，快捷方式无需改则不写；存程序备份/文件清单。失败还原程序，新程序已运行可能写数据后不自动回放旧数据；history采用向后兼容加表。隔离运行必须显式测试data-dir、合成草稿和空Key。

## 最小验收与未知项

- 设置：1280/1920/700/540真实offscreen事件循环截图，恰3顶部操作、三分区/Esc/取消/窄屏可达；2+6、文字/视频/文档/目录操作回归。置顶、命名、四种说明格式组合重启保留；复制正文=导出正文，旧镜像JSON不变。
- 网络/安全：真实Qt+本地mock核对检测只有GET且POST=0；合法/异常JSON、401/403/404/405/429/500、跳转、超时、取消、巨流/损图；每点击最多一次POST。合成Key真实DPAPI且state/ZIP/镜像/日志/Toast无明文，包括mock恶意回显。
- AI：各焦点图片paste只进refs、文本正常、底层state/revision不变；两模式/对比/偏好；生成不自动入库；显式保存原目标、源替换/页删/恢复/关闭晚到reply；覆盖history可定位，注入备份/ingest/DB失败原图不变。
- 数据：非空恢复取消/损坏/越界/提交失败原内容不变，成功逐ID逐哈希、恢复前包可恢复；清理有效/共享SHA/history/pin/未知/链接/活跃staging保护。屏障测试sync+save、export+replace+cleanup、restore+旧job、close+filejob无死锁，保留现慢sync快保存测试。
- 更新：合成安装允许后续已编辑库更新，不依赖旧迁移；缺模块/图标/依赖及锁占用拒绝，data/settings逐字节不变、失败回旧程序、不触真实入口。云端鉴权/计费/审美、未知模型/代理兼容未测，不把mock写成真实火山出图通过。
- 建议裁决先固定五契约：设置快照无Key、复制正文且旧JSON不变、PreviewTarget的ID/SHA/epoch、覆盖事务+history、restore/cleanup/export锁与pin；其余细节交实现阶段，不扩大范围。
