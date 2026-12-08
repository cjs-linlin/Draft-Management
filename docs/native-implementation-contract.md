# 原生实施协作契约

日期2026-12-08。用户已确认并启动 docs/development-plan.md v1。L3双分析、独立裁决已完成；现在正式实现，完工后须独立审查与独立测试。

## 写入分工

- 主控：src/native/ui.py、app.pyw、Qt控件/媒体、集成、docs、最后切换与验证。
- 开发A：src/native/storage.py，tests/native/test_storage.py、test_migration.py；不写UI/安装。
- 开发B：src/native/migration.py、legacy_export.js，build/migrate-native.py，tests/native/test_legacy_export*；不写storage/UI/安装。
- 安装开发：src/native/windows_integration.py、build/install-native.py、build/rollback-native.py、tests/native/test_install*；不写storage/UI/迁移。
- 正式源码不删除，旧HTML不被原生UI取代；不读取用户真实草稿作开发测试。所有测试使用 tests/native 下隔离目录。

## 数据模型

保留HTML原state：version=1,activeCategory,categories[{id,name,activePage,pages[{id,text:[{id,text,created}],media:[{id,kind,name,title,ext,type,size,created}]}]}]。不得重建已有ID、丢卡边界或当前选择。新ID用uuid，created毫秒时间戳。kind=image/video/document。

## Storage接口（主控UI依赖）

`Storage(data_dir:Path)`，同步本地主数据提交，耗时镜像由UI工作线程调用；连接需支持串行加锁跨线程使用。

- `.state` 返回可修改内存state快照；`.revision` 整数；`.binding` 为None或{path,rootId}（path=用户选总目录，不含草稿箱文件）；`.data_dir`。
- `.save(state, additions:dict[str,Path|bytes]={})`：验证完整state和所有引用资产，素材完整落盘后SQLite事务提交，立即更新state/revision。只在UI调用，失败仍保留上个已提交版本；未引用旧素材暂保留，不能先删再提交。
- `.asset_path(id)->Path`；`.materialize_asset(card)->Path` 为OS打开提供正确扩展名的本应用缓存文件；`.close()`。
- `.bind(path, expected_root_id=None)`、`.unbind()`持久保存配置。已有非空管理目录而无明确匹配expected_root_id时不得用初始state覆盖，应拒绝并提示需要导入；磁盘离线不清绑定。
- `.sync()->dict`：后台镜像当前一致性快照，兼容原草稿箱文件/目录说明JSON/manifest输出，路径校验、身份/rootId、未知重名保护。串行同步；保存与同步不持有长时间同一锁阻塞UI。返回synced revision及结果；失败抛出异常，主数据不受影响。
- `.page_directory(category_id,page_id,create=True)->Path` 快路径，只确认绑定及当前页目录，不做全量同步；`.index_path()->Path`。
- `.export_backup(path:Path)` 完整原生迁移包ZIP，可恢复state及所有媒体；`.import_package(path:Path,binding_path=None,expected_root_id=None)` 事务导入空原生库，先校验完成才提交；返回统计及哈希报告。导入不向真实目录同步、不改源ZIP。
- `.describe()->dict` 返回不含正文的计数、媒体哈希等验收信息。

迁移包：ZIP manifest.json={format:'draftbox-migration-v1',state:<完整>,media:[{id,path:'assets/N.bin',size,sha256}],binding:{name,rootId?}}。媒体是原字节。允许更多可选元数据，读写契约以本格式为准。须拒绝ZIP重复项/越界、状态重复ID/引用失效、媒体遗漏/篡改、未登记条目及不合理容量，生产实现须流式处理。

## 迁移实现

旧应用自己的导出功能在原闭包中等saveChain，冻结编辑，读取完整state与media Map，调用已有ZIP实现输出新迁移包。不要解析ChromeProfile，不用浏览器调试协议/控制桌面。推荐一次性自动下载唯一token文件名到系统Downloads，本地控制器只认该文件并核验；若下载需要用户操作/保存对话框，明确停在该步，不绕过浏览器安全。失败保留旧入口。

`migration.py` 提供 `make_export_html(original_html, token)->str`、`make_retired_html(original_html)->str`：导出模式暂停旧版目录同步，读写旧IndexedDB仅由旧应用自身执行；退休模式只读防止切换后旧版再次写目录。

`build/migrate-native.py` 通过本应用ChromeProfile正常关闭/重开临时导出页，等待唯一迁移文件，不强杀、不给浏览器传降低保护参数。未成功完整导出前失败才恢复旧安装HTML；成功导出后持续保持含本次token的retired只读HTML，即使后续导入失败也不自动恢复可写入口，原文另存备份。输出 report.json、完整ZIP与冻结凭据，安装共享verify_frozen_export核验；仅当前完整导入及持续冻结均通过才cutover_ready=true。不直接读取ChromeProfile；用户草稿只随完整包由应用自身导入。

绑定不能以目录名/缓存候选猜测恢复。只有旧持久句柄权限已granted、在实际管理根写出本次rootId/token凭据且缓存物理路径也匹配才自动恢复；未知同名凭据文件不得覆盖。权限不足/证明不足则完整导入但保持未绑定，报告明确binding_restored=false；原生首次可由用户明确选择实际目标，后续持久记住。

## Windows/安装接口

`windows_integration.py` 提供 APP_ID='DraftBox.Native.Desktop', `set_app_id()`，`open_folder(path)` 使用os.startfile/ShellExecute，无shell字符串；快捷方式设置与读取需完整AppUserModelID属性支持。所有入口指向本机明确pythonw.exe与固定安装目录native/app.pyw，配原图标。

安装脚本先验证依赖、应用完整性、迁移报告和原生库；备份三快捷方式/HTML/协议状态，原子复制原生程序并设置对应AppID。不迁移或删除旧ChromeProfile，不启动Explorer或其他app，不重启Explorer。更新成功后可启动原生窗口，核验进程/窗口标题，无需接管输入。回滚恢复原快捷方式与HTML，先保留原生数据，不能让旧状态自动覆盖新版目录。

## 验收

用户2026-12-08追加：打开文件夹旁增加“复制文件夹路径”，必须复制当前分类当前页的绝对路径，剪贴板写入只由该按钮用户操作触发；测试用offscreen隔离剪贴板，不写用户真实剪贴板。

主控完成原生UI与功能；独立审查检查实现与迁移安全；独立测试实际运行合成数据端到端、离屏截图/交互、重开、保存故障、窄屏、媒体、迁移、入口安装回滚。真实切换最后做，不能把离屏或mock说成任务栏点击实测。
