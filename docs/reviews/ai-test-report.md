# desktop-ai-001 独立测试报告

日期：2026-12-08。角色：独立测试，未参与产品实现。分支：`feature/volcengine-ai-settings`。本批以已集成核心 `c52fac3` 与主控当时未提交的 `ui.py/settings_dialog.py` 为被测对象；尚非最终交付版本。

## 当前结论

**首批 5 项独立场景通过；整体验收未完成。** 设置/配置、说明格式、部分真实存储事务与恢复/清理保护已实际运行。主控要求在网络与控件已知问题修复后再做最终增量，因此本批没有运行新增的 network/UI 生成整链分组，不能用首批结果替代最终回归。

未接触真实用户库、Key、剪贴板、桌面和正式应用窗口；全部数据生成在 ignored 的 `tests/native/ai-independent-evidence/`。未调用火山云端或付费接口，未改产品源码、现有测试和 Git。只新增独立脚本及本报告。

## 执行与证据

独立脚本：`tests/native/independent_ai_acceptance.py`。环境为本机 Python 3.14、PySide6/Qt 6.12，`QT_QPA_PLATFORM=offscreen`，使用与正式入口相同的 Microsoft YaHei 字体初始化。

| 场景 | 结果 | 实际核对 |
| --- | --- | --- |
| 540×460 设置及取消 | 通过 | 设置图标打开三分区；导航切换；面板492×412、四周24px；保存按钮/导航在可见区域；各区无水平溢出；长内容局部滚动。顶部恰为打开文件夹、复制文件夹路径、复制说明文档。取消不改变配置或草稿 revision。 |
| 设置保存、DPAPI、重启 | 通过 | 设置UI写入合成Key，真实当前用户DPAPI加密，磁盘不含明文；快照不含密文；备份只有manifest/assets、不含Key/设置；空字段保留、明确清除；风格模板/比例/覆盖偏好/命名/置顶持久化，重新构造应用后仍生效。 |
| 说明格式及旧协议 | 通过 | 未绑定和已绑定分别遍历分组×绝对路径共8份正文；文字空行与归属保留；未绑定不伪造绝对路径；已绑定按偏好附路径；旧JSON仍是draftbox-ai-index；未同步新revision时导出失败且原文件字节不变。 |
| 覆盖/恢复事务与历史 | 通过 | 真实SQLite触发器注入历史插入失败，原state/revision/素材不变；成功覆盖保留ID/标题/创建时间并登记history；切分类后存新图仍落原页；删源后陈旧提交拒绝；恢复取消/坏ZIP/revision写入故障不切换；成功恢复epoch递增，恢复前包重新导入可还原；重启和清理后旧图/history仍可定位。 |
| 保守清理 | 通过 | preview不删除；真实孤儿被删；pin有效时保护旧图，release幂等后可回收；未知文件、活staging、外部硬链接保留；过期revision拒绝执行。 |

执行命令：

```powershell
python -X utf8 tests/native/independent_ai_acceptance.py --group settings
python -X utf8 tests/native/independent_ai_acceptance.py --group storage
```

- `tests/native/ai-independent-evidence/20261208-153846/results.json`：设置2项通过；已查看三分区截图，中文、布局和按钮均可读，长页滚动后末端操作可见。
- `tests/native/ai-independent-evidence/20261208-153846/settings-540-{storage,ai,general}.png`：有效离屏截图。
- `tests/native/ai-independent-evidence/20261208-153815/results.json`：存储3项通过；同目录包含8份正文JSON、说明Markdown、旧JSON及合成备份/恢复证据。
- 早期`153803`截图因测试脚本未初始化应用中文字体出现方框，修正测试脚本后已在`153846`重跑，属于测试环境问题，不列产品缺陷。

## 待最终修复后的增量

1. 真QtNetwork到loopback服务的探测、生成、错误分类/正文脱敏、3xx不跳转、超限、超时、取消晚到、请求次数；探测不得POST。
2. AI预览两模式、主图/参考图顺序、收起与540布局、生成不落库、显式保存的真实Storage副作用、覆盖/添加/重复提交、切页/删源/恢复epoch/关闭晚到。
3. 使用合成MIME来源替代系统剪贴板的Ctrl+V、Shift+Insert、右键粘贴、拖图与纯文本隔离；不接触用户剪贴板。
4. 维护确认取消、任务屏障/关闭、同步与保存、备份/恢复/清理并发；旧分类/页面/文字/图片/视频/文件导入行为及默认命名。
5. 主控最终隔离预览入口与合成增量更新演练、失败回滚。

网络/控件已知问题由独立审查报告及实现者跟踪，本报告不把尚未独立复现/复验的结论计为本批通过。真实云出图、账号权限/余额和桌面置顶视觉效果仍需用户环境验收，离屏flag与mock均不替代这些结论。
