# OpenMontage → X Share（Chrome 扩展）

在已登录的 Chrome 里打开 X 发帖页，自动填文案、挂上成片视频并（可选）点 Post。  
**不使用 X Post API。**

## 安装 / 更新后必做

1. 打开 Chrome → `chrome://extensions`
2. 开启「开发者模式」
3. 「加载已解压的扩展程序」→ 选本目录（已加载则点 **重新加载**）
4. **刷新** OpenMontage Studio 页面（否则旧桥接脚本还在）
5. 确认已登录 [x.com](https://x.com)
6. 成片页点「分享视频到 X」

## 设置

扩展图标 → **自动点击 Post**（可关，改手动确认）

## 排查

| 现象 | 处理 |
|------|------|
| 提示未检测到扩展 | 重载扩展 + 硬刷新 Studio（Cmd+Shift+R） |
| 打开了 X 但没挂视频 | 扩展弹窗关掉自动 Post，看是否出现附件；确认 x.com 已登录 |
| 发帖按钮灰 | 等视频处理完；或关自动 Post 后手动点 |

不会调用 Twitter/X 的发推 API。
