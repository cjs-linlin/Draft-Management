# 草稿箱图片处理与设置页面实施记录

任务 desktop-ui-001，覆盖 U4 和 U5。实现位于 `src/native/ai_widgets.py`、`src/native/settings_dialog.py`，由 `NativeWindow` 的页面栈管理来源与返回。

## 图片处理

- 图片名称与原图／生成结果切换放在顶部，宽屏为独立预览和参数浮岛。宽度低于 820px 时，在图片和工具视图之间切换。短窗把风格选项压为一行并保留翻页。
- 覆盖与添加可从宽屏参数浮岛和窄屏当前视图操作。参考图仍支持四格分页、选择、粘贴和拖入。保留删除、替换文件及打开原文件入口。
- 进入风格预设或接口设置后复用同一图片会话。保存设置后重读当前平台的配置和风格，保留会话已选的平台、模型、比例、提示词、参考图和候选图。已删风格沿用现有默认回退。关闭图片页仍使用既有请求失效、取消和引用释放路径。

## 设置

2026-12-10后续接入以[ui-kit-adoption.md](ui-kit-adoption.md)为当前基线：四Tab使用公共原生样式，短窗以固定返回/保存栏加唯一正文滚动保证36px控件与完整可达，替代前轮压缩间距的方式；原业务契约保留。

- 左导航和右表单双白浮岛，右侧表单左对齐、最大宽度 600px，保存与取消固定在右侧底栏。窄窗压缩导航宽度与表单间距。
- 四个设置分组、跨平台 Key 内存草稿、DPAPI 保存和即时目录操作沿用原入口。返回或取消会丢弃设置草稿。

## 离屏验证

- `test_detail_pages.py` 4 项通过。使用 NativeWindow、临时数据目录和模拟服务，覆盖宽窄页布局、生成结果比较与保存入口、四个设置分组，以及返回同一会话时的进行中请求、取消 Key 和已保存配置。
- `test_ai_widgets.py` 19 项通过，`test_ai_integration.py` 10 项通过，`test_multi_provider_ui.py` 5 项通过。`test_compact_layout.py` 更新旧版 65:35 布局断言后复跑，7 项通过。
- [图片处理 1440×900](../tests/native/ui-iteration-evidence/detail/image-result-1440.png)、[窄窗参数](../tests/native/ui-iteration-evidence/detail/image-tools-540.png)、[窄窗结果](../tests/native/ui-iteration-evidence/detail/image-result-540.png)、[设置中心 1440×900](../tests/native/ui-iteration-evidence/detail/settings-storage-1440.png)及 [540×460 设置分组](../tests/native/ui-iteration-evidence/detail/)已经截图检查。记录的是 Qt 离屏逻辑尺寸。实体 Windows 缩放和人工操作另行验收。
- 专项使用合成图片、临时配置和模拟请求。保存设置后直接检验临时配置及会话状态。
