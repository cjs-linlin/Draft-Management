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


## 完成记录（2026-12-08）

- 开发与修复提交：10e5ef8（schema v2 / ai_config）、4e10aa4（watermark）、78d8080（紧凑布局与风格管理）、8234c0f（独立审查问题修复）。全部位于 feature/volcengine-ai-settings；main 仍 c53064d，未合并或推送。
- 设置四分区全部使用直接布局，不再含页面 QScrollArea；AI 工具面板也无 QScrollArea。默认及窄窗口直接显示所有表单操作，提示词弹性伸缩；多风格/参考图小型翻页，固定“无”在胶囊末尾。长名称展示省略但保留完整原值，提示模板保留编辑器内部滚动。
- 全部生图分支（含自定义/精修）实际 loopback 请求含 watermark:false；未调用火山真实云端，不能将该验证称作云端效果验收。
- 新旧配置、DPAPI 密文延续、风格 CRUD/全删/取消、原子保存及备份凭据排除经过实际验证。风格数据持久化于 app-settings.json；ai_config.py 仅负责配置逻辑，用户模板不写 Python 源码。
- 独立检查发现并闭环：打开设置后缩小主窗口时 overlay 不随动；跨屏窗口内下拉菜单钳制到原主屏；新增/加载长风格名称被200字符编辑限制静默截断。修复只涉及当前设置/AI弹窗、共享下拉控件与风格编辑，未扩改全局 Modal。最终 owner Move/Resize 同步、viewport 分页即时重算、控件中心所在屏幕定位、长名完整保留均通过。

## 实测结果与证据

- 完整现有 unittest discover（78d8080）：134 项，133 通过、1 项 Windows symlink 权限不可用跳过，退出0，231.025秒。包括配置、真实 QtNetwork loopback、原生UI、存储、备份恢复、迁移、安装、更新、旧导出回归。日志 [ai-layout-unit-tests.log](../output/ai-layout-unit-tests.log)。
- 三项边界修复后的最终受影响 UI 组合回归（8234c0f）：test_ai_widgets、test_ai_integration、test_compact_layout、test_ui_flow 共34项全部通过，55.237秒。包含7项新布局专项：长名称（新建240字符/合法已加载40000字符）、反复owner缩放、双800x800虚拟屏实际popup定位、风格翻页/删除/重启与none锁定。日志 [ai-layout-final-ui-tests.log](../output/ai-layout-final-ui-tests.log)。两组为重复覆盖，不能相加当作不同用例总量。
- 现有 independent_ai_acceptance.py 的 settings/forms/layout/ui 四组共5条端到端操作链均通过；旧滚动定位断言升级为四分区及可见控件完整包含，无 ensureWidgetVisible 或先滚到底的方式。涵盖绑定/导出/恢复/清理、GET-only探测、QtNetwork→AI→真实合成Storage、9MP异步粘贴/关闭与小窗页脚。
- 非实现者独立复测：见 [独立审查](ai-layout-review.md)。仅离屏Qt与合成数据，没有接管鼠标键盘，没有读取真实用户Key、将真实草稿用于测试或发起付费出图。
- 截图已实际检查：[默认双列接口页](../output/ai-layout-independent-review/settings-ai-1280x704.png)、[独立风格分区](../output/ai-layout-independent-review/settings-styles-1280x704.png)、[540×460忙碌/错误/多参考图](../output/ai-layout-independent-review/ai-busy-error-refs-540x460.png)、[主窗口缩小后设置随动](../output/ai-layout-independent-review/settings-owner-shrink-after-fix.png)。所有可操作控制完整包含于各自页面/面板，风格列表实际 scroll range=0，生成按钮完整；超长单行内容用原生编辑水平访问或省略+完整tooltip。
- 功能预览已正常重新打开，后台确认 PID 34076 的可见窗口标题“草稿箱 · 功能预览 - 草稿箱”。直接使用既有 output/ai-settings-preview/data；未重新初始化或清空。正式程序/任务栏入口未替换，等待用户验收。入口 [草稿箱-功能预览.lnk](../output/ai-settings-preview/草稿箱-功能预览.lnk)。
- 静态检查：Python编译与安装源文件完整性已由上述测试覆盖；git -c core.whitespace=cr-at-eol diff --check 通过（项目保留既有Windows文档换行）。


## desktop-ai-003 收尾微调（2026-12-08，已完成，待用户验收）

用户授权基于当前功能分支继续3项局部UI微调，不更改接口、数据结构或存储逻辑。基准de1d415；按L2局部迭代，主控实施、运行与截图，独立审查复核实际操作。产品修改仅ai_widgets.py，测试及此任务记录相应更新。

- 参考区单行最多4个等宽等高圆角格：主图固定第1格，角标“主”，去掉下方文字；额外参考图hover删除，添加格为“+ / 粘贴/拖入”，同尺寸、选择/拖入/Ctrl+V均保留。原13张额外参考上限不改，3个后续格翻页，最后空位为添加入口。满页时下一页仍可添加，不丢已选图、不改变请求载荷。低高度窗口用近正方形，保证提示与生成按钮完整可见。
- 两模式生成结果统一为左次级“覆盖原图”、右主“添加到画板”；移除参考模式的UI覆盖限制，继续使用既有overwrite/new信号及事务替换/历史备份。存储/网络代码不改，配置字段仍兼容。
- 模型下拉保留完整可编辑ID；未聚焦时从左显示并在右侧省略，聚焦时编辑完整值；tooltip始终完整，焦点退出/模型变更/缩放后同样正确，不把省略后的展示值写入请求。
- 验证等格几何、主角标、0/1/2/3/13张参考与翻页/删除/添加、粘贴隔离、两种模式覆盖事务/备份/重复保存及回滚、长模型鼠标/键盘/粘贴/请求值、默认及540×460/busy/error/owner缩放截图；当前分支保留待验收，未明确授权前不合并/推送或更新正式安装。


### 003 完成与验证

- 当前产品提交：ab0b2ba（三项UI）、d0b7518（回收未进入布局的旧添加按钮）、919789b（显式显示重建的主图与页箭头，消除快速翻页时依赖后续布局才可见的时序）。产品代码仅 src/native/ai_widgets.py；volcengine_images.py、ai_config.py、app_settings.py、storage.py 相对 de1d415 无差异。接口、数据结构和本地保存实现未改变。
- 参考卡片均分四列：默认约77×77，小窗低高为约111×76近正方形；主角标叠加、无底部文字，图像按原比例完整容纳，额外图悬浮×。满页主+3图，主卡底部页箭头访问其余参考及添加格；原13张数据均保留。
- 两模式生成后始终仅有两个结果按钮：左次级覆盖，右主添加；new_button 为既有new操作的同一按钮兼容句柄，不额外显示第三个操作。重复提交/忙碌/已保存禁用、失败可重试、冻结原图目标和事务备份保持。
- 模型闲置自绘为左起右省略，完整ID tooltip；聚焦编辑仍使用完整原生QLineEdit，失焦、选择模型、缩放后不再向左截首，API捕获值始终完整。
- 完整 unittest discover（ab0b2ba）：140项，139通过、1项Windows符号链接权限跳过，退出0，172.471秒。[日志](../output/ai-polish-full-tests.log)。现有UI/layout两条QtNetwork回环→UI→Storage操作链同样通过，[UI](../output/ai-polish-ui-acceptance.log)、[小窗/异步](../output/ai-polish-layout-acceptance.log)。
- 最后资源清理和页箭头显示修复后的受影响UI组合（919789b）：test_ai_widgets + test_ai_integration + test_compact_layout 共36项全部通过，34.403秒，[最终日志](../output/ai-polish-final-ui-rerun.log)。含真实点击反复16次翻页，每次DeferredDelete后只余一个当前添加控件；两模式结果动作、reference实际SQL触发器提交失败→状态/原图/历史不变→重试成功→覆盖前原字节历史及重开检查；完整模型ID请求；四尺寸与busy/error可视包含。此36项与完整回归存在重复，不能相加作为独立总数。
- 失败轨迹保留：首轮旧测试仍期望“默认覆盖按钮为主”而失败，已按用户明确新交互改成次级覆盖/主添加并重跑通过（ai-polish-first-tests.log / ai-polish-ui-tests.log）。独立审查另发现满页hidden picker不在layout清理范围，已回收；新增资源测试也发现快速翻页时页控件未显式show的可见性失败，显式show后原失败用例及36组合通过（ai-polish-final-ui-tests.log保留失败，ai-polish-final-ui-rerun.log为修复后结果）。未删除断言或将不可见控制直接发click冒充可用。
- 独立实际复核与发现闭环见 [ai-layout-review.md 的003节](ai-layout-review.md)。主控实际查看默认四格、主角标/悬浮×、540×460 busy/error/结果操作和长模型截图；未使用真实草稿、用户Key或云端付费接口。没有接管桌面鼠标键盘。
- 验收截图：[四格参考](../output/ai-polish-independent-review/refs-2-desktop.png)、[满格与下一页添加](../output/ai-polish-independent-review/refs-3-next-add.png)、[参考模式结果双按钮](../output/ai-polish-independent-review/reference-result-540.png)、[540×460生成中与长错误](../output/ai-polish-independent-review/busy-error-540x460.png)、[长模型左起右省略](../output/ai-polish-independent-review/model-idle-1280x752.png)。
- 仍保留 feature/volcengine-ai-settings，main=c53064d不变；未合并、推送或更新正式安装。完成后仅正常重开既有数据的功能预览，交用户验收后再决定合并。

- 最终919789b独立复审：119/119检查点通过；另16次短事件步进翻页，主图及两页控件点击后立即可见，17个picker计数观测始终为1，无开放问题。独立证据及SHA256见003审查节。
- 功能预览已用原data-dir正常重开；只读窗口元信息确认PID28872可见，标题“草稿箱 · 功能预览 - 草稿箱”，[启动记录](../output/ai-polish-preview-status.json)。未清空/重置已有预览数据，未更新正式入口。git差异检查通过，工作分支交付待用户验收。
