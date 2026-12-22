"""点歌姬登录音乐账号（2026-11-26）：弹出一个登录窗口，打开网易云 / QQ 音乐官网的登录页。

以前用接口生成二维码登录，扫完确认后常被平台拦下（风控不让第三方程序扫码登录），一直登不上。
现在走官网自己的登录流程：主播在弹出来的窗口里像平常一样登录（扫码、密码都行），
雾幕从这个窗口读到登录信息（Cookie），交给 music.py 的 set_cookie 核对，然后把窗口关掉。

2026-11-29 独立客户端改造：Windows 下优先直接用雾幕内置的 WebView2 窗口（data/music-webview），
不再依赖电脑上是否安装 Edge / Chrome；只有在没装 pywebview 时才回退到外部 Edge / Chrome。
"""
import asyncio
import json
import os
import subprocess
import sys
import threading
import time

import aiohttp

from platforms import find_browser

PAGES = {'163': 'https://music.163.com/#/login', 'qq': 'https://y.qq.com/'}
TITLES = {'163': '登录网易云音乐 · 雾幕', 'qq': '登录 QQ 音乐 · 雾幕'}
NEED = {'163': ('MUSIC_U',), 'qq': ('qqmusic_key', 'qm_keyst')}
WAIT = 300  # 最多等 5 分钟
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0


def cookie_text(src, cookies):
    """从浏览器的 Cookie 里挑出登录要的那几个，拼成一段"""
    jar = {}
    for c in cookies or []:
        if not isinstance(c, dict):
            continue
        dom = str(c.get('domain') or '').lstrip('.').lower()
        if (src == '163' and dom.endswith('163.com')) or (src == 'qq' and dom.endswith('qq.com')):
            jar[str(c.get('name') or '')] = str(c.get('value') or '')
    if src == '163':
        if not jar.get('MUSIC_U'):
            return ''
        return '; '.join(f'{k}={jar[k]}' for k in ('MUSIC_U', '__csrf') if jar.get(k))
    key = jar.get('qqmusic_key') or jar.get('qm_keyst')
    uin = jar.get('uin') or jar.get('qqmusic_uin') or jar.get('wxuin')
    if not key or not uin:
        return ''
    parts = [f'uin={uin}', f'qqmusic_key={key}']
    for k in ('qm_keyst', 'qqmusic_uin', 'wxuin', 'wxopenid', 'wxrefresh_token', 'tmeLoginType',
              'euin', 'psrf_qqopenid', 'psrf_qqaccess_token', 'psrf_qqunionid', 'p_skey', 'p_uin'):
        if jar.get(k):
            parts.append(f'{k}={jar[k]}')
    return '; '.join(parts)


def cookies_from_simple(items, fallback_domain=''):
    """把 pywebview window.get_cookies() 返回的 SimpleCookie 列表转成统一字典列表"""
    out = []
    for jar in items or []:
        if type(jar) is dict and 'name' in jar and 'value' in jar:
            out.append(jar)
            continue
        if not hasattr(jar, 'items'):
            continue
        for name, morsel in jar.items():
            val = getattr(morsel, 'value', None)
            if val is None:
                continue
            dom = ''
            try:
                dom = str(morsel['domain'] or '')
            except Exception:
                dom = ''
            out.append({'name': str(name), 'value': str(val), 'domain': dom or fallback_domain})
    return out


def _webview_python():
    """启动内置 WebView2 子进程用的 Python：必须用 python.exe（配合 CREATE_NO_WINDOW 不出黑框），
    因为 pythonw.exe 在 Windows 下 sys.stdout/sys.stdin 可能是 None，会导致父子进程通信失败。"""
    exe = sys.executable
    if os.name == 'nt' and exe.lower().endswith('pythonw.exe'):
        py = exe[:-len('pythonw.exe')] + 'python.exe'
        if os.path.isfile(py):
            return py
    return exe


def _use_builtin_webview():
    if sys.platform != 'win32':
        return False
    try:
        import native_window
        return native_window.available()
    except Exception:
        return False


async def _webview_login(src, data_dir, check, log, timeout=WAIT):
    """用雾幕内置的 WebView2 窗口打开官网登录页，完全不依赖外部 Edge / Chrome。
    如果内置窗口本身起不来（例如系统未装 WebView2），返回 (None, 原因) 让上层回退到外部浏览器。"""
    proc = await asyncio.create_subprocess_exec(
        _webview_python(), os.path.abspath(__file__), '--webview', src, data_dir,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        creationflags=NO_WINDOW,
    )
    started = False
    last_try = ''
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    try:
        while True:
            rem = deadline - loop.time()
            if rem <= 0:
                if proc.stdin:
                    try:
                        proc.stdin.write(b'QUIT\n')
                        await proc.stdin.drain()
                    except OSError:
                        pass
                return False, '等了 5 分钟还没登录好，再点一次「登录」'
            try:
                raw = await asyncio.wait_for(proc.stdout.readline(), timeout=min(rem, 25 if not started else 15))
            except asyncio.TimeoutError:
                if not started:
                    return None, '内置登录窗口启动超时'
                continue
            if not raw:
                err = ''
                if proc.stderr:
                    try:
                        err = (await asyncio.wait_for(proc.stderr.read(800), timeout=1)).decode('utf-8', 'replace').strip()
                    except Exception:
                        pass
                if not started:
                    return None, f'内置登录窗口没打开{("：" + err.splitlines()[-1]) if err else ""}'
                return False, '登录窗口被关掉了，还没登录好'
            try:
                msg = json.loads(raw.decode('utf-8', 'replace'))
            except ValueError:
                continue
            kind = msg.get('event')
            if kind == 'ready':
                started = True
                continue
            if kind == 'fail':
                return None, str(msg.get('msg') or '内置登录窗口没打开')
            if kind == 'cookie':
                started = True
                ck = str(msg.get('cookie') or '')
                if ck and ck != last_try:
                    last_try = ck
                    ok, why = await check(src, ck)
                    if ok:
                        if proc.stdin:
                            try:
                                proc.stdin.write(b'OK\n')
                                await proc.stdin.drain()
                            except OSError:
                                pass
                        return True, why
                    log.info('内置登录窗口读到了登录信息，但核对没过：%s', why)
    except asyncio.CancelledError:
        raise
    except (OSError, aiohttp.ClientError) as e:
        return (None if not started else False), f'登录窗口出错了：{e}'
    finally:
        if proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=3)
            except (OSError, asyncio.TimeoutError):
                try:
                    proc.kill()
                except OSError:
                    pass


async def _cdp_login(src, data_dir, check, log, timeout=WAIT):
    """兜底方案：拉起 Edge / Chrome 窗口走 CDP 读 Cookie（没有 WebView2 / pywebview 时使用）"""
    exe = find_browser()
    if not exe:
        return False, '没找到内置窗口组件或 Edge / Chrome，用「粘贴登录信息」吧'
    prof = os.path.join(data_dir, 'music-browser')
    os.makedirs(prof, exist_ok=True)
    port_file = os.path.join(prof, 'DevToolsActivePort')
    try:
        os.remove(port_file)
    except OSError:
        pass
    args = [exe, '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--remote-allow-origins=http://127.0.0.1',
            f'--user-data-dir={prof}', '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-sync',
            '--disable-features=msImplicitSignin', '--window-size=1100,800', '--new-window', PAGES[src]]
    import paths
    with paths.devnull_sink('rb') as sink_in, paths.devnull_sink('ab') as sink_out:
        proc = subprocess.Popen(args, stdin=sink_in, stdout=sink_out, stderr=sink_out,
                                creationflags=NO_WINDOW)
    try:
        async with aiohttp.ClientSession() as s:
            port = 0
            for _ in range(100):
                await asyncio.sleep(0.2)
                try:
                    with open(port_file, encoding='utf-8') as f:
                        port = int(f.readline().strip())
                    break
                except (OSError, ValueError):
                    pass
            if not port:
                return False, '登录窗口没打开'
            async with s.get(f'http://127.0.0.1:{port}/json/version', timeout=aiohttp.ClientTimeout(total=5)) as r:
                ws_url = (await r.json(content_type=None)).get('webSocketDebuggerUrl')
            async with s.ws_connect(ws_url, max_msg_size=0) as ws:
                seq = 0
                loop = asyncio.get_event_loop()
                end = loop.time() + timeout
                last_try = ''
                while loop.time() < end:
                    seq += 1
                    await ws.send_str(json.dumps({'id': seq, 'method': 'Storage.getCookies'}))
                    while True:
                        msg = await ws.receive(timeout=10)
                        if msg.type != aiohttp.WSMsgType.TEXT:  # 窗口关了，浏览器跟着退出
                            return False, '登录窗口被关掉了，还没登录好'
                        m = json.loads(msg.data)
                        if m.get('id') == seq:
                            break
                    ck = cookie_text(src, (m.get('result') or {}).get('cookies') or [])
                    if ck and ck != last_try:
                        last_try = ck
                        ok, why = await check(src, ck)
                        if ok:
                            seq += 1
                            try:  # 登好了：把窗口关掉
                                await ws.send_str(json.dumps({'id': seq, 'method': 'Browser.close'}))
                            except (aiohttp.ClientError, ConnectionResetError):
                                pass
                            return True, why
                        log.info('官网登录读到了登录信息，但核对没过：%s', why)
                    await asyncio.sleep(2)
                try:
                    await ws.send_str(json.dumps({'id': seq + 1, 'method': 'Browser.close'}))
                except (aiohttp.ClientError, ConnectionResetError):
                    pass
                return False, '等了 5 分钟还没登录好，再点一次「登录」'
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
        return False, f'登录窗口出错了：{e}'
    finally:
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass


async def web_login(src, data_dir, check, log, timeout=WAIT):
    """开窗口等登录。优先内置 WebView2（不依赖 Edge/Chrome），起不来再回退外部浏览器。返回 (ok, msg)"""
    if src not in PAGES:
        return False, '不支持的音乐平台'
    if _use_builtin_webview():
        ok, msg = await _webview_login(src, data_dir, check, log, timeout=timeout)
        if ok is not None:
            return ok, msg
        log.info('内置音乐登录窗口未启用（%s），改用外部浏览器', msg)
    return await _cdp_login(src, data_dir, check, log, timeout=timeout)


# ---------- 内置 WebView2 子进程入口（Windows） ----------
def _emit(obj):
    if sys.stdout is None:
        return
    try:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + '\n')
        sys.stdout.flush()
    except OSError:
        pass


def _read_all_webview_cookies(win, src):
    """在 Windows WebView2 中读取整个 profile 下的所有 Cookie（包含 HttpOnly 与跨子域 Cookie）。"""
    fallback_dom = 'music.163.com' if src == '163' else 'y.qq.com'
    try:
        from System import Action
        done = threading.Event()
        bag = []

        def fetch_on_ui():
            try:
                core = win.native.browser.webview.CoreWebView2
                if core is None:
                    done.set()
                    return
                task = core.CookieManager.GetCookiesAsync('')

                def on_done(t):
                    try:
                        res = t.Result
                        if res is not None:
                            for c in res:
                                bag.append({'name': str(c.Name), 'value': str(c.Value), 'domain': str(c.Domain)})
                    except Exception:
                        pass
                    finally:
                        done.set()
                task.ContinueWith(Action[object](on_done))
            except Exception:
                done.set()

        win.native.BeginInvoke(Action(fetch_on_ui))
        if done.wait(4) and bag:
            return bag
    except Exception:
        pass
    try:
        return cookies_from_simple(win.get_cookies(), fallback_domain=fallback_dom)
    except Exception:
        return []


def _run_webview_worker(src, data_dir):
    if src not in PAGES:
        _emit({'event': 'fail', 'msg': '不支持的音乐平台'})
        return
    try:
        import webview
        import native_window
    except Exception as e:
        _emit({'event': 'fail', 'msg': str(e)})
        return
    native_window.set_app_id()
    store = os.path.join(data_dir, 'music-webview')
    os.makedirs(store, exist_ok=True)
    stop = threading.Event()
    win = webview.create_window(TITLES[src], PAGES[src], width=1100, height=800, min_size=(820, 620), text_select=True)

    def before_show(window=None):
        try:
            import clr  # noqa: F401
            from System.Drawing import Icon
            win.native.Icon = Icon(native_window.icon_path())
            native_window.apply_titlebar_theme(native_window.hwnd_of(win), True, '#0c131d')
        except Exception:
            pass

    def watch_stdin():
        if sys.stdin is None:
            return
        try:
            for line in sys.stdin:
                cmd = line.strip().upper()
                if cmd in ('OK', 'QUIT'):
                    stop.set()
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    return
        except Exception:
            pass

    def poll_cookies():
        _emit({'event': 'ready'})
        last = ''
        while not stop.is_set():
            try:
                ck = cookie_text(src, _read_all_webview_cookies(win, src))
                if ck and ck != last:
                    last = ck
                    _emit({'event': 'cookie', 'cookie': ck})
            except Exception:
                pass
            stop.wait(2)

    def on_closed():
        stop.set()

    try:
        win.events.before_show += before_show
    except Exception:
        pass
    win.events.closed += on_closed
    threading.Thread(target=watch_stdin, daemon=True).start()
    try:
        webview.start(poll_cookies, gui='edgechromium', private_mode=False, storage_path=store, debug=False)
    except Exception as e:
        _emit({'event': 'fail', 'msg': str(e)})


if __name__ == '__main__':
    if len(sys.argv) >= 4 and sys.argv[1] == '--webview':
        _run_webview_worker(sys.argv[2], sys.argv[3])
