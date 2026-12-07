import logging
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import platforms  # noqa: E402


class Hub:
    def __init__(self):
        self.ev = []

    def danmaku(self, uid, name, face, text, **k):
        self.ev.append(('dm', uid, name, text, k.get('plat')))

    def gift(self, uid, name, face, gift, num, yuan, img='', **k):
        self.ev.append(('gift', uid, name, gift, num, yuan, k.get('plat')))

    def enter(self, uid, name, face, kind, guard, **k):
        self.ev.append(('enter', uid, name, k.get('plat')))


class PlatformTests(unittest.TestCase):
    def test_rooms_are_cleaned(self):
        rows = platforms.clean_rooms([{'plat': 'douyu', 'room': ' 9999 '}, {'plat': 'huya', 'room': 'abc333003'}, {'plat': 'douyu', 'room': '9999'}])
        self.assertEqual(rows, [{'plat': 'douyu', 'room': '9999', 'on': True}, {'plat': 'huya', 'room': '333003', 'on': True}])
        for bad in ([{'plat': 'kuaishou', 'room': '1'}], [{'plat': 'douyu', 'room': 'x'}], [{'plat': 'douyu', 'room': str(i)} for i in range(1, 9)]):
            with self.assertRaises(ValueError):
                platforms.clean_rooms(bad)

    def test_uids_never_clash_with_bilibili(self):
        self.assertEqual(platforms.puid('douyu', 123), 10 ** 14 + 123)
        self.assertEqual(platforms.puid('huya', 1199531641790), 2 * 10 ** 14 + 1199531641790)

    def test_douyu_messages(self):
        h = Hub()
        src = platforms.Douyu(h, 'douyu', '9999', None)
        src.gift_names = {'824': ('粉丝荧光棒', 0.0, '')}
        src.handle(platforms._dy_parse('type@=chatmsg/uid@=5/nn@=小明@S/txt@=你好@A/ic@=avatar@Sx/bnn@=牌/bl@=3/'))
        src.handle(platforms._dy_parse('type@=dgb/uid@=5/nn@=小明/gfid@=824/gfcnt@=10/'))
        src.handle(platforms._dy_parse('type@=dgb/uid@=5/nn@=小明/gfid@=0/'))
        src.handle(platforms._dy_parse('type@=uenter/uid@=6/nn@=小红/'))
        self.assertEqual(h.ev[0], ('dm', 10 ** 14 + 5, '小明/', '你好@', 'douyu'))
        self.assertEqual(h.ev[1][:5], ('gift', 10 ** 14 + 5, '小明', '粉丝荧光棒', 10))
        self.assertEqual(len(h.ev), 3)
        self.assertEqual(h.ev[2][0], 'enter')

    def test_tars_roundtrip(self):
        w = platforms._TW().int(0, 1400).str(1, '弹幕').int(2, 2 ** 40).bytes(3, b'\x01\x02').strlist(4, ['a', 'b'])
        d, _ = platforms.tars_read(bytes(w.b))
        self.assertEqual(d, {0: 1400, 1: '弹幕', 2: 2 ** 40, 3: b'\x01\x02', 4: ['a', 'b']})



class DouyinTests(unittest.TestCase):
    """抖音（2026-11-26）：页面上读到的一条 → 雾幕里的弹幕 / 礼物 / 进房"""
    def test_items_map_to_hub(self):
        got = []

        class Hub:
            def danmaku(self, *a, **k): got.append(('dm', a, k))
            def gift(self, *a, **k): got.append(('gift', a, k))
            def enter(self, *a, **k): got.append(('enter', a, k))
        d = platforms.Douyin(Hub(), 'douyin', '123', logging.getLogger('t'))
        d.on_item({'k': 'prices', 'p': {'跑车': 1200}})
        d.on_item({'k': 'dm', 'name': '光*****', 'text': '几点钟开直播'})
        d.on_item({'k': 'gift', 'name': 'a', 'gift': '跑车', 'num': 2, 'img': 'https://p3-webcast.douyinpic.com/x.png'})
        d.on_item({'k': 'enter', 'name': 'b'})
        d.on_item({'k': 'act', 'name': 'c', 'text': '为主播点赞了'})
        d.on_item({'k': 'dm', 'name': '', 'text': '没名字的不要'})
        self.assertEqual([g[0] for g in got], ['dm', 'gift', 'enter'])
        self.assertEqual(got[0][1][1:4], ('光*****', '', '几点钟开直播'))
        self.assertEqual(got[0][2]['plat'], 'douyin')
        self.assertEqual(got[1][1][3:6], ('跑车', 2, 240.0))  # 1 钻 = 0.1 元
        self.assertEqual(got[0][1][0], got[0][1][0])
        self.assertEqual(platforms.puid('douyin', platforms.dy_uid('光*****')), got[0][1][0])

    def test_room_must_be_digits(self):
        self.assertEqual(platforms.clean_rooms([{'plat': 'douyin', 'room': 'https://live.douyin.com/721320032658'}])[0]['room'], '721320032658')

    def test_main_douyin_syncs_live_status_and_login_warn(self):
        updates = []

        class MainHub:
            def room_update(self, **kw): updates.append(kw)
            def danmaku(self, *a, **k): pass
            def gift(self, *a, **k): pass
            def enter(self, *a, **k): pass

        d = platforms.Douyin(MainHub(), 'douyin', '123', logging.getLogger('t'), is_main=True)
        d.on_item({'k': 'ready', 'url': 'https://live.douyin.com/123', 'title': '主播的房间 - 抖音直播'})
        d.on_item({'k': 'health', 's': 'login', 'live': -1, 'title': ''})
        self.assertTrue(d.warn)
        self.assertIn('登录', d.state)
        d.on_item({'k': 'health', 's': 'ok', 'live': 1, 'title': '主播的房间'})
        self.assertFalse(d.warn)
        self.assertEqual(d.state, '已连接')
        d.on_item({'k': 'health', 's': 'ended', 'live': 0, 'title': ''})
        self.assertIn({'title': '主播的房间'}, updates)
        self.assertIn({'live': 1}, updates)
        self.assertIn({'live': 0}, updates)
        d.close()

        # 副房间（同时收其他平台）不能覆盖主直播间开播状态
        sub_updates = []

        class SubHub(MainHub):
            def room_update(self, **kw): sub_updates.append(kw)

        s = platforms.Douyin(SubHub(), 'douyin', '123', logging.getLogger('t'), is_main=False)
        s.on_item({'k': 'health', 's': 'ok', 'live': 1, 'title': '别家'})
        self.assertEqual(sub_updates, [])
        s.close()

    def test_platforms_exposes_main_and_dedupes_same_room(self):
        import asyncio
        import tempfile

        class MainHub:
            def __init__(self):
                self.main_src = None

        h = MainHub()
        ms = platforms.Douyin(h, 'douyin', '9988', logging.getLogger('t'), is_main=True)
        ms.state = '已连接'
        h.main_src = ms
        with tempfile.TemporaryDirectory() as d:
            p = platforms.Platforms(h, d, False, lambda *a: None, logging.getLogger('t'), lambda: None)
            p.rooms = [{'plat': 'douyin', 'room': '9988', 'on': True}]
            p.apply()
            self.assertEqual(p.tasks, {})  # 与主直播间重复时不另起第二个进程
            v = p.view()
            self.assertEqual(v['main']['room'], '9988')
            self.assertIn('主直播间', v['rooms'][0]['state'])

            called = []

            async def fake_show(on):
                called.append(('show', on))
                return True

            async def fake_reload():
                called.append(('reload', True))
                return True

            ms.show = fake_show
            ms.reload = fake_reload
            self.assertTrue(asyncio.run(p.show('douyin', '9988', True)))
            self.assertTrue(asyncio.run(p.reload('douyin', '9988')))
            self.assertEqual(called, [('show', True), ('reload', True)])
        ms.close()

if __name__ == '__main__':
    unittest.main()
