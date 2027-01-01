<p align="center">
  <img src="docs/images/ciallo.png" width="100%" alt="Ciallo 的组会工作台，桌上摆着电脑、论文和日历">
</p>

<h1 align="center">Ciallo ～(∠・ω&lt; )⌒★!</h1>

<p align="center"><strong>你只管更新组会安排，剩下的交给 Ciallo！</strong></p>

<p align="center">
  🍎 macOS 14+　·　Apple Silicon 与 Intel　·　<a href="https://github.com/songfei-psy/Ciallo/releases/tag/v1.1.0">v1.1.0</a>　·　<a href="LICENSE">MIT</a>
</p>

<p align="center">
  <a href="#下载与安装"><strong>📥 下载 DMG</strong></a>　·
  <a href="https://raw.githubusercontent.com/songfei-psy/Ciallo/main/templates/ccnn-schedule.xlsx">📋 排期模板</a>　·
  <a href="#快速开始">📖 使用指南</a>　·
  <a href="#界面预览">🖥️ 界面预览</a>
</p>

Ciallo 是一款在 Mac 本地运行的实验室组会助手。学期初设好时间，按月预约会议室和腾讯会议。每周只需维护一张腾讯文档，Ciallo 会在**会前两天**读取最新安排，整理文献和通知草稿。你核对后复制发送即可。

## 它能做什么？

| 功能 | Ciallo 会帮你做什么 |
| :--- | :--- |
| 📅 组会排期 | 从腾讯文档读取本次和下次汇报。某周没有安排，就跳过那周的通知。 |
| 🏫 线下会议室 | 按月核对并预约北大王克桢楼的会议室，线下时段可单独设置。 |
| 🎥 腾讯会议 | 通过交我办或北京大学预约三小时的线上会议，核对会议号。 |
| 📚 文献下载 | 同一人可汇报多篇文献。逐篇查找公开 PDF，下载失败时可单独重试。 |
| 📢 组会通知 | 汇总时间、地点、会议号和下次安排，生成可复制的通知，不自动发到群里。 |
| 🌙 后台运行 | 按北京时间定时检查。线上和线下可分别选择不使用、只核对或自动补订。 |

## 界面预览

**本次组会** · 左边核对通知，右边查看预约和文献。即使有一篇 PDF 暂时找不到，也能先复制完整通知。

[![本次组会，含两篇文献、下次安排和逐篇下载状态](docs/images/meeting.png)](docs/images/meeting.png)

<details>
<summary>观看 12 秒演示 · 从读取排期到复制通知</summary>

![演示读取腾讯文档、生成通知、补齐第二篇文献和复制通知的过程](docs/images/notice.gif)

</details>

<table>
  <tr>
    <th width="50%">月度预约</th>
    <th width="50%">学期计划</th>
  </tr>
  <tr>
    <td valign="top"><a href="docs/images/month.png"><img src="docs/images/month.png" width="100%" alt="按日期并排核对腾讯会议、线下会议室和通知时间"></a></td>
    <td valign="top"><a href="docs/images/semester.png"><img src="docs/images/semester.png" width="100%" alt="设置学期范围、组会时间和两种预约的后台模式"></a></td>
  </tr>
  <tr>
    <td>哪一周只订了会议室，还缺腾讯会议？按行就能看清。</td>
    <td>线上开三小时，线下只用两小时？两个时段可以分开设。</td>
  </tr>
</table>

<sub>点击截图可查看大图。截图和动图均使用虚构的演示数据，会议号已隐藏。</sub>

## 下载与安装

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

<details>
<summary>如何校验安装包和升级旧版？</summary>

在下载目录打开终端，执行 `shasum -a 256 Ciallo-Mac-1.1.0-AppleSilicon.dmg`，其他版本请换成实际文件名。在对应格式的校验文件里找到同名文件，比对两处 SHA-256 值。若不一致，请停止安装。

完成安装后，从「应用程序」打开一次 Ciallo。此版沿用原计划和文档设置。如果看到后台读取规则的更新提示，请在「设置 → 通知与文献」中点击「同步读取规则」。

</details>

## 快速开始

1. **接入排期表。** 将[组会排期模板](https://raw.githubusercontent.com/songfei-psy/Ciallo/main/templates/ccnn-schedule.xlsx)导入腾讯文档，或沿用符合下方格式的在线表格。到「设置 → 通知与文献」粘贴链接，点击「验证并保存」。
2. **登录需要的平台。** 在「设置 → 登录与资料」选择腾讯会议账号和线下会议室。只使用其中一项时，只需登录对应平台。
3. **先做一次只读核对。** 在「月度预约」确认日期、时段和已有预约。可以先测试单场预填，核对无误后再提交。
4. **设置学期计划。** 选择学期起止日期、星期和每天检查的时间。预览日期和权限，确认后才会启用后台。建议先选择「只核对」。需要自动补订时，再补齐预约资料并单独授权。

### 每周只维护一张表

工作表命名为「汇报名单」。同一场组会只填一行，多篇文献**从 E 列向右连续填写，每格一篇，遇到空白就停止读取**。F 列起可沿用腾讯文档自动生成的列名。

| B · 日期 | C · 姓名 | D · 汇报类型 | E · 备注（文献题目） | F · 列1 |
| --- | --- | --- | --- | --- |
| 2027.03.03 | 示例同学甲 | 文献汇报 | How We Remember a Route | Learning to Plan in a Changing World |
| 2027.03.10 | 示例同学乙 | 个人进展 | | |

- **文献汇报**可在每个题目后空一格附上 DOI 或公开链接。通知只显示题目，多篇按顺序编号。可指定 PDF 下载目录，选择手动或自动下载。
- **个人进展**无需填写题目，应用会跳过文献检索。
- **临时调整**时，通知生成前直接修改表格即可。生成后有变动，可在「本次组会」点击「重读文档」。停会时跳过对应日期即可。月度预约仍按学期计划执行，已预约的资源不会自动取消。

<details>
<summary>平台登录、校园网与权限</summary>

- **交我办**使用 jAccount 登录云视频服务。
- **北京大学**需要分别登录信息门户和腾讯会议网页。SSO 企业域名为 `pku`。先创建会议，再申请锁定资源，提交后请核对审批结果。
- **北大线下会议室**需要可信的校园网环境。校内服务使用 HTTP，验证码和统一认证由本人完成。
- **后台检查**需要校内登录时，请保持 Ciallo 运行并登录对应平台。退出应用后，后台仍可读取公开排期，但无法复用学校登录状态。登录失效时只会提醒你核对，后台不会弹出网页。

</details>

<details>
<summary>排期表可以放哪些信息？</summary>

排期链接需允许持有链接的人免登录查看。请只填写可按这种方式分享的组会信息，不要填写电话、校园卡号、账号密码等资料。

公开发行版没有预设课题组的文档链接。链接保存在当前 Mac 用户目录中。学校登录会话仅在本次运行期间保留，不从 Safari 或旧版浏览器导入。检索公开 PDF 时会向文献服务查询题目或 DOI。

</details>

<details>
<summary>开发、维护与许可</summary>

网站改版时，可从[适配模块与测试对照表](docs/maintenance.md)定位需要调整的部分。仓库保留跨平台 Python 逻辑与早期 Qt 入口，当前仅发布 macOS 安装包。

Ciallo 的原创源码（含 V1.0）采用 [MIT 许可证](LICENSE)。使用、修改和再分发时请保留版权和许可声明。项目名称及[图标](mac/art/Ciallo.png)单独说明，源码许可不授予图标的独立再利用权。

Mac 版使用系统 WebKit。Python 与 certifi 的许可见[组件及来源](packaging/Notices/Components.txt)和应用随附的许可文件。

</details>

## 幕后开发者

<table>
  <tr>
    <th width="33%">💡 Fei Song</th>
    <th width="34%">🎨 Mack Ma</th>
    <th width="33%">💻 Codex</th>
  </tr>
  <tr>
    <td align="center">整体构想</td>
    <td align="center">软件命名与图标创意</td>
    <td align="center">全部技术实现</td>
  </tr>
</table>

<p align="center"><img src="docs/images/plane.png" width="300" alt=""></p>

<p align="center">
  <strong>愿每一个组会管理员，都能早点下班。</strong><br>
  Ciallo ～(∠・ω&lt; )⌒★!
</p>
