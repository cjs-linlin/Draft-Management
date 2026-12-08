# desktop-ai-001 独立代码审查

日期：2026-12-08。角色：未参与实现的独立代码审查者。包含核心首轮和最终集成增量复审；下文保留原失败证据及修复状态。

## 范围与结论

- 首轮固定版本：`c52fac3bc42e51e74b35ea81a6930ff94b873a8a`。最终集成增量：`944f8d676bce546722dd7c242e9b80f3fa78d299`，跟进 `da7e449`、`eec02f0ee310a0a1d2870e217c99b599d434eb8c`；最终复验以 `eec02f0` 为准。
- 已实查：`src/native/app_settings.py`、`volcengine_images.py`、`ai_widgets.py`、`storage.py`、`settings_dialog.py`、`ui.py`、`app.pyw`、`build/install-native.py` 更新路径及 `build/run-ai-preview.pyw`；对应任务书、精确实施契约、独立裁决和适用规则。
- 共确认 **1 项 P1、4 项 P2，全部按原复现独立关闭**，没有未关闭的已确认 P0/P1/P2。没有将其他 Agent 正在修改的文件或工作树状态作为缺陷。
- 全程只用合成 `TemporaryDirectory`、loopback HTTP 与 Qt offscreen。未读取真实 Key、真实用户库、浏览器 profile，未操作桌面，未调用付费 API；未改产品代码、提交、合并或推送。
- **本次独立代码专项审查通过，可进入约定的隔离功能验收。** 该结论涵盖本报告已实查范围和实际运行反例，不等于真实云出图、正式安装/发布或人工验收通过。具体执行与未验证边界见后文。

## CR-AI-01：合法图片元数据回显的密钥进入业务结果和完整备份

**P2；已关闭。** 原位置：`volcengine_images.py:424-441`（`Operation._decoded`），关联 `_inspect_image` 保留原始字节。

触发条件是服务在合法图片字节内回显本次请求的密钥。这不是正常生成返回的必然行为，但属于当前任务明确要求防护的恶意响应/凭据排除边界。当前代码只拒绝 URL、模型列表里的 `_secret`；`GeneratedImage` 直接成功返回。保存后 CAS 和完整备份都保留该明文字节，违背“Key 不进入业务结果/草稿备份”的契约。

**合成复现（真实 QtNetwork loopback）：**

1. 创建普通 `QImage(32,24,RGB32)` 并保存为 PNG，得到 `base`；本次 Key 设为任意合成 ASCII 字符串。
2. 在 IEND 前插入合法 PNG `tEXt` chunk：

   ```python
   text = b'Comment\x00' + synthetic_key.encode('ascii')
   kind = b'tEXt'
   chunk = (struct.pack('>I', len(text)) + kind + text
            + struct.pack('>I', zlib.crc32(kind + text) & 0xffffffff))
   image = base[:-12] + chunk + base[-12:]
   assert not QImage.fromData(image).isNull()
   ```

3. loopback 服务对唯一 POST 返回 `{'data':[{'b64_json': base64.b64encode(image).decode()}]}`。
4. 使用 `ImageClient(allow_loopback_http=True).generate(...)`；事件循环等待终态。取成功对象调用隔离 `Storage.apply_generated(..., 'new')`，再导出完整包。
5. 解压检查包内 `assets/*`（不打印合成 Key）。

实测：`succeeded=1, failed=0, key_in_result_bytes=true, key_in_backup_asset=true`。原图合法、返回图合法、无错误正文展示；问题出在成功结果字节的凭据排除。

**修复与验收建议：** 在成功结果发出前，对 `GeneratedImage.data` 同样检查本次 `_secret`，安全失败且不返回图片字节；兼顾 b64 与独立 URL 下载两条路径，不能把密钥拼入错误。补合法 PNG ancillary metadata 含合成 Key 的 loopback 回归，验证失败只发一次、没有保存信号/草稿变化/备份泄露。

**复验：** `5af17fb` 增加生成结果 bytes 检查。在最终集成版重跑本报告原 IEND 前 tEXt chunk 复现：`success=0, failure=1, terminals=1, error_has_key=false`，无业务结果可保存。新增 b64 与无 Bearer URL 下载反射回归也通过。

## CR-AI-02：复制网页链接无法作为普通文字粘贴

**P2；已关闭。** 原位置：`ai_widgets.py:601-619`、`671-687`，关联 `_PromptEdit.insertFromMimeData`、`_paste`。

`_has_media` 将所有 `hasUrls()` 都视为图片。带 `text/uri-list` 的普通网页链接同时有纯文字，`hasImage=false`，却进入参考槽分支后被“仅支持本地参考图”拒绝。提示词或模型编辑器内的 URL 文本因此被吞掉。

**离屏复现：**

```python
mime = QMimeData()
url = 'https://example.invalid/reference-description'
mime.setUrls([QUrl(url)])
mime.setText(url)
dialog._clipboard_mime_data = lambda: mime  # 不读写系统剪贴板
dialog.prompt.setFocus()
QTest.keyClick(dialog.prompt, Qt.Key_V, Qt.ControlModifier)
app.processEvents()
```

实测：`formats=['text/uri-list','text/plain']`、`hasImage=false`、提示词为空、参考图数量 0、状态为“仅支持本地参考图”。预期是在文本编辑焦点中保留网页链接文字，满足普通文本可粘贴。

**修复与验收建议：** 区分图片 MIME/本地图片 URL 与普通远程 URL 文本；后者在文本控件走正常文本粘贴。复测 Ctrl+V、Shift+Insert、右键粘贴、`insertFromMimeData`，继续保证真实/无效图片 MIME 均不落到底层画板。

**复验：** `7c0c0db` 区分本地图片 URL 与普通 URI 文本。在最终集成版重跑本报告原 Ctrl+V 复现：`text_equal=true, refs=0, jobs=0`。提示词与模型输入的 Ctrl+V/Shift+Insert/右键及 prompt.insertFromMimeData 新增回归通过，没有触发底层 ApplicationShortcut。

## CR-AI-03：允许大小的剪贴板图片编码阻塞关闭

**P2；已关闭。** 原位置：`ai_widgets.py:623-639`。

文件参考图加载与生成 payload 已异步，但剪贴板 `QImage` 分支在 GUI 线程执行完整 PNG 编码和缩略图解码。允许输入会使事件循环暂停，关闭、取消及其他输入都要等编码完成。

**离屏复现：**

```python
raw = os.urandom(3072 * 3072 * 3)
image = QImage(raw, 3072, 3072, 3072 * 3, QImage.Format_RGB888)
mime = QMimeData()
mime.setImageData(image)
start = time.perf_counter()
closed = []
QTimer.singleShot(0, lambda: (closed.append(time.perf_counter()-start), dialog.reject()))
dialog.add_reference_mime(mime)
elapsed = time.perf_counter()-start
app.processEvents()
```

本机单次实测：9,437,184 像素，PNG 28,364,837 字节，均低于 64M 像素/30MiB 限额；同步调用耗时 **1.934 秒**，已排队的 0ms 关闭定时器同样延迟 **1.934 秒**。这是单机测量值，不声称其他机器有同样耗时。

**修复与验收建议：** GUI 线程只取安全的图片快照，PNG 编码/缩略图交给可取消 worker；关闭立即失效并忽略晚到结果。补当前允许输入的心跳/关闭延迟验证，同时检查引用数/总字节限额、重复图片、关闭后不追加引用。

**复验：** `7c0c0db` 将 PNG 编码/缩略图移到 worker，GUI 线程只深拷贝快照。最终集成版重跑同尺寸随机 QImage 原复现：`dispatch_seconds=0.0090, close_timer_delay_seconds=0.0092, late_references=0, jobs=0, workers_finished=true`。真实 9MP 编码心跳、worker 已开始后关闭并销毁控件、encoded MIME 解码取消回归均通过；测量只代表本机。

## CR-AI-04：已绑定目录时说明复制/导出任务丢失

**P1；已关闭。** 首次复现版本 `944f8d6`。原位置：`ui.py:_sync_success`、`_with_description.ready`、`run_file_job`。

同步 result 信号先于 finished，`_sync_success` 当场调用说明 ready 时，`self._job` 仍是同步任务。`run_file_job` 因此只提示“请稍候。”并返回；ready 已从回调队列取走，不再执行，复制按钮保持禁用，导出也不会产生文件。影响已有目录绑定用户的正常说明链路。

**独立复现：** 创建 temp Storage，`store.save(store.state)` 使 revision=1；创建合成 mirror 并 bind；NativeWindow(test_mode=True) 完成一次 sync；调用 `_with_description(callback=output.append)`，等任务结束及后续事件循环。实测：`bound=true, revision=1, synced_revision=1, description_callback_count=0, copy_button_enabled=false, toast='请稍候。'`。

**修复复验：** `da7e449` 在 ready 里以 10ms 回排等待旧 Job finished，再复核 closing/epoch/维护状态/同步 revision。独立运行新增真实绑定集成回归通过：复制得到含绑定路径的正文，导出成功；目录离线时剪贴板/已有文件保留。未用静态阅码代替链路运行。

## CR-AI-05：说明导出判定草稿变化失败时已覆盖原文件

**P2；已关闭。** 首次复现版本 `da7e449`；位置 `ui.py:_with_description` 的 work/produced 顺序。

worker 直接执行 `Storage.export_description(destination)`，已经发布外部输出；`produced` 才校验捕获 revision。慢导出期间草稿更新时，UI 提示“草稿已变化，请重试。”，但用户目的文件已被旧快照覆盖，违背失败不动原输出的已确认语义。

**门闩反例：** 创建 rev1 合成库及现有 `description.md=b'keep original export'`；包装真实 `store.description_text`，先完整渲染再用 Event 暂停返回；调用 `_with_description(destination=target)`；等渲染完成后修改窗口分类名并 `save_now()`，revision 变2；放行 worker，等 Job 结束。

实测：`revision=2, old_output_preserved=false, exported_current_name=false, reported='草稿已变化，请重试。'`。该反例只暂停确定性时序，渲染、保存和文件写入均是真实路径。

**修复与验收建议：** worker 仅渲染快照；通过 revision/epoch/绑定同步校验后再发布目标，或采用有门闩的 expected_revision 原子发布。保存/维护期间失效时，已有文件字节必须不变；继续保证大素材遍历不在 GUI 线程执行。复验本门闩场景及绑定正常导出、离线失败保留。

**修复复验：** `eec02f0` 在 `Storage.export_description` 增加 expected revision/epoch 与绑定快照，慢渲染不持 save 锁；发布阶段持 save 锁，先核对快照再原子替换。UI 对已提交的文件导出不再用随后发生的编辑误报失败；剪贴板仍发布前核对。

- 本报告原 render 后暂停→真实 UI 保存到 rev2→放行反例：`old_output_preserved=true`，安全失败“草稿已变化，未覆盖原说明文档”。
- 完成真实原子发布后、worker 返回 result 前暂停→UI 再编辑保存→放行：`output_committed=true, reports_success=true, later_edit_saved=true`。文件发布作为提交点，后续编辑不反转成功结果。
- 只更换绑定而 revision 不变的反例：真实渲染后暂停→`Storage.bind(B)`→放行；`revision_unchanged=true, binding_changed=true, old_output_preserved=true, errors=['StorageError'], deadlock=false`。UI 同时有本地 file Job 期间禁止更换目录的门闩。
- 最终版窄范围回归 3/3 通过（6.778 秒）：新 UI revision 竞态、真实绑定复制/导出与离线保留、存储四种说明偏好/旧输出保护。没有因此重复整套未受影响测试。

## 已通过的当前验证

| 检查 | 实际结果 |
| --- | --- |
| 现有 `test_ai_storage.py` | 21/21 通过，27.676 秒；包含恢复取消/损坏/提交故障、history、pin、共享 SHA、外部读者、junction、旧导出快照、恢复与清理串行、锁顺序及关闭屏障 |
| 现有 `test_ai_config.py` | 7/7 通过；真实当前用户 DPAPI、UI_FORBIDDEN、无 LOCAL_MACHINE、原子替换失败保旧、坏文件/解密失败保原件 |
| 现有 `test_volcengine_images.py` | 19/19 通过；真实 QtNetwork loopback、GET 检测、单 POST、无重定向、TLS 拒绝自签名、限量、坏响应、取消、超时、无 Bearer 下载 |
| 控件重点选择用例 | 6/6 通过；模式/冻结参数、保存重入门闩、各焦点图片粘贴、右键、窄窗保存错误、关闭后晚到结果 |
| 独立反例：服务读取 POST 后直接关闭连接 | `posts=1, successes=0, failures=1, terminals=1`，未自动重发付费 POST |
| 独立反例：恢复 `_put('storage_epoch')` 抛错 | 已写 state/revision 后事务回滚；重开隔离库后 state/epoch 保旧，旧 blob 完整 |
| 独立反例：暂停导出旧快照→AI 覆盖→启动清理 | 清理等待读屏障；释放后两线程结束，无死锁；导出包仍是旧 state/旧字节，可在另一个空隔离库导入；旧 SHA 由 history 保护 |

运行入口：PowerShell 设置 `QT_QPA_PLATFORM=offscreen`、`PYTHONDONTWRITEBYTECODE=1`；`python -X utf8 -m unittest discover -s tests/native -p test_ai_storage.py -v`，配置与网络替换对应文件模式。控件只运行指定六项，未运行其截图写入用例。新增反例为 stdin 临时 Python，不新增产品/测试代码，临时数据由 `TemporaryDirectory` 自动清理。

## 最终集成增量已验证

- 修复相关 7 项重点回归全部通过（10.307 秒）：b64/download 的 Key 反射、取消准备后子进程显式 `sendPostedEvents(DeferredDelete)`、慢准备取消、URL 文本、真实大 QImage 心跳与关闭销毁、真实 encoded MIME 后台解码取消。原 Fatal 反例子进程 exit0，正常输出 DeferredDelete 完成标识。
- 4 项主窗集成通过：配置命名/置顶/重启持久化；预览粘贴不改画板且保存去重；覆盖后侧栏编辑目标刷新；非空恢复保配置并关闭陈旧预览。另新增绑定说明回归 1 项通过。
- 更新器 5 项全部通过（13.697 秒）：真实隔离 startup update 每个数据字节不变；切换后注错恢复旧程序；data-dir 锁占用拒绝；源缺模块拒绝；复制哈希错拒绝。没有使用真实安装目录或真实数据。
- 隔离预览独立核验：把 launcher/源码复制到 TEMP，拦截 Popen 核对实际命令，生成 2 张有效合成 PNG、没有 app-settings 文件；命令含 `--preview` 和明确 TEMP data-dir。随后真 `app.pyw --preview --smoke-test --data-dir TEMP` 离屏启动 exit0/status ok/AppID `DraftBox.Native.Preview`，`browser_modules=[]`。没有运行可见桌面 launcher。
- 目视检查现有 `settings-final-ai-540.png`、`settings-final-storage-540.png` 和 `ai-integrated-540.png`：字体可读，设置长页局部滚动，图片结果底部保存与三项原媒体操作在面板内。
- 实查维护 pending→等待旧本地 Job→重读库/epoch→丢弃旧同步回调的保护；AI 预览持 pin，关闭释放并取消，保存调用 Storage 最终稳定目标校验。更新器使用同 data-dir QLockFile、同目录 staging、隔离 verify-install、逐文件 hash、备份原程序并失败回退；预览与正式 AppID/data-dir 分开。

## 待完成/未验证

- 本审查范围内没有待修复或待复验的已确认问题。后续独立测试报告、人工验收和正式程序更新由主控按已确认边界分别办理。
- 未验证真实火山账号鉴权、模型权限、额度或云端出图效果；本地 mock 通过不等于云端通过。
- 未操作 Windows 桌面、系统剪贴板或真实应用更新；置顶实际桌面视觉和用户验收保持原边界。
- 本报告仅记录本次只读审查证据；没有执行正式修复或清理。
