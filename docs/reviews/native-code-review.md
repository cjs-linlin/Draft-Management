# 原生实现独立代码审查

日期：2026-12-08。任务：desktop-native-001，L3 独立代码审查。审查者未参与 `src/native` 和安装/迁移实现；此前仅参与路线裁决及合成 PoC。正式依据为已确认的 `docs/development-plan.md`，包括本轮追加的“复制文件夹路径”。

## 增量复审结论（当前）

**代码审查通过，可以进入已授权的受控真实迁移；正式安装仍须由生产运行结果通过冻结凭据、完整内容和运行互斥检查。** 原报告 R1–R5 均已关闭，首轮问题和失败轨迹保留在下文。此结论不代表真实草稿已迁移、正式入口已切换或任务栏体验已验收。

增量核验包括：重新读取修改及调用链；实际重跑原 UI 导入覆盖反例；明确选择已有目录的取消/接受；迁移命令持锁拒绝；旧导出/冻结/目录凭据回归；完整源隔离安装和实际图标绘制。全程仍未访问真实草稿/Profile、未操作用户桌面或真实入口。

| 原问题 | 修复与独立复验 | 当前状态 |
| --- | --- | --- |
| R1 名称/旧缓存猜绑定 | 仅 `queryPermission` 已为 granted 的实际目录句柄可写本次随机凭据；控制器必须匹配 token、rootId、凭据及明确路径。无证据完整导入但保持未绑定，并记录原因。实际原生界面选择已有合法目录后，取消保持未绑定，再点“使用此目录”才绑定；实际 path/rootId 与所选目录一致，未托管 `foreign.txt` 字节保留。 | 已关闭 |
| R2 导出后恢复可写 | 替换导出入口发生在关闭原窗口之前；成功导出持续 retired，失败前恢复原文，成功后下游失败仍冻结。控制器和安装器共享 `verify_frozen_export`，核对本次 token、ZIP、原文备份、退休页和冻结凭据哈希；入口变更前后重新检查。 | 已关闭 |
| R3 UI 陈旧状态覆盖导入 | 通过实际 `import_package()` API，模拟 `_ingest` 延迟 0.6 秒，预置 180ms 待保存定时器，50ms 时强行程序写旧 editor 并调用 `save_now`。导入期编辑器禁用、定时器停止、save 被拒绝。成功和中途 close 两条路径保留 `MIGRATED-CONTENT` 与原媒体字节、revision=1；模拟 ingest 失败为 revision=0、无半包；三条路径结束 UI state 与 Storage 相同、编辑恢复。生产菜单也已移除非基线导入入口。 | 已关闭 |
| R4 SVG 未安装 | 图标进入受控资源清单和逐文件哈希，SVG 禁止外链/脚本。独立重跑完整源隔离安装＋真实 pythonw `--verify-install`＋真实 NativeWindow 离屏绘制，11 个图标均有非透明像素；已实际查看安装后截图。 | 已关闭 |
| R5 参数/数据锁缺口 | 参数守卫覆盖分离参数、等号参数和默认目录；安装/回滚持有应用同一 QLockFile。增量曾再次复现迁移 CLI 未守锁并退回实现者；现 CLI 在 Storage、冻结或浏览器动作前取同一 `instance.lock`，报告写完才释放。原持锁反例现返回 failed，目标数据库未创建。 | 已关闭 |

### 本轮执行证据与范围

- 独立运行 `python -X utf8 -m pytest tests/native/test_legacy_export.py -q`：**34 passed**。随后实现者补充迁移 CLI 锁测试的完整 **37 passed** 是实现者记录；本角色另实际复验了相同持锁拒绝，不将开发者结果改称本角色执行。
- 独立运行安装专项 4 项：等号/默认参数、QLockFile 排斥安装与回滚、完整源安装与图标/启动、冻结凭据 gate，**4 passed**。本轮没有再次重复全套 COM 并行测试。既有开发者 16 项双轮及当前模板复测记录保留于 `tests/native/test_install_results.json`。
- 实际查看 `tests/native/test_install_artifacts/current-template/installed-ui.png`，11 图标像素结果在相邻 JSON。该截图拍摄早于首次显示重排修正，不能用它证明最新首屏布局；重排修正已阅码，独立测试角色另对首次显示 5 场景和分类 Esc 做实际 exec 增量验证。
- 已阅 `showEvent` / 顶层与 viewport Resize 合并 0ms reflow 的修改，及 `app.pyw` 首次无 geometry 时按屏幕可用区限高/居中。后者本角色只阅码，实际窗口边界由独立测试角色继续核验；已有 geometry 的恢复逻辑保留。
- 已独立读取主控生成的真实浏览器合成下载 ZIP、隔离数据库：完整 state 相同，5 份素材逐字节、大小、SHA-256 相同，状态哈希 `80464ef7cc85f2817ca933610090df2b41c98362264bba5bb7584bf5a24a45e6`；包 SHA-256 `a99f4f60e94439aab5433a683b4edccae4e1cddacd0ec3c2231829ff685145ee`。对应报告 `tests/native/browser-e2e-20261208/report/report.json` 的 `cutover_ready=false`，正确地不能批准生产切换。浏览器下载与实际 app 重开由主控执行，本角色没有再次操作浏览器。
- 原生重绑的早期手动 `processEvents` 同步等待探针曾超时，保留该轨迹，不据其声称同步通过。最终改用实际 QApplication.exec：取消/确认绑定成立，1.5 秒采样时同步线程仍在工作，之后正常关闭、Storage 关闭和进程退出 0。目录同步完整性仍结合存储及独立操作测试证据判断。

### 进入真实迁移与安装的条件

1. 使用下列已复审源码。生产迁移先取得同库锁，正常关闭本应用旧窗口，通过原应用自己的完整导出；遇到下载、权限或安全保护提示按实际边界处理，不代点确认、不改保护。
2. 核对生产完整 state、结构、卡片身份及媒体数量/大小/哈希；任何缺失或校验失败均不得切换。导出成功后保留退休页、原文备份、唯一 token 和冻结凭据，原应用保持只读。
3. 生产报告必须为 `status=verified` 且 `cutover_ready=true`，原生库描述与报告一致，安装器实时 `verify_frozen_export` 通过。合成包、只有完整导入而没有生产冻结的包，均不能作为入口切换依据。
4. 目录证据不足时不启用真实目录同步、不借旧缓存补绑定；允许原生用户通过已验证的选择/确认流程采用目录。未能恢复的绑定必须在交接中明确，不能称为“已自动记住原目录”。
5. 备份三个入口原字节、协议状态和旧程序；安装/回滚全程保持同库互斥，失败按已验证恢复路径处理，旧入口继续只读。新版编辑不会反写旧 IndexedDB。
6. 安装后检查真实进程链、窗口、数据重开、三入口属性。任务栏实际点击/分组、用户中文输入法和真实 Explorer 可见体验仍没有在本角色中执行；不得把代码审查通过写成这些体验均已验收。

### 增量通过版本

| 文件 | SHA-256 |
| --- | --- |
| `src/native/storage.py` | `CE3BF4497BB2F15ED9A42F3CB8D104C71C673F19EFA27767B99B2198E85DED7F` |
| `src/native/migration.py` | `EC9A35F0837FE13E9BB655F7968BB1BC66A897C5DC5D6F691FA99C5BC74249D6` |
| `src/native/legacy_export.js` | `8F4A561764EAB68E5BD2865E635A0EC1CD8589936A5FF14A414041B1F0215CEA` |
| `src/native/windows_integration.py` | `F2996BBE8B560A65211AB39038780FA63D9859C39A0793F6B9A3B0CED5FE0217` |
| `src/native/ui.py` | `EDC0094773592D2F38685C44303D4F92642230488E4AA77E73B466227EB961F6` |
| `src/native/app.pyw` | `97057DB1CB74165012D457CA7DF69ECDA5F68F70F927CC3A50FA4F40291404EE` |
| `build/migrate-native.py` | `94B5F256807E681E6DF2BE2086F82F922EB4036DF3005D17BD76116267652CF0` |
| `build/install-native.py` | `4C76912C5212198CC695C2E1843A8D481BF6E88FFA899141BAADBBF573F00C65` |
| `build/rollback-native.py` | `3F1F2DFD68B8C9B78AEADE5254604DA3EFD422DB0547EB4ED25EAE1C273A996A` |

## 首轮结论（历史轨迹）

**暂不通过，不能进行真实迁移或正式入口切换。** 首轮确认 3 项 P1 和 2 项 P2，已逐项交主控修复。报告记录发现时的实现；已收到修复安排，但未经本角色针对修复版本的增量复验，不能关闭问题。

本轮实际读取 `src/native` 全部 Python/JavaScript 实现及调用链、`build/migrate-native.py`、`install-native.py`、`rollback-native.py`、相关测试和当前规则。没有修改实现、操作用户桌面、读写真实草稿或 ChromeProfile。隔离验证只使用合成数据和临时目录；没有触发真实迁移、默认安装或默认回滚。

## 问题

### R1 · P1 · 绑定只有目录名，旧缓存可被误认作当前目录

- 位置：`src/native/legacy_export.js:161-162`；`build/migrate-native.py:72-113`。
- 证据：旧应用持久目录句柄只被导出为 `{name: folder.name}`。控制器随后按该名称遍历 `folder-roots.json`，只要缓存中有唯一同名路径且其管理清单匹配缓存 rootId，便返回绑定。源句柄的 rootId 或本次身份凭据未进入比对。
- 可触发情形：用户后来选择另一处同名保存总目录，但还没有执行打开/复制操作来刷新本机路径缓存。导出来源为新目录的句柄，控制器却会接受旧缓存目录。目录副本也不能凭同名或相同 rootId 排除。完整 state / 媒体哈希一致不能证明绑定位置正确。
- 影响：导入内容正确但绑定错误，启用原生自动同步后可能改写错误目录内的托管文件，违反“目录副本不可误命中”。
- 复审条件：从旧应用实际句柄取得可核验的目录身份/本次凭据，并与明确本机路径核对。若当前授权或机制不足，允许完整导入内容但保持未绑定，由原生用户明确选择并核对；不能把目录名加旧缓存包装为已确认绑定。
- 状态：主控已安排迁移实现者修复；待增量复审。

### R2 · P1 · 导出完成到安装之间，旧版重新可写

- 位置：`build/migrate-native.py:392-405`、`temporary_export_html():260-317`；`build/install-native.py:215-233,316-322`。
- 证据链：完成导出并关闭导出窗口后，离开 `temporary_export_html` 会恢复原可写 HTML；只有后续独立安装命令才生成 retired HTML。安装只比较迁移包与原生库，并检查此刻无相关进程，不再检查旧 IndexedDB 是否产生新修订。
- 复现顺序：成功导出 → 原 HTML 恢复 → 用户重开旧版新增/修改并正常关闭 → 安装。进程检查和原生/包哈希仍可通过，但新修改不在包中。
- 影响：遗漏最新旧版编辑仍宣称“完整迁移”，仅检查安装时没有进程不足以建立唯一写者。
- 复审条件：成功完整导出后持续保持旧入口只读，直至安装或明确恢复；失败恢复的状态也要可追溯。验证成功导出至安装间重新启动旧入口不会写 IndexedDB/绑定目录，同时确认已有旧可写窗口已正常关闭；或者在切换前执行重新导出与最新性核对。
- 状态：主控已安排持续 retired 方案；待增量复审。

### R3 · P1 · UI 导入期间的自动保存覆盖导入结果

- 位置：`src/native/ui.py:574-595,1251-1274`；`src/native/storage.py:855-970`。
- 已实际复现：在全新目标库中启动完整包导入，把 `_ingest` 延迟 0.6 秒模拟媒体落盘；50ms 后用实际 QTextEdit 输入 `TYPED-DURING-IMPORT`。180ms 自动保存定时器在主线程进入 `save_now`，等待导入持有的 `_save_lock`。导入提交后，主线程先保存旧 `self.state`，再处理导入成功信号。最终 `stored_texts=["TYPED-DURING-IMPORT"]`，包内 `MIGRATED-CONTENT` 不再存在，作业已结束。
- 影响：一次正常大包导入期间的输入即可覆盖导入后的完整草稿，界面仍报告成功。数据库事务和线程内锁不能保护 UI 状态切换。
- 复审条件：导入前处理未保存编辑并拒绝在已使用库中导入；导入期间冻结编辑/相关操作、停止待执行保存、禁止陈旧 UI state 回写，完成后只以已提交库替换 UI state。加入真实 Qt 事件时序回归，覆盖成功、失败及导入中关闭。
- 状态：主控正在修 UI 导入互斥；待增量复审。

### R4 · P2 · 安装包漏掉全部 SVG，正式界面图标消失

- 位置：`build/install-native.py:236-248,299-308`；`src/native/ui.py:39-40,93-111`。
- 已实际验证：`validate_source(src/native)` 返回的 SVG 数量为 0，而源目录 `icons` 有 11 个 SVG。所有 glyph 均通过 `HERE/icons/<name>.svg` 加载。
- 影响：安装后的设置、增减页面、展开、删除等无文字按钮为空白；源码窗口正常不能证明安装后 UI 正常。
- 测试缺口：安装测试在 fixture 中使用占位 `ui.py` / `app.pyw`，只验证程序文件和入口，未验证完整资源集或安装后的真实 UI。
- 复审条件：安装阶段包含真实 UI 资源并校验哈希；用完整源安装到隔离目录后启动离屏窗口，核验关键 QIcon 非空及可见截图，不只断言文件复制完成。
- 状态：主控已安排修复及完整源隔离安装验证；待增量复审。

### R5 · P2 · 运行中检查漏掉合法的等号参数形式

- 位置：`build/install-native.py:188-212`；`src/native/app.pyw:15-22,58-68`。
- 已隔离验证：给 `assert_not_running` 一个合成 `pythonw.exe` 进程，命令为“项目源 `app.pyw`＋`--data-dir=<目标数据目录>`”，它不会拒绝。该参数形式是当前 argparse 接受的形式。守卫仅识别独立 `--data-dir` token，且精确脚本路径只比较安装目录，因而不能补救源路径运行。
- 影响：运行中同一原生库可能通过安装/回滚前置检查。另需注意应用锁目前仅由 `app.pyw` 持有，迁移 CLI 不共享该锁；命令行字符串匹配不等价于同库唯一写者。
- 复审条件：统一解析两种参数形式、绝对路径和默认数据目录；在迁移/安装/回滚的完整数据关键区间使用与应用一致的互斥依据，验证活动原生库不能被另一迁移/切换操作改写。
- 状态：已通知主控；待修复及复审。

## 实际执行的检查

| 检查 | 本轮结果 | 范围与局限 |
| --- | --- | --- |
| `python -X utf8 -m unittest discover -s tests/native -p test_storage.py -v` | 15 项：14 通过，1 跳过 | 跳过 Windows 符号链接权限测试；不是链接防护实测通过 |
| `python -X utf8 -m unittest discover -s tests/native -p test_migration.py -v` | 8 通过 | 完整 state/字节、损坏包、引用与路径、失败回滚、绑定延迟初始化；不证明真实旧数据最新性 |
| `python -X utf8 -m pytest tests/native/test_legacy_export.py -q` | 17 通过 | 合成 JS/控制器链；现有名称绑定测试恰好接受 R1 中不充分的前提 |
| 安装套件首次与其他独立套件并行 | 10 tests，errors=10 | 多数错误发生在 fixture 创建 `.lnk` 时，见下方失败轨迹；含成对 cleanup 错误，不是“10 个独立业务用例均失败” |
| 同一安装套件独立串行重跑 | 10 通过 | 真实 COM 链接与隔离文件/协议快照，没有触碰桌面、真实注册表或实际任务栏点击 |
| R3 时序反例 | 复现覆盖导入数据 | 全新合成源/目标库、Qt offscreen、实际 textChanged 和 QTimer，无真实数据 |
| R4 / R5 探针 | 均复现 | 实际资源枚举及合成进程列表；未启动假目标进程或安装正式入口 |

首次安装失败轨迹：`windows_integration.py:166` 的 `os.replace(temporary, path)` 出现 `PermissionError: [WinError 32] 另一个程序正在使用此文件`，随后 `:169` 清理临时 `.lnk` 同样失败，目标均在 `tests/native/install-fixture-*`。串行重跑已通过；目前只能确认共享占用的暂态失败，不能武断认定是 COM 对象生命周期或外部扫描。应保留该事实，并在修订安装接线时检查 COM 释放、有限重试和清理失败是否掩盖原始错误，不把首次失败删掉或写成全绿。

UI 主控正在修复关闭等待与测试初始页数量假设，本角色未重复执行仍在修改的 UI 套件；上面的核心测试通过不能代替关闭、输入法、真实任务栏及安装后 UI 验收。

## 已核对的实现性质与风险界限

- SQLite 是主数据，素材按内容哈希存储，先写完字节再提交引用；主状态与同步目录解耦，离线或目录错误不会主动清空绑定。
- ZIP 导入有完整结构/引用、逐素材 SHA-256、条目数量/大小、路径、重复/大小写碰撞、链接及加密项目检查；流式读取和暂存目录符合计划。它解决包本身可信完整，不解决 R1/R2 的来源位置和最新性。
- 同步使用已提交 state 快照，慢媒体复制不占状态锁；打开/复制当前页目录直接走 `page_directory`，不等待全量复制，未把“打开”改成复制路径。
- 原生启动与快捷方式直接使用 pythonw＋`.pyw`；目录打开为本机系统 API，无 cmd/PowerShell 协议链。迁移阶段枚举旧 Chrome 进程的 PowerShell 是静态命令并使用 `CREATE_NO_WINDOW`，不是日常入口。
- 未见直接读取/复制/解析 ChromeProfile 的代码；旧导出是在原应用闭包内通过只读 IndexedDB 事务读取本应用 state/媒体。未见关闭安全设置、自动接受授权或重造 WebView2 EXE。
- 入口备份保留 `.lnk` 原字节和属性，失败恢复与只读旧入口回滚有合成覆盖；新版数据不会反写旧 IndexedDB，回滚保持旧入口只读可以避免旧状态覆盖新版目录。
- 实际 Windows 显示窗口/任务栏身份、三个入口点击与分组、中文输入法、真实下载流程和真实数据迁移没有在本角色审查中执行，不标为通过。

## 版本记录与复审范围

项目没有 Git 仓库，首轮主要审查快照 SHA-256 如下；开发者并行修复后的版本必须另记哈希并复审受影响路径：

| 文件 | 首轮 SHA-256 |
| --- | --- |
| `src/native/storage.py` | `CE3BF4497BB2F15ED9A42F3CB8D104C71C673F19EFA27767B99B2198E85DED7F` |
| `src/native/migration.py` | `A3709689DC700F7359D4CA006A428ED3EDF6450F17A3F04BBC1E59C64E6FF1D6` |
| `src/native/legacy_export.js` | `AA4C0F54E6EC84556339B3078852AC171CF5290C6DF45B6FE998923A22B2CA8A` |
| `src/native/windows_integration.py` | `DE0C9F57739194B036FC57BC26BCA6660A6CDF6F68C58353E747F5ACB03558FA` |
| `src/native/ui.py` | `1741DEB4C99EA7FCBF5BCFA962C6023DDAAB53443D8B8EA9E2D65764D60BCE78` |
| `src/native/app.pyw` | `FE89E784ABE27589F055616DA29C6A499AC1E237865757710B6169C768684039` |
| `build/migrate-native.py` | `332A00FD57CF0C44678385FA4045A03411F429561BAE26C4DA0CDC85D3DE29C9` |
| `build/install-native.py` | `9839516F0334E21357BC0F49BB55760F7675D77D4D937DC4CE25E0A0AA93DBF9` |
| `build/rollback-native.py` | `210AAE668D43C05EFF164C96E053958A8A2A48D5197EFC1DBAD8389274DDB6B0` |

复审需覆盖：R1 的目录身份不足安全未绑定；R2 的导出/失败/切换完整状态机；R3 的导入成功失败及中途输入/关闭；R4 的完整源安装资源与实际原生窗口；R5 的同库运行守卫及互斥。关闭问题后再由独立测试角色验证受影响行为，不能凭实现者说明直接将本报告改为通过。
