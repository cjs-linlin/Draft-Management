独立分析 A 完成。建议使用现有 **pythonw + PySide6 QtWidgets** 重建当前界面，直接读写本地文件；先完成隔离原生样机及迁移器验证，再切换正式入口。当前证据不能支持“仅凭绑定目录完成最新数据的无损迁移”。

**已核实的基线**

- 已读取工作空间、项目规则、软件开发技能、多 Agent 手册与开发/UI 偏好。未写正式文件、未读浏览器 profile、未读真实草稿正文或素材、未操作桌面。
- [index.html](E:/AI-Workspace/Projects/草稿箱/src/index.html) SHA256：`0E3BFBC692C4FAE9AD5B5F17BE7D8937A9570CDAA70B007E13AA80FB9BF3B364`。项目无 Git 仓库，`docs/development-plan.md` 不存在。
- 本轮实际解释器为 **Python 3.14.2**，与输入中的 3.14.0 有差异；路径相同。PySide6/Qt 6.12.0、QtWidgets、QtMultimedia、QtMultimediaWidgets、QtSvg 均可导入，`pythonw.exe` 存在。
- 桌面、开始菜单、任务栏三个快捷方式仍启动 Chrome。任务栏固定项带 Chrome 专属 AppUserModelID，不能只改 TargetPath 就宣称任务栏迁移完成。
- 绑定目录管理清单合法：`draftbox-files-v1`，rootId 与缓存一致；11 个登记文件全部存在，含3个文字文件、7个素材文件及 `目录说明.json`。只检查了名称、大小、存在性及时间，没有读取其内容。

**方案比较**

| 方案 | 适配程度与代价 |
|---|---|
| **PySide6 QtWidgets，推荐** | 无 Chrome、WebView2 或浏览器权限；已有依赖即可运行。需重写视图与事件，但业务规模可控，能实现当前2＋6等宽布局、隐藏滚动条及自定义弹窗。 |
| PySide6 Qt Quick/QML | 同样可实现原生交互，视觉细节较灵活；新增 QML 与 Python 跨层维护，本项目收益不足。 |
| Tkinter | 可用现有 Python；复刻当前样式、缩略图和视频预览的成本更高。 |
| QtWebEngine、Electron、Tauri | 更容易复用 HTML，但仍以浏览器引擎承载，不适合作为本次“原生、不依赖浏览器”的默认解释。 |
| C#/WPF/WinUI 新 EXE | 可做原生，但增加构建与分发条件，并重新面对未签名程序拦截；不推荐，也不应复造已被拦截的 WebView2 EXE。 |

Qt 官方提供 [Widgets](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/index.html) 和[媒体播放器、视频控件](https://doc.qt.io/qt-6/qtmultimedia-index.html)能力；导入成功仍不能代替目标机器上的视频解码实测。

**磁盘清单的迁移边界**

代码证据：

- [index.html:213](E:/AI-Workspace/Projects/草稿箱/src/index.html:213)：IndexedDB 的 `kv/state` 与 `media` 是当前主数据。
- [index.html:217](E:/AI-Workspace/Projects/草稿箱/src/index.html:217)：本地保存与目录同步分开执行。
- [index.html:339](E:/AI-Workspace/Projects/草稿箱/src/index.html:339)：`目录说明.json` 保留分类/页面顺序、逐卡文字内容、素材名称、类型、大小及相对路径。
- [index.html:364](E:/AI-Workspace/Projects/草稿箱/src/index.html:364)：目录同步延迟700ms；授权失效、关闭或写入失败可使目录落后。
- [index.html:351](E:/AI-Workspace/Projects/草稿箱/src/index.html:351)：同步期间先写路径并集日志；清单没有事务完成标志、数据修订号或校验和。

因此：

1. **`草稿箱目录.json` 本身不足以恢复草稿。** 它只有管理路径、rootId、时间。
2. 配合 `目录说明.json` 和素材文件，可恢复**最后成功同步的业务内容**，但原分类/页面/卡片 ID、创建时间、当前分类与当前页丢失。
3. `文字.txt` 将多张卡片用空行连接，不能用它可靠恢复卡片边界；必须优先使用 index 的 `text_cards`。
4. `available:false` 的素材没有导出字节，不能补造；中途失败也可能留下旧 index 与部分新文件。
5. 当前清单所有文件存在，只能证明文件齐备，**无法证明与 IndexedDB 最新状态一致**。本轮没有、也不能进行该比较。

建议定义版本化迁移包，包含完整 `state`、每个素材的原ID/大小/校验和、二进制文件以及完成标记。若严格禁止任何浏览器数据读取，则只能交付“最后同步目录恢复”，并保留旧入口待补迁移；不能称为无损完成。通过旧应用正常导出的方案仍需要主控先核对用户数据授权，本轮未执行。

**推荐实现边界**

- 程序用 `pythonw.exe` 直接启动 `.pyw`，不经 cmd/PowerShell，不新增自编 EXE。
- 本地主数据与程序分离；建议 SQLite 保存完整状态及素材引用，素材先完整落盘、再提交数据库。设置持久记录绑定绝对路径和 rootId，启动时校验；目录离线或 ACL 变化时保留绑定并报错，不自动重选。
- 保持既有磁盘输出格式，新增原生内部状态不得混入现有受管路径。
- 导入先写独立暂存目录，验证路径归属、缺失文件、大小和哈希，全部通过后提交；首次导入及失败期间不向真实绑定目录自动同步。
- 原生打开当前页直接调用系统文件夹打开接口，不再走 `draftbox-folder` 协议。[QDesktopServices](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QDesktopServices.html) 支持本地文件 URL；也可用 ShellExecuteW。路径必须由当前分类/页生成并校验归属。
- 保留分类、页面增删、文字就地编辑、素材粘贴/拖入/上传、重命名、替换、预览、备份；不能只重建截图中的空壳。
- 原生与旧 Chrome 不得同时写同一管理目录。切换前正常关闭旧应用；仅原生单实例锁不足以阻止旧版并发覆盖。

**任务栏、安装与回滚**

- 固定程序路径、图标与稳定原生 AppUserModelID；运行进程与桌面/开始菜单/任务栏快捷方式必须使用一致 ID。[Microsoft 官方要求](https://learn.microsoft.com/en-us/windows/win32/shell/appids)也覆盖宿主进程场景。
- 安装先备份三个 `.lnk`、当前应用文件和本应用协议注册值，再更新入口；保留旧 HTML、原 URL、ChromeProfile 与旧协议。
- 任务栏的缓存分组、点击后是否出现第二图标、关闭后是否仍可启动，需要独立检查；后台修改快捷方式并不足以证明这些体验。
- 回滚程序可恢复旧快捷方式和文件；**新原生编辑不会自动回到旧 IndexedDB**。须保留原生数据和导出包，明确程序回滚与数据恢复的区别。
- 现成 Python/PySide 是本机依赖；本次能避免安装新依赖，不代表可直接分发到其他电脑。

**最小验证与关键未知**

1. 用隔离 fixture 测目录导入：多文字卡片含连续空行、空分类/空页、缺失素材、中文和特殊文件名、畸形/越界路径、部分同步清单；比较结构、原文件字节与哈希。
2. 用隔离数据实际启动原生窗口并截图：1280/1920宽首行2＋6等宽，窄屏降列，无侧栏品牌、无可见滚动条，滚轮/键盘仍有效。
3. 实测文字输入、粘贴、拖入、图片与MP4预览、重命名、替换、删除确认、Esc/遮罩关闭，以及退出重开保存。
4. 模拟目录不可写、磁盘满、写入中断、双实例和绑定目录暂时消失；失败不得覆盖已保存状态或清空绑定。
5. 验证打开当前页只解析/创建必要目录，不等待全量媒体；进程链无控制台宿主。实际 Explorer 与任务栏效果仍需可获授权的非接管验证，不能用 mock 代替。
6. 在隔离安装目录演练升级和回滚，检查旧 HTML/profile/真实目录均未改动。

当前最大未知是 **IndexedDB 是否存在尚未同步的新内容**；其次是 Qt 在本机实际媒体解码、精确界面还原及任务栏分组。技术迁移属于 L3，且缺少开发计划，应先把上述迁移与切换边界纳入可审查计划，再进入正式实现。
