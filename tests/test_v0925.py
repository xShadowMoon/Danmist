"""0.9.25（直播间实用互动套件）专项回归测试：
- 弹幕抽奖（口令/精确匹配/粉丝牌/大航海/去重/公平开奖与不重复补抽/历史记录）
- 弹幕投票（多格式识别/改票与锁票/倒计时自动截止）
- OBS 目标进度条（大航海/流水/弹幕/关注/手动/偏移微调/持久化）
- 直播高能切片打点（手动打点/开播偏移时间轴/15秒弹幕飙升自动检测与冷却/清零）
- 命令校验与前端静态资源契约
"""
import json
import os
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src', 'danmist'))

import input_validation  # noqa: E402
import interact  # noqa: E402
import keywords  # noqa: E402


def _fake_state():
    return types.SimpleNamespace(
        room={'live': 1, 'live_time': 1000},
        session_start=900,
        bot_uids={999999},
        guards=[{'uid': 1, 'num': 2}, {'uid': 2, 'num': 1}],
        flow={'gift': 12.5, 'sc': 30.0, 'guard': 198.0},
        stats={'dm': 42, 'follows': 7},
    )


def _write_json(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)


class InteractSuiteTests(unittest.TestCase):
    def make_suite(self, td=None, state=None):
        st = state or _fake_state()
        pushes = []
        path = os.path.join(td, 'interact.json') if td else None
        suite = interact.InteractSuite(path, _write_json, lambda: st, lambda k, d: pushes.append((k, d)))
        return suite, st, pushes

    def test_raffle_filters_dedupe_draw_and_no_repeat(self):
        suite, _st, _ = self.make_suite()
        ok, _ = suite.raffle_cmd({
            'action': 'start', 'title': '月卡', 'keyword': '抽我',
            'exact': False, 'count': 1, 'min_medal': 5, 'guard_only': False, 'allow_repeat': False,
        })
        self.assertTrue(ok)
        # 机器人忽略
        suite.on_dm({'uid': 999999, 'name': 'bot', 'text': '抽我', 'medal_level': 20, 'guard': 3}, now=1100)
        # 粉丝牌不够忽略
        suite.on_dm({'uid': 10, 'name': '低牌', 'text': '抽我', 'medal_level': 3, 'guard': 0}, now=1101)
        # 口令不匹配忽略
        suite.on_dm({'uid': 11, 'name': '路过', 'text': '晚上好', 'medal_level': 10, 'guard': 0}, now=1102)
        # 有效参与 + 重复发送去重
        suite.on_dm({'uid': 1, 'name': '小明', 'text': '我也抽我呀', 'medal_level': 6, 'guard': 3}, now=1103)
        suite.on_dm({'uid': 1, 'name': '小明', 'text': '抽我', 'medal_level': 6, 'guard': 3}, now=1104)
        suite.on_dm({'uid': 2, 'name': '小红', 'text': '抽我！', 'medal_level': 12, 'guard': 0}, now=1105)
        self.assertEqual(suite.raffle_view()['pool_count'], 2)

        # 抽第 1 名，再补抽第 2 名，不重复
        ok1, _ = suite.raffle_cmd({'action': 'draw', 'count': 1})
        self.assertTrue(ok1)
        ok2, _ = suite.raffle_cmd({'action': 'draw', 'count': 1})
        self.assertTrue(ok2)
        winners = suite.raffle_view()['winners']
        self.assertEqual(len(winners), 2)
        self.assertEqual({w['uid'] for w in winners}, {1, 2})
        # 池子抽空后再抽返回 False
        ok3, _ = suite.raffle_cmd({'action': 'draw', 'count': 1})
        self.assertFalse(ok3)
        self.assertEqual(len(suite.raffle_view()['history']), 2)

        # 仅大航海 + 精确口令
        suite.raffle_cmd({'action': 'start', 'keyword': '666', 'exact': True, 'guard_only': True})
        suite.on_dm({'uid': 2, 'name': '非舰', 'text': '666', 'guard': 0}, now=1200)
        suite.on_dm({'uid': 1, 'name': '舰长', 'text': '6666', 'guard': 3}, now=1201)
        suite.on_dm({'uid': 3, 'name': '提督', 'text': '666', 'guard': 2}, now=1202)
        self.assertEqual(suite.raffle_view()['pool_count'], 1)
        suite.raffle_cmd({'action': 'stop'})
        suite.on_dm({'uid': 4, 'name': '迟到', 'text': '666', 'guard': 3}, now=1203)
        self.assertEqual(suite.raffle_view()['pool_count'], 1)

    def test_poll_matching_change_and_expiry(self):
        suite, _st, _ = self.make_suite()
        ok_bad, _ = suite.poll_cmd({'action': 'start', 'title': '测试', 'options': ['只有一项']})
        self.assertFalse(ok_bad)

        ok, _ = suite.poll_cmd({
            'action': 'start', 'title': '玩啥', 'options': ['瓦罗兰特', '永劫无间', '聊天'],
            'duration': 60, 'allow_change': True,
        })
        self.assertTrue(ok)
        t0 = suite.poll['started_at']
        suite.on_dm({'uid': 1, 'name': 'A', 'text': '1'}, now=t0 + 1)
        suite.on_dm({'uid': 2, 'name': 'B', 'text': '投票 2'}, now=t0 + 2)
        suite.on_dm({'uid': 3, 'name': 'C', 'text': '聊天'}, now=t0 + 3)
        # 用户 1 改票到选项 2
        suite.on_dm({'uid': 1, 'name': 'A', 'text': '#2'}, now=t0 + 4)
        pv = suite.poll_view(now=t0 + 5)
        self.assertEqual(pv['total'], 3)
        self.assertEqual([o['votes'] for o in pv['options']], [0, 2, 1])

        # 倒计时到期后自动关闭且不计新票
        suite.on_dm({'uid': 4, 'name': 'D', 'text': '1'}, now=t0 + 100)
        pv2 = suite.poll_view(now=t0 + 101)
        self.assertEqual(pv2['status'], 'closed')
        self.assertEqual(pv2['total'], 3)

        # 不允许改票模式
        suite.poll_cmd({'action': 'start', 'title': '锁定', 'options': ['A', 'B'], 'duration': 0, 'allow_change': False})
        suite.on_dm({'uid': 10, 'name': 'U', 'text': '选1'}, now=t0 + 200)
        suite.on_dm({'uid': 10, 'name': 'U', 'text': '2'}, now=t0 + 201)
        self.assertEqual([o['votes'] for o in suite.poll_view()['options']], [1, 0])

    def test_goal_metrics_steps_and_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            suite, _st, _ = self.make_suite(td)
            # 默认大航海：2 + 1 = 3 / 10
            gv = suite.goal_view()
            self.assertEqual((gv['current'], gv['target'], gv['pct'], gv['done']), (3, 10, 30.0, False))

            # 微调 +2 -> 5 / 10
            suite.goal_cmd({'action': 'step', 'delta': 2})
            self.assertEqual(suite.goal_view()['current'], 5)

            # 切换流水指标：12.5 + 30 + 198 = 240.5 + offset 2 = 242.5
            suite.goal_cmd({'action': 'set', 'metric': 'yuan', 'target': 200, 'style': 'neon', 'color': '#ff6699'})
            gv2 = suite.goal_view()
            self.assertEqual(gv2['current'], 242.5)
            self.assertEqual(gv2['pct'], 100.0)
            self.assertTrue(gv2['done'])
            self.assertEqual(gv2['unit'], '元')

            # 手动指标与持久化重载
            suite.goal_cmd({'action': 'set', 'title': '今晚唱10首', 'metric': 'manual', 'target': 10, 'unit': '首'})
            suite.goal_cmd({'action': 'step', 'delta': 4})
            self.assertEqual(suite.goal_view()['current'], 4)

            suite2, _, _ = self.make_suite(td)
            gv3 = suite2.goal_view()
            self.assertEqual(gv3['title'], '今晚唱10首')
            self.assertEqual(gv3['metric'], 'manual')
            self.assertEqual(gv3['current'], 4)
            self.assertEqual(gv3['style'], 'neon')
            self.assertEqual(gv3['color'], '#ff6699')

    def test_clips_manual_auto_surge_and_reset(self):
        with tempfile.TemporaryDirectory() as td:
            suite, _st, _ = self.make_suite(td)
            suite.clip_cmd({'action': 'config', 'auto_on': True, 'auto_threshold': 10, 'auto_cooldown': 60})
            # 15 秒内发 10 条弹幕触发自动高能打点
            for i in range(10):
                suite.on_dm({'uid': 100 + i, 'name': f'观众{i}', 'text': '666太强了'}, now=1360 + i * 0.5)
            items = suite.clips_view()['items']
            self.assertEqual(len(items), 1)
            self.assertTrue(items[0]['auto'])
            self.assertEqual(items[0]['offset'], '00:06:04')  # 1364.5 - 1000 = 364s = 00:06:04

            # 冷却期内继续发不重复自动打点
            for i in range(12):
                suite.on_dm({'uid': 200 + i, 'name': f'粉{i}', 'text': '哈哈哈'}, now=1370 + i * 0.3)
            self.assertEqual(len(suite.clips_view()['items']), 1)

            # 手动打点 + 删除
            ok, _ = suite.clip_cmd({'action': 'mark', 'label': '名场面', 'note': '极限反杀'})
            self.assertTrue(ok)
            self.assertEqual(len(suite.clips_view()['items']), 2)
            cid = suite.clips_view()['items'][0]['id']
            ok_del, _ = suite.clip_cmd({'action': 'del', 'id': cid})
            self.assertTrue(ok_del)
            self.assertEqual(len(suite.clips_view()['items']), 1)

            # 换场重置清空本场打点
            suite.on_session_reset()
            self.assertEqual(len(suite.clips_view()['items']), 0)

    def test_validation_and_static_hooks(self):
        for ok_cmd in (
            {'cmd': 'raffle_cmd', 'action': 'start', 'title': '周边', 'keyword': '参加', 'count': 3, 'min_medal': 5, 'guard_only': False},
            {'cmd': 'poll_cmd', 'action': 'start', 'title': '选歌', 'options': ['晴天', '七里香'], 'duration': 120, 'allow_change': True},
            {'cmd': 'goal_cmd', 'action': 'set', 'title': '舰长', 'metric': 'guard', 'target': 20, 'style': 'candy', 'color': '#ff88aa', 'show': True},
            {'cmd': 'clip_cmd', 'action': 'mark', 'label': '高能', 'note': '笑死'},
            {'cmd': 'clip_cmd', 'action': 'del', 'id': 'a1b2c3d4'},
        ):
            self.assertEqual(input_validation.validate_command(ok_cmd, keywords.clean_rules)['cmd'], ok_cmd['cmd'])

        for bad_cmd in (
            {'cmd': 'raffle_cmd', 'action': 'start', 'count': 99},
            {'cmd': 'poll_cmd', 'action': 'start', 'options': ['只有一条']},
            {'cmd': 'goal_cmd', 'action': 'set', 'color': 'red'},
            {'cmd': 'clip_cmd', 'action': 'config', 'auto_cooldown': 5},
            {'cmd': 'clip_cmd', 'action': 'del', 'id': '../bad'},
        ):
            with self.assertRaises(ValueError):
                input_validation.validate_command(bad_cmd, keywords.clean_rules)

        self.assertTrue(os.path.exists(os.path.join(ROOT, 'static', 'obs-goal.html')))
        self.assertTrue(os.path.exists(os.path.join(ROOT, 'static', 'app', 'interact.js')))
        with open(os.path.join(ROOT, 'static', 'index.html'), encoding='utf-8') as f:
            html = f.read()
        for tok in ('id="interactbtn"', 'id="interactbox"', 'id="ix-rf-start"', 'id="ix-pl-start"',
                    'id="ix-gl-save"', 'id="ix-cl-mark"', 'id="ix-rp-cv"', '/static/app/interact.js'):
            self.assertIn(tok, html)


if __name__ == '__main__':
    unittest.main()
