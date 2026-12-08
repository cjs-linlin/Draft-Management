# desktop-ai-001 独立代码审查

日期：2026-12-08。角色：未参与实现的独立代码审查者。当前为核心模块首轮结论，等待主控最终集成增量及修复复审。

## 范围与结论

- 固定版本：`feature/volcengine-ai-settings@c52fac3bc42e51e74b35ea81a6930ff94b873a8a`；核验时四个核心文件无未提交差异。
- 已实查：`src/native/app_settings.py`、`volcengine_images.py`、`ai_widgets.py`、`storage.py`；对应任务书、精确实施契约、独立裁决和适用规则。
- 首轮发现 **3 项 P2，均已复现、待修复**。未发现已确认的 P0/P1；不将未完成的主窗、统一设置或安装器记作缺陷。
- 全程只用合成 `TemporaryDirectory`、loopback HTTP 与 Qt offscreen。未读取真实 Key、真实用户库、浏览器 profile，未操作桌面，未调用付费 API；未改产品代码、提交、合并或推送。
- 所有现有重点检查均通过，但不能覆盖下述新增反例。首轮不出整体交付通过结论。

## CR-AI-01：合法图片元数据回显的密钥进入业务结果和完整备份

**P2；已确认，待修复。** 位置：`volcengine_images.py:424-441`（`Operation._decoded`），关联 `_inspect_image` 保留原始字节。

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

## CR-AI-02：复制网页链接无法作为普通文字粘贴

**P2；已确认，待修复。** 位置：`ai_widgets.py:601-619`、`671-687`，关联 `_PromptEdit.insertFromMimeData`、`_paste`。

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

## CR-AI-03：允许大小的剪贴板图片编码阻塞关闭

**P2；已确认，待修复。** 位置：`ai_widgets.py:623-639`。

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

## 待完成/未验证

- 收到最终增量后检查统一设置、主窗维护状态、预览目标/lease、安装更新与集成测试，并复验上述三项原复现及相关回归。
- 未验证真实火山账号鉴权、模型权限、额度或云端出图效果；本地 mock 通过不等于云端通过。
- 未操作 Windows 桌面、系统剪贴板或真实应用更新；置顶实际桌面视觉和用户验收保持原边界。
- 本报告仅记录本次只读审查证据；没有执行正式修复或清理。
