独立分析 B 建议采用 **PySide6 QtWidgets 原生界面＋QtMultimedia，使用现有 pythonw.exe 启动**。保留现有布局和业务，不再承载 HTML。但**现有磁盘清单只能恢复最近一次同步的业务内容，不能证明完整无损迁移**；迁移核对完成前不能让新版自动回写真实绑定目录。

1. 基线与已验证事实

- 已读取工作空间、项目规则及软件开发技能、分析角色和个人偏好。
- `src/index.html` SHA-256：`0E3BFBC692C4FAE9AD5B5F17BE7D8937A9570CDAA70B007E13AA80FB9BF3B364`。
- 本机指定 Python 下实际导入成功：PySide6 / Qt **6.12.0**、QtWidgets、QtMultimedia；QtMultimediaWidgets、QSaveFile、QLockFile 可用。没有启动 GUI。
- 桌面、开始菜单、已固定任务栏三个现有快捷方式均指向 Chrome；任务栏快捷方式参数与另两处不同。
- 仅读取真实目录的管理清单及文件存在性、大小：`draftbox-files-v1`，`updatedAt=2026-12-07T02:21:37.190Z`，11 个托管文件全部存在，包括3个文字文件、7个媒体文件和目录说明。未读取文字文件或媒体正文。
- 项目无 Git 仓库，`docs/development-plan.md` 不存在；实施前须由主控固化本次迁移基线。

2. 实现方案比较

| 方案 | 用户目标适配 | 代价与判断 |
|---|---|---|
| QtWidgets＋QtMultimedia | 真正不使用浏览器，直接读写本地文件 | 推荐；需重新实现控件和交互，并做截图比对 |
| QtWebEngine＋本地桥接 | 可最大程度保留 HTML，不需要安装 Chrome | 仍基于 Chromium，难以兑现用户对“原生”的严格理解；还需重做存储桥接和迁移。[Qt 官方说明](https://doc.qt.io/qt-6.8/qtwebengine-overview.html) |
| Tkinter | 不使用浏览器，依赖少 | 视频和现有界面还原成本更高，已具备 Qt 时没有优势 |
| 再造 WebView2 EXE / 改安全设置 | 不适用 | 已被项目规则明确禁止 |

原生层建议保留现有数据模型，以本机 SQLite 保存完整 state 和媒体，事务提交后再异步镜像到绑定目录。程序与数据分离；配置保存绑定路径和 rootId，目录离线时保留绑定并显示错误，不自动清空或改选。

打开当前页面目录直接调用 `os.startfile` 或 `QDesktopServices.openUrl(QUrl.fromLocalFile(...))`，没有外部协议确认，也无需 PowerShell/cmd。Qt 官方支持本地文件 URL 交给系统相应应用打开。[Qt 文档](https://doc.qt.io/QT-6/qdesktopservices.html)

3. 磁盘迁移完整性

源码证据：

- [index.html:213](E:/AI-Workspace/Projects/草稿箱/src/index.html:213)：IndexedDB 分别保存 `kv/state`、目录句柄、`absoluteRoot` 和以媒体 ID 为键的 Blob。
- [index.html:338](E:/AI-Workspace/Projects/草稿箱/src/index.html:338)：`目录说明.json` 保存分类、页面顺序、逐卡文字内容及媒体名称、类型、大小和路径。
- [index.html:339](E:/AI-Workspace/Projects/草稿箱/src/index.html:339)：磁盘输出**丢弃原分类、页面、卡片 ID、created、当前分类及每分类当前页**。
- [index.html:327](E:/AI-Workspace/Projects/草稿箱/src/index.html:327)：当前“导出备份”也使用 `diskSnapshot('')`，因此现有 ZIP 同样不是完整 state 导出。
- [index.html:351](E:/AI-Workspace/Projects/草稿箱/src/index.html:351)：先写合并管理清单，再删旧文件、写新文件，最后更新清单；同步中断时可能出现不同批次的文件，清单没有内容哈希或明确提交状态。

因此：

- **仅 `草稿箱目录.json` 不足恢复内容**，它只有路径列表。
- `目录说明.json` 配合全部媒体可恢复已同步的文字卡边界、素材和业务顺序；不能按 `文字.txt` 中空行分卡，用户文字本身可能含空行。
- 无法从磁盘证明 IndexedDB 没有未同步新增、编辑、删除或未导出的媒体。
- `available:false` 或文件缺失必须明确保留缺失状态并中止“完整迁移”结论，不能静默跳过。
- 当前单个缓存 rootId 是定位线索，不能单独证明它仍是旧应用当前绑定目录。

建议提供专门的“一次迁移包”：原应用内部导出**完整 state＋媒体 ID 对照＋原始二进制＋大小/哈希**，绑定信息使用已核对的本地路径恢复。由应用自身读取自己的 IndexedDB，不直接解析或复制 Chrome profile。若当前边界下不能取得这份包，只能标注“导入最近同步版本”，保留旧入口，不能宣称无损完成。

4. 切换与回滚要求

- 新程序先安装到独立子目录，新数据使用独立 `Native` 数据目录；旧 HTML URL、ChromeProfile、原桥接和真实文件都保留。
- 导入先进入暂存区，验证后事务提交；导入阶段禁止在原绑定目录删文件或同步空 state。
- 保留原三个 `.lnk` 的完整副本和属性。新快捷方式直接指向明确的 `pythonw.exe` 与 `.pyw`，不能经 `.bat`、cmd 或 PowerShell。
- 创建窗口前设置固定 AppUserModelID，快捷方式使用相同 ID、原图标及明确重启命令；否则 Python 宿主可能出现分组或重启入口错误。微软明确要求宿主型应用使用相应 AppID 属性管理任务栏身份。[微软文档](https://learn.microsoft.com/en-us/windows/desktop/properties/props-system-appusermodel-id)
- 安装器先做依赖与原生程序自检，再切换入口；任一步失败恢复快捷方式。不能重启 Explorer 或强杀其他 Chrome。
- 回滚应用入口不等于回滚新数据：新版开始写入后，旧 IndexedDB 不会自动获得新版编辑。回滚时须先保存新版备份，避免旧应用把旧 state 同步覆盖新目录。

5. 最小验证与关键未知

必须使用隔离目录和合成数据：

- Qt 离屏渲染及控件事件测试，截图核对 ≥1150px 的 2＋6 等宽、窄屏降列、无侧栏品牌、隐藏滚动条且滚轮/键盘仍可访问。
- 文字输入、中文输入法、分类/页面增删改、媒体粘贴/拖放/替换/重命名、原格式导出和删除确认。
- 导入完整度校验，以及缺文件、大小错误、路径穿越、大小写碰撞、损坏清单、未知文件不覆盖。
- 保存后重启、目录暂时不可用后恢复、并发双开、写入中断；不得丢失最后已提交 state。
- Qt 视频实际解码、播放与暂停需要使用测试 MP4 验证；“模块能导入”不证明格式可播放。Qt 官方也要求在目标平台验证媒体后端及编解码能力。[Qt Multimedia 文档](https://doc.qt.io/qtforpython-6/PySide6/QtMultimedia/index.html)
- 检查启动进程树不含 Chrome/WebView/控制台，以及三个快捷方式与任务栏 AppID。任务栏实际点击和 Explorer 可见结果若未执行，应如实保留为验收缺口。

本轮没有修改正式代码、安装入口或真实草稿。一次项目级 `rg` 范围过宽，匹配到了 `tests/evidence` 下旧测试浏览器 profile 的扩展源码；未读取真实 `%LOCALAPPDATA%\DraftBoxDesktop\ChromeProfile`，未修改任何 profile，后续查询已限制为明确源码路径。
