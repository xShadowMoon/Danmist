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

BRIDGE_JS = """(function(){
  if (window.__danmist) return;
  window.__danmist = function(payload) {
    try {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.push) {
        window.pywebview.api.push(String(payload));
      }
    } catch (e) {}
  };
})();
"""


def is_video_url(url):
    """判断请求是否是抖音直播视频拉流地址（拦掉省 CPU、显卡和网速，不影响弹幕连接）"""
    return bool(VIDEO_RE.search(str(url or '')))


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
    state = {'quitting': False, 'hooked': False}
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
        x=-32000,
        y=-32000,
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

    def _move_offscreen():
        try:
            from System.Drawing import Point
            win.native.ShowInTaskbar = False
            win.native.Location = Point(-32000, -32000)
        except Exception:
            pass

    def _move_onscreen():
        try:
            from System.Drawing import Point
            from System.Windows.Forms import FormWindowState
            win.native.ShowInTaskbar = True
            win.native.WindowState = FormWindowState.Normal
            win.native.Location = Point(80, 60)
            win.native.Show()
            win.native.Activate()
            win.native.BringToFront()
        except Exception:
            try:
                win.show()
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
            win.native.ShowInTaskbar = False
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
            # 拦截视频流请求，只收聊天区
            try:
                from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext
                core.AddWebResourceRequestedFilter('*', CoreWebView2WebResourceContext.All)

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
