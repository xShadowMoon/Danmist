"""雾幕自己的窗口（2026-11-26）：记住窗口大小位置、第一次从 Edge 窗口搬设置过来。窗口本身要有桌面才能开，这里不开。"""
import json
import os
import tempfile
import unittest
from unittest import mock

import native_window as nw


class StateTests(unittest.TestCase):
    def test_state_roundtrip_and_limits(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(nw, 'STATE', os.path.join(d, 'w.json')), mock.patch.object(nw, 'DATA', d):
                self.assertEqual(nw.load_state(), {'width': 1400, 'height': 900, 'x': None, 'y': None})
                win = mock.Mock(width=1600, height=1000, x=40, y=30)
                nw.save_state(win)
                self.assertEqual(nw.load_state(), {'width': 1600, 'height': 1000, 'x': 40, 'y': 30})
                nw.save_state(mock.Mock(width=160, height=30, x=-32000, y=-32000))  # 最小化时关的不记
                self.assertEqual(nw.load_state()['width'], 1600)
                json.dump({'w': 100, 'h': 99999, 'x': 'a'}, open(os.path.join(d, 'w.json'), 'w'))
                self.assertEqual(nw.load_state(), {'width': 900, 'height': 4320, 'x': None, 'y': None})

    def test_carry_over_settings_from_edge_window_once(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, 'desktop-browser', 'Default', 'Local Storage', 'leveldb')
            os.makedirs(old)
            open(os.path.join(old, '000003.log'), 'w').write('x')
            open(os.path.join(old, 'LOCK'), 'w').write('')
            with mock.patch.object(nw, 'DATA', d), mock.patch.object(nw, 'STORE', os.path.join(d, 'webview')):
                nw.carry_over_storage()
                new = os.path.join(d, 'webview', 'EBWebView', 'Default', 'Local Storage', 'leveldb')
                self.assertTrue(os.path.isfile(os.path.join(new, '000003.log')))
                self.assertFalse(os.path.exists(os.path.join(new, 'LOCK')))
                open(os.path.join(old, '000003.log'), 'w').write('changed')
                nw.carry_over_storage()  # 已经有了就不再覆盖
                self.assertEqual(open(os.path.join(new, '000003.log')).read(), 'x')

    def test_parse_colorref_and_hotkeys(self):
        self.assertEqual(nw.parse_colorref('#112233'), 0x00332211)
        self.assertEqual(nw.parse_colorref('#0c131d'), 0x001D130C)
        self.assertEqual(nw.parse_colorref('#abc'), 0x00CCBBAA)
        self.assertIsNone(nw.parse_colorref(''))
        self.assertIsNone(nw.parse_colorref('not-a-color'))
        actions = [spec[3] for spec in nw.HOTKEY_SPECS]
        self.assertEqual(set(actions), {'music_next', 'tts_toggle', 'pop_toggle', 'pop_through'})

        # parse_hotkey & clean_hotkeys
        self.assertEqual(nw.parse_hotkey('alt+ctrl+p'), (0x4003, ord('P'), 'Ctrl+Alt+P'))
        self.assertEqual(nw.parse_hotkey('F9'), (0x4000, 0x78, 'F9'))
        self.assertIsNone(nw.parse_hotkey(''))
        with self.assertRaises(ValueError):
            nw.parse_hotkey('A')  # bare letter rejected
        with self.assertRaises(ValueError):
            nw.parse_hotkey('Ctrl+Alt')  # modifier only rejected
        with self.assertRaises(ValueError):
            nw.clean_hotkeys({'pop_toggle': 'Ctrl+Alt+P', 'music_next': 'ctrl+alt+p'})  # duplicate rejected

        with tempfile.TemporaryDirectory() as d:
            cfg = os.path.join(d, 'config.json')
            with open(cfg, 'w', encoding='utf-8') as f:
                json.dump({'room': 12345}, f)
            saved = nw.save_hotkeys({'pop_toggle': 'Shift+Alt+P', 'music_next': ''}, cfg)
            self.assertEqual(saved['pop_toggle'], 'Alt+Shift+P')
            self.assertEqual(saved['music_next'], '')
            self.assertEqual(nw.load_hotkeys(cfg), saved)
            with open(cfg, encoding='utf-8') as f:
                self.assertEqual(json.load(f)['room'], 12345)  # unrelated config keys preserved

        hk = nw.GlobalHotkeys(lambda a: None)
        hk.stop()  # 未启动时调用 stop 应安全无报错

    def test_snap_rect_and_pop_prefs(self):
        # 贴到另一个小窗右边 + 顶边对齐
        other = (100, 100, 400, 600)
        self.assertEqual(nw.snap_rect((510, 108, 360, 500), [other], (0, 0, 1920, 1040), threshold=16), (500, 100))
        # 贴到另一个小窗下边 + 左边对齐
        self.assertEqual(nw.snap_rect((105, 712, 400, 300), [other], (0, 0, 1920, 1040), threshold=16), (100, 700))
        # 距离超过阈值时不吸附
        self.assertEqual(nw.snap_rect((530, 130, 360, 500), [other], (0, 0, 1920, 1040), threshold=16), (530, 130))
        # 靠近屏幕工作区右/下边时吸附屏幕边
        self.assertEqual(nw.snap_rect((1550, 530, 360, 500), [], (0, 0, 1920, 1040), threshold=16), (1560, 540))
        # 窗口贴边优先于屏幕边（同距时）
        self.assertEqual(nw.snap_rect((10, 10, 300, 400), [(310, 10, 300, 400)], (0, 0, 1920, 1040), threshold=16), (10, 10))

        # 吸附联动分组：sc <-> gift <-> dm 竖向贴在一起，users 独立
        rects = {
            'sc': (1500, 100, 360, 175),
            'gift': (1500, 275, 360, 200),
            'dm': (1500, 475, 360, 400),
            'users': (900, 100, 360, 360),
        }
        self.assertTrue(nw.are_docked(rects['sc'], rects['gift']))
        self.assertFalse(nw.are_docked(rects['sc'], rects['users']))
        self.assertEqual(nw.find_docked_group('sc', rects), {'sc', 'gift', 'dm'})
        self.assertEqual(nw.find_docked_group('dm', rects), {'sc', 'gift', 'dm'})
        self.assertEqual(nw.find_docked_group('users', rects), {'users'})

        # 整组联动吸附到屏幕右边
        dx, dy = nw.snap_group_rects([rects['sc'], rects['gift'], rects['dm']], [], (0, 0, 1870, 1040), threshold=16)
        self.assertEqual((dx, dy), (10, 0))

        # 默认同宽紧凑堆叠（默认小窗为 礼物 + 弹幕）
        widths = {spec[1] for spec in nw.POP_SPECS.values()}
        self.assertEqual(widths, {360})
        self.assertEqual(nw.DEFAULT_POP_GROUP, ('gift', 'dm'))
        stacked = nw.stack_pop_rects(('sc', 'gift', 'dm'), work_area=(0, 0, 1920, 1040), bottom_inset=7)
        self.assertEqual(list(stacked.keys()), ['sc', 'gift', 'dm'])
        self.assertEqual(stacked['sc']['w'], stacked['gift']['w'])
        self.assertEqual(stacked['gift']['w'], stacked['dm']['w'])
        self.assertEqual(stacked['gift']['y'], stacked['sc']['y'] + stacked['sc']['h'] - 7)
        self.assertEqual(stacked['dm']['y'], stacked['gift']['y'] + stacked['gift']['h'] - 7)

        # 连锁合体（merge_dock_bounds）与拆分（split_dock_bounds）
        panels, dock_rect = nw.merge_dock_bounds({
            'dm': {'x': 1200, 'y': 420, 'w': 360, 'h': 400},
            'gift': {'x': 300, 'y': 120, 'w': 380, 'h': 210},
        }, work_area=(0, 0, 1920, 1040))
        self.assertEqual(panels, ['gift', 'dm'])  # 按位置/规范排序，礼物在上弹幕在下
        self.assertEqual(dock_rect['w'], 380)  # 取最宽统一宽度
        self.assertEqual(dock_rect['h'], 610)  # 400 + 210
        self.assertGreaterEqual(dock_rect['x'], 0)
        self.assertLessEqual(dock_rect['x'] + dock_rect['w'], 1920)
        self.assertLessEqual(dock_rect['y'] + dock_rect['h'], 1040)

        split = nw.split_dock_bounds(['gift', 'dm'], {'x': 1400, 'y': 100, 'w': 380, 'h': 610}, work_area=(0, 0, 1920, 1040), bottom_inset=7)
        self.assertEqual(list(split.keys()), ['gift', 'dm'])
        self.assertEqual(split['gift']['w'], 380)
        self.assertEqual(split['dm']['w'], 380)
        self.assertEqual(split['gift']['x'], 1400)
        self.assertEqual(split['dm']['x'], 1400)
        self.assertEqual(split['dm']['y'], split['gift']['y'] + split['gift']['h'] - 7)

        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'popouts.json')
            self.assertEqual(nw.load_pop_prefs(p), {'link': True, 'snap': True, 'opacity': 0.92, 'rects': {}})
            nw.save_pop_prefs({
                'link': False,
                'opacity': 0.85,
                'rects': {'dm': {'x': 120, 'y': 80, 'w': 360, 'h': 400}, 'dock': {'x': 120, 'y': 60, 'w': 360, 'h': 610}},
            }, p)
            loaded = nw.load_pop_prefs(p)
            self.assertFalse(loaded['link'])
            self.assertFalse(loaded['snap'])
            self.assertEqual(loaded['opacity'], 0.85)
            self.assertEqual(loaded['rects']['dm'], {'x': 120, 'y': 80, 'w': 360, 'h': 400})
            self.assertEqual(loaded['rects']['dock']['h'], 610)
            # 旧版（v1/v2）升级到 v3 时自动重置 rects（保留 link/opacity）
            with open(p, 'w', encoding='utf-8') as f:
                json.dump({'v': 2, 'snap': False, 'opacity': 0.8, 'rects': {'dm': {'x': 10, 'y': 10, 'w': 400, 'h': 640}}}, f)
            migrated = nw.load_pop_prefs(p)
            self.assertEqual(migrated, {'link': False, 'snap': False, 'opacity': 0.8, 'rects': {}})


if __name__ == '__main__':
    unittest.main()
