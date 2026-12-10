# 原生开发实施与交付记录

## 2026-12-10 UI正式更新与侧栏修复

- 用户明确「开始迭代」并追加图片/侧栏截图，沿用原生更新及合并上传授权。新版L5设置、全页图片处理、工作台与交互反馈已实体部署，风格文案、模型下拉、整行设置、分类中央小窗/局部灰块及动画销毁回调一并修复，见[验证记录](image-panel-feedback.md)。
- 最终232项原生回归为231通过、1环境权限跳过，319.105秒，日志无AttributeError/RuntimeError；独立8项及逐用例强制GC的10项集成探针通过。前一轮231项中存在Qt槽异常的历史日志未冒称干净通过，已修复并重新全量验证。
- 正常通过本应用IPC关闭后备份，再执行原生--update，不重跑迁移；56个程序/资源文件SHA-256与最终源码完全一致，安装器data_unchanged=true。正式数据/素材/加密设置字节保留，未读取Key明文或把预览草稿覆盖正式库。
- 最终数据备份：%LOCALAPPDATA%/DraftBoxDesktop/Backups/pre-image-panel-update-20261210-174112；旧程序/报告：%LOCALAPPDATA%/Programs/DraftBox/native-backups/20261210T094113Z-update-6825abb4。程序、数据和三个入口原件均留有备份；不提交Git。
- 原桌面入口已实际启动正式PID64964，窗口“草稿箱”、Qt6120QWindowIcon、AppID DraftBox.Native.Desktop，窗口图标与relaunch路径正确；功能预览同一data目录正常重开。三个入口的图标路径与AppID已核对，系统Shell提取的任务栏/开始菜单图标已目视确认为新标记；当前桌面快捷方式图标提取API未返回句柄，保留原属性，不把旧截图冒充本轮验证。
- 全过程未接管桌面鼠标键盘；Windows隐藏原生后端24次带动画分类切换无独立窗口或异常，整行取色一致。未代做任务栏点击、中文输入法或真实收费出图验收。最终本机证据在output/image-panel-feedback/installed-verification.json及windows-sidebar-probe.json。

日期：2026-12-08。依据已确认的`development-plan.md`，本轮正式实施已由用户“开始吧”授权；新增“复制文件夹路径”也已实现。

## 当前阶段

开发、独立代码复审/测试、真实迁移、正式安装与正常关闭重开验证均完成，当前原生窗口已启动。用户实际体验验收另行进行；未执行的桌面体验见末尾边界。

## 已执行验证

- Storage：15项中14通过、1项Windows符号链接权限限制跳过；完整包/恶意状态与路径回归8项通过。
- 迁移：34项旧应用导出/控制器回归通过，独立角色另行重跑通过；补同库互斥后37项全部通过，独立复验原持锁反例已安全拒绝。
- 真实浏览器合成链：隐藏IAB读取独立IndexedDB，使用原`download()`生成真实ZIP，正式控制器导入、另进程原生重开；完整state和素材哈希一致。详见`../tests/native/browser-e2e-20261208/verification.md`。
- UI：实现者2项端到端回归通过（26.63秒）；独立角色完成12个场景，验证分类/页面/文字/媒体、复制当前页路径、2+6桌面等宽与窄屏、长内容滚动、Modal、保存失败、目录离线恢复、单实例和视频解码/暂停/seek。
- 启动布局：独立真实QApplication事件循环复现首开卡片宽度64而应115；已改为视口尺寸落定后重新排版。1280/1920/700/540首次打开几何、分类Esc、销毁事件生命周期均复验通过，退出码0且stderr为空。实际非smoke入口另在800×800离屏屏幕首次适配776×752、重启恢复通过。
- 完整源隔离安装：11个SVG逐文件哈希与实际Qt非透明像素、三个COM快捷方式的目标/参数/AppID、正式安装入口启动和回滚已验证。安装后编辑内容和原生备份保留。
- 关闭重开：真实入口两次完整进程分别8.586/8.226秒内自然退出，绑定/state/素材和镜像一致。早期QtTest.qWait阻塞Python线程造成的关闭超时已由真实事件循环排除，保留失败证据，不将扩大超时作为修复。

## 数据与切换约束

- 不直接读取ChromeProfile；只允许旧应用自己导出完整IndexedDB状态及素材。
- 完整包导出成功后，旧安装HTML持续只读；导入/安装失败也不恢复旧版可写，避免新旧草稿分叉。原始HTML另行备份，微信原件保留。
- 自动恢复绑定必须有旧已授权句柄写出的本次token/rootId凭据，并与实际路径对应。没有凭据则完整导入但不猜测绑定；原生允许用户明确选择原目录并确认，随后持久记住。
- 原生运行、迁移、安装/回滚使用同一数据目录互斥锁。导入期间UI停保存/同步并禁输入，结束只重新读取事务提交状态。
- 正式入口使用已有官方pythonw.exe，AppID `DraftBox.Native.Desktop`；不使用浏览器内核、PowerShell/cmd协议或HTTP服务。

## 正式迁移与安装结果

- 第一次生产导出已成功生成完整包，但下载完成时旧窗口状态一度不唯一，正常关闭守卫安全拒绝；未强杀、未切换入口。旧HTML持续冻结，原始字节备份与冻结凭据保留。
- 重新只读枚举后确认只有本应用“草稿箱”窗口，正常关闭；复用同一个完整包和原冻结凭据恢复导入，未重开可写旧版，未以磁盘快照替代。
- 正式报告`%LOCALAPPDATA%\DraftBoxDesktop\NativeMigration\20261208-native-final-import\report.json`为`verified`、`cutover_ready=true`。完整state哈希`f11d0e297f24c6ecd0b865a6d438f4d4f570a735ea598b8aab635c116dc386ee`；2分类、4页面、2文字、7素材、1,881,357字节全部核对。
- 完整包`D:\下载\draftbox-migration-6fcc0670-3a80-4514-80e4-19e584861752.zip`，SHA-256 `b309870df815db00da3867b88a8fcd29f8e92d5797006eaf73eb85262ac388b3`。原始HTML、持续退休页和凭据位于相邻`20261208-native-final`目录。
- 旧句柄权限为`permission-not-granted`，按约定先保持未绑定。用户在本轮明确回答“是，继续使用此目录”后，才在共享互斥锁下采用`D:\AAA-cjs\Obsidian\06-工具\草稿箱\草稿箱数据`，新鲜核对清单rootId `4ef5c8fc-2b06-4d50-a9dc-5051e0701fd8`；同步完成，完整内容描述不变。`binding-confirmed.json`保留授权与核对记录，不将其称为旧句柄自动恢复。
- 安装器实时核验完整内容及持续冻结通过，19个正式程序/资源文件与源码/安装清单哈希一致；三个真实快捷方式target、arguments、AppID和relaunch属性均核对为原生入口。安装备份为`%LOCALAPPDATA%\Programs\DraftBox\native-backups\20261208T064259Z-b09994c4`。
- 实际原生进程44392显示“草稿箱”，窗口类`Qt6120QWindowIcon`，读得真实窗口AppID `DraftBox.Native.Desktop`，无子进程。通过本应用IPC正常关闭，退出码0；完整数据/素材/目录绑定描述重开前后完全一致。
- 随后重新启动真实原生进程49204，窗口标题、Qt窗口类和AppID一致，无浏览器/控制台子进程；旧独立ChromeProfile没有剩余Chrome主进程。`post-install-verification.json`为`verified`。
- 所有真实迁移与验证只针对本应用，未接管用户鼠标键盘。临时合成浏览器测试HTTP服务已停止；正式应用无需该服务。

## 验证边界

用户不允许接管桌面，因此未执行任务栏真实点击/分组观察、中文输入法、Explorer出现耗时或桌面视频像素/音频听感测试。离屏视频已验证真实解码与控制，不能据此声称桌面视频观感验收。正式原生窗口及真实窗口AppID已通过后台API核验，不能替代实际点击体验。

独立报告：`reviews/native-code-review.md`、`reviews/native-test-report.md`。开发检查与用户实际体验验收分别记录。


## 2026-12-08 AI 功能验收与更新安装

- 用户明确验收通过，并授权合并、推送至 https://github.com/cjs-linlin/Draft-Management 与重新安装。feature/volcengine-ai-settings 在本地 main 通过非快进提交 b74b71a 合并，产品树与已验收3381120一致。对应产品919789b的最终UI36项、独立119检查点通过；完整回归140项含139通过及1系统权限跳过。
- 使用 build/install-native.py --update --no-launch，仅切换原生程序；25个程序/资源逐一与源文件SHA256一致，安装器data_unchanged=true。正式state/binding/revision和素材表在安装及启动后与关闭前只读快照一致，数据库完整性ok。未重新导入或迁移真实草稿。
- 正式程序目录保持%LOCALAPPDATA%/Programs/DraftBox/native，主数据保持%LOCALAPPDATA%/DraftBoxDesktop/Native。旧程序备份native-backups/20261208T093515Z-update-a422b14f/previous-native；正式数据逐字节校验备份在%LOCALAPPDATA%/DraftBoxDesktop/Backups/pre-ai-update-20261208-173514。
- 原正式版无app-settings.json；沿用同一Windows用户预览版的设置文件到正式目录，密文逐字节一致，未解密或记录API Key；预览草稿/绑定/设置原件仍保留在其独立目录，没有将预览草稿覆盖正式库。
- 已正常通过本应用IPC关闭两种窗口，并从原桌面快捷方式启动新版。正式PID17796，标题“草稿箱”，窗口类Qt6120QWindowIcon，AppID DraftBox.Native.Desktop；未启动浏览器。原桌面/开始菜单入口有效；关闭阶段发现任务栏lnk已缺失，按同一正式AppID重建本应用lnk并核对属性，未改其他快捷方式；未代做任务栏人工点击/视觉验收。
- 更新前备份/配置复用已完成，但采集shortcut基线时因任务栏文件缺失报错；安装器本身成功(data_unchanged=true)。后续以已完成的数据备份补做只读签名/程序哈希核验，并恢复缺失的本应用lnk；保留本机output/release-*日志与校验记录，没有回滚或改写草稿。
- 发布排除真实数据、设置、日志与密钥；待推送历史148个文本/二进制blob检查中仅有本地TLS回环测试fixture的固定私钥命中，非用户凭据，其用途在test_volcengine_images.py的127.0.0.1测试中可查。


## 2026-12-08 多平台参考图版本更新

- 用户在增加平台需求后明确“开发完合并上传，重新安装”。多平台已完成，最终完整回归186项为185通过、1系统权限跳过；独立配置/UI61、网络50、原子重试7检查点均通过，产品d799aaf，最后夹具修复a8b448d不改产品。详见multi-provider-images.md和multi-provider-review.md。
- main合并提交84f2e6b包含火山、MiniMax H3与硅基Qwen Image Edit，智谱官方仅文本因用户限定参考图而暂缓。没有引入文字生图，未更改Storage或草稿格式。
- 通过--update仅切换程序，26文件SHA256与源码相符；更新前后及启动后正式state/binding/revision、素材表签名不变，原加密设置字节完全保留，sqlite integrity_check=ok。备份在%LOCALAPPDATA%/DraftBoxDesktop/Backups/pre-multi-provider-update-20261208-183624；程序备份与安装报告在native-backups/20261208T103624Z-update-a9c31c67。
- 桌面快捷方式实启PID50132，标题草稿箱、Qt6120QWindowIcon、AppID DraftBox.Native.Desktop，无子进程；桌面/开始菜单/任务栏lnk属性核对通过。本轮未接管鼠标键盘，未发真实云生成请求，未把私人设置/草稿/备份加入Git。

## 2026-12-09 自定义模型透传修复更新

- 按用户“模型ID自己填、平台返回”改为候选仅作建议，取消本地模型白名单与名称推断限制；完整ID及所有参考图按既有平台协议提交，安全展示平台错误。未改配置结构、草稿或事务保存。产品75a578b经功能分支合并1b444b8并推送main；193项最终回归为192通过1跳过，独立增量审查通过，见multi-provider-review.md的005记录。
- 经用户既有授权正常关闭、完整备份后使用原生--update --no-launch更新。26个程序文件与源码SHA256全部相符；安装器data_unchanged=true；启动后再验数据库完整性、state/绑定/素材签名及加密设置字节均不变。未迁移/重置用户数据，未读取Key明文或沿用预览设置。
- 原桌面入口已实启PID42448，标题草稿箱、Qt6120QWindowIcon、AppID DraftBox.Native.Desktop，窗口1280级可见、无子进程；桌面/开始菜单/任务栏三个入口属性保留并核对。
- 私有数据回滚备份：%LOCALAPPDATA%/DraftBoxDesktop/Backups/pre-custom-model-update-20261209-101229；旧程序/安装报告：%LOCALAPPDATA%/Programs/DraftBox/native-backups/20261209T021231Z-update-4a4c88c0。证据为output/custom-model-install-*及custom-model-startup.json。未调用真实收费云生图，未接管鼠标键盘。
