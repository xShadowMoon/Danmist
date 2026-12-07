"""抖音直播间内置 WebView2 读取进程（2026-11-29 独立客户端改造）。

用雾幕自带的 WebView2 在后台隐藏窗口打开 live.douyin.com/<room>，拦掉视频流、注入 platforms.DY_JS，
通过 stdout JSON 行把弹幕 / 礼物 / 进房推给 platforms.Douyin，完全不依赖外部 Edge / Chrome。
需要登录或过验证时，父进程往 stdin 写 SHOW 即可弹出窗口；点窗口右上角 ✕ 时自动藏回后台不中断连接。
"""
import json
import os
import re
import sys
import threading

VIDEO_RE = re.compile(
    r'(?:://[^/]*pull-[^/]*\.(?:douyincdn|douyinliving)\.com/|\.(?:flv|m3u8|ts)(?:\?|$))',
    re.I,
)

# 仅对直播视频拉流地址挂 WebResourceRequested 过滤，避免全站 JS/CSS/WS 请求全部阻塞在 Pythonnet UI 线程
VIDEO_FILTER_URLS = (
    '*pull-*.douyincdn.com/*',
    '*pull-*.douyinliving.com/*',
    '*.flv?*',
    '*.flv',
    '*.m3u8*',
    '*.ts?*',
)

# 避免使用 (-32000, -32000)：那是 Windows 最小化窗口的哨兵坐标，容易让 Chromium/WebView2 误判最小化而停绘
OFFSCREEN_POS = (-2400, -2400)

BRIDGE_JS = """(function(){
  if (window.__danmist) return;
  var q = [];
  function flush() {
    if (!(window.pywebview && window.pywebview.api && window.pywebview.api.push)) return false;
    while (q.length) {
      try { window.pywebview.api.push(q.shift()); } catch (e) {}
    }
    return true;
  }
  window.__danmist = function(payload) {
    var s = String(payload);
    if (window.pywebview && window.pywebview.api && window.pywebview.api.push) {
      try { flush(); window.pywebview.api.push(s); return; } catch (e) {}
    }
    if (q.length < 200) q.push(s);
  };
  window.addEventListener('pywebviewready', flush);
  var t = setInterval(function() { if (flush() && !q.length) clearInterval(t); }, 400);
  setTimeout(function() { clearInterval(t); }, 30000);
})();
"""


def is_video_url(url):
    """判断请求是否是抖音直播视频拉流地址（拦掉省 CPU、显卡和网速，不影响弹幕连接）"""
    return bool(VIDEO_RE.search(str(url or '')))


def _set_taskbar_visible(hwnd, visible):
    """通过 Win32 扩展样式切换任务栏图标显示，绝不修改 WinForms 的 ShowInTaskbar。
    运行时修改 Form.ShowInTaskbar 会触发 WinForms RecreateHandle() 重建窗口句柄，导致嵌入的 WebView2 控制器失联变白屏。"""
    if sys.platform != 'win32' or not hwnd:
        return False
    try:
        import ctypes
        u32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_APPWINDOW = 0x00040000
        SW_HIDE = 0
        SW_SHOWNOACTIVATE = 4
        h = ctypes.c_void_p(int(hwnd))
        get_l = getattr(u32, 'GetWindowLongPtrW', u32.GetWindowLongW)
        set_l = getattr(u32, 'SetWindowLongPtrW', u32.SetWindowLongW)
        get_l.restype = ctypes.c_ssize_t
        ex = int(get_l(h, GWL_EXSTYLE))
        want = (ex & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW if visible else (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        if want == ex:
            return True
        u32.ShowWindow(h, SW_HIDE)
        set_l(h, GWL_EXSTYLE, ctypes.c_ssize_t(want))
        u32.SetWindowPos(h, ctypes.c_void_p(0), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0004 | 0x0010 | 0x0020)
        u32.ShowWindow(h, SW_SHOWNOACTIVATE)
        return True
    except Exception:
        return False


def _emit(obj):
    if sys.stdout is None:
        return
    try:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + '\n')
        sys.stdout.flush()
    except OSError:
        pass


def run_worker(room, data_dir):
    try:
        import webview
        import native_window
        from platforms import DY_JS
    except Exception as e:
        _emit({'event': 'fail', 'msg': str(e)})
        return

    native_window.set_app_id()
    store = os.path.join(data_dir, 'douyin-webview')
    os.makedirs(store, exist_ok=True)
    # 后台隐藏窗口也要保持定时器与页面活跃，并静音防止漏音
    extra_args = '--mute-audio --disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows'
    prev = os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', '').strip()
    os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = (prev + ' ' + extra_args).strip()

    url = f'https://live.douyin.com/{room}'
    state = {'quitting': False, 'hooked': False, 'shown': False}
    stop = threading.Event()
    script = BRIDGE_JS + '\n' + DY_JS

    class Api:
        def push(self, payload):
            try:
                _emit({'event': 'item', 'data': json.loads(payload)})
            except ValueError:
                pass
            return True

    win = webview.create_window(
        f'抖音直播间 {room} · 雾幕',
        url,
        width=1280,
        height=860,
        x=OFFSCREEN_POS[0],
        y=OFFSCREEN_POS[1],
        min_size=(800, 600),
        hidden=False,
        text_select=True,
        js_api=Api(),
    )

    def _ui(fn):
        try:
            from System import Action
            win.native.BeginInvoke(Action(fn))
        except Exception:
            try:
                fn()
            except Exception:
                pass

    def _ensure_webview_visible():
        try:
            wv = win.native.browser.webview
            wv.Visible = True
            wv.Refresh()
            core = wv.CoreWebView2
            if core is not None and hasattr(wv, 'CoreWebView2Controller') and wv.CoreWebView2Controller is not None:
                wv.CoreWebView2Controller.IsVisible = True
        except Exception:
            pass

    def _move_offscreen():
        state['shown'] = False
        try:
            from System.Drawing import Point
            win.native.Location = Point(OFFSCREEN_POS[0], OFFSCREEN_POS[1])
            _set_taskbar_visible(native_window.hwnd_of(win), False)
        except Exception:
            pass

    def _move_onscreen():
        state['shown'] = True
        try:
            from System.Drawing import Point
            from System.Windows.Forms import FormWindowState
            _set_taskbar_visible(native_window.hwnd_of(win), True)
            win.native.WindowState = FormWindowState.Normal
            win.native.Location = Point(80, 60)
            win.native.Show()
            _ensure_webview_visible()
            win.native.Activate()
            win.native.BringToFront()
        except Exception:
            try:
                win.show()
            except Exception:
                pass

    def _reload_page():
        try:
            core = win.native.browser.webview.CoreWebView2
            if core is not None:
                cur = str(getattr(core, 'Source', '') or '')
                if f'live.douyin.com/{room}' in cur:
                    core.Reload()
                else:
                    core.Navigate(url)
                return
        except Exception:
            pass
        try:
            win.load_url(url)
        except Exception:
            pass

    def on_form_closing(sender, e):
        """主播点右上角 ✕ 关掉登录/验证窗口时只移回屏幕外，不 Hide 也不销毁，不断掉弹幕"""
        try:
            from System.Windows.Forms import CloseReason
            if not state['quitting'] and e.CloseReason == CloseReason.UserClosing:
                e.Cancel = True
                _move_offscreen()
                _emit({'event': 'hidden'})
        except Exception:
            pass

    def before_show(window=None):
        try:
            import clr  # noqa: F401
            from System.Drawing import Icon
            win.native.Icon = Icon(native_window.icon_path())
            win.native.FormClosing += on_form_closing
        except Exception:
            pass

    def hook_webview():
        if state['hooked']:
            return
        try:
            core = win.native.browser.webview.CoreWebView2
            if core is None:
                return
            state['hooked'] = True
            # 允许在弹出窗口中右键菜单与 F5/Ctrl+R 刷新
            try:
                core.Settings.AreDefaultContextMenusEnabled = True
                core.Settings.AreBrowserAcceleratorKeysEnabled = True
            except Exception:
                pass
            # 只拦截视频流请求，放行所有网页、脚本与聊天连接
            try:
                from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext
                for pat in VIDEO_FILTER_URLS:
                    core.AddWebResourceRequestedFilter(pat, CoreWebView2WebResourceContext.All)

                def on_req(sender, args):
                    try:
                        if is_video_url(str(args.Request.Uri)):
                            args.Response = core.Environment.CreateWebResourceResponse(None, 403, 'Blocked', '')
                    except Exception:
                        pass
                core.WebResourceRequested += on_req
            except Exception:
                pass
            try:
                core.AddScriptToExecuteOnDocumentCreatedAsync(script)
            except Exception:
                pass
            try:
                core.ExecuteScriptAsync(script)
            except Exception:
                pass
            if not state['shown']:
                _set_taskbar_visible(native_window.hwnd_of(win), False)
        except Exception:
            pass

    def on_started():
        _emit({'event': 'ready'})
        # 等 WebView2 初始化好马上挂视频流拦截和脚本注入，不干等 loaded
        for _ in range(30):
            if stop.is_set() or state['hooked']:
                break
            _ui(hook_webview)
            stop.wait(0.5)

    def on_loaded():
        _ui(hook_webview)
        try:
            win.evaluate_js(script)
        except Exception:
            pass

    def on_closed():
        stop.set()

    def watch_href():
        """每分钟检查是否被跳离直播间（登录 / 验证码）"""
        while not stop.wait(60):
            try:
                href = win.evaluate_js('location.href')
                if href:
                    _emit({'event': 'href', 'url': str(href)})
            except Exception:
                pass

    def watch_stdin():
        if sys.stdin is None:
            return
        try:
            for line in sys.stdin:
                cmd = line.strip().upper()
                if cmd == 'SHOW':
                    _ui(_move_onscreen)
                elif cmd == 'HIDE':
                    _ui(_move_offscreen)
                elif cmd == 'RELOAD':
                    _ui(_reload_page)
                elif cmd == 'QUIT':
                    state['quitting'] = True
                    stop.set()
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    return
        except Exception:
            pass

    try:
        win.events.before_show += before_show
    except Exception:
        pass
    win.events.loaded += on_loaded
    win.events.closed += on_closed
    threading.Thread(target=watch_stdin, daemon=True).start()
    threading.Thread(target=watch_href, daemon=True).start()
    try:
        webview.start(on_started, gui='edgechromium', private_mode=False, storage_path=store, debug=False)
    except Exception as e:
        _emit({'event': 'fail', 'msg': str(e)})


if __name__ == '__main__':
    if len(sys.argv) >= 3:
        run_worker(sys.argv[1], sys.argv[2])
