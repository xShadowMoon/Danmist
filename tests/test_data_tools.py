"""数据管理（2026-11-28）：每类多大、分类清理、两场合成一场"""
import gzip
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import data_tools  # noqa: E402


def write(path, data=b'x' * 100):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def wj(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False)


def summary(sid, start, end, **kw):
    brief = {'id': sid, 'title': 't', 'start': start, 'end': end, 'total': kw.get('total', 10.0), 'income': 5.0,
             'flow': kw.get('flow', {'gift': 10.0, 'sc': 0.0, 'guard': 0.0}), 'dm_total': kw.get('dm', 3), 'user_count': kw.get('users', 2),
             'sc_count': 0, 'guard_count': 0, 'peak_online': kw.get('peak', 5), 'reason': '下播'}
    return {**brief, 'brief': brief, 'room_id': 1, 'stats': {'watched': kw.get('watched', 10)}, 'outages': [],
            'rank': kw.get('rank', []), 'scs': [], 'guards': [], 'gift_stats': kw.get('gifts', []), 'big_gifts': [],
            'viewers': kw.get('viewers', []), 'dm_log_count': kw.get('dm', 3)}


class DataToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = self.tmp.name
        self.data = os.path.join(self.app, 'data')
        write(os.path.join(self.data, 'imgcache', 'a.webp'), b'x' * 1000)
        write(os.path.join(self.data, 'webview', 'EBWebView', 'Default', 'Cache', 'Cache_Data', 'f1'), b'x' * 2000)
        write(os.path.join(self.data, 'webview', 'EBWebView', 'Default', 'Local Storage', 'leveldb', 'keep.ldb'), b'x' * 300)
        for i in range(5):
            p = os.path.join(self.app, '备份', '数据', f'data-2026112{i}.zip')
            write(p, b'x' * 500)
            os.utime(p, (time.time() - (10 - i) * 86400,) * 2)
        self.h = os.path.join(self.data, 'history', '1')
        old, new = '20200101-1200', '20261128-1200-abcdefabcdef'
        wj(os.path.join(self.h, old + '.json'), summary(old, 1577851200, 1577854800))
        write(os.path.join(self.h, old + '.dm.jsonl'), b'{"t":1}\n' * 10)
        wj(os.path.join(self.h, new + '.json'), summary(new, int(time.time()) - 60, int(time.time())))
        write(os.path.join(self.h, new + '.dm.jsonl'), b'{"t":2}\n' * 10)

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self):
        return {r['key']: r for r in data_tools.report(self.app)}

    def test_report(self):
        r = self.rows()
        self.assertEqual(r['img']['bytes'], 1000)
        self.assertEqual(r['browser']['bytes'], 2000)  # 登录信息（Local Storage）不算缓存
        self.assertEqual((r['backup']['bytes'], r['backup']['files']), (2500, 5))
        self.assertEqual(r['dm']['files'], 2)
        self.assertGreater(r['total']['bytes'], 5000)

    def test_clean_keeps_logins_and_new(self):
        data_tools.clean(self.app, 'browser')
        self.assertFalse(os.path.exists(os.path.join(self.data, 'webview', 'EBWebView', 'Default', 'Cache', 'Cache_Data', 'f1')))
        self.assertTrue(os.path.exists(os.path.join(self.data, 'webview', 'EBWebView', 'Default', 'Local Storage', 'leveldb', 'keep.ldb')))
        data_tools.clean(self.app, 'img')
        self.assertEqual(self.rows()['img']['bytes'], 0)
        data_tools.clean(self.app, 'backup', keep=2)
        _, names = data_tools.backups(self.app)
        self.assertEqual(names, ['data-20261124.zip', 'data-20261123.zip'])  # 最近的两份
        data_tools.clean(self.app, 'dm', days=90)
        self.assertFalse(os.path.exists(os.path.join(self.h, '20200101-1200.dm.jsonl')))
        self.assertTrue(os.path.exists(os.path.join(self.h, '20200101-1200.json')))  # 那场的数字还在
        self.assertTrue(os.path.exists(os.path.join(self.h, '20261128-1200-abcdefabcdef.dm.jsonl')))
        with self.assertRaises(ValueError):
            data_tools.clean(self.app, 'history')

    def test_clean_protects_current(self):
        data_tools.clean(self.app, 'dm', days=0, protect=('20261128-1200-abcdefabcdef',))
        self.assertTrue(os.path.exists(os.path.join(self.h, '20261128-1200-abcdefabcdef.dm.jsonl')))

    def test_merge_sessions(self):
        a, b = '20261127-2000-111111111111', '20261127-2030-222222222222'
        wj(os.path.join(self.h, a + '.json'), summary(a, 1000, 2000, total=10.0, dm=2, users=2, peak=5,
                                                      viewers=[[1, '甲', 1, 5.0, 1], [2, '乙', 1, 0, 1]],
                                                      rank=[{'uid': 1, 'name': '甲', 'face': '', 'spend': 5.0, 'guard': 0, 'dm': 1}],
                                                      gifts=[{'name': '小心心', 'num': 2, 'yuan': 0.2}]))
        wj(os.path.join(self.h, b + '.json'), summary(b, 2100, 3000, total=6.0, dm=3, users=2, peak=9,
                                                      flow={'gift': 6.0, 'sc': 0.0, 'guard': 0.0},
                                                      viewers=[[1, '甲改名', 2, 1.0, 1], [3, '丙', 1, 5.0, 1]],
                                                      rank=[{'uid': 1, 'name': '甲改名', 'face': '', 'spend': 1.0, 'guard': 0, 'dm': 2}],
                                                      gifts=[{'name': '小心心', 'num': 3, 'yuan': 0.3}]))
        with gzip.open(os.path.join(self.h, a + '.dm.jsonl.gz'), 'wt', encoding='utf-8') as f:
            f.write('{"t":1,"text":"a"}\n')
        write(os.path.join(self.h, b + '.dm.jsonl'), '{"t":2,"text":"b"}\n'.encode())
        wj(os.path.join(self.h, 'index.json'), [summary(a, 1000, 2000)['brief'], summary(b, 2100, 3000)['brief']])

        def writer(path, obj):
            wj(path, obj)
        m = data_tools.merge_sessions(self.h, b, a, writer)  # 顺序反着给也是留先开始的那场
        self.assertEqual(m['id'], a)
        self.assertEqual((m['start'], m['end'], m['total'], m['dm_total'], m['peak_online']), (1000, 3000, 16.0, 5, 9))
        self.assertEqual(m['user_count'], 3)  # 甲两场都来了，算一个人
        v = {x[0]: x for x in m['viewers']}
        self.assertEqual(v[1], [1, '甲改名', 3, 6.0, 2])
        self.assertEqual(m['rank'][0]['spend'], 6.0)
        self.assertEqual(m['gift_stats'][0]['num'], 5)
        self.assertFalse(os.path.exists(os.path.join(self.h, b + '.json')))
        self.assertFalse(os.path.exists(os.path.join(self.h, a + '.dm.jsonl.gz')))
        self.assertEqual([r['text'] for r in data_tools.read_dm(self.h, a)], ['a', 'b'])
        with open(os.path.join(self.h, 'index.json'), encoding='utf-8') as f:
            idx = json.load(f)
        self.assertEqual([x['id'] for x in idx], [a])
        with self.assertRaises(ValueError):
            data_tools.merge_sessions(self.h, a, a, writer)

    def test_clean_skips_invalid_sid_timestamp(self):
        bad = os.path.join(self.h, '99999999-9999.dm.jsonl')
        write(bad, b'{"t":1}\n')
        data_tools.clean(self.app, 'dm', days=0)
        self.assertTrue(os.path.exists(bad))

    def test_merge_dedupes_events_reindexes_dm_and_handles_short_viewers(self):
        a, b = '20261127-2000-aaaaaaaaaaaa', '20261127-2030-bbbbbbbbbbbb'
        sa = summary(a, 1000, 2000, dm=2, viewers=[[1, '甲'], [2, '乙', 1, 0, 1]])
        sa['scs'] = [{'id': 'sc1', 'price': 30, 'text': 'hi'}]
        sa['sc_count'] = 1
        sa['guards'] = [{'id': 'g1', 'uid': 1}]
        sa['guard_count'] = 1
        sb = summary(b, 2001, 3000, dm=2, viewers=[[1, '甲新名', 3, 2.5, 1]])
        sb['scs'] = [{'id': 'sc1', 'price': 30, 'text': 'hi'}, {'id': 'sc2', 'price': 50, 'text': 'yo'}]
        sb['sc_count'] = 2
        sb['guards'] = [{'id': 'g1', 'uid': 1}]
        sb['guard_count'] = 1
        wj(os.path.join(self.h, a + '.json'), sa)
        wj(os.path.join(self.h, b + '.json'), sb)
        write(os.path.join(self.h, a + '.dm.jsonl'), '{"i":0,"t":1,"text":"a0"}\n{"i":1,"t":2,"text":"a1"}\n'.encode())
        write(os.path.join(self.h, b + '.dm.jsonl'), '{"i":0,"t":3,"text":"b0"}\n{"i":1,"t":4,"text":"b1"}\n'.encode())
        m = data_tools.merge_sessions(self.h, a, b, wj)
        v = {x[0]: x for x in m['viewers']}
        self.assertEqual(v[1], [1, '甲新名', 3, 2.5, 1])
        self.assertEqual([x['id'] for x in m['scs']], ['sc1', 'sc2'])
        self.assertEqual(m['sc_count'], 2)
        self.assertEqual([x['id'] for x in m['guards']], ['g1'])
        self.assertEqual(m['guard_count'], 1)
        self.assertEqual(m['dm_log_count'], 4)
        rows = data_tools.read_dm(self.h, a)
        self.assertEqual([r['i'] for r in rows], [0, 1, 2, 3])


class KeywordTests(unittest.TestCase):
    """关键词回应（2026-11-28）"""

    def test_rules_and_cooldown(self):
        import keywords
        with tempfile.TemporaryDirectory() as d:
            kw = keywords.Keywords(os.path.join(d, 'keywords.json'), wj)
            kw.set([{'words': '晚安，睡了', 'reply': '晚安 {name}', 'read': True, 'cd': 30},
                    {'words': ['签到'], 'reply': '签到成功', 'exact': True, 'say': True, 'read': False},
                    {'words': [], 'reply': ''}])  # 空的那条丢掉
            self.assertEqual(len(kw.rules), 2)
            again = keywords.Keywords(os.path.join(d, 'keywords.json'), wj)
            self.assertEqual(again.rules[0]['words'], ['晚安', '睡了'])
            hits = kw.match({'uid': 1, 'name': '小鱼', 'text': '主播晚安啦'}, now=1000)
            self.assertEqual([t for _, t in hits], ['晚安 小鱼'])
            self.assertEqual(kw.match({'uid': 2, 'name': '乙', 'text': '晚安'}, now=1010), [])  # 规则冷却中
            self.assertEqual(len(kw.match({'uid': 2, 'name': '乙', 'text': '晚安'}, now=1040)), 1)
            self.assertEqual(kw.match({'uid': 1, 'name': '小鱼', 'text': '晚安'}, now=1080), [])  # 同一个人 2 分钟内
            self.assertEqual(kw.match({'uid': 3, 'name': '丙', 'text': '我来签到'}, now=2000), [])  # 整句一样才算
            self.assertEqual(len(kw.match({'uid': 3, 'name': '丙', 'text': '签到'}, now=2000)), 1)
            with self.assertRaises(ValueError):
                kw.set([{'words': ['x'], 'reply': ''}])

    def test_fit_danmaku_shortens_long_name(self):
        import keywords
        self.assertEqual(keywords.fit_danmaku('欢迎 {name} 来到直播间', '小鱼'), '欢迎 小鱼 来到直播间')
        out = keywords.fit_danmaku('欢迎 {name} 来到直播间，祝开心', '名字超级无敌特别长的观众一号')
        self.assertLessEqual(len(out), 20)
        self.assertTrue(out.startswith('欢迎 '))
        self.assertTrue(out.endswith('来到直播间，祝开心'))


class VoiceTrainTests(unittest.TestCase):
    def test_stop_process_terminates_running_child(self):
        import subprocess
        import voice_train
        voice_train.stop_process(None)
        p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        self.assertIsNone(p.poll())
        voice_train.stop_process(p, timeout=3)
        self.assertIsNotNone(p.poll())


class DataServiceTests(unittest.TestCase):
    """DataService 权限边界与服务层单测"""

    def test_remote_admin_blocked_from_local_mutations_and_event_token(self):
        import asyncio
        import logging
        import threading
        import types

        with tempfile.TemporaryDirectory() as app:
            emitted = []
            hub = types.SimpleNamespace(state=types.SimpleNamespace(archive_id=''), emit=lambda k, d: emitted.append((k, d)))
            hist = types.SimpleNamespace(dir=os.path.join(app, 'data', 'history', '1'), _viewers=1, _dm=('a', 'b'))
            limits = [14, 2.0]

            def set_limits(k, w):
                limits[:] = [k, w]

            svc = data_tools.DataService(
                app, 8373, False, hub, hist, threading.Lock(),
                wj, lambda: tuple(limits), set_limits, logging.getLogger('test'),
            )
            # 本机打开事件接口后，本机能拿到 token，远端拿不到 token 也改不了开关
            ok, _, extra = asyncio.run(svc.handle_cmd({'cmd': 'event_api', 'on': True}, local=True))
            self.assertTrue(ok)
            self.assertIn('token=', extra['event_api']['url'])

            ok_r, _, extra_r = asyncio.run(svc.handle_cmd({'cmd': 'event_api'}, local=False))
            self.assertTrue(ok_r)
            self.assertTrue(extra_r['event_api']['on'])
            self.assertEqual(extra_r['event_api']['url'], '')

            ok_mut, msg_mut, _ = asyncio.run(svc.handle_cmd({'cmd': 'event_api', 'on': False}, local=False))
            self.assertFalse(ok_mut)
            self.assertIn('这台电脑', msg_mut)

            for cmd in (
                {'cmd': 'storage_clean', 'kind': 'img'},
                {'cmd': 'storage_set', 'backup_keep': 2},
                {'cmd': 'hist_merge', 'a': '20261127-2000', 'b': '20261127-2030'},
            ):
                ok_c, _, _ = asyncio.run(svc.handle_cmd(cmd, local=False))
                self.assertFalse(ok_c)

            ok_css, _, _ = asyncio.run(svc.handle_cmd({'cmd': 'obs_css_set', 'css': '.it{color:red}</style>'}, local=False))
            self.assertTrue(ok_css)
            self.assertNotIn('</style>', svc.get_obs_css())
            self.assertEqual(emitted[-1][0], 'obs_css')


if __name__ == '__main__':
    unittest.main()


class ThanksTests(unittest.TestCase):
    """机器人答谢（2026-12-02）：默认关、连击送完再谢、门槛、排队合并、不发太旧的"""

    def test_flow(self):
        import asyncio
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'danmist'))
        import thanks
        sent = []

        async def send(text):
            sent.append(text)
            return True, ''

        async def go():
            with tempfile.TemporaryDirectory() as d:
                t = thanks.Thanks(os.path.join(d, 'thanks.json'), wj, send, lambda: True, logging_stub())
                self.assertFalse(t.conf['on'])  # 默认关
                t.on_gift({'id': 'g0', 'name': '甲', 'gift': '小花花', 'num': 1, 'yuan': 1})
                self.assertEqual(t.timers, {})  # 关着时什么都不排
                t.set({'on': True, 'gift_min': 1, 'gap': 3})
                item = {'id': 'g1', 'name': '甲', 'gift': '小花花', 'num': 1, 'yuan': 0.1}
                t.on_gift(item)
                item.update(num=20, yuan=2.0)  # 连击：同一条累加
                t.on_gift(item)
                t.on_gift({'id': 'g2', 'name': '乙', 'gift': '辣条', 'num': 1, 'yuan': 0.1})  # 不到门槛
                await asyncio.sleep(thanks.COMBO_WAIT + 0.3)
                self.assertEqual([q[3] for q in t.queue], ['谢谢 甲 的小花花×20'])
                t.queue.clear()
                for n in ('丙', '丁', '戊'):
                    t.push('gift', n, f'谢谢 {n} 的礼物')
                self.assertEqual(t.next_text(), '谢谢 丙、丁、戊 的礼物～')
                t.queue = [(0, 'sc', '旧', '太旧了')]
                self.assertEqual(t.next_text(), '')  # 排了超过 1 分钟的不发
                t.on_sc({'name': '己', 'price': 30, 'source': '补录'})
                self.assertEqual(t.queue, [])
                t.on_guard({'name': '庚', 'level_name': '提督'})
                self.assertEqual(t.next_text(), '感谢 庚 开通提督！')
                with self.assertRaises(ValueError):
                    t.set({'gift': ''})
        asyncio.run(go())

    def test_auto_welcome_and_follow(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'danmist'))
        import thanks
        import input_validation as valid

        async def send(text):
            return True, ''

        with tempfile.TemporaryDirectory() as d:
            t = thanks.Thanks(os.path.join(d, 'thanks.json'), wj, send, lambda: True, logging_stub())
            self.assertFalse(t.conf['enter_on'])
            self.assertFalse(t.conf['follow_on'])
            valid.validate_command({'cmd': 'thanks_set', 'on': True, 'enter_on': True, 'enter_guard_only': False,
                                    'follow_on': True, 'enter': '欢迎 {name}～', 'follow': '谢谢 {name} 关注'}, lambda x: x)
            t.set({'on': True, 'enter_on': True, 'follow_on': True, 'maxlen': 30})
            # 进房欢迎 + 同人冷却
            t.on_enter({'uid': 1, 'name': '小甲', 'kind': 'enter', 'guard': 0})
            t.on_enter({'uid': 1, 'name': '小甲', 'kind': 'enter', 'guard': 0})  # 冷却期内不重复
            self.assertEqual(len(t.queue), 1)
            self.assertEqual(t.next_text(), '欢迎 小甲 来到直播间～')
            # 多人进房合并 + 礼物优先于进房欢迎
            t.on_enter({'uid': 2, 'name': '小乙', 'kind': 'enter', 'guard': 0})
            t.on_enter({'uid': 3, 'name': '小丙', 'kind': 'enter', 'guard': 0})
            t.on_sc({'name': '大佬', 'price': 50})
            self.assertEqual(t.next_text(), '谢谢 大佬 的醒目留言～')  # SC 先发
            self.assertEqual(t.next_text(), '欢迎 小乙、小丙 来到直播间～')  # 进房合并
            # 仅欢迎舰长
            t.set({'enter_guard_only': True})
            t.on_enter({'uid': 4, 'name': '路人', 'kind': 'enter', 'guard': 0})
            self.assertEqual(t.queue, [])
            t.on_enter({'uid': 5, 'name': '舰长大人', 'kind': 'enter', 'guard': 3})
            self.assertEqual(t.next_text(), '欢迎 舰长大人 来到直播间～')
            # 新关注答谢与跨平台过滤
            t.on_enter({'uid': 6, 'name': '新粉', 'kind': 'follow', 'guard': 0})
            t.on_enter({'uid': 7, 'name': '跨平台', 'kind': 'enter', 'guard': 3, 'plat': 'douyin'})
            self.assertEqual(t.next_text(), '谢谢 新粉 的关注～')
            self.assertEqual(t.next_text(), '')
            # 进房欢迎过期时间更短（ENTER_STALE）
            t.queue = [(time.time() - thanks.ENTER_STALE - 5, 'enter', '已走', '欢迎 已走 来到直播间～')]
            self.assertEqual(t.next_text(), '')


def logging_stub():
    import logging
    return logging.getLogger('test')


class OwnSayTests(unittest.TestCase):
    """雾幕自己发出去的弹幕能认出来（2026-12-03）：不念、不触发关键词和点歌"""

    def test_mark_and_match(self):
        import server
        dummy = type('H', (), {})()
        self.assertFalse(server.Hub.is_own_say(dummy, '谢谢 甲 的小花花×20'))
        server.Hub.mark_own_say(dummy, '谢谢 甲 的小花花×20')
        self.assertTrue(server.Hub.is_own_say(dummy, '谢谢 甲 的小花花×20 '))
        self.assertFalse(server.Hub.is_own_say(dummy, '谢谢 乙'))
        dummy.own_sent[0] = (dummy.own_sent[0][0], time.time() - 40)  # 30 秒以前发的就不算了
        self.assertFalse(server.Hub.is_own_say(dummy, '谢谢 甲 的小花花×20'))
