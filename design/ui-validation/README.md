# UI 实测截图

2026-12-10，desktop-ui-004。以下为真实Qt离屏窗口截图，来自ego-browser操作的原生镜像，全部使用新建合成库，不含真实草稿或Key。源码同步时补入仓库，供GitHub直接核对；截图不代表已更新本机正式安装。

| 场景 | 结果 |
| --- | --- |
| 工作台分类悬停 | 明确浅灰反馈，完整短标题不弹系统提示 |
| 风格预设1440×900 | 提示词填满余高，新增/删除固定等宽 |
| 风格预设540×460 | 已直接完成新增及删除，外层滚动范围0 |
| 危险按钮悬停 | 浅红底与红字 |

![工作台分类悬停](workbench-hover.png)

![风格预设桌面布局](styles-desktop.png)

![风格预设短窗布局](styles-short.png)

![危险操作悬停](delete-hover.png)

完整过程、测试限制及独立复审见[实施记录](../../docs/interaction-feedback.md)。本机完整状态核对页保留在被Git忽略的`output/interaction-feedback/comparison.html`。

## 图片面板与侧栏追加修复

2026-12-10，desktop-ui-005。以下为独立合成库的Qt实测截图，正式程序已按原生更新流程同步；[验证与边界](../../docs/image-panel-feedback.md)。

![风格文案与模型下拉](image-panel.png)

![设置整行悬停](settings-row-hover.png)

![分类按下使用整行统一底色](category-row-pressed.png)
