<img src="static/art/icon-256.png" width="84" align="right" alt="Danmist">

# 雾幕 Danmist

**简体中文** | [English](README.en.md)

[![Release](https://img.shields.io/github/v/release/xShadowMoon/Danmist?label=%E4%B8%8B%E8%BD%BD)](https://github.com/xShadowMoon/Danmist/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

面向 **B 站（及多平台）主播**的本地化弹幕工作台、点歌姬与 OBS 浏览器源套件。
全部运行在你的电脑本地，无需云端服务器，直播数据自动本地存档，不上传任何隐私。

![雾幕主界面](docs/screenshots/01-dashboard.webp)

---

## 快速开始（Windows 开箱即用）

### 方式一：安装版（推荐）

1. 前往 [Releases](https://github.com/xShadowMoon/Danmist/releases/latest) 下载 `Danmist-Setup-vX.Y.Z.exe`（国内下载慢可使用 [百度网盘](https://pan.baidu.com/s/1Ag5Ykctgn8S5OyVNB30jSg?pwd=xn55)，提取码 `xn55`）。
2. 双击安装（默认安装到 `%LOCALAPPDATA%\Programs\Danmist`，无需管理员权限；若 Windows SmartScreen 提示「已保护你的电脑」，点击「更多信息 → 仍要运行」）。
3. 打开 **雾幕**，在首次引导卡片中选择平台并填入直播间号即可开始使用。

### 方式二：绿色便携版

1. 下载 `Danmist-vX.Y.Z-windows-x64.zip`（内置完整 Python 运行环境，无需另外安装）。
2. 完整解压到一个固定文件夹（不要在压缩包内直接运行）。
3. 双击 `Danmist.exe`（或 `start.bat`）启动。想先预览效果可双击 `demo.bat` 运行演示数据。

> **防止 B 站用户名打码**：点击发弹幕框左侧头像，扫码登录一个 B 站账号（建议小号），几秒后新弹幕即可显示完整昵称。也支持 B 站直播开放平台「主播身份码」模式，见 [配置文档](docs/zh/configuration.md)。

---

## 接入 OBS 浏览器源

1. 在主界面顶栏点击 **OBS 弹幕**，打开可视化样式设置页（`/obs-setup`）。
2. 选择弹幕样式（6 套内置风格 + 10 款开源字体）、字号与配色，右侧实时预览。
3. 点击 **复制网址**，在 OBS 添加「浏览器」来源并粘贴即可（歌单 `/obs-songs`、点歌姬 `/obs-music`、歌词 `/obs-lyrics` 同理）。

---

## 核心功能一览

- **桌面端体验**：原生 `Danmist.exe` 独立窗口（自动适配深色标题栏）、托盘驻留、窗口置顶、**游戏悬浮透明鼠标穿透弹幕窗**，以及全局快捷键（`Ctrl+Alt+P` 弹幕窗、`Ctrl+Alt+T` 鼠标穿透、`Ctrl+Alt+N` 切歌、`Ctrl+Alt+M` 开关朗读）。
- **直播监控与互动**：弹幕、SC 置顶倒计时、付费礼物与大航海统计/连送合并、观众档案与备注、房管禁言/解禁、关键词自动回应、机器人答谢（自动发弹幕谢礼物，默认关）、自定义表情（OBS 同步）、定时公告防刷屏轮播。
- **点歌单 & 点歌姬**：支持歌回曲库排歌，也支持点歌姬直连网易云 / QQ 音乐自动播放（内置登录窗、黑名单拦截、投票切歌、大航海/礼物流水插队、OBS 状态浮层）。
- **语音朗读**：内置 Windows 系统语音（SAPI）朗读，也支持对接本机 [GPT-SoVITS](docs/zh/ai-voice.md) 播报自定义 AI 音色。
- **OBS 与历史存档**：每场直播自动归档、收益/送礼榜/陪伴天数统计、历史合并与一键备份恢复；支持只读普通链接与可作废房管链接。

<details>
<summary>点击展开更多界面截图</summary>

![深色模式](docs/screenshots/02-dark.webp)
![观众卡片](docs/screenshots/03-viewer-card.webp)
![历史场次](docs/screenshots/04-history.webp)
![OBS 设置页](docs/screenshots/06-obs-setup.webp)
![OBS 弹幕样式](docs/screenshots/07-obs-styles.webp)
![OBS 歌单样式](docs/screenshots/08-obs-songs.webp)

</details>

---

## 进阶文档

普通用户只需看上面内容即可开箱即用；进阶配置、开发与排障请按需查阅：

| 文档 | 内容 |
|---|---|
| [配置与高级玩法](docs/zh/configuration.md) | `config.json` 完整配置、自定义皮肤包与进阶参数 |
| [B 站开放平台（身份码直连）配置指南](docs/zh/open-live.md) | 4 步免费申请开发者测试项目、获取密钥与身份码及常见报错排查 |
| [手机 / 房管远程联机教程](docs/zh/remote-access.md) | 同 Wi-Fi 手机打开、免费内网穿透（Cloudflare / Tailscale / Frp）与服务器反代保姆级教程 |
| [AI 音色指南](docs/zh/ai-voice.md) | GPT-SoVITS 本地训练、接口对接与安全策略 |
| [源码运行与构建](docs/zh/development.md) | 目录架构（`src/` layout）、源码运行、单元测试、Windows 打包脚本 |
| [常见问题与隐私](docs/zh/faq.md) | 常见故障排查、版本更新与迁移、数据隐私说明 |
| [贡献指南](CONTRIBUTING.md) | Conventional Commits 规范、代码结构与 PR 要求 |
| [更新日志](CHANGELOG.md) | 历史版本变更记录 |

---

## 免责声明与许可

- 本项目为非官方第三方工具，与哔哩哔哩无任何关联；使用扫码登录、发弹幕、房管操作等功能可能触发平台风控，请自行评估风险（建议连接直播间使用小号）。
- 本项目基于 [MIT License](LICENSE) 开源；内置的 [`third_party/blivedm`](third_party/blivedm) 保留原作者（xfgryujk）MIT 许可；`static/fonts/` 字体遵循 SIL OFL 1.1（见 [`static/fonts/LICENSES.txt`](static/fonts/LICENSES.txt)）。
