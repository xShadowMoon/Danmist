"""独立客户端改造单测（2026-11-29）：
- 内置 WebView2 音乐登录（IPC 协议与 Cookie 提取）
- 内置 WebView2 抖音弹幕读取（视频流过滤与 SHOW/HIDE/item 协议）
- Danmist.exe 启动器路径、开机自启与热更新 .exe 替换
- Windows 内置系统语音 sys_tts 语速换算、中文优先排序与降级
"""
import asyncio
import http.cookies
import json
import logging
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import desktop  # noqa: E402
import douyin_webview  # noqa: E402
import music_login  # noqa: E402
import platforms  # noqa: E402
import server  # noqa: E402
import sys_tts  # noqa: E402
import updates  # noqa: E402


class MusicLoginStandaloneTests(unittest.TestCase):
    def test_cookies_from_simple_and_cookie_text(self):
        jar = http.cookies.SimpleCookie()
        jar['MUSIC_U'] = 'abc123'
        jar['MUSIC_U']['domain'] = '.music.163.com'
        jar['__csrf'] = 'xyz'
        jar['__csrf']['domain'] = '.music.163.com'
        rows = music_login.cookies_from_simple([jar])
        self.assertEqual(music_login.cookie_text('163', rows), 'MUSIC_U=abc123; __csrf=xyz')

        jar_qq = http.cookies.SimpleCookie()
        jar_qq['uin'] = 'o123456'
        jar_qq['qqmusic_key'] = 'k999'
        rows_qq = music_login.cookies_from_simple([jar_qq], fallback_domain='y.qq.com')
        self.assertEqual(music_login.cookie_text('qq', rows_qq), 'uin=o123456; qqmusic_key=k999')

    def test_webview_login_ipc_success_and_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            fake_worker = os.path.join(d, 'fake_worker.py')
            with open(fake_worker, 'w', encoding='utf-8') as f:
                f.write(
                    'import json, sys\n'
                    'print(json.dumps({"event": "ready"}), flush=True)\n'
                    'print(json.dumps({"event": "cookie", "cookie": "MUSIC_U=ok1"}), flush=True)\n'
                    'line = sys.stdin.readline().strip()\n'
                    'sys.exit(0 if line == "OK" else 2)\n'
                )

            seen = []

            async def fake_check(src, ck):
                seen.append((src, ck))
                return True, '网易云已登录：测试'

            with patch.object(music_login, '__file__', fake_worker), \
                 patch.object(music_login, '_webview_python', return_value=sys.executable):
                ok, msg = asyncio.run(music_login._webview_login('163', d, fake_check, logging.getLogger('test'), timeout=10))
            self.assertTrue(ok)
            self.assertIn('测试', msg)
            self.assertEqual(seen, [('163', 'MUSIC_U=ok1')])

            # 失败事件返回 ok=None，提示上层回退到外部浏览器
            fail_worker = os.path.join(d, 'fail_worker.py')
            with open(fail_worker, 'w', encoding='utf-8') as f:
                f.write('import json; print(json.dumps({"event": "fail", "msg": "no webview2"}), flush=True)\n')
            with patch.object(music_login, '__file__', fail_worker), \
                 patch.object(music_login, '_webview_python', return_value=sys.executable):
                ok2, msg2 = asyncio.run(music_login._webview_login('163', d, fake_check, logging.getLogger('test'), timeout=10))
            self.assertIsNone(ok2)
            self.assertIn('no webview2', msg2)


class DouyinWebViewTests(unittest.TestCase):
    def test_is_video_url_filters_media_not_chat(self):
        self.assertTrue(douyin_webview.is_video_url('https://pull-flv-f26.douyincdn.com/stage/stream-123.flv?auth=1'))
        self.assertTrue(douyin_webview.is_video_url('https://pull-hls-l11.douyinliving.com/live/abc.m3u8?k=1'))
        self.assertTrue(douyin_webview.is_video_url('https://cdn.example.com/seg01.ts?t=1'))
        self.assertFalse(douyin_webview.is_video_url('https://live.douyin.com/123456'))
        self.assertFalse(douyin_webview.is_video_url('https://webcast5-ws-web-lf.douyin.com/webcast/im/push/v2/'))

    def test_douyin_connect_webview_receives_items_and_handles_show(self):
        class FakeHub:
            def __init__(self):
                self.dms = []

            def danmaku(self, uid, name, face, text, *a, **kw):
                self.dms.append((name, text, kw.get('plat')))

        with tempfile.TemporaryDirectory() as d:
            worker = os.path.join(d, 'douyin_webview.py')
            with open(worker, 'w', encoding='utf-8') as f:
                f.write(
                    'import json, sys\n'
                    'print(json.dumps({"event": "ready"}), flush=True)\n'
                    'print(json.dumps({"event": "item", "data": {"k": "dm", "name": "小鱼", "text": "你好呀"}}), flush=True)\n'
                    'cmd = sys.stdin.readline().strip()\n'
                    'if cmd == "SHOW":\n'
                    '    print(json.dumps({"event": "hidden"}), flush=True)\n'
                )
            hub = FakeHub()
            src = platforms.Douyin(hub, 'douyin', '12345', logging.getLogger('test'))

            async def run():
                task = asyncio.create_task(src.connect_webview())
                for _ in range(50):
                    if hub.dms:
                        break
                    await asyncio.sleep(0.05)
                ok = await src.show(True)
                self.assertTrue(ok)
                with self.assertRaises(RuntimeError):
                    await task

            with patch.object(platforms, '__file__', os.path.join(d, 'platforms.py')), \
                 patch.object(platforms, '_webview_python', return_value=sys.executable):
                asyncio.run(run())
            self.assertEqual(hub.dms, [('小鱼', '你好呀', 'douyin')])
            src.close()

    def test_webview_avoids_handle_recreation_and_supports_reload(self):
        self.assertNotEqual(douyin_webview.OFFSCREEN_POS, (-32000, -32000))
        self.assertNotIn('*', douyin_webview.VIDEO_FILTER_URLS)
        with open(douyin_webview.__file__, encoding='utf-8') as f:
            code = f.read()
        self.assertNotIn('.ShowInTaskbar =', code)
        self.assertIn("cmd == 'RELOAD'", code)
        self.assertIn('pywebviewready', douyin_webview.BRIDGE_JS)

        class FakeHub:
            def danmaku(self, *a, **kw):
                pass

        with tempfile.TemporaryDirectory() as d:
            worker = os.path.join(d, 'douyin_webview.py')
            with open(worker, 'w', encoding='utf-8') as f:
                f.write(
                    'import json, sys\n'
                    'print(json.dumps({"event": "ready"}), flush=True)\n'
                    'cmd = sys.stdin.readline().strip()\n'
                    'if cmd == "RELOAD":\n'
                    '    print(json.dumps({"event": "item", "data": {"k": "health", "s": "ok", "live": 1}}), flush=True)\n'
                )
            src = platforms.Douyin(FakeHub(), 'douyin', '67890', logging.getLogger('test'))

            async def run():
                task = asyncio.create_task(src.connect_webview())
                for _ in range(50):
                    if src.state == '已打开，等弹幕':
                        break
                    await asyncio.sleep(0.05)
                ok = await src.reload()
                self.assertTrue(ok)
                with self.assertRaises(RuntimeError):
                    await task

            with patch.object(platforms, '__file__', os.path.join(d, 'platforms.py')), \
                 patch.object(platforms, '_webview_python', return_value=sys.executable):
                asyncio.run(run())
            self.assertEqual(src.state, '已连接')
            src.close()


class LauncherIntegrationTests(unittest.TestCase):
    def test_desktop_and_autostart_prefer_danmist_exe(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'python'), exist_ok=True)
            py = os.path.join(d, 'python', 'python.exe')
            pyw = os.path.join(d, 'python', 'pythonw.exe')
            exe = os.path.join(d, 'Danmist.exe')
            for p in (py, pyw):
                with open(p, 'wb') as f:
                    f.write(b'MZ')

            with patch.object(desktop, 'APP', d), patch.object(server, 'DIR', d):
                self.assertEqual(desktop.python_exe(), py)
                t0, a0 = desktop.shortcut_target()
                self.assertEqual(t0, pyw)
                self.assertIn('desktop.py', a0)
                self.assertIn('pythonw.exe', server.autostart_cmd())

                with open(exe, 'wb') as f:
                    f.write(b'MZ')
                self.assertEqual(desktop.python_exe(), py)
                t1, a1 = desktop.shortcut_target()
                self.assertEqual((t1, a1), (exe, ''))
                self.assertEqual(server.autostart_cmd(), f'"{exe}" --tray')

    def test_updates_apply_swaps_locked_exe(self):
        with tempfile.TemporaryDirectory() as d:
            staged = os.path.join(d, 'data', 'update', 'pkg')
            os.makedirs(staged, exist_ok=True)
            with open(os.path.join(staged, 'server.py'), 'w', encoding='utf-8') as f:
                f.write('# new\n')
            with open(os.path.join(staged, 'Danmist.exe'), 'wb') as f:
                f.write(b'NEWEXE')
            with open(os.path.join(d, 'Danmist.exe'), 'wb') as f:
                f.write(b'OLDEXE')
            with open(os.path.join(d, 'data', 'update', 'ready.txt'), 'w', encoding='utf-8') as f:
                f.write('0.9.18\n' + staged + '\n')

            real_copy2 = updates.shutil.copy2
            failed_once = [False]

            def flaky_copy2(src, dst, *a, **kw):
                if dst.endswith('Danmist.exe') and not failed_once[0]:
                    failed_once[0] = True
                    raise PermissionError('locked exe')
                return real_copy2(src, dst, *a, **kw)

            with patch.object(updates.shutil, 'copy2', side_effect=flaky_copy2):
                v = updates.apply(d, say=lambda *a: None)
            self.assertEqual(v, '0.9.18')
            with open(os.path.join(d, 'Danmist.exe'), 'rb') as f:
                self.assertEqual(f.read(), b'NEWEXE')
            with open(os.path.join(d, 'Danmist.exe.old'), 'rb') as f:
                self.assertEqual(f.read(), b'OLDEXE')


class SysTTSTests(unittest.TestCase):
    def test_rate_and_voice_sorting(self):
        self.assertEqual(sys_tts.speed_to_sapi_rate(1.0), 0)
        self.assertGreater(sys_tts.speed_to_sapi_rate(1.5), 0)
        self.assertLess(sys_tts.speed_to_sapi_rate(0.6), 0)
        sorted_v = sys_tts.sort_voices([
            {'id': 'En1', 'name': 'Microsoft Zira', 'lang': 'en-US'},
            {'id': 'Zh1', 'name': 'Microsoft Huihui', 'lang': 'zh-CN'},
            {'id': 'Zh1', 'name': 'Microsoft Huihui', 'lang': 'zh-CN'},
        ])
        self.assertEqual([v['id'] for v in sorted_v], ['Zh1', 'En1'])

    def test_disabled_sys_tts_degrades_gracefully(self):
        svc = sys_tts.SysTTS(enabled=False)
        self.assertEqual(asyncio.run(svc.voices()), [])
        with self.assertRaises(ValueError):
            asyncio.run(svc.speak('Zh1', '你好'))
        svc.close()


if __name__ == '__main__':
    unittest.main()
