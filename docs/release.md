## Ciallo · 下载 Mac 版

适用于 **macOS 14 及以上**。在苹果菜单中打开「关于本机」，查看「芯片」或「处理器」，选择下方一个 DMG 即可。三个版本功能相同，均使用 macOS 自带的 WebKit，无需另装 Python 或浏览器。

| 你的 Mac | 下载 DMG · v1.1.0 | 大小 |
| :--- | :--- | ---: |
| Apple M 系列芯片 | **[Apple 芯片版（Apple Silicon）](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/Ciallo-Mac-1.1.0-AppleSilicon.dmg)** | 约 15 MB |
| Intel 处理器 | **[Intel 版](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/Ciallo-Mac-1.1.0-Intel.dmg)** | 约 15 MB |
| 不确定芯片，或想把同一文件发给不同机型的同学 | **[通用版（Universal）](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/Ciallo-Mac-1.1.0-Universal.dmg)** | 约 23 MB |

### 拖放安装

1. 双击下载的 `.dmg` 文件。升级前请先退出旧版 Ciallo。
2. 将 **Ciallo** 拖到镜像窗口里的 **Applications（应用程序）** 文件夹。如果已安装旧版，按提示选择「替换」。
3. 等待复制完成，推出磁盘镜像。从访达的「应用程序」打开 Ciallo。

升级会沿用旧版的排期链接、预约记录和后台计划。首次使用校内服务时，请到「设置 → 登录与资料」重新登录。

应用和安装包未使用 Apple Developer ID 签名，也未经 Apple 公证。请核对 [DMG 的 SHA-256 校验值](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/SHA256SUMS-DMG.txt)，并遵循设备的安全策略。如遇安全提示，请参阅 [Apple 官方说明](https://support.apple.com/zh-cn/102445)。

<details>
<summary>备用下载 · 使用 macOS 安装器（PKG）</summary>

需要用 macOS 安装器时，可选择 [Apple 芯片版 PKG](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/Ciallo-Mac-1.1.0-AppleSilicon.pkg)、[Intel 版 PKG](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/Ciallo-Mac-1.1.0-Intel.pkg) 或 [通用版 PKG](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/Ciallo-Mac-1.1.0-Universal.pkg)。核对 [PKG 的 SHA-256 校验值](https://github.com/songfei-psy/Ciallo/releases/download/v1.1.0/SHA256SUMS.txt) 后双击文件，按系统提示完成安装。DMG 和 PKG 二选一即可。

</details>

### 这一版有什么变化

- **安装包更小。** 腾讯文档、北大线下会议室、交我办和北大腾讯会议及门户申请都改用系统 WebKit，移除了随应用分发的 Firefox、Chromium 和驱动。
- **按需登录，静默核对。** 登录窗口关闭后，Ciallo 在本次运行期间复用相应平台的会话。每次退出再打开后，使用校内服务前请重新登录。腾讯文档仍使用免登录的排期链接。
- **沿用已有计划。** 线上与线下可分别设为只核对或自动补订。需要定时核对校内预约时，请保持 Ciallo 运行并登录对应平台。退出后后台仍可读取公开排期，但无法复用学校登录状态。遇到登录失效，后台会提示你核对，不会弹出网页。
- **保留原来的组会流程。** 按月核对和预约，会前两天读取最新排期。多篇文献逐篇查找 PDF，组会通知生成后由你复制发送。
