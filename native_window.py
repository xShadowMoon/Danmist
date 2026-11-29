"""雾幕自己的软件窗口（2026-11-26 用户：要完整的独立软件，不靠 Edge）。

用 Windows 自带的 WebView2（Win10 / Win11 都有）显示雾幕的页面：窗口、标题栏、任务栏图标都是雾幕自己的，
不会再带上 Edge 的扩展、账号和地址栏。界面还是同一套网页，所以功能一样。

开不起来（没装 WebView2、缺组件）时 show() 返回 False，启动器就照旧用 Edge 的应用窗口。
"""
import json
import os
import shutil
import sys
import threading
import time

APP = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(APP, 'data')
STATE = os.path.join(DATA, 'window.json')     # 上次关窗口时的大小和位置
STORE = os.path.join(DATA, 'webview')         # 网页的设置、登录过的号（localStorage）存在这里


def available():
    if sys.platform != 'win32':
        return False
    try:
        import webview  # noqa: F401
        return True
    except Exception:
        return False


def icon_path():
    """换过看板娘就用换的图标"""
    try:
        mine = sorted(n for n in os.listdir(os.path.join(DATA, 'mascot')) if n.startswith('mascot-') and n.endswith('.ico'))
        if mine:
            return os.path.join(DATA, 'mascot', mine[-1])
    except OSError:
        pass
    return os.path.join(APP, 'static', 'art', 'icon.ico')


def load_state():
    try:
        with open(STATE, encoding='utf-8') as f:
            s = json.load(f)
        w, h = int(s.get('w', 1400)), int(s.get('h', 900))
        x, y = s.get('x'), s.get('y')
        return {'width': max(900, min(w, 7680)), 'height': max(600, min(h, 4320)),
                'x': int(x) if isinstance(x, int) and -10000 < x < 20000 else None,
                'y': int(y) if isinstance(y, int) and -10000 < y < 20000 else None}
    except (OSError, ValueError, TypeError):
        return {'width': 1400, 'height': 900, 'x': None, 'y': None}


def save_state(win):
    try:
        s = {'w': int(win.width), 'h': int(win.height), 'x': int(win.x), 'y': int(win.y)}
        if s['w'] < 300 or s['h'] < 200:  # 最小化的时候关的：不记
            return
        os.makedirs(DATA, exist_ok=True)
        with open(STATE, 'w', encoding='utf-8') as f:
            json.dump(s, f)
    except Exception:
        pass


def carry_over_storage():
    """以前用 Edge 窗口时的设置（主题、布局、登录过的号）在 data/desktop-browser 里：第一次换成自己的窗口时搬过来"""
    old = os.path.join(DATA, 'desktop-browser', 'Default', 'Local Storage')
    new = os.path.join(STORE, 'EBWebView', 'Default', 'Local Storage')
    if os.path.isdir(old) and not os.path.exists(new):
        try:
            shutil.copytree(old, new, ignore=shutil.ignore_patterns('LOCK'))
        except OSError:
            pass


def set_app_id():
    """任务栏上单独一组、用雾幕的图标（不跟别的 Python 程序挤在一起）"""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('xShadowMoon.Danmist')
    except Exception:
        pass


SHOW_EVENT = 'Local\\Danmist-Show-{}'  # 再双击一次雾幕时，叫已经开着的那个窗口出来（2026-11-28）


def signal_running(port):
    """已经开着一个雾幕了：叫它把窗口拿出来。叫到了返回 True（这边就不用再开窗口）"""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.OpenEventW.restype = ctypes.c_void_p
        h = k32.OpenEventW(0x0002, False, SHOW_EVENT.format(port))  # EVENT_MODIFY_STATE
        if not h:
            return False
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # 让那边的窗口能跳到最前面
        ok = bool(k32.SetEvent(ctypes.c_void_p(h)))
        k32.CloseHandle(ctypes.c_void_p(h))
        return ok
    except Exception:
        return False


def wait_show_requests(port, on_show):
    """在后台等「再双击了一次雾幕」的信号"""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.CreateEventW.restype = ctypes.c_void_p
        h = k32.CreateEventW(None, False, False, SHOW_EVENT.format(port))
        if not h:
            return
    except Exception:
        return

    def loop():
        while True:
            if k32.WaitForSingleObject(ctypes.c_void_p(h), 0xFFFFFFFF) == 0:
                on_show()
    threading.Thread(target=loop, daemon=True).start()


def log(text):
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(os.path.join(DATA, 'desktop.log'), 'a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + text + '\n')
    except OSError:
        pass


def parse_colorref(hex_color):
    """把 '#RRGGBB' / '#RGB' 转成 Windows COLORREF (0x00BBGGRR)；无效返回 None"""
    s = str(hex_color or '').strip().lstrip('#')
    if len(s) == 3 and all(c in '0123456789abcdefABCDEF' for c in s):
        s = ''.join(c * 2 for c in s)
    if len(s) != 6 or not all(c in '0123456789abcdefABCDEF' for c in s):
        return None
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    return (b << 16) | (g << 8) | r


def hwnd_of(win):
    """从 pywebview 窗口拿 Win32 HWND 整数"""
    try:
        return int(str(win.native.Handle.ToInt64()))
    except Exception:
        return 0


def apply_titlebar_theme(hwnd, dark=True, bg_hex=''):
    """Win10/Win11 原生深色标题栏 + Win11 标题栏底色与主题同步，去掉刺眼白边"""
    if sys.platform != 'win32' or not hwnd:
        return False
    try:
        import ctypes
        dwm = ctypes.windll.dwmapi
        h = ctypes.c_void_p(hwnd)
        val = ctypes.c_int(1 if dark else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE: Win10 20H1+/Win11 用 20，旧版 Win10 1903/1909 用 19
        res = dwm.DwmSetWindowAttribute(h, 20, ctypes.byref(val), ctypes.sizeof(val))
        if res != 0:
            dwm.DwmSetWindowAttribute(h, 19, ctypes.byref(val), ctypes.sizeof(val))
        cref = parse_colorref(bg_hex)
        if cref is not None:
            cval = ctypes.c_uint(cref)
            dwm.DwmSetWindowAttribute(h, 35, ctypes.byref(cval), ctypes.sizeof(cval))  # DWMWA_CAPTION_COLOR (Win11)
        tval = ctypes.c_uint(0x00F3EBE3 if dark else 0x00241A12)
        dwm.DwmSetWindowAttribute(h, 36, ctypes.byref(tval), ctypes.sizeof(tval))      # DWMWA_TEXT_COLOR (Win11)
        return True
    except Exception:
        return False


def set_click_through(hwnd, on):
    """切换窗口鼠标穿透（游戏内悬浮弹幕窗：点下去直接穿透到游戏，不抢焦点）"""
    if sys.platform != 'win32' or not hwnd:
        return False
    try:
        import ctypes
        u32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_LAYERED = 0x00080000
        h = ctypes.c_void_p(hwnd)
        # 64 位 Windows 优先 GetWindowLongPtrW / SetWindowLongPtrW
        get_l = getattr(u32, 'GetWindowLongPtrW', u32.GetWindowLongW)
        set_l = getattr(u32, 'SetWindowLongPtrW', u32.SetWindowLongW)
        get_l.restype = ctypes.c_ssize_t
        ex = int(get_l(h, GWL_EXSTYLE))
        if on:
            ex = ex | WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            ex = ex & ~WS_EX_TRANSPARENT
        set_l(h, GWL_EXSTYLE, ctypes.c_ssize_t(ex))
        # SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
        u32.SetWindowPos(h, ctypes.c_void_p(0), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0004 | 0x0010 | 0x0020)
        return True
    except Exception:
        return False


# 默认全局快捷键：MOD_CONTROL(0x2) | MOD_ALT(0x1) | MOD_NOREPEAT(0x4000)
HOTKEY_SPECS = (
    (1, 0x4003, 0x4E, 'music_next', 'Ctrl+Alt+N', '点歌姬切下一首'),
    (2, 0x4003, 0x4D, 'tts_toggle', 'Ctrl+Alt+M', '暂停 / 恢复朗读'),
    (3, 0x4003, 0x50, 'pop_toggle', 'Ctrl+Alt+P', '呼出 / 隐藏悬浮弹幕小窗'),
    (4, 0x4003, 0x54, 'pop_through', 'Ctrl+Alt+T', '切换小窗鼠标穿透（游戏模式）'),
)


class GlobalHotkeys:
    """Windows 原生全局快捷键（RegisterHotKey）：打游戏不切屏也能切歌、静音朗读、开关弹幕小窗穿透。"""

    def __init__(self, on_action):
        self.on_action = on_action
        self.tid = 0
        self.active = []
        self._thread = None

    def start(self):
        if sys.platform != 'win32':
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        if sys.platform != 'win32' or not self.tid:
            return
        try:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.tid, 0x0012, 0, 0)  # WM_QUIT
        except Exception:
            pass

    def _run(self):
        try:
            import ctypes
            from ctypes import wintypes
            u32 = ctypes.windll.user32
            self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
            id_map = {}
            for hid, mod, vk, action, label, desc in HOTKEY_SPECS:
                if u32.RegisterHotKey(None, hid, mod, vk):
                    id_map[hid] = action
                    self.active.append({'action': action, 'keys': label, 'desc': desc})
            if not id_map:
                return
            msg = wintypes.MSG()
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312:  # WM_HOTKEY
                    act = id_map.get(int(msg.wParam))
                    if act:
                        try:
                            self.on_action(act)
                        except Exception:
                            pass
            for hid in id_map:
                try:
                    u32.UnregisterHotKey(None, hid)
                except Exception:
                    pass
        except Exception as e:
            log(f'全局快捷键未启用：{e}')


def _configure_webview_settings(core):
    """去掉 WebView2 的浏览器味：禁缩放、禁左右滑动翻页、禁左下角网址状态栏、禁 F5/Ctrl+P 等浏览器快捷键"""
    s = core.Settings
    for k in ('IsZoomControlEnabled', 'IsPinchZoomEnabled', 'IsSwipeNavigationEnabled',
              'IsStatusBarEnabled', 'AreBrowserAcceleratorKeysEnabled'):
        try:
            setattr(s, k, False)
        except Exception:
            pass


def show(url, title="雾幕", port=None, hidden=False, status=None, close_mode=None, remember_close=None):
    """开窗口，一直到窗口关掉（退出雾幕）才返回。返回 True = 窗口正常开过；False = 开不起来（启动器换 Edge）
    2026-11-28：右下角托盘图标；关窗口缩到托盘（close_mode() 返回 'quit' 时直接退出）；hidden=True 开机自启时只放在托盘里；
    2026-11-29 路线 A：深色原生标题栏（主题联动）、主窗口置顶、游戏内透明鼠标穿透悬浮弹幕窗、全局热键、去除浏览器状态栏与快捷键。"""
    try:
        import webview
    except Exception:
        return False
    set_app_id()
    carry_over_storage()
    st = load_state()
    shown = threading.Event()
    box = {
        'tray': None, 'hooked': False, 'topmost': False,
        'dark': True, 'bg': '#0c131d',
        'pop': None, 'pop_through': False, 'pop_opacity': 0.92,
        'hotkeys': None,
    }
    # 点歌姬由雾幕自己出声（2026-11-26 用户：主播也要听到）：不用先点一下页面也能放
    os.environ.setdefault('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', '--autoplay-policy=no-user-gesture-required')
    try:
        webview.settings['ALLOW_DOWNLOADS'] = True                  # 导出诊断信息、导出设置这些要能下载
        webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True   # GitHub、B 站这些链接用平时的浏览器开
    except Exception:
        pass
    base = url.split('?')[0]

    def _ui(target, fn):
        try:
            from System import Action
            target.native.BeginInvoke(Action(fn))
        except Exception:
            try:
                fn()
            except Exception:
                pass

    def _eval(target, code):
        if target is None:
            return
        threading.Thread(target=lambda: _safe(lambda: target.evaluate_js(code)), daemon=True).start()

    def _safe(fn):
        try:
            return fn()
        except Exception:
            return None

    def _pop_alive():
        p = box['pop']
        if p is not None and p in list(webview.windows):
            return p
        for w in list(webview.windows):
            if getattr(w, 'title', '') == '弹幕小窗':
                box['pop'] = w
                return w
        box['pop'] = None
        box['pop_through'] = False
        return None

    def _push_desktop_state():
        payload = json.dumps({
            'topmost': bool(box['topmost']),
            'pop_open': _pop_alive() is not None,
            'pop_through': bool(box['pop_through']),
            'pop_opacity': round(float(box['pop_opacity']), 2),
        })
        code = f'window.onDesktopState && window.onDesktopState({payload})'
        _eval(win, code)
        p = _pop_alive()
        if p is not None:
            _eval(p, code)

    def _apply_pop_mode(p, through):
        box['pop_through'] = bool(through)

        def do():
            try:
                from System.Windows.Forms import FormBorderStyle
                f = p.native
                f.TopMost = True
                f.FormBorderStyle = getattr(FormBorderStyle, 'None') if through else FormBorderStyle.Sizable
                f.ShowInTaskbar = not through
                f.Opacity = max(0.3, min(1.0, float(box['pop_opacity'])))
                set_click_through(hwnd_of(p), through)
                if not through:
                    apply_titlebar_theme(hwnd_of(p), box['dark'], box['bg'])
            except Exception as ex:
                log(f'切换弹幕小窗穿透出错：{ex}')
        _ui(p, do)
        _push_desktop_state()

    def _hook_pop(p):
        def do_init():
            try:
                import clr  # noqa: F401
                from System.Drawing import Icon
                p.native.Icon = Icon(icon_path())
                p.native.TopMost = True
                p.native.Opacity = max(0.3, min(1.0, float(box['pop_opacity'])))
                apply_titlebar_theme(hwnd_of(p), box['dark'], box['bg'])
            except Exception:
                pass
            try:
                core = p.native.browser.webview.CoreWebView2
                if core is not None:
                    _configure_webview_settings(core)
            except Exception:
                pass
        _ui(p, do_init)

    def _open_or_toggle_pop(toggle=False):
        p = _pop_alive()
        if p is not None:
            if toggle:
                try:
                    p.destroy()
                except Exception:
                    pass
                box['pop'] = None
                box['pop_through'] = False
                _push_desktop_state()
                return False
            _ui(p, lambda: (p.native.Show(), p.native.Activate()))
            return True
        p = webview.create_window(
            '弹幕小窗', base + '?pop=1&app=1', width=400, height=640, min_size=(260, 260),
            on_top=True, background_color=box['bg'], text_select=True, js_api=api,
        )
        box['pop'] = p
        box['pop_through'] = False
        try:
            p.events.loaded += lambda: (_hook_pop(p), _push_desktop_state())
            p.events.closed += lambda: (box.update(pop=None, pop_through=False), _push_desktop_state())
        except Exception:
            pass
        return True

    def _toggle_pop_through():
        p = _pop_alive()
        if p is None:
            _open_or_toggle_pop(toggle=False)
            t = box['tray']
            if t is not None:
                t.ui(lambda: t.balloon('已打开悬浮弹幕小窗', '再按一次 Ctrl+Alt+T 开启游戏鼠标穿透', 4))
            return False
        nxt = not box['pop_through']
        _apply_pop_mode(p, nxt)
        t = box['tray']
        if t is not None:
            t.ui(lambda: t.balloon(
                '弹幕小窗：已开启鼠标穿透' if nxt else '弹幕小窗：已解除鼠标穿透',
                '现在鼠标可直接点穿打游戏，按 Ctrl+Alt+T 恢复拖动' if nxt else '现在可以拖动位置和调整大小',
                3,
            ))
        return nxt

    class Api:
        """页面里能叫的（window.pywebview.api.xxx）"""

        def popout(self):
            """弹幕小窗：在雾幕里开一个浮在最上面的透明/穿透小窗"""
            return _open_or_toggle_pop(toggle=False)

        def set_theme(self, dark=True, bg_hex=''):
            box['dark'] = bool(dark)
            if bg_hex:
                box['bg'] = str(bg_hex)
            _ui(win, lambda: apply_titlebar_theme(hwnd_of(win), box['dark'], box['bg']))
            p = _pop_alive()
            if p is not None and not box['pop_through']:
                _ui(p, lambda: apply_titlebar_theme(hwnd_of(p), box['dark'], box['bg']))
            return True

        def set_topmost(self, on):
            box['topmost'] = bool(on)
            _ui(win, lambda: setattr(win.native, 'TopMost', box['topmost']))
            _push_desktop_state()
            return box['topmost']

        def set_pop_opacity(self, val):
            try:
                op = max(0.3, min(1.0, float(val)))
            except (TypeError, ValueError):
                op = 0.92
            box['pop_opacity'] = op
            p = _pop_alive()
            if p is not None:
                _ui(p, lambda: setattr(p.native, 'Opacity', op))
            _push_desktop_state()
            return round(op, 2)

        def set_pop_through(self, on):
            p = _pop_alive()
            if p is None:
                return False
            _apply_pop_mode(p, bool(on))
            return box['pop_through']

        def toggle_pop_through(self):
            return _toggle_pop_through()

        def get_desktop_state(self):
            hk = box['hotkeys'].active if box['hotkeys'] is not None else []
            return {
                'topmost': bool(box['topmost']),
                'pop_open': _pop_alive() is not None,
                'pop_through': bool(box['pop_through']),
                'pop_opacity': round(float(box['pop_opacity']), 2),
                'hotkeys': hk,
            }

    api = Api()
    win = webview.create_window(title, url, width=st['width'], height=st['height'], x=st['x'], y=st['y'],
                                min_size=(900, 600), background_color='#0c131d', text_select=True, hidden=hidden, js_api=api)

    def handle_hotkey(action):
        if action == 'pop_toggle':
            _open_or_toggle_pop(toggle=True)
        elif action == 'pop_through':
            _toggle_pop_through()
        elif action in ('music_next', 'tts_toggle'):
            _eval(win, f'window.desktopHotkey && window.desktopHotkey({json.dumps(action)})')
            t = box['tray']
            if t is not None:
                label = '已切下一首歌' if action == 'music_next' else '已切换弹幕朗读'
                t.ui(lambda: t.balloon('雾幕快捷键', label, 2))

    def tray_ok():
        return box['tray'] is not None and box['tray'].ni is not None

    def on_form_closing(sender, e):
        """点 ✕：默认弹窗问「缩到托盘 / 退出雾幕」，勾了「不再提醒」就按记下的来（关机、注销时照常关）"""
        try:
            from System.Windows.Forms import CloseReason
            t = box['tray']
            if not tray_ok() or t.quitting or e.CloseReason != CloseReason.UserClosing:
                return
            mode = close_mode() if close_mode else 'ask'
            if mode not in ('tray', 'quit'):
                import tray
                mode, remember = tray.ask_close(sender)
                if not mode:  # 取消：窗口留着
                    e.Cancel = True
                    return
                if remember and remember_close:
                    remember_close(mode)
            if mode == 'quit':
                t.quitting = True
                t.remove()
                try:
                    for w in list(webview.windows):
                        if w is not win:
                            w.destroy()
                except Exception:
                    pass
                return
            e.Cancel = True
            save_state(win)
            sender.Hide()
        except Exception as ex:
            log(f'缩到托盘出错：{ex}')

    def before_show(window=None):
        try:  # 窗口和任务栏的图标 + 原生深色标题栏
            import clr  # noqa: F401
            from System.Drawing import Icon
            win.native.Icon = Icon(icon_path())
            apply_titlebar_theme(hwnd_of(win), box['dark'], box['bg'])
        except Exception:
            pass
        try:
            import tray
            t = tray.Tray(win, title, icon_path(), actions={
                'pop_toggle': lambda: _open_or_toggle_pop(toggle=False),
                'pop_through': _toggle_pop_through,
                'music_next': lambda: handle_hotkey('music_next'),
                'tts_toggle': lambda: handle_hotkey('tts_toggle'),
            })
            t.build()
            box['tray'] = t
            win.native.FormClosing += on_form_closing
        except Exception as ex:
            log(f'托盘图标没做起来：{ex}')

    def on_download(sender, args):
        """下载（导出诊断信息、导出设置）：保存窗口是 pywebview 弹的，这里把 Edge 自己的下载面板藏掉，存好了在雾幕里说一声"""
        try:
            if args.Cancel:
                return
            args.Handled = True
            op, path = args.DownloadOperation, str(args.ResultFilePath)

            def changed(s, e):
                try:
                    state = str(op.State)
                    if state == 'Completed':
                        code = f"typeof note === 'function' && note({json.dumps('已保存：' + path)}, true)"
                    elif state == 'Interrupted':
                        code = "typeof note === 'function' && note('没保存成功，换个文件夹再试', false)"
                    else:
                        return
                    threading.Thread(target=lambda: win.evaluate_js(code), daemon=True).start()
                except Exception:
                    pass
            op.StateChanged += changed
        except Exception as ex:
            log(f'下载处理出错：{ex}')

    def hook_webview():
        if box['hooked']:
            return
        core = win.native.browser.webview.CoreWebView2
        if core is None:
            return
        box['hooked'] = True
        _configure_webview_settings(core)
        core.DownloadStarting += on_download

    def loaded():
        shown.set()
        try:
            from System import Action
            win.native.BeginInvoke(Action(lambda: (apply_titlebar_theme(hwnd_of(win), box['dark'], box['bg']), hook_webview())))
        except Exception as ex:
            log(f'窗口设置没改上：{ex}')

    def closing():
        save_state(win)

    def bring_up():
        t = box['tray']
        if t is not None:
            t.ui(t.open)

    def watch_status():
        while status:
            try:
                time.sleep(5)
                t = box['tray']
                if t is not None and t.ni is not None:
                    t.update_status(status())
            except Exception:
                pass

    try:
        win.events.before_show += before_show
    except Exception:
        pass
    win.events.loaded += loaded
    win.events.closing += closing
    if port:
        wait_show_requests(port, bring_up)
    if status:
        threading.Thread(target=watch_status, daemon=True).start()
    hk = GlobalHotkeys(handle_hotkey)
    box['hotkeys'] = hk
    hk.start()
    try:
        webview.start(gui='edgechromium', private_mode=False, storage_path=STORE, debug=False)
    except Exception:
        return False
    finally:
        hk.stop()
        if box['tray'] is not None:
            box['tray'].remove()
    return shown.is_set() or hidden
