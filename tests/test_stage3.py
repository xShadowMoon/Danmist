import asyncio
import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src', 'danmist'))
sys.path.insert(0, os.path.join(ROOT, 'third_party', 'blivedm'))

import bili
import blivedm.models.open_live as open_models
import input_validation as validation
import live_extras
import music
import server


class DummyHub:
    def __init__(self):
        self.events = []
        self.admin_events = []
        self.calls = []
        self.state = SimpleNamespace(room={'live': 0})
        self.wake = asyncio.Event()

    def emit(self, kind, data):
        self.events.append((kind, data))

    def emit_admin(self, kind, data):
        self.admin_events.append((kind, data))

    def danmaku(self, *args, **kwargs):
        self.calls.append(('danmaku', args, kwargs))

    def gift(self, *args, **kwargs):
        self.calls.append(('gift', args, kwargs))

    def guard_buy(self, *args, **kwargs):
        self.calls.append(('guard_buy', args, kwargs))

    def super_chat(self, *args, **kwargs):
        self.calls.append(('super_chat', args, kwargs))

    def enter(self, *args, **kwargs):
        self.calls.append(('enter', args, kwargs))

    def room_update(self, **kwargs):
        self.state.room.update(kwargs)
        self.calls.append(('room_update', (), kwargs))

    def close_broadcast(self, why):
        self.calls.append(('close_broadcast', (why,), {}))


def _write_json(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)


import logging


class MusicStage3Tests(unittest.TestCase):
    def _make_svc(self, tmp):
        hub = DummyHub()
        svc = music.MusicService(tmp, True, _write_json, logging.getLogger('test_music'), hub.emit, hub.emit_admin)
        svc.command({'cmd': 'music_rules', 'on': True, 'need_ok': False, 'skip_votes': 3, 'pri_guard': True, 'pri_yuan': 30,
                     'ban_songs': '大悲咒, 禁止歌', 'ban_artists': '黑名单歌手', 'ban_users': '999, 888'})
        return hub, svc

    def test_blacklist_users_songs_artists(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, svc = self._make_svc(tmp)
            self.assertIn('不能点歌', svc.check({'uid': 999, 'name': 'A', 'guard': 0}, True, True, '晴天'))
            self.assertIn('禁点', svc.check({'uid': 1, 'name': 'B', 'guard': 0}, True, True, '放一首大悲咒'))
            self.assertEqual('', svc.check({'uid': 1, 'name': 'B', 'guard': 0}, True, True, '晴天'))
            self.assertIn('歌手', svc._banned_text('晴天', '黑名单歌手'))

            # Post-search artist blacklist should deny viewer requests but allow host requests
            async def fake_find(text):
                return ({'src': '163', 'sid': '101', 'title': text, 'artist': '黑名单歌手', 'dur': 180, 'cover': ''}, '')

            svc.find = fake_find
            asyncio.run(svc.request({'uid': 2, 'name': '观众', 'guard': 0}, '普通歌名', True, True, host=False))
            self.assertEqual(svc.queue[-1]['state'], 'deny')
            self.assertIn('歌手', svc.queue[-1]['why'])

            asyncio.run(svc.request({'uid': 0, 'name': '主播', 'guard': 0}, '普通歌名', True, True, host=True))
            self.assertEqual(svc.queue[-1]['state'], 'ok')

    def test_vote_skip_dedupe_and_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub, svc = self._make_svc(tmp)
            svc.queue.append({'id': 'q1', 'uid': 10, 'name': 'U10', 'sid': 's1', 'title': '歌A', 'state': 'play'})
            # Same user voting twice only counts once
            self.assertTrue(svc.skip_by({'uid': 21, 'name': 'A', 'guard': 0}))
            self.assertTrue(svc.skip_by({'uid': 21, 'name': 'A', 'guard': 0}))
            self.assertEqual(len(svc.skip_voters), 1)
            self.assertEqual(svc.queue[0]['state'], 'play')

            self.assertTrue(svc.skip_by({'uid': 22, 'name': 'B', 'guard': 0}))
            self.assertEqual(len(svc.skip_voters), 2)
            self.assertEqual(svc.queue[0]['state'], 'play')

            # 3rd unique voter reaches threshold -> skips & clears skip_voters
            self.assertTrue(svc.skip_by({'uid': 23, 'name': 'C', 'guard': 0}))
            self.assertEqual(svc.queue[0]['state'], 'skip')
            self.assertEqual(len(svc.skip_voters), 0)
            toasts = [d for k, d in hub.events if k == 'music_toast']
            self.assertTrue(any(t['kind'] == 'vote' for t in toasts))
            self.assertTrue(any(t['kind'] == 'skip' for t in toasts))

    def test_priority_queue_guard_and_gift_ticket(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub, svc = self._make_svc(tmp)
            # Existing queue: playing + normal song
            svc.queue = [
                {'id': 'p0', 'uid': 1, 'name': 'A', 'sid': 's0', 'title': '正在放', 'state': 'play'},
                {'id': 'n1', 'uid': 2, 'name': 'B', 'sid': 's1', 'title': '普通1', 'state': 'ok'},
            ]
            # Gift < 30 does not grant ticket; >= 30 grants ticket
            self.assertFalse(svc.grant_priority(50, 19.9))
            self.assertTrue(svc.grant_priority(50, 30))
            self.assertEqual(svc.pri_tickets.get(50), 1)

            counter = [10]
            async def fake_find(text):
                counter[0] += 1
                return ({'src': '163', 'sid': f's{counter[0]}', 'title': text, 'artist': '歌手', 'dur': 180, 'cover': ''}, '')

            svc.find = fake_find
            # Ticket holder cuts in front of 普通1 and consumes ticket
            asyncio.run(svc.request({'uid': 50, 'name': '老板', 'guard': 0}, '老板歌', True, True))
            self.assertNotIn(50, svc.pri_tickets)
            self.assertEqual([x['title'] for x in svc.queue], ['正在放', '老板歌', '普通1'])
            self.assertTrue(svc.queue[1].get('pri'))

            # Guard cuts behind existing pri song 老板歌, still ahead of 普通1
            asyncio.run(svc.request({'uid': 60, 'name': '舰长', 'guard': 3}, '舰长歌', True, True))
            self.assertEqual([x['title'] for x in svc.queue], ['正在放', '老板歌', '舰长歌', '普通1'])

            # Normal viewer appends at the end
            asyncio.run(svc.request({'uid': 70, 'name': '路人', 'guard': 0}, '路人歌', True, True))
            self.assertEqual([x['title'] for x in svc.queue], ['正在放', '老板歌', '舰长歌', '普通1', '路人歌'])
            toasts = [d for k, d in hub.events if k == 'music_toast']
            self.assertTrue(any(t['kind'] == 'pri' for t in toasts))


class OpenLiveStage3Tests(unittest.TestCase):
    def test_open_uid_and_config(self):
        self.assertEqual(bili.open_uid(''), 0)
        u1 = bili.open_uid('abc-open-id')
        u2 = bili.open_uid('abc-open-id')
        u3 = bili.open_uid('xyz-open-id')
        self.assertEqual(u1, u2)
        self.assertNotEqual(u1, u3)
        self.assertGreaterEqual(u1, 4 * 10 ** 14)

        self.assertIsNone(bili.open_live_config({}))
        self.assertIsNone(bili.open_live_config({'open_live': {'enabled': False, 'access_key_id': 'a', 'access_key_secret': 'b', 'app_id': 1, 'auth_code': 'c'}}))
        self.assertIsNone(bili.open_live_config({'open_live': {'access_key_id': 'a', 'access_key_secret': 'b', 'app_id': 0, 'auth_code': 'c'}}))
        cfg = bili.open_live_config({'open_live': {'access_key_id': 'ak', 'access_key_secret': 'sk', 'app_id': '12345', 'room_owner_auth_code': 'CODE123'}})
        self.assertEqual(cfg, {'access_key_id': 'ak', 'access_key_secret': 'sk', 'app_id': 12345, 'auth_code': 'CODE123'})

        # Redact should mask auth_code
        redacted = server.redact({'open_live': {'auth_code': 'SECRET_CODE', 'app_id': 123}})
        self.assertEqual(redacted['open_live']['auth_code'], '***')

    def test_open_live_handler_callbacks(self):
        hub = DummyHub()
        h = bili.Handler(hub)

        dm = open_models.DanmakuMessage(
            uname='测试观众', open_id='oid_1', uface='https://i0.hdslb.com/a.jpg', msg='你好',
            room_id=12345, fans_medal_level=12, fans_medal_name='测试牌', fans_medal_wearing_status=True,
            guard_level=3, is_admin=1, dm_type=0, glory_level=20, reply_uname='主播', msg_id='m1',
        )
        h._on_open_live_danmaku(None, dm)
        self.assertEqual(hub.calls[-1][0], 'danmaku')
        self.assertEqual(hub.calls[-1][1][1], '测试观众')
        self.assertEqual(hub.calls[-1][1][9], 12345)
        self.assertEqual(hub.calls[-1][1][11], 1)

        # Free gift ignored; paid gift recorded and deduped by msg_id
        free_g = open_models.GiftMessage(open_id='oid_1', uname='A', paid=False, gift_name='辣条', gift_num=1, price=100, r_price=100, msg_id='g0')
        h._on_open_live_gift(None, free_g)
        self.assertEqual(len(hub.calls), 1)

        paid_g = open_models.GiftMessage(open_id='oid_1', uname='A', paid=True, gift_name='小花花', gift_num=2, price=100, r_price=100, msg_id='g1', gift_id=9)
        h._on_open_live_gift(None, paid_g)
        h._on_open_live_gift(None, paid_g)  # duplicate msg_id ignored
        self.assertEqual(len([c for c in hub.calls if c[0] == 'gift']), 1)

        guard = open_models.GuardBuyMessage(
            user_info=open_models.UserInfo(open_id='oid_2', uname='舰长B'),
            guard_level=3, guard_num=1, guard_unit='月', price=198000, msg_id='gd1',
        )
        h._on_open_live_buy_guard(None, guard)
        self.assertEqual(hub.calls[-1][0], 'guard_buy')
        self.assertAlmostEqual(hub.calls[-1][1][4], 198.0)

        sc = open_models.SuperChatMessage(message_id=77, open_id='oid_3', uname='SC观众', rmb=30, message='加油', guard_level=0, end_time=9999999999)
        h._on_open_live_super_chat(None, sc)
        self.assertEqual(hub.calls[-1][0], 'super_chat')

        h._on_open_live_like(None, open_models.LikeMessage(open_id='oid_4', uname='点赞D'))
        self.assertEqual(hub.calls[-1][1][3], 'like')

        h._on_open_live_enter_room(None, open_models.RoomEnterMessage(open_id='oid_5', uname='进房E'))
        self.assertEqual(hub.calls[-1][1][3], 'enter')

        h._on_open_live_start_live(None, open_models.LiveStartMessage(title='开播标题', area_name='单机'))
        self.assertEqual(hub.state.room['live'], 1)
        self.assertTrue(hub.wake.is_set())

        h._on_open_live_end_live(None, open_models.LiveEndMessage())
        self.assertEqual(hub.state.room['live'], 0)
        self.assertEqual(hub.calls[-1][0], 'close_broadcast')


class LiveExtrasStage3Tests(unittest.TestCase):
    def test_custom_emots_validation_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'custom-emots.json')
            ce = live_extras.CustomEmots(path, _write_json)
            saved = ce.set([
                {'key': '哈哈', 'url': 'haha.png'},
                {'key': '[打call]', 'url': 'https://example.com/call.webp'},
                {'key': '[哈哈]', 'url': 'dup.png'},  # duplicate skipped
                {'key': '', 'url': ''},  # blank row ignored
            ])
            self.assertEqual(len(saved), 2)
            self.assertEqual(ce.as_map()['[哈哈]'], '/emots/haha.png')
            self.assertEqual(ce.as_map()['[打call]'], 'https://example.com/call.webp')

            # Reload from disk
            ce2 = live_extras.CustomEmots(path, _write_json)
            self.assertEqual(ce2.as_map(), ce.as_map())

            # Reject unsafe URLs
            with self.assertRaises(ValueError):
                live_extras.clean_emots([{'key': '[坏]', 'url': 'javascript:alert(1)'}])
            with self.assertRaises(ValueError):
                live_extras.clean_emots([{'key': '[坏]', 'url': '../secret.png'}])

    def test_announcer_interval_min_dm_live_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'announce.json')
            ann = live_extras.Announcer(path, _write_json)
            with self.assertRaises(ValueError):
                ann.set({'on': True, 'lines': []})

            ann.set({'on': True, 'interval': 10, 'min_dm': 2, 'only_live': True, 'lines': ['第一条', '第二条']})
            t0 = ann.last_at
            # Too early
            self.assertEqual(ann.due(now=t0 + 300, live=True), '')
            # Offline blocked by only_live
            ann.on_dm()
            ann.on_dm()
            self.assertEqual(ann.due(now=t0 + 601, live=False), '')
            # Live + interval + min_dm satisfied -> returns line 1 and resets dm_since
            self.assertEqual(ann.due(now=t0 + 601, live=True), '第一条')
            self.assertEqual(ann.dm_since, 0)
            # Enough time passed, but 0 viewer danmaku -> anti-spam blocks
            self.assertEqual(ann.due(now=t0 + 1300, live=True), '')
            # After 2 viewer danmaku -> returns line 2
            ann.on_dm()
            ann.on_dm()
            self.assertEqual(ann.due(now=t0 + 1300, live=True), '第二条')

    def test_input_validation_stage3_commands(self):
        clean_rules = lambda c: c
        validation.validate_command({'cmd': 'music_rules', 'skip_votes': 4, 'pri_guard': True, 'pri_yuan': 50,
                                     'ban_songs': '测试', 'ban_artists': '歌手', 'ban_users': '123'}, clean_rules)
        validation.validate_command({'cmd': 'emots_set', 'items': [{'key': '草', 'url': 'cao.png'}]}, clean_rules)
        validation.validate_command({'cmd': 'announce_set', 'on': True, 'interval': 15, 'min_dm': 3, 'only_live': True, 'lines': ['欢迎']}, clean_rules)
        with self.assertRaises(validation.InputError):
            validation.validate_command({'cmd': 'emots_set', 'items': [{'key': '草', 'url': 'http://insecure.example/x.png'}]}, clean_rules)
        with self.assertRaises(validation.InputError):
            validation.validate_command({'cmd': 'announce_set', 'on': True, 'interval': 15, 'min_dm': 3, 'only_live': True, 'lines': []}, clean_rules)


if __name__ == '__main__':
    unittest.main()
