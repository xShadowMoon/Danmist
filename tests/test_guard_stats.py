import csv
import datetime
import io
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src', 'danmist'))
sys.path.insert(0, os.path.join(ROOT, 'third_party', 'blivedm'))

import guard_stats
import input_validation as validation


def _bj_ts(y, m, d, hh=12, mm=0, ss=0):
    return int(datetime.datetime(y, m, d, hh, mm, ss, tzinfo=guard_stats.BJ).timestamp())


class DummyHistory:
    def __init__(self, rows):
        self._rows = rows

    def list(self):
        return [{'id': sid} for sid in self._rows]

    def get(self, sid):
        return self._rows.get(sid)


class GuardStatsTests(unittest.TestCase):
    def test_level_and_months_normalization(self):
        self.assertEqual(guard_stats.normalize_level(1), (1, '总督'))
        self.assertEqual(guard_stats.normalize_level(2), (2, '提督'))
        self.assertEqual(guard_stats.normalize_level(3), (3, '舰长'))
        self.assertEqual(guard_stats.normalize_level(None, '提督'), (2, '提督'))
        self.assertEqual(guard_stats.normalize_level(99, ''), (3, '舰长'))
        self.assertEqual(guard_stats.normalize_months(None, '月'), 1)
        self.assertEqual(guard_stats.normalize_months(0, '月'), 1)
        self.assertEqual(guard_stats.normalize_months(3, '月'), 3)
        self.assertEqual(guard_stats.normalize_months(1, '年'), 12)

    def test_beijing_timezone_boundary(self):
        # 2026-09-30 16:30:00 UTC == 2026-10-01 00:30:00 Beijing time (UTC+8)
        ts = int(datetime.datetime(2026, 9, 30, 16, 30, 0, tzinfo=datetime.timezone.utc).timestamp())
        ev = guard_stats.normalize_guard_event({'uid': 1001, 'name': '小雾粉', 'level': 3, 'num': 1, 't': ts})
        self.assertEqual(ev['paid_at'], '2026-10-01 00:30:00')
        self.assertEqual(ev['month'], '2026-10')
        self.assertEqual(ev['uid'], '1001')
        self.assertEqual(ev['guard_level'], '舰长')

    def test_collect_and_deduplicate_across_sources(self):
        t1 = _bj_ts(2026, 10, 5, 20, 15, 30)
        t2 = _bj_ts(2026, 10, 18, 21, 0, 0)
        dup_event = {'id': 'ev-1', 'uid': 20566386, 'name': 'SulkyBaby', 'level': 3, 'num': 1, 'unit': '月', 't': t1, 'source': '下播'}
        # 同一事件既在历史里，也在下播文件里，也在当前 state 里，还多了一条无 id 但四元组完全相同的重复写入
        history = DummyHistory({
            's1': {'guards': [dict(dup_event)]},
            's2': {'guards': [dict(dup_event, op='续费'), {'uid': 20566386, 'name': 'SulkyBaby', 'level': 3, 'num': 1, 't': t1}]},
        })
        state = SimpleNamespace(
            room_id=373317,
            guards=[
                dict(dup_event),
                {'id': 'ev-2', 'uid': 68122590, 'name': 'Solicitous', 'level': 2, 'num': 2, 'unit': '月', 't': t2, 'op': '开通'},
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            off_dir = os.path.join(tmp, 'offline', '373317')
            os.makedirs(off_dir)
            with open(os.path.join(off_dir, 'off1.json'), 'w', encoding='utf-8') as f:
                json.dump({'guards': [dict(dup_event)]}, f)
            events = guard_stats.collect_guard_events(state, history, tmp)
        self.assertEqual(len(events), 2)
        by_uid = {e['uid']: e for e in events}
        self.assertEqual(by_uid['20566386']['op'], '续费')
        self.assertEqual(by_uid['68122590']['guard_level'], '提督')
        self.assertEqual(by_uid['68122590']['months'], 2)

    def test_streak_and_monthly_aggregation(self):
        raw = [
            # UID 100: 2026-08(1m), 2026-09(1m), 2026-10(1m 舰长 + 1m 提督) -> 10月2个月(最高提督), 历史累计4月, 连续4月(8,9,10,11), 10月算续费
            {'uid': 100, 'name': '旧昵称', 'level': 3, 'num': 1, 't': _bj_ts(2026, 8, 2, 10, 0, 0), 'op': '开通'},
            {'uid': 100, 'name': '旧昵称', 'level': 3, 'num': 1, 't': _bj_ts(2026, 9, 2, 10, 0, 0), 'op': '续费'},
            {'uid': 100, 'name': '新昵称A', 'level': 3, 'num': 1, 't': _bj_ts(2026, 10, 1, 20, 0, 0), 'op': '续费'},
            {'uid': 100, 'name': '新昵称A', 'level': 2, 'num': 1, 't': _bj_ts(2026, 10, 15, 22, 0, 0), 'op': '续费'},
            # UID 200: 2026-10 首开总督 3 个月 -> 覆盖 10,11,12 连续3月，首开
            {'uid': 200, 'name': '老板B', 'level': 1, 'num': 3, 't': _bj_ts(2026, 10, 10, 19, 30, 0), 'op': '开通',
             'phone': '13800138000', 'address': '北京市某区', 'email': 'secret@example.com'},
            # UID 300: 仅 2026-10 有一条 op=续费（系统上线前就是老舰长） -> 算续费
            {'uid': 300, 'name': '老舰长C', 'level': 3, 'num': 1, 't': _bj_ts(2026, 10, 20, 18, 0, 0), 'op': '续费'},
        ]
        events = guard_stats.deduplicate_events(raw)
        stats = guard_stats.build_guard_stats(events, month='2026-10', now=_bj_ts(2026, 10, 25))

        self.assertEqual(stats['month'], '2026-10')
        self.assertEqual(stats['summary']['total_users'], 3)
        self.assertEqual(stats['summary']['levels'], {'总督': 1, '提督': 1, '舰长': 1})
        self.assertEqual(stats['summary']['total_months'], 6)  # 2 + 3 + 1
        self.assertEqual(stats['summary']['new_users'], 1)     # UID 200
        self.assertEqual(stats['summary']['renew_users'], 2)   # UID 100, 300
        self.assertEqual(stats['summary']['total_events'], 4)

        by_uid = {u['uid']: u for u in stats['items']}
        self.assertEqual(by_uid['100']['username'], '新昵称A')
        self.assertEqual(by_uid['100']['guard_level'], '提督')
        self.assertEqual(by_uid['100']['month_months'], 2)
        self.assertEqual(by_uid['100']['total_months'], 4)
        self.assertEqual(by_uid['100']['max_streak_months'], 4)
        self.assertEqual(len(by_uid['100']['records']), 2)
        self.assertEqual(by_uid['200']['max_streak_months'], 3)

        # 严格隐私边界：返回结果中绝对不包含 phone / address / email
        serialized = json.dumps(stats, ensure_ascii=False)
        for secret in ('13800138000', '北京市某区', 'secret@example.com', 'phone', 'address', 'email'):
            self.assertNotIn(secret, serialized)

        # 搜索过滤（按 UID 与昵称）
        q_uid = guard_stats.build_guard_stats(events, month='2026-10', query='200', now=_bj_ts(2026, 10, 25))
        self.assertEqual([u['uid'] for u in q_uid['items']], ['200'])
        q_name = guard_stats.build_guard_stats(events, month='all', query='老舰长', now=_bj_ts(2026, 10, 25))
        self.assertEqual([u['uid'] for u in q_name['items']], ['300'])

    def test_cross_year_and_gap_streak(self):
        raw = [
            {'uid': 9, 'name': 'A', 'level': 3, 'num': 1, 't': _bj_ts(2025, 11, 5)},
            {'uid': 9, 'name': 'A', 'level': 3, 'num': 1, 't': _bj_ts(2025, 12, 5)},
            {'uid': 9, 'name': 'A', 'level': 3, 'num': 1, 't': _bj_ts(2026, 1, 5)},
            # 断档 2 月
            {'uid': 9, 'name': 'A', 'level': 3, 'num': 1, 't': _bj_ts(2026, 3, 5)},
            {'uid': 9, 'name': 'A', 'level': 3, 'num': 1, 't': _bj_ts(2026, 4, 5)},
        ]
        events = guard_stats.deduplicate_events(raw)
        self.assertEqual(guard_stats.calc_max_streak_months(events), 3)

    def test_csv_export_bom_header_and_dedup(self):
        t1 = _bj_ts(2026, 10, 12, 23, 59, 59)
        t2 = _bj_ts(2026, 10, 13, 0, 0, 1)
        events = guard_stats.deduplicate_events([
            {'uid': 3493123456789012, 'name': '小雾,粉丝', 'level': 3, 'num': 1, 't': t1},
            {'uid': 3493123456789012, 'name': '小雾,粉丝', 'level': 3, 'num': 1, 't': t1},  # 重复
            {'uid': 888, 'name': '提督大人', 'level': 2, 'num': 2, 't': t2},
            {'uid': 999, 'name': '九月舰长', 'level': 1, 'num': 1, 't': _bj_ts(2026, 9, 30, 20, 0, 0)},
        ])
        raw_bytes = guard_stats.build_guards_csv(events, month='2026-10')
        # 必须为 UTF-8 with BOM
        self.assertTrue(raw_bytes.startswith(b'\xef\xbb\xbf'))
        text = raw_bytes.decode('utf-8-sig')
        rows = list(csv.reader(io.StringIO(text)))
        self.assertEqual(rows[0], ['uid', 'username', 'guard_level', 'months', 'paid_at', 'month'])
        self.assertEqual(len(rows), 3)  # header + 2 rows in 2026-10
        self.assertEqual(rows[1], ['888', '提督大人', '提督', '2', '2026-10-13 00:00:01', '2026-10'])
        self.assertEqual(rows[2], ['3493123456789012', '小雾,粉丝', '舰长', '1', '2026-10-12 23:59:59', '2026-10'])

        self.assertEqual(guard_stats.csv_filename('2026-10'), 'guards_2026-10.csv')
        self.assertEqual(guard_stats.csv_filename('all'), 'guards_all.csv')

    def test_accompany_days_calibration_from_guardlist_and_event(self):
        # 模拟 2026-12-01（北京时间），系统刚从 11 月中旬开始记录后台数据
        now_ts = _bj_ts(2026, 12, 1, 17, 0, 0)
        events = guard_stats.deduplicate_events([
            # 1) 老舰长（事件未记录 op/days），但 guardlist 有实时陪伴 134 天 -> 11-18 当天陪伴 121 天 -> 续费、累计约 5 月
            {'uid': 37695450, 'name': '飞彩桑Ya', 'level': 3, 'num': 1, 't': _bj_ts(2026, 11, 18, 12, 31, 33)},
            # 2) 曾断舰重开（B 站文案写「开通」，但事件带 days=91） -> 应判为续费、累计约 4 月
            {'uid': 62516028, 'name': 'T天M才D', 'level': 3, 'num': 1, 't': _bj_ts(2026, 11, 28, 14, 35, 56), 'op': '开通', 'days': 91},
            # 3) 真正首开（days=1，实时陪伴 2 天） -> 首开、累计精确 1 月
            {'uid': 68122590, 'name': 'Solicitous', 'level': 3, 'num': 1, 't': _bj_ts(2026, 11, 30, 14, 35, 59), 'op': '开通', 'days': 1},
            # 4) 真正从第 1 天开始被本系统完整记录了 2 个月 -> 不重复累加（earliest_days=1 -> prior=0 -> total=2）
            {'uid': 90001, 'name': '全程记录', 'level': 3, 'num': 1, 't': _bj_ts(2026, 10, 15, 20, 0, 0), 'op': '开通', 'days': 1},
            {'uid': 90001, 'name': '全程记录', 'level': 3, 'num': 1, 't': _bj_ts(2026, 11, 15, 20, 0, 0), 'op': '续费', 'days': 32},
        ])
        guardlist = [
            {'uid': 37695450, 'days': 134},
            {'uid': 62516028, 'days': 94},
            {'uid': 68122590, 'days': 2},
            {'uid': 90001, 'days': 48},
        ]
        stats = guard_stats.build_guard_stats(events, month='2026-11', now=now_ts, guardlist=guardlist)
        by_uid = {u['uid']: u for u in stats['items']}

        self.assertEqual(stats['summary']['new_users'], 1)
        self.assertEqual(stats['summary']['renew_users'], 3)

        self.assertFalse(by_uid['37695450']['is_new'])
        self.assertEqual(by_uid['37695450']['accompany_days'], 134)
        self.assertEqual(by_uid['37695450']['prior_months'], 4)
        self.assertEqual(by_uid['37695450']['total_months'], 5)
        self.assertTrue(by_uid['37695450']['total_months_est'])
        self.assertEqual(by_uid['37695450']['records'][0]['days'], 121)
        self.assertTrue(by_uid['37695450']['records'][0]['days_est'])

        self.assertFalse(by_uid['62516028']['is_new'])
        self.assertEqual(by_uid['62516028']['accompany_days'], 94)
        self.assertEqual(by_uid['62516028']['prior_months'], 3)
        self.assertEqual(by_uid['62516028']['total_months'], 4)
        self.assertTrue(by_uid['62516028']['total_months_est'])

        self.assertTrue(by_uid['68122590']['is_new'])
        self.assertEqual(by_uid['68122590']['accompany_days'], 2)
        self.assertEqual(by_uid['68122590']['prior_months'], 0)
        self.assertEqual(by_uid['68122590']['total_months'], 1)
        self.assertFalse(by_uid['68122590']['total_months_est'])

        self.assertFalse(by_uid['90001']['is_new'])
        self.assertEqual(by_uid['90001']['prior_months'], 0)
        self.assertEqual(by_uid['90001']['total_months'], 2)
        self.assertFalse(by_uid['90001']['total_months_est'])

    def test_http_input_validation(self):
        self.assertEqual(validation.validate_http('guards_stats', {'month': '2026-10', 'q': '小雾'}, {}), {'month': '2026-10', 'q': '小雾'})
        self.assertEqual(validation.validate_http('guards_stats', {'month': 'all'}, {}), {'month': 'all', 'q': ''})
        self.assertEqual(validation.validate_http('guards_stats', {}, {}), {'month': '', 'q': ''})
        with self.assertRaises(validation.InputError):
            validation.validate_http('guards_stats', {'month': '2026-13'}, {})
        with self.assertRaises(validation.InputError):
            validation.validate_http('guards_stats', {'month': '../etc'}, {})


if __name__ == '__main__':
    unittest.main()
