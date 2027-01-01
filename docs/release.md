## Ciallo · 下载 Mac 版

**[下载 Ciallo v1.1.0 · Mac 通用版 DMG](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/Ciallo-Mac-1.1.0-Universal.dmg)**　约 26 MB

适用于 **macOS 14 及以上**。同一个安装包支持 Apple 芯片和 Intel 处理器。Ciallo 使用 macOS 自带的 WebKit，无需另装 Python 或浏览器。

1. 升级前先退出旧版 Ciallo，双击下载的 DMG。
2. 将 **Ciallo** 拖到 **Applications（应用程序）**。升级时按提示选择「替换」。
3. 推出磁盘镜像，从「应用程序」打开 Ciallo。首次使用校内服务时，到「设置 → 登录与资料」登录。

升级会沿用旧版的排期链接、预约记录和后台计划。应用未使用 Apple Developer ID 签名，也未经 Apple 公证。请核对 [SHA-256 校验文件](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/SHA256SUMS.txt)，并遵循设备的安全策略。如遇安全提示，请参阅 [Apple 官方说明](https://support.apple.com/zh-cn/102445)。

### 这一版有什么变化

- **安装包更小。** 腾讯文档、北大线下会议室、交我办和北大腾讯会议及门户申请都改用系统 WebKit，移除了随应用分发的 Firefox、Chromium 和驱动。
- **按需登录，静默核对。** 登录窗口关闭后，Ciallo 在本次运行期间复用相应平台的会话。每次退出再打开后，使用校内服务前请重新登录。腾讯文档仍使用免登录的排期链接。
- **沿用已有计划。** 线上与线下可分别设为只核对或自动补订。需要定时核对校内预约时，请保持 Ciallo 运行并登录对应平台。退出后后台仍可读取公开排期，但无法复用学校登录状态。遇到登录失效，后台会提示你核对，不会弹出网页。
- **保留原来的组会流程。** 按月核对和预约，会前两天读取最新排期。多篇文献逐篇查找 PDF，组会通知生成后由你复制发送。
