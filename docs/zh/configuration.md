# 配置与高级玩法

[返回首页](../../README.md) · [AI 音色](ai-voice.md) · [源码与构建](development.md) · [常见问题](faq.md)

---

## `config.json` 完整配置

除 `room` 外所有字段均为可选；命令行参数优先级高于 `config.json`（运行 `python server.py --help` 查看全部参数）。

| 键 | 含义 |
| --- | --- |
| `room` | 要连接的直播间号。 |
| `anchor_name` | 主播名称，显示在切换直播间列表中。 |
| `port`、`host` | 服务监听地址，默认 `127.0.0.1:8373`。 |
| `open` | 桌面端默认打开方式：`app`（独立软件窗口）或 `web`（系统浏览器）。 |
| `close` | 桌面端点击关闭按钮时的行为：`ask`（每次询问）、`tray`（缩到托盘）、`quit`（直接退出）。 |
| `lan` | 设为 `true` 允许同一局域网下的手机/平板访问。 |
| `login_file` | 连接直播间所用的 B 站账号登录文件路径，默认 `data/bili-login.json`。 |
| `open_live` | 可选：B 站直播开放平台「主播身份码」配置（见下文）。 |
| `public_url` | 公网反代/隧道地址（用于生成分享链接与断线提醒）。 |
| `discord_webhook` | 断线提醒与每日健康检查发送的 Discord Webhook，留空不发送。 |
| `bot_say_url` | 可选：外部机器人代发弹幕的本地 HTTP 接口（POST `{"text": ...}`，请求头 `X-Local-Token` 读自 `bot.token`）。 |
| `update_check` | 是否检查 GitHub 新版本，默认 `true`。 |
| `ai_voice` | 可选：本地 GPT-SoVITS 音色配置，见 [AI 音色指南](ai-voice.md)。 |
| `brand` | 可选：`{"name": "软件名", "short": "主播称呼", "medal": "粉丝牌名"}`。 |
| `pack` | 可选：自定义资源包目录（不进 git）。目录内 `static/` 同名文件优先，`static/ext/{页面}.css/.js` 会自动注入对应页面。 |
| `host_path` | 可选：主播专属链接路径，默认 `/host`。 |
| `login_readonly` | 可选：`true` 时只读登录文件不写回（与其他工具共用登录文件时使用）。 |
| `discord_webhook_file`、`alert_port` | 可选：从其他程序 JSON 读取 `discord_webhook`；仅指定端口实例发送提醒。 |
| `gequ_dir` | 可选：将指定目录中的 `index.html`、`songs.json` 暴露为 `/gequ.html`、`/gequ.json`。 |

其他本地文件（均被 `.gitignore` 忽略且不会打入 Release 压缩包）：
- `admin.key`：写入随机字符串可启用长期管理链接（`/?admin=<密钥>`）；日常更推荐在页面「设置 → 链接」里创建可随时作废的管理链接。
- `data/`：全部直播存档、设置、观众备注、自定义表情（`data/emots/`）和登录凭证。请定期备份，切勿公开分享。

---

## B 站直播开放平台（主播身份码模式）

如果你在 [open-live.bilibili.com](https://open-live.bilibili.com/) 申请了开发者应用，可在 `config.json` 中配置 `open_live`，即可免小号 Cookie 官方合规直连直播间且用户名不打码：

```json
{
  "room": 123456,
  "open_live": {
    "enabled": true,
    "access_key_id": "你的 AccessKeyId",
    "access_key_secret": "你的 AccessKeySecret",
    "app_id": 1234567890,
    "auth_code": "主播身份码"
  }
}
```

> 说明：开放平台接口仅用于接收直播间消息（弹幕、礼物、上舰、SC、点赞、进房、开下播）；如需在雾幕内发弹幕、改标题或禁言，仍需在「设置 → 账号」中扫码登录对应账号。

---

## 局域网与公网分享

> 详细图文/命令步骤（含免费 Cloudflare Tunnel、Tailscale 虚拟局域网、国内 Frp 与 Nginx WebSocket 反代配置）请直接看保姆级教学文档：**[手机 / 房管远程联机教程](remote-access.md)**。

- **同一 Wi-Fi 手机打开**：在「设置 → 链接」中开启「同一个 Wi-Fi 能打开」，手机扫码或访问局域网地址即可查看；如需在手机上管理，在同一页新建管理链接并扫码。
- **公网反代 / 隧道**：默认仅监听 `127.0.0.1`。若通过 Cloudflare Tunnel / Nginx 暴露到公网，请配置 `public_url`：
  - **普通链接**：只读视角，自动隐藏收益、礼物价格、历史与备注。
  - **管理链接**：给房管使用，随时可撤销或轮换；高危本机操作（清理磁盘、合并历史、开关事件接口）仅限本机执行。
  - **主播专属链接**（`/host`）：面向主播本人的精简操作界面。

---

## 自定义图片与表情

- **自定义表情（OBS 同步）**：将图片（`.png` / `.webp` / `.gif` / `.jpg`）放入 `data/emots/`，在「设置 → 弹幕 → 自定义表情」添加 `[关键词] -> 文件名`（或 `https://` 图片地址），主界面与 `/obs` 实时同步替换。
- **自定义图标与美术素材**：舰长徽章、头像框、横幅文件名约定见 [`static/art/README.md`](../../static/art/README.md)。
