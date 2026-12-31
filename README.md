<p align="center"><img src="mac/art/Ciallo.png" width="112" alt="Ciallo 图标"></p>

# Ciallo ～(∠・ω&lt; )⌒★!

一款在 Mac 本地运行的组会助手。提前核对和预约会议，再在会前两天按腾讯文档的最新安排生成通知，供管理员复制发送。

## 下载 V1.0

适用于 macOS 14 及以上。打开苹果菜单中的「关于本机」，根据芯片或处理器选择一个安装包。三个版本功能相同，都包含 Python、Playwright 和专用浏览器。

| 你的 Mac | 安装包 |
| --- | --- |
| Apple 芯片，M 系列 | [下载 Apple 芯片版](https://github.com/songfei-psy/Ciallo/releases/download/v1.0/Ciallo-Mac-1.0-AppleSilicon.pkg) |
| Intel 处理器 | [下载 Intel 版](https://github.com/songfei-psy/Ciallo/releases/download/v1.0/Ciallo-Mac-1.0-Intel.pkg) |
| 不确定芯片，或要分发给不同的 Mac | [下载通用版](https://github.com/songfei-psy/Ciallo/releases/download/v1.0/Ciallo-Mac-1.0-Universal.pkg) |

[所有版本与 SHA-256 校验值](https://github.com/songfei-psy/Ciallo/releases) · [排期模板](templates/ccnn-schedule.xlsx) · [维护手册](docs/maintenance.md)

安装包未使用 Apple Developer ID 签名，也未经 Apple 公证。macOS 可能阻止安装。请从本仓库的 Releases 下载并核对校验值，遵循设备的安全策略。安装前退出旧版，安装后从「应用程序」打开 Ciallo。

## 第一次使用

1. **设置排期表。** 在「设置 → 通知与文献」下载模板，将它导入腾讯文档。也可以直接填写自己的在线表格链接，点击「验证并保存」。公开发行版没有预设任何课题组的排期链接。
2. **按需登录。** 在「设置 → 登录与资料」选择交我办，或选择北京大学并分别登录北大门户和腾讯会议网页（SSO 企业域名 `pku`）。北大线下会议室需要在可信校园网内单独登录，该校内服务使用 HTTP。验证码和统一认证由本人完成。
3. **核对一场组会。** 在「月度预约」先只读核对。选择日期后可测试预填。正式提交前检查日期、房间、时段和账号。北大线上预约包括创建会议及申请锁定资源，创建成功后仍需核对申请状态。
4. **需要定时运行时**，前往「学期计划」设置星期、起止日期、线上时间和线下时段。确认计划后才会注册本机后台。建议先试用只读模式。自动补订需要额外确认并补齐相应的预约资料。

## 每周只维护一张表

使用「汇报名单」工作表，保留模板的列位置。日期在 B 列，姓名在 C 列，汇报类型在 D 列，备注在 E 列。

| 日期 | 姓名 | 汇报类型 | 备注（文献题目） |
| --- | --- | --- | --- |
| 2027.03.03 | 示例同学甲 | 文献汇报 | 填写完整论文标题 |
| 2027.03.17 | 示例同学乙 | 个人进展 | |

这个例子中，3 月 10 日没有排期，生成通知时按停会处理。个人进展无需题目。文献汇报可选择查找公开可获取的 PDF 并存入指定目录。月度预约依据学期计划，修改汇报人或删除排期不会自动取消已预约的资源。

读取表格需要链接持有者可免登录查看。只放允许这样分享的排期信息，勿在表格中存放联系方式、校园卡号或登录信息。链接保存在当前 Mac 用户目录，学校登录会话由各自的专用浏览器目录管理。后台运行依赖本机登录状态、网络和学校权限。通知保留为草稿，不会发到群里。

## 开发与维护

网站改版时请先查看[适配模块与测试对照表](docs/maintenance.md)。本次提供 macOS 客户端。仓库中保留跨平台 Python 逻辑与早期 Qt 入口，没有发布 Windows 安装包。

| 贡献 | 开发者 |
| --- | --- |
| 整体构想 | Fei Song |
| 软件命名和图标创意 | Mack Ma |
| 全部技术实现 | Codex |

## 许可

Ciallo 的原创源码（含 V1.0）采用 [MIT 许可证](LICENSE)。使用、修改和再分发时请保留版权和许可声明。

项目名称及[图标](mac/art/Ciallo.png)单独说明，源码许可不授予图标的独立再利用权。Python、Playwright、Firefox、Chromium 等第三方组件各自遵循原许可，详见[组件及来源](packaging/Notices/Components.txt)与安装包内的许可文件。
