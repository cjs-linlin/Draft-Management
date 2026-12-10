# 项目 UI 基线

在应用的公共样式入口加载一次（路径相对 HTML）：

```html
<link rel="stylesheet" href="./ui-kit.css">
```

也可按以下顺序逐一引入，二者选一：

```html
<link rel="stylesheet" href="./ui-kit/tokens.css">
<link rel="stylesheet" href="./ui-kit/components.css">
<link rel="stylesheet" href="./ui-kit/loaders.css">
<link rel="stylesheet" href="./theme-override.css">
```

业务 CSS 置于基线之后，只写布局与业务状态；不重写按钮、输入、选择控件、分段器、导航项的基础外观。
子页面、Tab、Modal 共用此入口，使用母版 L1–L5 骨架与标准 class。
基础 CSS 是完整快照，禁止逐页手改；升级时重新运行风格选择器并确认。theme-spec.json 的 baseline 记录文件摘要和引入顺序。
保留 ui-kit/assets 的相对位置及字体许可。根 assets/ 只放所选 Logo 和背景。
CSS 不提供业务交互或 Lucide 运行库；图标使用项目已有 Lucide 资源，导航保留标准图标槽位。
Qt 等原生界面须显式映射 Token 与组件状态，再运行截图核验；复制 CSS 不会自动给原生控件换肤。
