# desktop-ai-001 独立分析 B
日期：2026-12-08。基线：feature/volcengine-ai-settings，HEAD 306d13718dd73d5c1f72cf9d415375acaf78f3b1。用户已批准实施；本文不增加确认关卡。

## 范围与证据
已读工作空间/项目 AGENTS、软件开发技能/独立分析角色、软件开发及 UI 三份个人偏好、完整 docs/ai-settings-task.md、开发计划，以及 src/native 的 storage.py、ui.py、app.pyw 和 build/install-native.py。未读分析 A，未改正式代码/提交 Git/操作桌面/读取真实库或 Key/调用付费生成；唯一项目写入为本报告。
本机 Python TemporaryDirectory 合成探针实测：非空 import_package 返回“导入仅支持尚未使用的原生库”；同 ID 替换保留旧 blob；删除后 assets 表仍留旧行，asset_path 仍可读已删 ID。临时目录已退出清除，禁止把这当新功能通过证据。
源码证据：storage.py:319/383/403 先完成不可变 blob 再提交；701 的 sync 读快照并允许保存并发；820 备份只枚举 live state；855 导入仅限空库；ui.py:1256 copy_index 等待 sync 后复制 JSON 路径；1088 图片预览用局部 page/model 引用；1319 本地 Job 唯一；install-native.py:294/387 强制迁移报告及旧 HTML 冻结凭据；app.pyw:43/63 按 data-dir 单实例，107 独立窗口几何。
当前未跟踪旧版 C#/协议文件是既有文件，不纳入本次开发或清理。只读官方检索是接口证据，没有真实账号鉴权/出图实测。

## 推荐模块与接口
| 模块 | 边界 |
| --- | --- |
| app_settings.py | 版本化独立原子设置；load/save/get_api_key/set_api_key；仅此处调用 DPAPI，不把 Key 放 state/备份/repr。Storage.binding 是根目录唯一来源。 |
| settings_dialog.py | 自定义 Modal，左三导航 + 右 Stack；open_section('ai')；配置副本保存/取消。导出/恢复/清理为显式动作。 |
| volcengine_images.py | QObject + QtNetwork；纯 build_request；probe/generate/cancel 按 request_id 发一次终态；只返回候选，不写草稿。 |
| ai_widgets.py | 图片预览、340px 可收起面板、参考槽、对比；持不可变目标 ID/hash 和候选，不持 stale page/model 写入闭包。 |
| storage.py | 有界读取、事务覆盖、非空恢复、受控清理、说明正文渲染；保留旧迁移及镜像契约。 |
| ui.py/app.pyw | 注入服务、顶部三操作、统一本地任务调度、显式结果提交、生命周期/脱敏、置顶命名持久化。 |
| install-native.py | 新增明确原生增量更新模式，不以一次性迁移切换器代替升级。 |
设置字段：默认导出目录、说明附绝对路径/分组、Endpoint、默认模型、可选精修模型、默认比例/美化保存动作、六模板、置顶、序号/时间戳命名。Key 为独立 DPAPI 密文，草稿恢复不导入设置。

## UI 与说明文档语义
设置三分区“存储与导出 / AI 生图 / 常规与效率”；复用冷灰 Modal/Toast，不加解释段落/徽标。窄屏右侧局部滚动，540×460 仍可操作。移除 folder_button 的创建、reflow 和 update_binding 依赖，不能只 hide 留空位；顶部恰保留打开文件夹、复制路径、复制说明。
推荐明确改“复制说明文档”为复制 Markdown 正文：render_description(snapshot, include_absolute_paths, grouped) 同时服务剪贴板与 .md 导出，先 flush 本地编辑但不等镜像。分组为分类/页层级，不分组平铺但保留所属位置；关闭绝对路径时完全不输出根目录，未绑定不猜绝对路径；正确转义正文/标题。
旧 _disk_snapshot 的目录说明.json、index_path、format/路径字段保留兼容，不被新显示格式反向改变。备选为生成另一个 .md 后复制路径，但粘贴结果仍只有路径且依赖文件可达性，较难满足新语义，不推荐。正文语义交裁决明确，不需用户重批整份范围。
置顶切换 setWindowFlag 可能隐藏/重建原生窗口，需恢复 show/geometry 并重新应用本应用窗口标识；不能只存一个未生效 bool。序号/时间戳命名仅应用到新粘贴图片，不重命名已有素材。

## 凭据与 QtNetwork
DPAPI 使用当前用户范围 + CRYPTPROTECT_UI_FORBIDDEN，不设 LOCAL_MACHINE；后者会让本机其他用户可解密。[Microsoft DPAPI](https://learn.microsoft.com/en-us/windows/desktop/api/dpapi/nf-dpapi-cryptprotectdata)
Key 控件 Password；已有 Key 不必回填明文；空输入保持旧 Key与显式清除有不同语义。解密/写入失败保留旧密文，不回退明文、不静默覆盖。Key 不进入 state、备份、日志、异常文本、截图；Python 内存无法承诺完全擦除。
正式 Endpoint 仅 HTTPS，拒绝 userinfo/fragment/控制字符；本地 mock HTTP 仅构造器显式测试许可。带 Bearer 请求显式 ManualRedirectPolicy，3xx 失败，不跨 host 转发；不 ignoreSslErrors。setTransferTimeout 是闲置超时，另加整体 QTimer；abort + 单终态门闩 + deleteLater。[Qt Request](https://doc.qt.io/qt-6/qnetworkrequest.html)、[Qt Reply](https://doc.qt.io/qt-6/qnetworkreply.html)
readyRead 累计时限流，不能 readAll 后才检查大小；图像解码前限制像素/分配并验真实格式。日志只留本地请求 ID/HTTP 状态/已知类别；现 app 通用 excepthook 会记异常文本，网络层必须转译服务端原始错误，防 Key/提示词/dataURL 反射泄漏。

## 无生成检测与模型适配
检测只 GET 同 origin/API 根派生的 /models，默认 https://ark.cn-beijing.volces.com/api/v3/models，Bearer 无生成体。禁止 POST generations、空提示“测试图”、失败后降级付费请求。200 且列表结构有效才称鉴权可达；401 Key、403 权限、404/405 不支持检测，TLS/DNS/超时为失败；不能保证模型开通/余额/出图。[官方 Models API](https://docs.volcengine.com/docs/ark/models-api?lang=en)
官方本轮教程确认 doubao-seedream-4-0-20260415 是 ...-260415 别名；4.0 最多14参考，支持 data:image/格式;base64。保留批准默认值，不改回旧250828。[图片教程](https://docs.volcengine.com/docs/ark/image-generation-tutorial?lang=zh&redirect=1)
推荐 response_format=b64_json，4.0 显式 sequential_image_generation=disabled；其他模型按能力决定字段，禁止全模型套4.0参数。尺寸由主图实际比例缩放进该模型合法像素区间；未知模型/Endpoint ID 保守校验或明确拒绝不支持约束，不付费试错/偷偷换模型。精修模型空则回退默认模型。[生成 API](https://docs.volcengine.com/docs/ark/image-generation-api?lang=zh&redirect=1)
200 内嵌 error、空/多图 data、坏 Base64、过大图均失败。若兼容 url 返回，下载用独立无 Authorization GET，HTTPS/重定向/大小受控。高清增强是提示风格，不承诺无损超分。取消只停止本地等待，不能保证服务端未计费；不自动重试。

## 预览焦点与目标竞态
上下文 {session_id, storage_epoch, category_id, page_id, media_id, source_sha256}；主/额外参考读为有界已验 bytes，参考槽与结果尚未保存时不进入素材库。请求发出冻结模式/模型/提示/比例/参考；关闭预览立即使 session 失效并 abort，不占本地 _job、不阻塞关闭。
预览 scoped eventFilter 处理 ShortcutOverride/KeyPress Paste：图片 MIME/本地图片URL只到参考槽并消费；纯文字在文本控件原样粘贴。主窗 paste_media/keyPress/drop 及 CardEditor MIME 再加活动 Modal 防线，禁止绕过新增底层卡片；无效参考不能 fallback 到画板。不用永久全局 Ctrl+V shortcut。
保存时按 ID 重查捕获页/卡片，绝不 current_page 或旧引用；切页不改保存目标。删页/删源、源 SHA 变化、恢复 epoch 变化拒绝 stale 覆盖；CAS 在 Storage 做最后检查。存新图/添加新 UUID，失败不标已保存，成功防双击重复。按住对比 release/失焦/离开恢复结果，窄屏面板不撑出屏。

## 数据安全与并发
覆盖：仅保留旧 blob 不等于备份，清理会误删。推荐 asset_history 表记录旧 hash/size、原卡片元数据、时间/原因，与替换引用同一 SQL 事务提交；新 blob 先验写，history/commit/CAS失败全部保旧，提交后才更新内存。旧 history 引用受清理保护，重启仍可定位；无需加历史 UI。锁内不得再递归调用非重入 save。
输出真实格式更新 name/ext/type/size，保留原ID/title/created。完整备份必须含当前 state+live 字节；建议版本化扩展以含覆盖历史并兼容v1。若裁决仅本机保留历史，交接明确完整包不含历史，不能混称保证；任意版本不含 Key/settings/log/cache。
非空恢复保留 import_package 空库契约，新增 prepare_restore/restore_package 复用严格校验。顺序：隔离暂存校验→自定义替换确认→flush/捕获 revision→维护屏障→写并校验恢复前完整备份→发布 blob→单事务替换 state/live记录→revision递增→刷新UI/一次新同步。取消/坏包/备份失败/commit失败不改旧库/绑定/镜像。
不信包内 native_revision；默认保留当前绑定，不嫁接外部 rootId。恢复前备份使用受限 recovery 内部 helper，不能随意解除公开 export_backup 禁写 data-dir 的保护；不递归打包 recovery。提交后失效旧预览 epoch，清旧 _after_sync/_sync_again，维护期间 finished 不自动启动旧 sync。
清理只处理本应用 assets/staging/open-cache，绝不遍历用户绑定总目录；有效集合=live state记录+history/恢复引用，不能直接 SELECT assets 全行（当前有失效行）。仅删除确属 assets/前2位/64hex.bin 的未引用普通文件；未知命名/目录、多硬链接、软链接/reparse点跳过。父链 _no_links + resolved归属检查，禁止整体 rmtree；当前会话打开的物化文件保留。
单拿 save/sync 锁不够：export/describe/materialize 在 snapshot 后仍读旧 blob。建议加 asset_read RLock，导出/描述/物化/有界读取从 snapshot 到消费结束持有；维护/close 固定 save→sync→asset_read→folder→state 顺序；纯读者仅 asset_read→state，不反取 save/sync。正常 save 和慢 sync 保持原并发，避免全面串行阻塞。
UI 维护状态机先 pending 阻止新调度，等待现 Job 完成后冻结可编辑区，停 save/sync timers，再后台执行维护；不可 UI 线程拿锁等大复制。确认后的清理重新核 revision/引用/文件身份，不能照旧预览列表 unlink；存储锁不可仅用按钮disabled替代。

## 已有原生增量更新
当前 install-native.py 一次性切换器要求旧迁移 description，用户编辑后自然不再匹配；不能重迁移/覆盖库，也不能去掉校验继续伪装旧切换。
新增 --update-native/独立函数：验证本应用已安装归属、data/程序分离，同 QLockFile 拒绝运行中；sibling staging复制/哈希/编译，隔离data运行staged smoke；完整旧程序目录备份后原子切换。只换程序，不重导入、不读profile、不改绑定、不要求旧迁移description，默认不改快捷方式/协议；启动前失败回滚程序，启动后不覆盖用户新数据。
validate_source 虽自动收新 .py，REQUIRED仍需补新模块，图标检查扩展到新UI文件；依赖补 QtNetwork/SSL/win32crypt。合成安装副本演练缺模块/哈希错/占用/锁/切换失败回滚。验收前只交功能分支及隔离入口，不执行真实更新、不关闭正式窗口、不merge/push。

## 最小验收与未知项
1. 离屏Qt 1920/1280/850/540×460，三分区/三顶部操作/面板收起/Tab/Esc/遮罩；置顶、命名、格式重启保持；旧分类/页/文图视频文档/目录操作回归。
2. 合成独特Key实际DPAPI往返，密文坏/写失败保旧；ZIP/日志/状态/截图无明文；QtNetwork真实本地mock捕获仅GET检测，无生成POST；401/403/404/3xx/TLS/超时/取消晚到/大小/坏JSON与图像。
3. QTest向预览及prompt真实发Ctrl+V：图片只进参考槽、底层媒体数/revision不变，纯文本仍可粘贴；生成未保存不改库；两模式、对比、默认保存、切页/删页/换源/恢复竞态、防重复。
4. 覆盖 blob/history/commit 各注错，旧state/hash/revision不变；成功备份经重启+清理仍在。非空A→B恢复含取消/损坏/备份失败/commit失败，旧绑定/镜像保留，恢复前包完整。
5. barrier暂停save/sync旧快照/export/物化再发清理/恢复，验证无死锁、live/history字节齐全、未知/链接目标/在用cache不删；既有native存储/安装测试按适用范围重跑。
6. 合成“迁移后已有新编辑”的原生安装增量更新，快捷方式/数据不变，新模块完整，故障回滚旧程序。
未知：真实账号Key/权限/余额/生成效果/计费取消行为、桌面置顶与任务栏视觉，以及所有未来实现行为，均未验证。Models部分页面直接打开失败，官方索引可见其GET/Bearer定义；自定义网关/未知模型能力需保守处理。代码回滚不能用旧库覆盖新编辑，先导出当前草稿。
