## Apple 芯片 Mac 可直接拖放安装

如果之前打开 PKG 时安装器一直空白，选择 **Ciallo-Mac-1.0.2-AppleSilicon.dmg** 即可。它与同版本的 Apple 芯片 PKG 包含同一份应用，整个过程无需打开 macOS 安装器。

1. 确认「关于本机」中显示 Apple M 系列芯片和 macOS 14 或更高版本。升级前退出旧版 Ciallo。
2. 双击 DMG，把 Ciallo 拖到镜像里的 Applications 文件夹，等待复制完成。
3. 推出磁盘镜像，从「应用程序」打开 Ciallo。无需再安装 PKG。

## 其他安装方式

- 保留 AppleSilicon、Intel 和 Universal 三个 PKG。所有 PKG 均改用系统默认的欢迎页和完成页，减少对自定义 HTML 的依赖。Intel 处理器请选择 Intel 或 Universal 版。
- 这次只调整安装和验证流程。保留个人设置、预约记录与后台计划，不需要重新配置排期表。旧版安装包仍在原版本的发布页。
- 版本验证包括挂载并复制磁盘镜像、推出后自检，以及在干净的 Apple 芯片 Mac 上安装 PKG 并测试内置组件。

所有版本均内置 Python 和专用浏览器。应用和安装包未使用 Apple Developer ID 签名，也未经过 Apple 公证。请在下载后核对 SHA256SUMS.txt 并遵循本机安全策略。遇到系统安全提示时请参阅 [Apple 官方说明](https://support.apple.com/zh-cn/102445)。
