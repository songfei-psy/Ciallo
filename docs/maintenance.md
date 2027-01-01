# 网站适配与版本发布

## macOS 网页与登录

从 v1.1.0 起，Mac 版通过系统 WKWebView 访问腾讯文档、北大线下会议室、交我办和北大视频。保留 Python 解释器和证书，不再打包浏览器或驱动。跨平台的 Python 入口仍保留 Playwright 适配。

从旧版升级时，沿用应用标识、个人设置、钥匙串、已授权计划与预约记录，不导入旧浏览器或 Safari 的学校登录状态。在「设置 → 本机自检」可用四个本地示例页面检查网页操作、通知和临时后台副本。自检不会登录或注册任务。

北大线下、交我办、北大视频分别持有临时会话。腾讯文档每次读取都使用新的临时环境。登录窗口关闭后可继续使用当前会话，退出程序会结束会话。学校也可能提前使会话过期。

计划进程在应用运行时通过短时标记请求同版本前台处理，标记只含计划版本和截止时间。接收方重新检查已启用计划、日期、运行锁和当天执行记录。退出应用后，独立后台仍可读取公开文档和自己的记录，但失去学校登录状态。遇到登录失效会提示复核，未核实的会议号需人工确认。若已授权自动补订，「立即执行」会按原授权运行。只想查看结果时，请用「月度预约」核对，后台不会自行弹出登录窗口。

## 优先定位故障

| 出现问题的位置 | 优先检查 | 可复现的离线测试 |
| --- | --- | --- |
| 腾讯文档读不到日期、表头或题目 | [sheet.py](../ccnn/sheet.py) 的 select_header、read_grid 与 [Sheet.js](../mac/Sheet.js) | test_single_sheet、test_multi_paper、test_sheet_settings |
| 通知排版、个人进展、文献下载 | [notice.py](../ccnn/notice.py)、[papers.py](../ccnn/papers.py) | test_assistant、test_multi_paper |
| 北大线下会议室登录、房间、日期、表单 | [portal.py](../ccnn/portal.py) 负责网页，[rooms.py](../ccnn/rooms.py) 负责计划与记录 | test_rooms、test_room_form、test_room_choices |
| 交我办云视频 | [sjtu.py](../ccnn/sjtu.py) 的登录、记录查询、prefill、submit | test_video、test_platform_switch |
| 北大腾讯会议网页或资源申请 | [pku.py](../ccnn/pku.py) 的 fill_meeting、choose_capacity、fill_school、verify_school | test_pku_video、test_pku_dates、test_pku_capacity、test_pku_windows |
| 线上平台切换、跨账号冲突 | [video.py](../ccnn/video.py)、[VideoPage.swift](../mac/VideoPage.swift) | test_platform_switch、test_dashboard |
| 会前两天生成、同日去重、异常恢复 | [automation.py](../ccnn/automation.py)、[Agent.swift](../mac/Agent.swift) | test_automation、test_dashboard |

界面通过 [main.swift](../mac/main.swift) 调用 [worker.py](../worker.py)，每项任务开启独立进程，标准输入输出每行传一条 JSON。Mac 上的 [webkit.py](../ccnn/webkit.py) 在任务中调用 [WebKitHost.swift](../mac/WebKitHost.swift)，由主线程在独立脚本环境执行 [Controls.js](../mac/Controls.js) 或 [Sheet.js](../mac/Sheet.js)。检查数据流时先看 operation，再定位各模块的 dispatch。不要把调试日志写入标准输出。

## 网站更新后的最短路径

1. 先用只读核对确定出错阶段。区分登录过期、网络不可达、表头改变、控件定位失败、平台拒绝提交。给错误状态留出人工确认路径，不能把未读到列表当作空闲。
2. 把脱敏后的表头、列表文本或模拟控件写入相应测试。先复现问题，再只改对应的网页适配代码。不要提交真实排期、网页完整快照、身份信息或浏览器会话。
3. 用 Python 3.10 以上版本在仓库根目录执行离线回归。以下命令分别运行北大线上专项测试和全量测试。

```bash
python3 -B -m unittest discover -s tests -p 'test_pku*.py'
python3 -B -m unittest discover -s tests
```

4. 在 Mac 上实测「本机自检 → 只读核对 → 单场预填」。腾讯文档可单独运行「检查格式」。预填不会提交申请，但第三方平台可能保留输入。正式预约和取消操作单独取得管理员确认。
5. 特别检查同一时段已有预约、登录状态失效、提交后响应中断、资源锁定待审。线上会议已创建但资源未锁定时先核对既有会议号，避免重复创建。

## 在 Mac 上重新构建

需要 macOS 14 以上、包含 Swift 编译器的 Apple 开发工具、Python 3.10 以上、网络和足够的临时空间。发行版使用的解释器与开发工具互相独立。

```bash
bash packaging/build.sh
```

脚本逐步执行离线测试、依赖校验、编译、打包、解包核对和本机架构自检。每次使用新的构建目录，默认输出在 `dist/时间戳/release`。也可给脚本指定新的输出目录。Apple 芯片版、Intel 版和通用版各生成一个 DMG 和一个 PKG。README 和发布说明优先展示 DMG，PKG 放在备用下载区。应用只进行本地临时签名，脚本不含签名证书或公证凭据。

- [dependencies.json](../packaging/dependencies.json) 记录官方组件地址和 SHA-256。只升级网页适配代码时，可以把 CIALLO_PAYLOAD 设置为上一次已验证的轻量构建目录中 payload 的绝对路径，再运行构建。不要传入个人应用数据或浏览器配置目录。
- [runtime.py](../packaging/runtime.py) 准备双架构 Python 和 certifi。更新依赖时核对两种芯片的二进制文件和 [组件声明](../packaging/Notices/Components.txt)。同步更新打包检查及 selftest.py。
- [mac/build.sh](../mac/build.sh) 编译 SwiftUI 界面，组装独立应用。[package.py](../packaging/package.py) 为每种架构生成 PKG，再通过 [disk_image.py](../packaging/disk_image.py) 将同一份应用和 Applications 链接封装成只读 DMG。PKG 的欢迎和完成页使用系统默认界面。[verify.py](../packaging/verify.py) 比较源码及解包内容，挂载 DMG 并复制应用，在推出镜像后核对应用内容并在本机架构执行离线检查。
- 发布工作流会在临时 Apple 芯片 Mac 上实际安装 PKG 并运行离线自检。本地构建不会向「应用程序」目录安装软件。排查安装器空白时，记录芯片、系统版本、文件名和校验值，分开检查安装窗口、安装结果和首次启动。

## 发布与升级

版本号在 mac/Info.plist 的 CFBundleShortVersionString，内部构建号在 CFBundleVersion。迭代时递增构建号，核对 VideoPage.swift 与 SheetSettings.swift 中的后台副本升级判定。更新网站适配器后要确认已启用的后台也运行新版，保留计划权限、日期和去重记录。不要直接覆盖用户的日历、数据库或钥匙串。

只在 GitHub Releases 放安装包。用全新的 Git 标签发布新版本，保留既有版本与校验文件。更新 README 下载链接，在两种芯片上分别验收。检查下载链接和两组清单。下载了全部 DMG 后，可在下载目录运行第一条命令。第二条命令用于核对全部安装文件。

```bash
shasum -a 256 -c SHA256SUMS-DMG.txt
shasum -a 256 -c SHA256SUMS.txt
```

可以推送与版本号一致的 v 开头标签，或在主分支推送以 `[release] ` 开头的发布提交。普通代码推送不会发布。工作流核对版本号并完成三组 DMG 与 PKG 的检查后，再创建对应标签和 Release，不覆盖同名版本。
