"""0.9.24（语音与基础体验跃升）专项回归测试：
- Edge-TTS 纯 aiohttp 神经语音客户端（GEC 令牌、语速/音调、SSML 转义、WebSocket 合成、缓存、403 时钟校准重试、熔断）
- 关键词自动回复随机多文案与防连复
- B 站开放平台身份码配置校验
- 软件内更新日志新版本 body 预览与静态资源契约
"""
import asyncio
import email.utils
import os
import sys
import tempfile
import time
import unittest

import aiohttp
from aiohttp import web

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src', 'danmist'))

import edge_tts_client  # noqa: E402
import input_validation  # noqa: E402
import keywords  # noqa: E402
import updates  # noqa: E402


def _make_audio_frame(payload: bytes) -> bytes:
    hdr = b'X-RequestId:abc\r\nContent-Type:audio/mpeg\r\nPath:audio\r\n'
    return len(hdr).to_bytes(2, 'big') + hdr + payload


class EdgeTTSTests(unittest.TestCase):
    def test_helpers_gec_rate_pitch_ssml(self):
        # 5 分钟窗口内 GEC 一致，跨窗口变化
        t0 = 1700000100.0
        g1 = edge_tts_client.sec_ms_gec(now=t0)
        g2 = edge_tts_client.sec_ms_gec(now=t0 + 10.0)
        g3 = edge_tts_client.sec_ms_gec(now=t0 + 400.0)
        self.assertEqual(len(g1), 64)
        self.assertEqual(g1, g2)
        self.assertNotEqual(g1, g3)
        self.assertEqual(edge_tts_client.sec_ms_gec(now=t0, clock_skew=400.0), g3)

        self.assertEqual(edge_tts_client.speed_to_rate_str(1.0), '+0%')
        self.assertEqual(edge_tts_client.speed_to_rate_str(1.25), '+25%')
        self.assertEqual(edge_tts_client.speed_to_rate_str(0.1), '-50%')
        self.assertEqual(edge_tts_client.speed_to_rate_str(9.0), '+100%')

        self.assertEqual(edge_tts_client.pitch_to_hz_str(1.0), '+0Hz')
        self.assertEqual(edge_tts_client.pitch_to_hz_str(1.2), '+10Hz')
        self.assertEqual(edge_tts_client.pitch_to_hz_str(0.2), '-25Hz')
        self.assertEqual(edge_tts_client.pitch_to_hz_str(5.0), '+30Hz')

        self.assertEqual(
            edge_tts_client.format_voice_name('zh-CN-XiaoxiaoNeural'),
            'Microsoft Server Speech Text to Speech Voice (zh-CN, XiaoxiaoNeural)',
        )
        self.assertEqual(
            edge_tts_client.format_voice_name('zh-CN-liaoning-XiaobeiNeural'),
            'Microsoft Server Speech Text to Speech Voice (zh-CN-liaoning, XiaobeiNeural)',
        )

        ssml = edge_tts_client.build_ssml('zh-CN-XiaoxiaoNeural', 'A < B & C > D', '+10%', '-5Hz')
        self.assertIn("name='Microsoft Server Speech Text to Speech Voice (zh-CN, XiaoxiaoNeural)'", ssml)
        self.assertIn("rate='+10%'", ssml)
        self.assertIn("pitch='-5Hz'", ssml)
        self.assertIn('A &lt; B &amp; C &gt; D', ssml)
        self.assertNotIn('< B', ssml)

    def test_voices_and_validation(self):
        client = edge_tts_client.EdgeTTS()
        voices = client.voices()
        self.assertGreaterEqual(len(voices), 10)
        self.assertTrue(any(v['id'] == 'zh-CN-XiaoxiaoNeural' for v in voices))
        self.assertEqual(edge_tts_client.EdgeTTS(enabled=False).voices(), [])

        async def go():
            async with aiohttp.ClientSession() as s:
                with self.assertRaises(edge_tts_client.EdgeTTSError):
                    await client.speak(s, '../evil', '你好')
                with self.assertRaises(edge_tts_client.EdgeTTSError):
                    await client.speak(s, 'zh-CN-XiaoxiaoNeural', '   ')
                with self.assertRaises(edge_tts_client.EdgeTTSError):
                    await edge_tts_client.EdgeTTS(enabled=False).speak(s, 'zh-CN-XiaoxiaoNeural', '你好')
        asyncio.run(go())

    def test_websocket_synth_cache_and_403_skew_retry(self):
        async def go():
            calls = []
            fail_first_403 = {'left': 1}

            async def ws_handler(request):
                calls.append(dict(request.query))
                if fail_first_403['left'] > 0:
                    fail_first_403['left'] -= 1
                    srv_date = email.utils.formatdate(time.time() + 600, usegmt=True)
                    return web.Response(status=403, headers={'Date': srv_date})
                ws = web.WebSocketResponse()
                await ws.prepare(request)
                seen_ssml = False
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT and 'Path:ssml' in msg.data:
                        seen_ssml = True
                        await ws.send_bytes(_make_audio_frame(b'ID3_PART1_'))
                        await ws.send_bytes(_make_audio_frame(b'MP3_PART2'))
                        await ws.send_str('X-RequestId:abc\r\nPath:turn.end\r\n\r\n')
                        break
                self.assertTrue(seen_ssml)
                await ws.close()
                return ws

            app = web.Application()
            app.router.add_get('/edge', ws_handler)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, '127.0.0.1', 0)
            await site.start()
            port = site._server.sockets[0].getsockname()[1]
            orig_url = edge_tts_client.WSS_URL
            edge_tts_client.WSS_URL = f'ws://127.0.0.1:{port}/edge'
            try:
                client = edge_tts_client.EdgeTTS()
                async with aiohttp.ClientSession() as s:
                    audio = await client.speak(s, 'zh-CN-XiaoxiaoNeural', '测试神经语音', speed=1.1, pitch=1.05)
                    self.assertEqual(audio, b'ID3_PART1_MP3_PART2')
                    # 首次 403 自动校准时钟并重试成功，共请求 2 次且 GEC 发生变化
                    self.assertEqual(len(calls), 2)
                    self.assertNotEqual(calls[0]['Sec-MS-GEC'], calls[1]['Sec-MS-GEC'])
                    self.assertGreater(client.clock_skew, 300)

                    # 第二次相同内容命中内存 LRU 缓存，不发网络请求
                    audio2 = await client.speak(s, 'zh-CN-XiaoxiaoNeural', '测试神经语音', speed=1.1, pitch=1.05)
                    self.assertEqual(audio2, audio)
                    self.assertEqual(len(calls), 2)
            finally:
                edge_tts_client.WSS_URL = orig_url
                await runner.cleanup()

        asyncio.run(go())

    def test_breaker_opens_on_failures(self):
        async def go():
            orig_url = edge_tts_client.WSS_URL
            edge_tts_client.WSS_URL = 'ws://127.0.0.1:1/edge'
            try:
                client = edge_tts_client.EdgeTTS()
                async with aiohttp.ClientSession() as s:
                    for i in range(3):
                        with self.assertRaises(edge_tts_client.EdgeTTSError):
                            await client.speak(s, 'zh-CN-XiaoxiaoNeural', f'失败测试{i}')
                    # 连续 3 次失败后熔断器打开，直接抛出 EdgeTTSBusy
                    with self.assertRaises(edge_tts_client.EdgeTTSBusy):
                        await client.speak(s, 'zh-CN-XiaoxiaoNeural', '熔断测试')
            finally:
                edge_tts_client.WSS_URL = orig_url

        asyncio.run(go())


class KeywordMultiReplyTests(unittest.TestCase):
    def test_split_and_clean_rules(self):
        self.assertEqual(keywords.split_replies('  欢迎 | 来了呀｜晚上好\n坐坐  '), ['欢迎', '来了呀', '晚上好', '坐坐'])
        many = '|'.join(f'第{i}句' for i in range(20))
        self.assertEqual(len(keywords.split_replies(many)), keywords.MAX_REPLIES)
        long_one = '字' * 80
        self.assertEqual(len(keywords.split_replies(long_one)[0]), 40)

        cleaned = keywords.clean_rules([{'words': ['晚上好'], 'reply': '欢迎 {name}｜ 晚好呀 {name} |  '}])
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(cleaned[0]['reply'], '欢迎 {name} | 晚好呀 {name}')

    def test_random_multi_reply_anti_repeat(self):
        with tempfile.TemporaryDirectory() as td:
            saved = []
            kw = keywords.Keywords(os.path.join(td, 'kw.json'), lambda p, d: saved.append(d))
            kw.set([{'words': ['签到'], 'reply': 'A句 {name} | B句 {name}', 'cd': 5}])
            picks = []
            for i in range(8):
                hits = kw.match({'text': '签到', 'name': '小明', 'uid': 100 + i}, now=1000 + i * 10)
                self.assertEqual(len(hits), 1)
                rule, text = hits[0]
                self.assertIn(rule['_picked'], ('A句 {name}', 'B句 {name}'))
                self.assertEqual(text, rule['_picked'].replace('{name}', '小明'))
                picks.append(rule['_picked'])
            # 两句候选时防连复：相邻两次不应完全相同
            for a, b in zip(picks, picks[1:]):
                self.assertNotEqual(a, b)

    def test_single_reply_still_works(self):
        with tempfile.TemporaryDirectory() as td:
            kw = keywords.Keywords(os.path.join(td, 'kw.json'), lambda p, d: None)
            kw.set([{'words': ['几点'], 'reply': '现在直播中', 'cd': 5}])
            hits = kw.match({'text': '几点开播', 'name': '观众', 'uid': 1}, now=1000)
            self.assertEqual(len(hits), 1)
            rule, text = hits[0]
            self.assertEqual(text, '现在直播中')
            self.assertEqual(rule['_picked'], '现在直播中')


class OpenLiveAndUpdatesTests(unittest.TestCase):
    def test_open_live_set_validation(self):
        ok1 = input_validation.validate_command({
            'cmd': 'open_live_set',
            'enabled': True,
            'auth_code': 'ABC123456',
            'app_id': '123456789',
            'access_key_id': 'ak_test',
            'access_key_secret': 'sk_test',
            'restart': False,
        }, keywords.clean_rules)
        self.assertEqual(ok1['cmd'], 'open_live_set')
        ok2 = input_validation.validate_command({
            'cmd': 'open_live_set',
            'enabled': False,
            'app_id': '',
        }, keywords.clean_rules)
        self.assertFalse(ok2['enabled'])
        for bad in (
            {'cmd': 'open_live_set', 'app_id': 'not_a_number'},
            {'cmd': 'open_live_set', 'enabled': 'yes'},
            {'cmd': 'open_live_set', 'unknown_key': 1},
        ):
            with self.assertRaises(ValueError):
                input_validation.validate_command(bad, keywords.clean_rules)

    def test_fetch_latest_includes_trimmed_body(self):
        async def run():
            async def handler(request):
                return web.json_response({
                    'tag_name': 'v0.9.24',
                    'name': 'v0.9.24',
                    'html_url': f'https://github.com/{updates.REPO}/releases/tag/v0.9.24',
                    'body': '  - 新增 Edge 神经语音\n- 新增自定义读音词典  ' + ('x' * 3000),
                })

            app = web.Application()
            app.router.add_get('/latest', handler)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, '127.0.0.1', 0)
            await site.start()
            port = site._server.sockets[0].getsockname()[1]
            try:
                async with aiohttp.ClientSession() as session:
                    return await updates.fetch_latest(session, f'http://127.0.0.1:{port}/latest')
            finally:
                await runner.cleanup()

        info = asyncio.run(run())
        self.assertEqual(info['v'], '0.9.24')
        self.assertTrue(info['body'].startswith('- 新增 Edge 神经语音'))
        self.assertLessEqual(len(info['body']), 2000)

    def test_static_hooks_present(self):
        with open(os.path.join(ROOT, 'static', 'index.html'), encoding='utf-8') as f:
            html = f.read()
        for token in ('data-k="tts.dedupeSec"', 'data-k="tts.pronDict"', 'id="pronfill"',
                      'id="olbox"', 'id="olsave"', 'id="aboutchangelog"', 'data-opennews="1"'):
            self.assertIn(token, html)
        with open(os.path.join(ROOT, 'static', 'app', 'main.css'), encoding='utf-8') as f:
            css = f.read()
        for cls in ('.kwbadge', '.olstat', '#guide .nhead', '#guide .nupd', '#guide .nupdbody'):
            self.assertIn(cls, css)


if __name__ == '__main__':
    unittest.main()
