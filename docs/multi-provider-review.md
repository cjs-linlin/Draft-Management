# desktop-ai-004 多平台参考图生成独立审查

2026-12-08，审查项目 `E:\AI-Workspace\Projects\草稿箱`，分支 `feature/multi-provider-images`。基线 `8005513`，受审产品版本 `d799aaf4b28de5ecb81b0a333daf64fed723da14`。独立审查者未参与本轮产品实施，只写本报告及 `output/multi-provider-independent-review` 的合成验证证据，未更改产品、切分支、提交、推送或安装。

## 结论

**产品代码审查及本次独立实际操作通过，没有确认的开放 P0/P1/P2。** 独立执行配置/界面 61 个检查点、真实 QtNetwork loopback 50 个检查点、原子替换重试 7 个检查点，全部通过；正常 `app.pyw --smoke-test` 入口在独立 TemporaryDirectory 中退出 0。检查点数量不等同于 unittest 用例数量，也不与主控回归相加。

主控完整回归初跑 **186 项未全部通过**：184 通过、1 项 Windows symlink 权限跳过、1 项新测试断言失败。原日志中 `test_winerror_transient_replace_retries_without_changing_atomic_contract` 的 `count==2` 实为 3，原因是一次注入失败外又发生真实 Windows 短暂文件锁；该次设置提交成功，产品保持最多 4 次、每次检查冲突的边界。主控安排仅修测试夹具，区分注入与真实 WinError 5/32，保留提交/密文/次数上限及真实 backoff 断言。最终配置与 UI 回归结果由主控交付记录补齐；本报告不将初跑写成全过。[原完整回归日志](../output/multi-provider-full-tests.log)

测试夹具修复已提交 `a8b448d`，仅修改 `test_ai_config.py`，产品仍与 `d799aaf` 相同；主控冻结产品后另跑最终完整回归，结果由交付记录闭环。本独立结论对应上述产品文件，合并、上传和重新安装由主控按用户最新授权执行，并单独记录结果。

## 受审源与官方能力核对

产品差异包含平台元数据、schema3 多平台配置与 DPAPI、设置暂存、AI 平台选择、QtNetwork 适配及安装资源清单。`Storage`、草稿数据结构和 owner 的覆盖/新增保存接口没有修改。安装所需文件已包含 `image_platforms.py`；正常启动入口实跑通过。[源版本及 5 个核心文件 SHA256](../output/multi-provider-independent-review/reviewed-source.json)

本次实际打开官方文档核对：

- MiniMax H3 与 Highspeed 的图片编辑接口接收参考图，使用 `/v1/images/edits` 与 `images[].image_url`；宽高、输入比例、64 MiB 整体请求、输出比例和禁收费重试约定与实现相符。本应用保留 14 图、30 MiB 单图及本地 JPEG/PNG/WebP 的较严边界。[MiniMax 官方](https://platform.minimax.cn/docs/guides/image-generation.md)
- Qwen Image Edit 2509 具有 `image/image2/image3`，旧 Edit 只有 `image`；两者不使用 `image_size`，响应为 `images[].url`。[硅基官方](https://api-docs.siliconflow.cn/docs/api/images-generations-post)
- 智谱 GLM-Image 页面明确输入模态为文本，示例也只有文本提示；按本轮“仅支持参考图”的限定，不加入可用模型或 Key 入口是正确范围处理。[智谱官方](https://docs.bigmodel.cn/cn/guide/models/image-generation/glm-image)

## 独立配置与实际 UI：61/61

从 `NativeWindow(Storage(TemporaryDirectory/...))` 启动真实 Qt，使用 QtTest 鼠标、键盘、下拉列表选择及真实信号；网络替换为只捕获参数的本地合成 Client。字体 Microsoft YaHei 10，Qt 6.12，平台为 offscreen。

| 检查内容 | 实际结果 |
| --- | --- |
| 合成 v1/v2 加载、显式保存 | 加载不改原文件；内存升级到 v3；原修改模板、火山模型及旧火山 DPAPI 密文逐字保留；显式保存才写 schema3。 |
| 三个平台 Key | 三份明文可各自解密，密文不同；snapshot 不包含明文或密文；旧 `api_key` 只更新本次选中的平台。 |
| 多 Key 原子失败、坏密文修复 | 注入 replace 失败后磁盘、snapshot、原 Key 保持；将硅基密文放入 MiniMax 槽不能解密；显式修复失败仍保留原件，成功后保留完整旧文件备份及其他平台 Key。 |
| 设置未保存草稿 | 实际切三平台并编辑 Key、Endpoint、生图与精修模型，再来回切换，输入全部保留；取消后文件与 snapshot 完全不变，瞬时 Key 字段及 drafts 清空。 |
| 多 Key 保存及单 Key 清除 | 三平台 Key 一次保存后重载正确；MiniMax 清除草稿跨平台切换仍保留，保存只清 MiniMax，其他两家的明文和密文不变。 |
| 当前平台测试连接与晚回调 | 捕获当前 MiniMax 的 endpoint/provider/Key，测试期间不能切平台，没有生成调用；关闭取消后再注入成功、失败、finished，未污染新设置弹窗。 |
| 四种窗口、三种平台 | 1280×704、1280×752、1920×1080、540×460 的设置页与 AI 面板实际操作并截图。可见控件完整包含；busy＋长错误时平台、设置、生成、模型、比例、提示均完整。 |
| 模型能力限制 | MiniMax 添加 4 张额外图后切硅基，5 张输入仍完整保留并阻止生成；旧 Edit 单图同样阻止；2509 只跟随原图，删除多余图后恢复生成并阻止继续加图。 |
| 未知模型 | 新平台未知模型在 UI 阻止，直接调用 UI 的 generate 也没有 Client 请求；智谱不在可用列表。 |
| 请求与保存冻结 | 实际点击参考模式生成，捕获硅基 provider、对应 Key、Endpoint、原图第 1 张及全部参考图；busy 时改平台被拒绝。随后修改配置中的平台和 Key，已发请求及 captured target 不变。 |
| 新平台结果与数据安全 | 硅基合成结果实际点击覆盖，Storage 更新字节、保留原 card 历史；Ctrl+V 未改画板。草稿 ZIP 不含 app-settings、明文 Key 或 DPAPI 密文。 |

[配置/UI 结果](../output/multi-provider-independent-review/ui-config-results.json)、[日志](../output/multi-provider-independent-review/ui-config-run.log)、[独立脚本](../output/multi-provider-independent-review/ui_config_review.py)

## 独立真实 QtNetwork loopback：50/50

自建 `127.0.0.1` ThreadingHTTPServer，使用产品 `ImageClient`、真实 QtNetwork 和合成图片；没有导入既有测试夹具。网络验证与前述 UI 捕获分开记录，不把合成 Client 当作真实 HTTP。

- 三平台 URL 下载与 base64 响应均归一为相同有效图片；收费 POST 使用合成 Bearer，后续图片 GET 不携 Authorization 或平台水印头。
- 三个平台 probe 只有同 origin 的 GET `/models`，没有 POST。
- MiniMax 两个 H3 模型均实际发送 14 张图片，顺序和原字节一致；`images[].image_url`、`n=1`、`response_format=url` 等字段正确。JPEG、PNG、WebP 均成功。
- 未知新模型、MiniMax 15 图/小于 128 像素/输入超 4:1/BMP/原图输出超 3:1、硅基超图数或非跟随比例，均在 POST 前失败，服务器记录为 0。
- 硅基 2509 三字段顺序正确且不发送 `image_size`；旧 Edit 只发一张。火山 custom 模型原请求仍成功且 watermark=false。
- 64 MiB 常量正确；将上限缩到一个已知最终 UTF-8 序列化 body 的大小减 1 后，完整请求被拒绝且没有 POST。这是精确边界注入，并非本独立脚本重复分配 64 MiB 大图。
- 三平台 302、401 凭据反射、返回 URL 夹带 Key，均安全失败，不重试、不额外下载，也不在错误中回显 Key。
- MiniMax 在途请求的总计时器及 POST transferTimeout 实测均为 600000 ms；取消约 0.1 ms 返回，仅一条 POST、一次 finished、无成功回调。HTTPS 对明文 loopback 服务失败，没有忽略 TLS。

[网络结果](../output/multi-provider-independent-review/network-results.json)、[日志](../output/multi-provider-independent-review/network-run.log)、[自建 loopback 脚本](../output/multi-provider-independent-review/network_review.py)

## 原子替换独立补测：7/7

没有 mock 掉 sleep。两次注入 WinError 32 后真实替换成功，合成 Key 及其他平台 Key 正确；最大 4 次边界成立。持续 4 次 transient 失败后原文件、内存及 Key 保持。第一次失败后外部写入不同字节，下一轮即检测冲突，不继续 replace，临时文件清除。该脚本将注入次数与真实总次数分开统计，未复用主控初跑的脆弱精确次数断言。

[原子重试结果](../output/multi-provider-independent-review/retry-results.json)、[脚本](../output/multi-provider-independent-review/atomic_retry_review.py)、[正常入口结果](../output/multi-provider-independent-review/entry-smoke.json)

## 实际查看的截图与限制

已实际查看 [MiniMax 小窗设置](../output/multi-provider-independent-review/settings-minimax-540x460.png)、[硅基默认设置](../output/multi-provider-independent-review/settings-siliconflow-1280x704.png)、[硅基小窗 busy＋长错误](../output/multi-provider-independent-review/panel-busy-siliconflow-540x460.png)、[MiniMax 默认面板](../output/multi-provider-independent-review/panel-busy-minimax-1280x752.png)。平台名称完整，底栏操作清楚，生成按钮未裁切；未发现基础对齐、间距或组件问题。

未访问生产 APPDATA 或用户已使用的 preview/data/Key，没有真实云端收费生成，没有桌面鼠标键盘接管或正式安装。本结论不证明真实账户权限、服务端可用性或云端视觉效果。真实自签名证书、超大图、下载重定向等更广边界由主控现有回归覆盖，本独立脚本只报告上述实跑项；源代码核对未发现放宽 TLS、重定向、独立下载管理器、凭据清理或取消守卫。

---

# desktop-ai-005 自填模型 ID 透传独立增量审查（2026-12-09）

本节独立于 004 历史。005 的用户指令“模型id这种我自己填，平台做返回就好”覆盖旧白名单、按模型名限制参考数量和强制比例的要求；本次没有按旧白名单判定回归。

受审分支 `fix/custom-model-pass-through`，基线 `f12d21b421978cd79de82da638e524b521c910c7`，对象为最终工作树差异。独立审查者未参与实现，除追加本节外未改产品、测试或其他项目文件，没有提交、部署或访问真实 data/Key。独立脚本、合成数据及截图均使用 TemporaryDirectory，按本轮写入边界检查后清理，没有新增永久 output 证据。

## 005 结论

**最终产品增量独立审查通过，无仍开放的阻断项。** 初审确认一项 P1 凭据编码回显问题和 HTTP 200 业务错误处理的 P2 缺口，均已由主控修复并经独立真实 QtNetwork 复测闭环。主控全量测试、提交、合并和安装结果另行记录，不能用早于安全修复的全量结果代替最终版本。

最终受审产品文件 SHA256：

| 文件 | SHA256 |
| --- | --- |
| `src/native/ai_widgets.py` | `6CC7E1C3FD2674B5D9C233D0C00BB378CBF4C6FC4986AC9A41A7D6D5097DCB83` |
| `src/native/image_platforms.py` | `AE0CA3388FD64BF1B302582FEA00E9B53035CB84476EF1952CF5F18EC1B9B330` |
| `src/native/volcengine_images.py` | `7B31FF9D3386CD7D90FECA8C9826D34B8601344614DB6C1641C13E980AAE5B6D` |

## 005 确认问题与闭环

| 问题 | 初审复现及影响 | 最终复测 |
| --- | --- | --- |
| P1，`_public_error` URL/Base64 脱敏不全 | 合法合成 Key `sk-005+secret/KEY==` 的小写 percent 编码、`quote(secret)` 默认保留 `/` 的部分编码，以及无 padding Base64 未被完整替换。实际 HTTP 400 和 HTTP 200 错误路径会将可解码恢复 Key 的字符串显示出来。第一轮修复后，默认保留 `/` 的变体仍实际泄露，因此继续阻断并补修。 | 先隐藏明文及标准/URL-safe Base64 的有/无 padding 表示，再做有界 percent 规范化并重复隐藏，最后才截断。实际 HTTP 400/200 × 8 种变体共 16 组全部通过，每组只有一条 POST；原值、编码值均不再显示。 |
| P2，HTTP 200 生成业务错误详情丢失 | `{'code':'ModelNotFound','message':'CUSTOM MODEL IS UNAVAILABLE','data':[]}` 只显示泛化的“服务未返回单张图片”，没有平台真正的 code/message；硅基 `images:[]` 同类。 | 三平台均实际返回真实 code/message，不生成错误候选，不重试。 |
| P2，同一业务错误覆盖遗漏 probe | 三平台 GET 返回 `{'code':401,'message':'API key invalid','data':[]}`，甚至有有效 models 时，原路径都可能发出 `authenticated=True`，在设置页误报鉴权通过。 | 在集合与 probe 校验前统一识别显式根业务失败。三平台各测空列表失败、有模型失败、正常无 code/error 空列表成功，共 9 组通过；仍只有 GET。 |

这些问题的修复未改 Key 存储、草稿、保存事务、默认 Endpoint 或平台协议路由。

## 005 独立执行与证据

- 实际读取了 `reference_limits` → AI 模型/参考/比例状态 → `generate` → 平台 payload → `_parse_response`/HTTP 失败 → `_response_error` → `_public_error` → UI 状态的调用链。候选列表只作建议；应用仍保留总 14 张、大小、格式与安全边界。没有因自填 ID 静默删图或退回建议模型。
- 初始相关平台网络 24 项及多平台 UI 5 项，独立运行 29 项全部通过，22.369 秒。测试截图目录重定向到 TemporaryDirectory，使用 `python -B` 避免写入项目缓存。
- 最终相关组合实际运行 32 项：31 项通过，1 项加载了旧测试夹具的整段 `.lower()` 变体，错误地将 Key 中的 `KEY` 改为 `key` 后仍要求出现隐藏标记。该字符串已不是原 Key 的等价 URL 编码。主控将夹具改为只降低 `%HH` 大小写，未为此改变产品；独立重新运行该项通过，1.500 秒。没有将这次测试夹具失败写成产品泄露或隐去结果。
- 另做独立实际 HTTP 透传：三平台分别使用 `image-01-live`、`custom/image-next-v9`、旧 SeedEdit ID，14 张不同尺寸合成图片逐字节核对顺序，模型值不变、原图始终第 1 张；16:9 也进入请求，硅基显式提交 `image_size`。三个实际 POST 均通过，未使用捕获 Client 冒充 HTTP。
- 独立错误变体验证使用自选合成 Key，覆盖明文、默认保留 `/` 的 quote、只降低 percent 大小写、双层 quote、标准/URL-safe Base64 各有/无 padding。16 组 HTTP 400/200 回显验证全部通过。并实际验证无效 surrogate Key 能安全失败并 finished，不出现挂起。
- 独立真实 Qt UI 12 组：1280×704、1280×752、1920×1080、540×460 × 三平台。实际键入自填/旧 SeedEdit ID、选择 16:9、点击生成，捕获完整 ID 与全部 14 张输入；不误禁生成或比例。注入长平台失败反馈后可再次生成，模型、比例、提示、平台、设置、生成按钮全部完整包含。1280 与 540 截图已实际查看，没有发现裁切、重叠或基础对齐问题。截图仅在本轮 TemporaryDirectory 中保留至检查完成。

相关单测包含 TLS、取消、重定向停止、下载无 Key、响应边界和无收费重试；本次代码核对这些保护仍在原请求/终止路径。错误只从有限结构化字段提取，控制字符和 HTML 括号按纯文本处理，详情长度有界，并在 Key 清理前脱敏。未发现额外需修的输入或生命周期问题。

## 005 限制与交付边界

以上仅使用合成 Key/图片、TemporaryDirectory、Qt offscreen 与 loopback；未接管桌面，未访问生产 APPDATA 或用户预览 data，未调用真实付费云。独立测试不证明实际账号开通情况或云端画面效果。最终工作树通过本轮独立审查；正式提交、最终完整回归与用户已授权的合并/推送/原生更新由主控完成并追加发布证据。
