# 顶部栏页码与新增入口修复

## 已确认范围
只恢复顶部栏多页码与新增入口；不修改侧边栏、文字区、图片列表。L1 局部 Bug 修复，额外进行了独立根因分析与复审。

## 历史与根因
已执行 git log -p -n 5 -- src/native/ui.py 与 window_chrome.py。顶部栏合并提交 7dfbd47 后，页签仍由 render_tabs 遍历生成，新增按钮仍绑定 new_page，Storage.save/sync 的页面目录生成逻辑完整。问题为外层/内部滚动区域尺寸缓存导致48px裁剪，以及全局按钮padding让控件超过32px。

## 实施
仅生产文件 src/native/window_chrome.py：按按钮实际宽度计算页码区，限制在操作区左侧可用空间内，同时同步滚动区宽度；动态新增、分类切换与窗口缩放重新计算。页码容器局部覆盖padding/min-height，保留32px高度。底层新增、持久化与目录同步代码未改。

## 验证及边界
专用 DraftBoxRuntime 离屏执行 unittest discover -s tests/native -p test_title_bar.py：5项通过，含新增后多页码完整可见、点击新增写入隔离存储、切页、540–1440px窗口几何、拖拽与窗口按钮回归。原缺陷先以48px viewport复现。只使用合成临时数据，未访问真实密钥或付费接口。
截图：output/titlebar-fix/three-tabs-and-add.png，已视觉检查页码与新增图标完整，操作按钮无重叠。
手测包：output/titlebar-acceptance/preview.cmd，独立native程序副本与data目录，首次创建至少3页，不覆盖已有预览数据。
自检：布局通过；间距通过；按钮层级保留；主题未引入色值；交互专项通过；正式桌面视觉与交互尚未执行。
未替换正式包、未启动手测窗口、未提交/合并/推送。原Projects/草稿箱-2未提交改动保留。工作区个人偏好文件缺失已如实报告。

## 本地正式更新与重启
用户随后要求重新启动，已正常退出旧程序，以修复版执行 --update --no-launch 后重新启动。更新器返回 updated、data_unchanged=true。备份：%LOCALAPPDATA%\Programs\DraftBox\native-backups\20261223T145759Z-update-d685ffd3。正式窗口实际视觉交互仍未执行，未提交或推送。
