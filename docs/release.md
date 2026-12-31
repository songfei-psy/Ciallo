## Ciallo · 下载 Mac 版

适用于 **macOS 14 及以上**。在苹果菜单中打开「关于本机」，查看「芯片」或「处理器」，选择下方一个 DMG 即可。三个版本功能相同，都内置 Python、Playwright 和专用浏览器。

| 你的 Mac | 下载 DMG · v1.0.2 | 大小 |
| :--- | :--- | ---: |
| Apple M 系列芯片 | **[Apple 芯片版（Apple Silicon）](https://github.com/songfei-psy/Ciallo/releases/download/v1.0.2/Ciallo-Mac-1.0.2-AppleSilicon.dmg)** | 300 MB |
| Intel 处理器 | **[Intel 版](https://github.com/songfei-psy/Ciallo/releases/download/v1.0.2/Ciallo-Mac-1.0.2-Intel.dmg)** | 320 MB |
| 不确定芯片，或想把同一文件发给不同机型的同学 | **[通用版（Universal）](https://github.com/songfei-psy/Ciallo/releases/download/v1.0.2/Ciallo-Mac-1.0.2-Universal.dmg)** | 621 MB |

### 拖放安装

1. 双击下载的 `.dmg` 文件。升级前请先退出旧版 Ciallo。
2. 将 **Ciallo** 拖到镜像窗口里的 **Applications（应用程序）** 文件夹。如果已安装旧版，按提示选择「替换」。
3. 等待复制完成，推出磁盘镜像。从访达的「应用程序」打开 Ciallo。

如果之前的 PKG 安装器窗口空白，退出安装器后直接用 DMG 即可。已经装好 v1.0.2 的同学无需重装。

应用和安装包未使用 Apple Developer ID 签名，也未经 Apple 公证。请核对 [DMG 的 SHA-256 校验值](https://github.com/songfei-psy/Ciallo/releases/download/v1.0.2/SHA256SUMS-DMG.txt)，并遵循设备的安全策略。如遇安全提示，请参阅 [Apple 官方说明](https://support.apple.com/zh-cn/102445)。

<details>
<summary>备用下载 · 使用 macOS 安装器（PKG）</summary>

需要用 macOS 安装器时，可选择 [Apple 芯片版 PKG](https://github.com/songfei-psy/Ciallo/releases/download/v1.0.2/Ciallo-Mac-1.0.2-AppleSilicon.pkg)、[Intel 版 PKG](https://github.com/songfei-psy/Ciallo/releases/download/v1.0.2/Ciallo-Mac-1.0.2-Intel.pkg) 或 [通用版 PKG](https://github.com/songfei-psy/Ciallo/releases/download/v1.0.2/Ciallo-Mac-1.0.2-Universal.pkg)。核对 [PKG 的 SHA-256 校验值](https://github.com/songfei-psy/Ciallo/releases/download/v1.0.2/SHA256SUMS.txt) 后双击文件，按系统提示完成安装。DMG 和 PKG 二选一即可。

</details>

### 这一版有什么变化

- Apple 芯片、Intel 和通用版均支持拖放安装。通用版包含两种架构，可跨机型分发。
- 对应架构的 DMG 与 PKG 包含同一份应用。PKG 使用系统默认的欢迎和完成页面。
- 本次只补充安装格式，应用版本仍为 v1.0.2。沿用已有的排期表、预约记录和后台计划。
