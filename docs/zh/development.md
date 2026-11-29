# 源码运行、目录架构与 Windows 打包

[返回首页](../../README.md) · [配置文档](configuration.md) · [常见问题](faq.md) · [贡献指南](../../CONTRIBUTING.md)

---

## 目录结构（`src/` layout）

```text
Danmist/
├── src/danmist/           # 核心 Python 模块（服务、B 站/多平台、点歌姬、桌面窗口、托盘、TTS）
│   ├── paths.py           # 统一路径解析（APP_DIR / DATA_DIR / STATIC_DIR / BLIVEDM_DIR）
│   ├── server.py          # aiohttp HTTP/WebSocket 主服务与 Hub
│   ├── desktop.py         # 桌面启动器（管理后端进程、WebView2 窗口、热更新）
│   ├── native_window.py   # WebView2 窗口、DWM 标题栏、游戏穿透小窗、全局快捷键
│   ├── bili.py            # B 站 Web 协议 + 开放平台身份码客户端
│   ├── music.py           # 点歌姬引擎（网易云 / QQ 音乐 / 黑名单 / 投票切歌 / 插队）
│   └── ...
├── static/                # 前端工作台、OBS 浏览器源（obs / obs-songs / obs-music / obs-lyrics）
├── third_party/blivedm/   # 内置 blivedm 库（MIT）
├── scripts/               # Windows 打包、IExpress 安装器、Danmist.exe C 启动器源码
├── tests/                 # 300+ 项离线单元测试与页面脚本检查
├── docs/                  # 分层中英文文档与截图
├── server.py              # 根目录薄入口（兼容 `python server.py` 与旧版自动更新）
├── desktop.py             # 根目录薄入口（兼容 `Danmist.exe` 与 `start.bat`）
└── pyproject.toml         # 项目元数据与包结构定义
```

---

## 从源码运行（Windows / macOS / Linux）

需要 Python 3.11 或更新版本：

```sh
git clone https://github.com/xShadowMoon/Danmist.git
cd Danmist
pip install -r requirements.txt
cp config.example.json config.json   # 修改 room 为你的直播间号
python server.py                     # 打开 http://127.0.0.1:8373
```

- 演示模式（无需真实直播间）：`python server.py --demo --port 8375`
- Windows 源码运行也可直接双击 `start.bat`，首次启动会自动检查并安装依赖。

---

## 运行测试

```sh
# 1. 离线后端与逻辑单元测试（300+ 项）
python -m unittest discover -s tests

# 2. 前端 JS 语法检查（需 Node.js）
node --check static/app/*.js

# 3. 无头浏览器全页面回归检查（Windows / Edge）
python tests/run_ui.py

# 4. 演示服务端到端冒烟测试
python tests/smoke_demo.py
```

---

## 打包 Windows 便携包与安装器

在 Windows 环境下（需安装 Python 与 `git`；若装有 `gcc`/`zig`/`cl` 会自动编译原生 `Danmist.exe`）：

```powershell
# 1. 打便携压缩包：dist\Danmist-vX.Y.Z-windows-x64.zip (+ .sha256)
powershell -ExecutionPolicy Bypass -File scripts\build-windows.ps1 -Version 0.9.19

# 2. 打安装程序（使用 Windows 自带 IExpress）：dist\Danmist-Setup-vX.Y.Z.exe (+ .sha256)
powershell -ExecutionPolicy Bypass -File scripts\build-installer.ps1 -Version 0.9.19
```

也可以通过 GitHub Actions 工作流 [`.github/workflows/build-windows.yml`](../../.github/workflows/build-windows.yml) 手动触发或推送 `v*-test*` 标签在云端 Windows 机器上自动构建。
