# 草稿箱原生独立测试报告

日期：2026-12-08。角色：L3 独立测试，未参与实现，仅新增 `tests/native/independent_*` 和本报告。当前增量结论：**本角色范围内的隔离测试通过；首轮图标缺失、增量首次显示布局及销毁异常已修复复验，关闭超时已确认是测试等待方式导致的假阳性。可以进入真实迁移准备及完整导出，但真实数据、持续冻结和正式入口切换仍须逐项核对，不能把隔离演练当成生产切换。**

## 最终增量复验（14:40）

| 范围 | 实际结果与证据 |
| --- | --- |
| 正式 UI、路径、持久化、完整安装/回滚 | `independent_acceptance.py` 12 项全部通过，`tests/native/independent-run-20261208-143427/result.json`。当前分类/当前页路径复制、文字/分类/页操作、媒体改名预览删除、540/700窄屏和隐藏滚动均回归。使用释放 GIL 的 `time.sleep` 等待，并显式处理 `DeferredDelete`；未扩大原关闭超时界限。 |
| 完整源安装图标 | 真实 `src/native` 隔离安装，11 SVG 均存在；逐文件 SHA-256 相同，Qt 24×24 渲染与源逐像素相同，含非透明像素；安装 UI 截图实际查看；正式安装目录 `app.pyw --smoke-test` 返回0；三隔离入口与回滚新编辑保留通过。 |
| 实际 QApplication.exec 关闭重开 | `tests/native/independent-incremental-20261208-143322/result.json`。未修改 `app.pyw`，6 媒体、9 页、绑定目录合成库，连续两次实际入口启动并正常退出0，完整进程耗时8.586s、8.226s；重开 state、binding、哈希和镜像媒体均一致。此为整进程耗时，不是独立 close 延迟。 |
| 导入与编辑互斥 | 同目录3项通过：空库导入期间实际控件禁输入、save timer停止、`save_now`拒绝陈旧state、close等待作业结束，完成只采库中提交state且重开保留；已有未保存草稿拒绝导入。设置菜单只有保存目录、导出备份、导出说明文档。文件选择器返回值和导入延迟为受控测试替代，不代表系统文件选择器实测。 |
| 迁移安全回归 | 本角色实际重跑 `python -X utf8 -m pytest tests/native/test_legacy_export.py -q`，34项通过，78.61s，记录 `tests/native/independent-migration-regression.json`。覆盖当前句柄身份凭据/同名副本拒绝、未证明安全未绑定、导出后持续只读冻结及token/包/HTML凭据绑定、原下载anchor一次默认动作和UI冻结。此套使用合成JS闭包/浏览器API替代，不能单独证明实际浏览器下载。 |
| 首次显示、分类Esc及退出清洁 | `tests/native/independent-initial-layout-20261208-143821/result.json`：真实 `QApplication.exec` 首次show后500ms，**抓图前未人为reflow**。空/填1280卡宽115，填1920卡宽195；700文字231/素材150、540文字334/素材161，全部横滚0、无横溢出；分类行内编辑Esc保持原名。5场景通过，全部截图已实际查看，进程退出0，stderr为0字节。标准输出/错误保留于 `independent-initial-layout-last-stdout.txt` 和 `independent-initial-layout-last-stderr.txt`。 |
| 首次启动屏幕适配及历史尺寸恢复 | `tests/native/independent-screen-fit-20261208-144038/result.json`：实际非smoke `app.pyw`＋`QApplication.exec`，offscreen原生可用屏800×800，无历史window.ini首次窗口776×752、frame(12,24,780,756)完整落在屏内；第二次存在历史geometry时仍恢复776×752。两个进程均退出0、stderr0，首次截图已实际查看。仅将`configure_window`替代为空操作，避免offscreen假HWND触及系统；此项不验证真实任务栏属性或用户桌面。 |

本轮完整业务回归先在UI `85e9aab...` 上通过；随后首次显示和生命周期小修在最终UI `EDC009...` 上独立验证了受影响的5场景与分类Esc；最后app首次屏幕适配在`97057d...`上验证无历史/有历史两个实际入口进程。各版本证据保留，没有把后来的通过覆盖旧失败记录。

主控另行完成的实际隔离浏览器导出下载→`migrate-native.py`导入→正式app重开，证据 `tests/native/browser-e2e-20261208/report/report.json`、`reopen.json`。本角色核对这两份产物：1分类、2页、2文字、5媒体/303字节及state/media哈希一致，导入为verified；同时明确 `source.frozen=false`、`binding=null`、`cutover_ready=false`。因此它支持真实下载和原生恢复链路，**不支持生产冻结、绑定恢复或正式入口切换已通过**。

## 环境、输入及隔离边界

- 项目：`E:\AI-Workspace\Projects\草稿箱`，读取工作空间与项目规则、已确认开发计划、实施契约、原生裁决及软件开发的测试规范。
- 本机 Python 3.14 / Qt 6.12.0；所有 Qt 窗口均强制 `QT_QPA_PLATFORM=offscreen`，显式加载 `C:/Windows/Fonts/msyh.ttc`；素材为自行生成的 PNG、文字和已有合成 `tests/v5/sample.mp4`。
- 使用正式 `src/native` 代码与正式 Storage/UI/安装/回滚接口。安装测试使用完整源码，没有用空 `app.pyw` / `ui.py` 代替正式程序。仅“保存失败”故障点使用明确标注的异常注入。
- 全部数据、目录、快捷方式、协议替代 JSON、ZIP、截图和进程参数均位于 `tests/native` 隔离路径。未读写真实草稿、ChromeProfile、真实快捷方式、注册表、系统剪贴板，未打开 Explorer，未使用全局鼠标键盘或用户桌面。
- 路径复制仅使用 Qt offscreen 平台内部剪贴板；QtTest 点击和按键仅发送给离屏测试控件。中文 `setText` / 绘制不算中文输入法验收。

本轮脚本：`tests/native/independent_acceptance.py`、`tests/native/independent_resilience.py`。首轮证据目录：

- `tests/native/independent-run-20261208-140828/`：`result.json`、四尺寸截图、视频控制截图、完整源安装/回滚及迁移包证据。
- `tests/native/independent-resilience-20261208-141144/`：`result.json`、`scroll-bottom.png`、单实例两个真实入口进程证据。

## 首轮与增量失败轨迹及关闭状态

| 编号 | 严重性 | 实测问题 | 证据与影响 |
| --- | --- | --- | --- |
| NT-01 | 首轮暂判P1，现撤销产品缺陷 | 绑定目录、编辑和目录同步后，`NativeWindow.close()` 在测试中等12秒仍未隐藏。 | 首轮 JSON `close-and-reopen-persistence`保留。QtTest.qWait持续持GIL，Python QThread多次文件系统调用重争GIL导致镜像被测试等待拖慢；改为释放GIL且使用实际`QApplication.exec`，同一12秒界限内连续两次真实入口正常退出/重开通过；不是通过放宽超时关闭。 |
| NT-02 | 已修复关闭 | 完整源码安装漏掉全部11个SVG。 | 首轮缺失证据保留；最新完整源隔离安装11文件哈希/渲染像素/图标可见截图及启动/回滚均通过，见最终增量表。 |
| NT-03 | 已修复关闭 | 增量发现首次show时viewport尚未稳定，1280窗口空库和2文字6素材卡均64px，期望115px；显式reflow后才正确。 | `independent-initial-layout-20261208-143549/`保留500ms实际exec复现。主控增加viewport Resize和show/resize后的合并延迟布局；最终五种初始场景不强制reflow均正确。修复初版退出又出现已销毁QScrollArea的eventFilter异常，证据143716；缓存viewport并检查事件生命周期后最终143821 stderr0，分类Esc也通过。 |

NT-02 的安装目录随后按测试流程正常回滚，程序原件保留在该证据目录 `program/.native-rolledback-*`，入口备份及回滚报告在 `install-backup`。

首轮 `hidden-scroll-keeps-content-accessible` 失败属于测试断言过严：`QTextEdit` 最后光标可见时滚动值为 2471、最大为 2475，保留 4px 余量。已更正为“光标到正文末尾且位于视口内”，独立补测通过；此项**不计产品缺陷**。原始失败记录保留以便追溯。

## 已执行及通过

| 验收链路 | 实测结果 |
| --- | --- |
| 1280×820、1920×1080 桌面布局 | 两张文字与六张素材首排同一 y，分别全部 115px / 195px 等宽；横滚最大值为 0，工具栏与卡片不横向溢出。 |
| 700×740、540×740 窄屏 | 实际窗口分别为 700 / 540px，未被最小宽度撑大；文字/素材降列，工具栏换行，横滚最大值为 0。已实际查看四张截图，中文可读。 |
| 隐藏滚动条、内容完整可达 | 160 行正文以 CtrlEnd 到末尾，最后光标在 253px 视口内；540px 窗口中九张文档与末尾粘贴卡可滚至底部，滚动值/最大值 951/951，末尾卡 y=392、高144，小于视口560。已实际查看 `scroll-bottom.png`。 |
| 新增“复制文件夹路径” | 点击实际按钮，先复制分类一第1页，切到第2页得到不同绝对目录，再切分类二得到该分类当前页目录；每个目录存在，等于 Storage 当前分类/页结果。“打开文件夹”测试模式返回相同目录，未启动 Explorer。 |
| 文字、分类、页 | QtTest 文字输入后实际持久化；新分类 Modal 新建成功，分类行内改名成功；页面新增、删除取消/确认成功；分类删除 Esc 取消、确认成功。 |
| 素材改名、图片、删除 | 改名提交到 state；图片预览打开并由遮罩关闭；素材删除取消保持数量，确认后数量减少并持久化。 |
| 视频预览控制 | 正式 QMediaPlayer/QVideoWidget 预览实际收到 400×300 视频帧；时长1000ms，暂停状态和 seek 到500ms通过，Esc关闭。离屏抓图的 QVideoWidget 区域为白色，因此仅判解码与控制通过，**视频画面视觉呈现未验证**。 |
| Storage 完整迁移往返 | 正式 export_backup→import_package→关闭后重开；完整 state、分类/页选择、原卡片 ID/created、卡片空行与边界、视频原字节一致；源 ZIP SHA-256 不变。重复文字 ID 包拒绝，空库上一版本未变、staging清空。 |
| 保存失败恢复 | 在 Storage.save 注入 OSError，界面提示失败，上一已提交 state/revision 不变；关闭被阻止且窗口保留；恢复保存后重开内容一致。此为故障注入测试，不是实际磁盘损坏。 |
| 绑定目录离线恢复 | 真实重命名隔离目录使其离线，sync失败；本地编辑可提交，重开绑定/正文均保留；原目录恢复后sync成功，新文字写入镜像。 |
| 实际入口单实例 | 两个进程实际运行未修改 `app.pyw`，同一隔离 data_dir；第一窗口存活时第二入口返回0并激活已有实例，第二输出文件不存在，未走第二窗口构建；两个进程均正常退出0。预加载第二进程导入仅为在200ms smoke生命周期内进入锁判断，没有替换锁、QApplication、计时器或入口代码。 |
| 完整源隔离安装可启动与入口属性 | 正式安装后实际运行安装目录 `app.pyw --smoke-test` 返回0，无 WebEngine/WebView 模块；三个隔离 `.lnk` 的 Target/Arguments/AppUserModelID核对成功。资产缺失 NT-02 使本项整体仍为失败。 |
| 安装后编辑再回滚 | 原生库新增编辑后正式 rollback；三隔离快捷方式逐字节恢复，原生编辑保留，完整新版 ZIP 备份存在，旧HTML仍只读，避免旧状态回写。 |

补测运行时源文件 SHA-256（当前开发仍可能继续修改，后续增量复验须重新记录）：

| 文件 | SHA-256 |
| --- | --- |
| src/native/ui.py | 9F2C172118D1D776EF6887E8C82B8339F9C23731331C6771B344765526A374F3 |
| src/native/app.pyw | FE89E784ABE27589F055616DA29C6A499AC1E237865757710B6169C768684039 |
| src/native/storage.py | CE3BF4497BB2F15ED9A42F3CB8D104C71C673F19EFA27767B99B2198E85DED7F |
| build/install-native.py | 9839516F0334E21357BC0F49BB55760F7675D77D4D937DC4CE25E0A0AA93DBF9 |

## 未执行与边界

- 本角色没有亲自操作实际旧应用浏览器导出；主控的实际隔离IndexedDB下载/导入产物已核对，边界如最终增量表。真实用户数据的最新完整导出与无损核验尚未执行。
- 未执行真实入口切换、真实系统任务栏点击/分组/第二图标观察、中文输入法、可见 Explorer、原生文件选择器及实际桌面视频渲染。读取隔离 `.lnk` / AppID 或离屏截图不能替代这些体验。
- 未覆盖所有编码、音频听感、大型真实媒体、真实磁盘断电、真实ACL不可写。离线测试使用隔离目录重命名；保存故障使用明确注入。
- 本报告范围内已无待关闭产品失败。上述未验证项目不得因隔离测试全过而写为通过。

## 进入真实迁移与切换的条件

1. 同版本独立代码复审完成；按已有授权开始本应用的真实完整导出与核对，保留原HTML、ChromeProfile、旧入口及回滚数据。不得使用旧目录快照代替最新包。
2. 从旧应用自己的最新state/媒体导出；正常关闭其可写窗口，导出后保持旧入口持续只读，核对当前HTML、原件备份、完整包SHA-256和同token冻结凭据，防止导出后旧版再产生未迁移编辑。
3. 原生暂存完整导入并核对分类/页/卡片ID、顺序、created、当前选择及每项媒体大小/哈希；全部通过前，不启用真实目录同步或切换入口。
4. 目录绑定必须由当前句柄的本次凭据与明确路径证明；缺证明时完整导入但保持未绑定，不能按同名目录/旧缓存猜测。绑定确认后才允许真实镜像写入。
5. 安装和切换继续执行依赖、同库互斥、导入描述、持续冻结和三个入口备份的正式检查。任何失败保留只读旧入口及完整新数据，按回滚流程恢复。
6. 用户不接管桌面的边界仍适用：任务栏点击/分组、中文输入法、可见Explorer及实际视频画面需要另行符合边界的验收；不能用本次离屏结果冒充这些体验。

最终增量版本 SHA-256：

| 文件 | SHA-256 |
| --- | --- |
| src/native/ui.py | EDC0094773592D2F38685C44303D4F92642230488E4AA77E73B466227EB961F6 |
| src/native/app.pyw | 97057DB1CB74165012D457CA7DF69ECDA5F68F70F927CC3A50FA4F40291404EE |
| src/native/migration.py | EC9A35F0837FE13E9BB655F7968BB1BC66A897C5DC5D6F691FA99C5BC74249D6 |
| src/native/legacy_export.js | 8F4A561764EAB68E5BD2865E635A0EC1CD8589936A5FF14A414041B1F0215CEA |
| build/install-native.py | 4C76912C5212198CC695C2E1843A8D481BF6E88FFA899141BAADBBF573F00C65 |
| build/rollback-native.py | 3F1F2DFD68B8C9B78AEADE5254604DA3EFD422DB0547EB4ED25EAE1C273A996A |
