# desktop-ai-001 独立测试报告

日期：2026-12-08。角色：独立测试，未参与产品实现。分支：`feature/volcengine-ai-settings`。最终增量依据：`eec02f0`，此前集成基线`944f8d6`；设置/核心首批基于`c52fac3`与当时主控集成，说明发布与交付路径已在最终源码复验。

## 结论

**本次独立专项验收13个不同场景全部通过，没有尚未修复的独立测试产品失败。** 可以提交用户在隔离预览中验收；本结论不代表用户已验收、允许正式替换应用或火山云端实际出图已通过。

全部使用离屏Qt、合成数据、当前用户DPAPI合成Key与loopback HTTP。生成主链只适配ImageClient的endpoint，实际执行生产QtNetwork、响应解析、控件和Storage；未以替换整个存储操作冒充写入。未接触真实用户主库、Key、系统剪贴板、桌面、现用窗口或付费接口。仅新增/修改自身独立测试脚本、ignored证据和本报告，未改产品、原测试或Git。

## 独立执行结果

脚本：`tests/native/independent_ai_acceptance.py`。环境：本机Python 3.14、PySide6/Qt 6.12；`QT_QPA_PLATFORM=offscreen`；使用正式入口的Microsoft YaHei字体。各分组为独立进程，真实素材、SQLite、备份和输出都位于`tests/native/ai-independent-evidence/`。

| # | 场景 | 实际验证与结果 |
| --- | --- | --- |
| 1 | 设置540布局与取消 | **通过**。设置图标打开三分区；面板492×412、四周24px，保存/导航完整，无水平溢出，长页局部滚动；顶部恰为打开文件夹、复制文件夹路径、复制说明文档；取消不改配置/revision。 |
| 2 | 设置DPAPI与重启 | **通过**。UI保存合成Key后真实DPAPI磁盘不含明文，快照无密钥字段，备份无设置/Key；空输入保留、明确清除；模板/比例/覆盖偏好/命名/置顶持久化，重新构造应用仍生效。置顶只验证Qt flag。 |
| 3 | 说明格式与旧协议 | **通过**。未绑定/绑定分别遍历分组×绝对路径共8份正文，文字空行和归属保留；未绑定不伪造绝对路径，绑定按偏好输出；旧JSON仍为draftbox-ai-index；未同步revision时失败且原输出字节不变。 |
| 4 | 真实覆盖/恢复事务 | **通过**。真实SQLite触发器注入history失败，原state/revision/素材不变；成功覆盖保留ID/标题/创建时间并有持久history；切分类新图仍落原页；删源拒绝陈旧提交；恢复取消/坏ZIP/revision提交注错保旧；成功epoch递增，恢复前包重新导入可还原，重启+清理后历史原图仍可定位。 |
| 5 | 清理保护 | **通过**。preview不删；实际孤儿删除；pin保护且release幂等；未知文件、活staging、外部硬链接保留；旧revision清理拒绝。 |
| 6 | 真实QtNetwork本地服务 | **通过**。14请求，探测只GET`/api/v3/models`、POST=0；401/403/404/405/429/3xx/坏JSON/超限/坏Base64/超时/取消晚到安全单终态，错误无Key/服务正文；3xx不跳转，每操作不重试；有效生成解码真实PNG，单图payload与尺寸合法；PNG元数据反射合成Key被拒绝。 |
| 7 | AI控件→网络→真实Storage | **通过**。预览/提示/模型焦点的Ctrl+V、Shift+Insert、提示MIME和菜单粘贴只加参考，纯文本正常，画板与revision不变；发送原图第一；生成先预览、对比，显式存新图才入原目标页；参考模式添加到画板；禁重复保存；关闭时真实晚到响应不写库，DeferredDelete不再Fatal。 |
| 8 | 设置表单完整动作 | **通过**。实际绑定/解除合成目录，选择默认导出后保存对话框以该目录起始；UI探测无POST；绑定后复制/导出正文一致；清理与恢复均验证取消和确认；非空恢复保设置/绑定、epoch关闭旧预览；真实合成MIME粘贴使用时间戳命名。复制使用注入文本接收器，未访问系统剪贴板。最终说明链复验通过。 |
| 9 | 整合窄窗与9MP异步 | **通过**。1280×820面板1180×780，540×460面板508×428；主控追加的删除/替换文件/打开原文件完整；窄窗AI工具与结果切换，生成/保存可达；实际查看截图。真实3000×3000随机图粘贴调用返回0.0106s，立即关闭0.0006s，线程完成无晚到写入。 |
| 10 | 合成程序增量更新 | **通过**。实际CLI`--update`、真实隔离runtime verify成功；源码与安装模块hash一致，旧程序有备份，5个数据文件逐字节不变；锁占用/缺模块/复制hash错拒绝；切换后注错回滚程序，数据字节仍不变。已用最终源码复验。 |
| 11 | 预览启动器与单实例 | **通过**。在完整合成项目副本实际运行启动器并播种2文字/2图、revision=1/空Key；实际app离屏进程第二次启动0退出、原进程保留，`--quit`正常关闭；Preview AppID/标题正确；合成LOCALAPPDATA对应正式data路径被拒绝且未建库。只替换了离屏环境无效的OS窗口属性注册，数据/锁/socket/应用逻辑均真实运行。 |
| 12 | 说明发布前并发保存 | **通过**。真实renderer完成后暂停发布，另一线程真实save新revision，再释放；旧导出被Storage门闩拒绝，原.md逐字节保留，新草稿仍保存。 |
| 13 | 说明发布后继续编辑 | **通过**。真实export已发布后暂停Job返回，UI继续编辑并save，再交付回调；输出保持合法已提交快照，新编辑入库，UI正确显示已导出说明文档，不误报失败。 |

## 复现命令与证据

```powershell
python -X utf8 tests/native/independent_ai_acceptance.py --group settings
python -X utf8 tests/native/independent_ai_acceptance.py --group storage
python -X utf8 tests/native/independent_ai_acceptance.py --group network
python -X utf8 tests/native/independent_ai_acceptance.py --group ui
python -X utf8 tests/native/independent_ai_acceptance.py --group forms
python -X utf8 tests/native/independent_ai_acceptance.py --group layout
python -X utf8 tests/native/independent_ai_acceptance.py --group delivery
python -X utf8 tests/native/independent_ai_acceptance.py --group description-race
```

证据根目录均为`tests/native/ai-independent-evidence/`，以下每个运行目录的`results.json`记录断言结果与耗时：

| 有效运行目录 | 内容 |
| --- | --- |
| `20261208-153846` | 设置2项；540三分区截图已目视检查。 |
| `20261208-153815` | 存储3项；8份说明正文、Markdown、旧JSON、覆盖/恢复/清理合成文件。 |
| `20261208-155841` | 真实AI UI→QtNetwork→Storage整链，宽屏结果截图。 |
| `20261208-160211` | 整合540/1280的工具及结果4张截图已目视检查，9MP异步与关闭计时。 |
| `20261208-160705` | 最终说明发布竞态2项。 |
| `20261208-160724-44976` | 最终设置表单、绑定copy/export链复验。 |
| `20261208-160724-45600` | 最终网络及PNG合成Key反射复验；`network-requests.json`含无明文Key的请求审计。 |
| `20261208-160724-37164` | 最终合成CLI更新与预览2项；包含runtime-check/update-report、完整合成数据/程序副本、Preview smoke JSON与进程输出。 |

测试脚本调试中曾有字体未初始化、重复图片被产品正确去重、在异步链两Job间隙过早断言、子进程cp936/UTF-8输出解码不一致四类测试环境问题，均修正harness后相关场景重跑通过，不列为产品缺陷。早期调试证据保留供追溯，不能替代上述有效运行目录。

## 结论边界

本报告独立通过数仅计上述13场景。模块原有测试、主控集成测试和独立审查的更广矩阵由对应报告记录，未加入本报告通过数；本脚本未逐项重复TLS证书、URL下载、所有拖图/输入格式、完整旧视频播放与全部并发故障矩阵。

火山真实鉴权/账号权限/余额/出图质量、桌面置顶观感、真实文件选择器及正式安装入口切换没有在此独立测试中执行。用户明确的隔离分支验收边界保持，未自动更新或关闭现用应用。

