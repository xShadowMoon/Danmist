"""雾幕桌面版启动器（2026-11-25）。

用法：python\\pythonw.exe desktop.py          软件窗口（默认）
      python\\pythonw.exe desktop.py --web    用浏览器打开（跟以前 start.bat 一样）
      python\\pythonw.exe desktop.py --tray   开机自动启动用：不弹窗口，只在右下角托盘里（2026-11-28）
      python desktop.py --shortcut             在桌面建一个「雾幕」快捷方式

做的事：
1. 在后台开雾幕服务（server.py，没有黑窗口），日志写 data/server.log；
2. 服务起来后，用雾幕自己的窗口打开它（native_window.py，Windows 自带的 WebView2，2026-11-26 起）；
   开不起来再用 Edge（没有就 Chrome）的「应用窗口」—— 用单独的配置文件夹 data/desktop-browser，不碰你平时的浏览器；
3. 点 ✕ 时弹窗问缩到右下角托盘还是退出（2026-11-28），可以勾「不再提醒」；缩到托盘后右键托盘「退出雾幕」才真的停；
4. 页面上点了「重启生效」（软件内更新）：服务以退出码 75 退出，这里把下载好的新版本换上，再把服务开起来，
   窗口不用关，几秒后页面自己连回来、刷新成新版本。
"""
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request

import paths
APP = paths.APP_DIR
if paths.SRC_DIR not in sys.path:
    sys.path.insert(0, paths.SRC_DIR)
import updates  # noqa: E402
import native_window  # noqa: E402
import threading  # noqa: E402

NO_WINDOW = 0x08000000 if sys.platform == 'win32' else 0
TOKEN = secrets.token_hex(16)  # 关窗口时叫服务先存好再退用的口令


def config():
    try:
        with open(os.path.join(APP, 'config.json'), encoding='utf-8-sig') as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def _log_path():
    try:
        d = os.path.join(APP, 'data')
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, 'desktop.log')
    except OSError:
        return os.path.join(tempfile.gettempdir(), 'danmist-desktop.log')


def say(text):
    """没有黑窗口时把话写进 data/desktop.log（目录不可写时回退到临时目录）；有窗口就也打印出来"""
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + str(text) + '\n'
    for path in (_log_path(), os.path.join(tempfile.gettempdir(), 'danmist-desktop.log')):
        try:
            with open(path, 'a', encoding='utf-8') as f:
                f.write(line)
            break
        except OSError:
            continue
    try:
        print(text, flush=True)
    except (OSError, ValueError, AttributeError):
        pass


def message(text):
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, '雾幕', 0x40)
    else:
        say(text)


def python_exe():
    """服务用 python.exe（不是 pythonw / Danmist.exe）跑，这样崩了能在日志里看到原因；用 CREATE_NO_WINDOW 不出黑窗口"""
    bundled = os.path.join(APP, 'python', 'python.exe')
    if os.path.isfile(bundled):
        return bundled
    exe = sys.executable
    if exe.lower().endswith('pythonw.exe'):
        exe = exe[:-len('pythonw.exe')] + 'python.exe'
    return exe


def port_open(port):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(('127.0.0.1', port)) == 0


def is_danmist_running(port):
    """确认占用端口的是雾幕自己，而不是其他软件"""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/ping', timeout=1.2) as r:
            return r.status == 200 and r.read(16).strip() == b'ok'
    except OSError:
        return False


def server_log_tail(max_lines=4):
    """读取 data/server.log 末尾几行非空内容，用于启动失败时直接弹窗提示原因"""
    try:
        with open(os.path.join(APP, 'data', 'server.log'), encoding='utf-8', errors='replace') as f:
            lines = [ln.strip() for ln in f if ln.strip()]
        return '\n'.join(lines[-max_lines:])
    except OSError:
        return ''


def start_server(port):
    os.makedirs(os.path.join(APP, 'data'), exist_ok=True)
    log = os.path.join(APP, 'data', 'server.log')
    env = dict(os.environ, BDB_LAUNCHER='1', BDB_TOKEN=TOKEN, PYTHONUTF8='1')
    with paths.devnull_sink('ab') as sink:
        return subprocess.Popen([python_exe(), os.path.join(APP, 'server.py'), '--log', log], cwd=APP, env=env,
                                creationflags=NO_WINDOW, stdout=sink, stderr=sink)


def wait_ready(port, proc, seconds=60):
    for _ in range(seconds * 5):
        if proc.poll() is not None:
            return False
        if is_danmist_running(port):
            return True
        time.sleep(0.2)
    return False


def find_browser():
    pf = [os.environ.get(k, '') for k in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA')]
    for base in pf:
        for rel in (r'Microsoft\Edge\Application\msedge.exe', r'Google\Chrome\Application\chrome.exe'):
            p = os.path.join(base, rel)
            if base and os.path.isfile(p):
                return p
    return None


QUIET_BROWSER = ['--disable-extensions', '--disable-sync', '--disable-features=Translate,msImplicitSignin',
                 '--autoplay-policy=no-user-gesture-required']  # 点歌姬由雾幕窗口自己出声，不用先点一下页面


def open_window(url):
    """Edge / Chrome 的应用窗口；都没有就用默认浏览器（这时没法知道窗口什么时候关）"""
    b = find_browser()
    if not b:
        import webbrowser
        webbrowser.open(url)
        return None
    prof = os.path.join(APP, 'data', 'desktop-browser')
    url += ('&' if '?' in url else '?') + 'app=1'  # 网页知道自己是在软件窗口里：右键菜单、快捷键按软件的来（2026-11-26）
    # 不装扩展、不登录同步（2026-11-26）：Edge 会自己把电脑上的微软账号登进这个窗口，再把你平时装的扩展同步过来，
    # 每次打开雾幕那些扩展就弹欢迎页、弹窗。雾幕的窗口用不到扩展，全关掉
    return subprocess.Popen([b, f'--app={url}', f'--user-data-dir={prof}', '--no-first-run', '--no-default-browser-check',
                             '--window-size=1400,900', *QUIET_BROWSER], creationflags=NO_WINDOW)


def window_open():
    """应用窗口还开着没有：浏览器开着时会独占配置文件夹里的 lockfile（Edge 启动时常常换一个进程，跟踪进程不准）"""
    lock = os.path.join(APP, 'data', 'desktop-browser', 'lockfile')
    if not os.path.exists(lock):
        return False
    try:
        open(lock, 'a').close()
        return False
    except PermissionError:
        return True
    except OSError:
        return True


def ask_room():
    """用 Windows 自带的输入框问直播间号（只能填数字）；点取消返回 0"""
    if sys.platform != 'win32':
        return int(input('直播间号：').strip() or 0)
    ps = ("Add-Type -AssemblyName Microsoft.VisualBasic;"
          "[Microsoft.VisualBasic.Interaction]::InputBox('第一次使用，请输入你的 B 站直播间号（直播间网址 live.bilibili.com/ 后面那串数字）', '雾幕', '')")
    for _ in range(3):
        r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, creationflags=NO_WINDOW)
        text = r.stdout.decode('utf-8', 'replace').strip() if r.stdout else ''
        if not text:
            text = r.stdout.decode('gbk', 'replace').strip() if r.stdout else ''
        if not text:
            return 0
        if text.isdigit():
            return int(text)
        message('只能填数字，再输一次')
    return 0


def shortcut_target():
    """快捷方式与开机启动的目标：(target_path, arguments)。有 Danmist.exe 就优先直接启动它"""
    exe = os.path.join(APP, 'Danmist.exe')
    if os.path.isfile(exe):
        return exe, ''
    pyw = os.path.join(os.path.dirname(python_exe()), 'pythonw.exe')
    return pyw, f'"{os.path.join(APP, "desktop.py")}"'


def make_shortcut():
    """桌面上建「雾幕」快捷方式：双击就是软件窗口，没有黑窗口，图标是雾幕的"""
    if sys.platform != 'win32':
        return False
    target, args_str = shortcut_target()
    icon = os.path.join(APP, 'static', 'art', 'icon.ico')
    try:  # 换过看板娘就用换的（2026-11-26）
        mine = sorted(n for n in os.listdir(os.path.join(APP, 'data', 'mascot')) if n.startswith('mascot-') and n.endswith('.ico'))
        if mine:
            icon = os.path.join(APP, 'data', 'mascot', mine[-1])
    except OSError:
        pass
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\\雾幕.lnk');"
          f"$s.TargetPath='{target}';$s.Arguments='{args_str}';$s.WorkingDirectory='{APP}';"
          f"$s.IconLocation='{icon}';$s.Description='雾幕';$s.Save()")
    r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps], creationflags=NO_WINDOW)
    return r.returncode == 0


def main():
    args = sys.argv[1:]
    if '--check' in args:
        return
    if '--shortcut' in args:
        ok = make_shortcut()
        message('桌面上已经有「雾幕」了，以后双击它打开' if ok else '快捷方式没建成，可以直接双击 start.bat')
        return
    c = config()
    if not os.path.exists(os.path.join(APP, 'config.json')):
        # 第一次打开：不再弹框问直播间号（2026-11-26 用户：填错了找不到地方改），软件里会出一张卡片让选平台、填房间号，
        # 以后在「设置 → 直播间」里随时能换
        try:
            with open(os.path.join(APP, 'config.example.json'), encoding='utf-8') as f:
                base = json.load(f)
        except (OSError, ValueError):
            base = {}
        c = {**base, **c, 'open': c.get('open', 'app')}
        with open(os.path.join(APP, 'config.json'), 'w', encoding='utf-8') as f:
            json.dump(c, f, ensure_ascii=False, indent=2)
    port = int(c.get('port') or 8373)
    web = '--web' in args or c.get('open') == 'web'
    url = f'http://127.0.0.1:{port}/'
    native = not web and '--edge' not in args and native_window.available()
    title = str((c.get('brand') or {}).get('name') or '雾幕') if isinstance(c.get('brand'), dict) else '雾幕'
    if port_open(port):  # 端口已占用：区分是雾幕自己还是其他软件
        if not is_danmist_running(port):
            say(f'端口 {port} 已被其他程序占用，无法启动')
            message(f'端口 {port} 已被其他程序占用，雾幕无法启动。\n\n请关闭占用该端口的程序，或在 config.json 中把 "port" 改为其他数字（如 8374）后重试。')
            return
        if native and native_window.signal_running(port):  # 2026-11-28：叫那个窗口出来（只开一个），不再开第二个
            return
        if '--tray' in args:  # 开机自启时发现已经开着了：什么都不用做
            return
        if web:
            import webbrowser
            webbrowser.open(url)
        elif not (native and native_window.show(url + '?app=1', title)):
            open_window(url)
        return
    updates.apply(APP, say)  # 上次下载好、还没换上的新版本，先换上
    new_bat = os.path.join(APP, 'start.bat.new')  # 从 start.bat 更新时没能当场换掉的
    if os.path.isfile(new_bat):
        try:
            os.replace(new_bat, os.path.join(APP, 'start.bat'))
        except OSError:
            pass
    old_exe = os.path.join(APP, 'Danmist.exe.old')  # 上次热更新换掉的旧版启动器
    if os.path.isfile(old_exe):
        try:
            os.remove(old_exe)
        except OSError:
            pass
    server = start_server(port)
    if not wait_ready(port, server):
        tail = server_log_tail()
        say(f'雾幕服务启动失败（退出码 {server.poll()}）：{tail or "无日志输出"}')
        tip = '雾幕没启动起来，请把 data\\server.log 和 data\\desktop.log 发给作者排查（也可尝试双击 start.bat 启动）。'
        if tail:
            tip += f'\n\n最近日志：\n{tail}'
        message(tip)
        try:
            server.kill()
        except OSError:
            pass
        return
    if native:  # 雾幕自己的窗口：窗口在主线程里一直开着，服务的看护放到后台线程
        state = {'server': server, 'stop': False}
        threading.Thread(target=watch_server, args=(port, state), daemon=True).start()
        ok = native_window.show(url + '?app=1', title, port=port, hidden='--tray' in args,
                                status=lambda: launcher_status(port), close_mode=lambda: config().get('close', 'ask'),
                                remember_close=remember_close)
        if ok:
            state['stop'] = True
            say('窗口关了，雾幕也停了')
            stop_server(port, state['server'])
            return
        say('雾幕自己的窗口没开起来（可能没装 WebView2），改用 Edge 的窗口')
        state['stop'] = True
        server = state['server']
    win = None
    if web:
        import webbrowser
        webbrowser.open(url)
    else:
        win = open_window(url)
        for _ in range(100):  # 等窗口真的开起来
            if window_open():
                break
            time.sleep(0.2)
    while True:
        code = server.poll()
        if code is not None:
            if code == updates.RESTART_CODE:  # 页面上点了「重启生效」
                v = updates.apply(APP, say)
                say(f'重启{"，换成 v" + v if v else ""}')
                server = start_server(port)
                wait_ready(port, server)
                continue
            say(f'服务停了（{code}），过 3 秒重开')
            time.sleep(3)
            server = start_server(port)
            continue
        if win is not None and not window_open():  # 窗口关了：一起停
            say('窗口关了，雾幕也停了')
            stop_server(port, server)
            return
        time.sleep(1)


def remember_close(mode):
    """关窗口的弹窗里勾了「不再提醒」：记进 config.json（设置 → 更多 → 软件 里能改回「每次问」）"""
    try:
        c = config()
        c['close'] = mode
        with open(os.path.join(APP, 'config.json'), 'w', encoding='utf-8') as f:
            json.dump(c, f, ensure_ascii=False, indent=2)
    except (OSError, ValueError) as e:
        say(f'没记住关窗口的选择：{e}')


def launcher_status(port):
    """托盘图标上显示的状态（直播间、连没连上、有没有新版本），2026-11-28"""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/launcher/status?t={TOKEN}', timeout=5) as r:
            return json.loads(r.read().decode('utf-8'))
    except (OSError, ValueError):
        return None


def stop_server(port, server):
    try:  # 先让它把这一场存好再退
        urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/api/launcher/quit?t={TOKEN}', data=b'', method='POST'), timeout=5)
        server.wait(10)
    except (OSError, subprocess.TimeoutExpired):
        server.kill()


def watch_server(port, state):
    """自己的窗口开着时，在后台看着服务：点了「重启生效」就换上新版本再开；意外停了就重开"""
    while not state['stop']:
        code = state['server'].poll()
        if code is not None and not state['stop']:
            if code == updates.RESTART_CODE:
                v = updates.apply(APP, say)
                say(f'重启{"，换成 v" + v if v else ""}')
            else:
                say(f'服务停了（{code}），过 3 秒重开')
                time.sleep(3)
            state['server'] = start_server(port)
            wait_ready(port, state['server'])
        time.sleep(1)


if __name__ == '__main__':
    try:
        main()
    except Exception as _exc:
        tb = traceback.format_exc()
        say(f'启动器发生未捕获异常：\n{tb}')
        message(f'雾幕启动时遇到错误：{_exc}\n\n详细日志已写入 {_log_path()}，可把日志发给作者排查，或尝试双击 start.bat 启动。')
        sys.exit(1)
