# desktop-ai-002 一屏布局与自定义风格

2026-12-08，用户明确要求在现有feature/volcengine-ai-settings继续实现五项：默认watermark=false；四分区设置和自由风格增删改；紧凑双列AI接口设置；图片面板紧凑参考槽/参数行/弹性提示和完整生成按钮；统一ComboBox箭头/弹出菜单。按L2迭代办理，复用当前架构和已批准视觉，不重走整体规划。main保持c53064d，不合并/推送，不替换正式安装，不读真实草稿或Key。

## 实施与接口

- 配置/请求实现工作树仅写src/native/ai_config.py、app_settings.py、volcengine_images.py及test_ai_config.py/test_volcengine_images.py。root写settings_dialog.py、ai_widgets.py、ui_controls.py、ui.py、安装资源完整性、集成/布局测试和文档。最终由非实现者独立审查/实际运行。
- 新ai_config.py负责风格配置逻辑。用户数据仍原子保存到本机app-settings.json（不得把用户模板当Python源码写回）。当前用户DPAPI、密钥不进snapshot/备份/日志等边界保持。
- 配置schema升version=2；canonical使用styles=[{'id':str,'name':str,'prompt':str},...]（不包含保留none）。支持删除所有自定义项。ID稳定唯一，名称非空（不含控制字符）、提示8k以内；总文件有界。固定“无”由运行时追加末尾，用户不可改删。已有version1 style_prompts必须保留修改后的模板并带原中文名迁移，密文保留不变；加载不自动写盘，显式保存才升级。
- AppSettings.snapshot()含styles新列表，并提供派生style_prompts兼容映射（含none:''）；update支持styles全量替换与旧style_prompts部分更新，二者互斥；get_api_key/has_api_key/三态update原API不变；DEFAULTS、STYLE_PRESETS、RATIO_CHOICES保留兼容出口。内存/磁盘并发与坏文件原件保护保持。
- ai_config.py导出DEFAULT_STYLES（5项不含none）、normalize_styles(items)->list、migrate_legacy_styles(mapping)->list、style_entries(config)->list[{id,name,prompt}]（读取styles，缺失则兼容旧映射，固定none在末尾）、style_prompt(config,id)->str。id消失时UI退回首项或none。
- 所有generate payload显式watermark=False，已知/自定义/精修模型同样；probe仍只GET models，不触付费生成。网络修改只增加该字段，不弱化异步/TLS/取消/凭据排除。
- 设置导航为storage存储与导出、ai AI接口设置、styles风格预设、general常规与效率。styles左列表+新增/删除，右名称/提示词；取消不保存，统一保存原子落盘，新增按现有自定义Modal输入名称。无独立API菜单。
- AI面板风格为动态胶囊+管理定位styles；参考条含原图缩略图、额外图/悬浮删除、虚线添加槽（选择/拖入/CtrlV），参数模型65%+比例35%同排，提示弹性、生成按钮锚底。保留异步准备/粘贴隔离/双模式/对比与保存安全。
- “无滚动条”必须解决容器溢出，不能仅隐藏条而裁切；默认窗口及540x460下，核心表单/按钮都在可视范围。无界风格/多参考用轻量翻页控制保持固定高度，无计数角标。必要长文本编辑保留内部键盘/滚轮，不通过滚动找表单控件。
- 全局自定义ComboBox使用Qt标准箭头图标、统一白底圆角弹出列表与无check-indicator委托；定位以控件与screen可用区域为准，不能弹错屏或超屏。

## 验证

合成旧配置（含修改模板/DPAPI）升级、增删改/全删/取消/重开、坏样本拒绝和原子失败保旧、各模型请求watermark false；真实QtNetwork loopback与原网络回归。UI实际操作并截图默认1280x704/752、1920x1080、540x460；四分区全控件及AI参数/生成完全可见、geometry containment/scroll range 0、多个自定义风格/13refs可管理、下拉箭头像素/弹出选择/关闭/边缘屏幕定位。原粘贴/生成/保存/目录/备份/恢复/清理回归；不调用真实付费服务。交付改动摘要、测试结果与截图要点，当前分支保留待用户验收。
