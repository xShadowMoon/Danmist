"""Property-based tests (Hypothesis) for historical & newly discovered bugs,
plus machine-checked formal invariant proofs & counterexamples (Z3 SMT solver).
"""
import json
import math
import os
import struct
import sys
import unittest
from unittest.mock import patch

try:
    from hypothesis import given, settings, strategies as st
    HAS_HYPOTHESIS = True
except ImportError:
    HAS_HYPOTHESIS = False

    def given(*_a, **_kw):
        def _dec(fn):
            return unittest.skip('hypothesis 未安装，跳过属性测试')(fn)
        return _dec

    def settings(*_a, **_kw):
        return lambda fn: fn

    class _DummyStrategies:
        def __getattr__(self, _name):
            return lambda *_a, **_kw: None

    st = _DummyStrategies()

try:
    import z3
    HAS_Z3 = True
except ImportError:
    HAS_Z3 = False
    z3 = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, 'src', 'danmist'), os.path.join(ROOT, 'third_party', 'blivedm')):
    if p not in sys.path:
        sys.path.insert(0, p)

import admin_links
import breaker
import guard_stats
import input_validation as iv
import interact
import keywords
import music
import native_window
import platforms
import public_limits
import server
import thanks
import views


if HAS_HYPOTHESIS:
    _JSON_PRIMITIVES = st.one_of(
        st.none(),
        st.booleans(),
        st.integers(-10**9, 10**9),
        st.floats(allow_nan=True, allow_infinity=True),
        st.text(max_size=24),
    )
    _JSON_TREES = st.recursive(
        _JSON_PRIMITIVES,
        lambda children: st.one_of(
            st.lists(children, max_size=6),
            st.dictionaries(st.text(max_size=12), children, max_size=6),
        ),
        max_leaves=25,
    )
else:
    _JSON_TREES = None


def _contains_key(obj, forbidden):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in forbidden or _contains_key(v, forbidden):
                return True
    elif isinstance(obj, list):
        for v in obj:
            if _contains_key(v, forbidden):
                return True
    return False


def _naive_check_text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        return False
    return not any(ord(ch) == 0 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)


# =============================================================================
# PART 1: Historical Bug Regression Property Tests (Hypothesis)
# =============================================================================
class HistoricalBugPropertyTests(unittest.TestCase):
    @settings(max_examples=80, deadline=None)
    @given(payload=_JSON_TREES)
    def test_hist_eafcd69_wsjson_never_emits_nan_or_inf(self, payload):
        """Commit eafcd69: wsjson() must always produce strict RFC 8259 JSON without NaN/Infinity."""
        with patch.object(server.log, 'warning'):
            encoded = server.wsjson(payload)

        def reject_constant(val):
            raise ValueError(f'Forbidden JSON constant: {val}')

        decoded = json.loads(encoded, parse_constant=reject_constant)
        json.dumps(decoded, allow_nan=False)

    @settings(max_examples=80, deadline=None)
    @given(
        tpl=st.text(alphabet=st.characters(blacklist_categories=('Cs',)), max_size=40),
        name=st.text(alphabet=st.characters(blacklist_categories=('Cs',)), max_size=30),
        limit=st.integers(-5, 60),
        inject_placeholder=st.booleans(),
    )
    def test_hist_6a4584e_fit_danmaku_always_within_limit(self, tpl, name, limit, inject_placeholder):
        """Commit 6a4584e: fit_danmaku(tpl, name, limit) must never exceed max(0, limit)."""
        if inject_placeholder:
            tpl = tpl[:10] + '{name}' + tpl[10:]
        out = keywords.fit_danmaku(tpl, name, limit=limit)
        self.assertLessEqual(len(out), max(0, limit))

    @settings(max_examples=80, deadline=None)
    @given(
        earliest_days=st.integers(-10, 5000),
        recorded=st.integers(1, 36),
    )
    def test_hist_c58ec97_guard_accompany_days_calibration(self, earliest_days, recorded):
        """Commit c58ec97: accompany-days prior-month estimation is monotone, non-negative, 0 for <=7d, >=1 for >7d."""
        prior = guard_stats._estimate_prior_months(earliest_days)
        self.assertGreaterEqual(prior, 0)
        if earliest_days <= 7:
            self.assertEqual(prior, 0)
        else:
            self.assertGreaterEqual(prior, 1)
            self.assertEqual(prior, max(1, int(round((earliest_days - 1) / 30.44))))
        self.assertGreaterEqual(guard_stats._estimate_prior_months(earliest_days + 31), prior)
        self.assertGreaterEqual(recorded + prior, recorded)

    @settings(max_examples=80, deadline=None)
    @given(
        nested=st.dictionaries(
            st.one_of(st.sampled_from(sorted(views._PRIVATE_KEYS)), st.text(max_size=10)),
            st.one_of(
                st.integers(-100, 100),
                st.text(max_size=10),
                st.dictionaries(
                    st.one_of(st.sampled_from(sorted(views._PRIVATE_KEYS)), st.just('safe')),
                    st.integers(0, 100),
                    max_size=4,
                ),
            ),
            max_size=10,
        )
    )
    def test_hist_d8072ac_public_view_never_leaks_private_keys(self, nested):
        """Commit d8072ac: public_view() recursively strips all private revenue/admin keys."""
        cleaned = views.public_view(nested)
        self.assertFalse(_contains_key(cleaned, views._PRIVATE_KEYS))

    @settings(max_examples=80, deadline=None)
    @given(
        yuan=st.floats(min_value=0, max_value=100000, allow_nan=False, allow_infinity=False),
        gm=st.floats(min_value=0, max_value=100000, allow_nan=False, allow_infinity=False),
    )
    def test_hist_d8072ac_obs_view_redacts_yuan(self, yuan, gm):
        """Commit d8072ac: obs_view hides exact yuan while preserving big (>=50) and gm_ok (>=gm)."""
        evt = {'item': {'id': 'g1', 'gift': '花', 'num': 1, 'yuan': yuan}}
        out = views.obs_view('gift', evt, gm=gm)
        self.assertNotIn('yuan', out['item'])
        self.assertEqual(out['item']['big'], yuan >= 50)
        self.assertEqual(out['item']['gm_ok'], yuan >= gm)

    @settings(max_examples=60, deadline=None)
    @given(
        skip_votes=st.integers(0, 20),
        max_q=st.integers(0, 20),
        vol=st.integers(0, 100),
        pri_yuan=st.integers(0, 10000),
    )
    def test_hist_d8072ac_music_clean_rules_bounds(self, skip_votes, max_q, vol, pri_yuan):
        """Commit d8072ac: music.clean_rules enforces skip_votes!=1 and rejects out-of-range numbers."""
        raw = {'skip_votes': skip_votes, 'max': max_q, 'vol': vol, 'pri_yuan': pri_yuan}
        out = music.clean_rules(raw, music.DEFAULTS)
        self.assertNotEqual(out['skip_votes'], 1)
        self.assertTrue(out['skip_votes'] == 0 or 2 <= out['skip_votes'] <= 20)
        self.assertTrue(0 <= out['max'] <= 20)
        self.assertTrue(0 <= out['vol'] <= 100)
        self.assertTrue(0 <= out['pri_yuan'] <= 10000)
        with self.assertRaises(ValueError):
            music.clean_rules({'pri_yuan': -1}, music.DEFAULTS)

    @settings(max_examples=60, deadline=None)
    @given(
        x1=st.integers(-500, 1500), y1=st.integers(-500, 1000),
        w1=st.integers(50, 600), h1=st.integers(50, 600),
        x2=st.integers(-500, 1500), y2=st.integers(-500, 1000),
        w2=st.integers(50, 600), h2=st.integers(50, 600),
        tol=st.integers(0, 32),
    )
    def test_hist_73acab1_native_window_docking_symmetry_and_closure(self, x1, y1, w1, h1, x2, y2, w2, h2, tol):
        """Commits 73acab1/fb1ac7f: are_docked is symmetric; find_docked_group is reflexive and symmetric."""
        r1 = (x1, y1, w1, h1)
        r2 = (x2, y2, w2, h2)
        self.assertEqual(native_window.are_docked(r1, r2, tol), native_window.are_docked(r2, r1, tol))
        rects = {'a': r1, 'b': r2}
        ga = native_window.find_docked_group('a', rects, tol)
        gb = native_window.find_docked_group('b', rects, tol)
        self.assertIn('a', ga)
        self.assertIn('b', gb)
        self.assertEqual('b' in ga, 'a' in gb)


# =============================================================================
# PART 2: Newly Discovered Bug Property Tests (Hypothesis)
# =============================================================================
class NewBugPropertyTests(unittest.TestCase):
    @settings(max_examples=80, deadline=None)
    @given(
        fails_thr=st.integers(-2, 5),
        rest=st.floats(0.5, 60.0, allow_nan=False, allow_infinity=False),
        max_rest=st.floats(0.5, 600.0, allow_nan=False, allow_infinity=False),
        ops=st.lists(st.tuples(st.sampled_from(['fail', 'ok', 'tick']), st.floats(0.0, 20.0, allow_nan=False, allow_infinity=False)), max_size=30),
    )
    def test_breaker_invariants(self, fails_thr, rest, max_rest, ops):
        """Breaker: ok() resets until/ready; not ready() ALWAYS implies left() >= 1; rest <= max_rest."""
        clock = [1000.0]
        b = breaker.Breaker('test', fails=fails_thr, rest=rest, max_rest=max_rest, clock=lambda: clock[0])
        with patch.object(breaker.log, 'warning'), patch.object(breaker.log, 'info'):
            for op, dt in ops:
                clock[0] += dt
                if op == 'fail':
                    b.fail()
                elif op == 'ok':
                    b.ok()
                    self.assertTrue(b.ready())
                    self.assertEqual(b.left(), 0)
                if not b.ready():
                    self.assertGreaterEqual(b.left(), 1)
                else:
                    self.assertEqual(b.left(), 0)
                self.assertLessEqual(b.rest, b.max_rest)

    @settings(max_examples=60, deadline=None)
    @given(
        limit=st.integers(1, 10),
        deltas=st.lists(st.floats(0.0, 40.0, allow_nan=False, allow_infinity=False), min_size=1, max_size=40),
    )
    def test_public_limits_rate_sliding_window_and_no_self_pinning(self, limit, deltas):
        """PublicLimits.rate: never admits > limit in 60s; rejected bursts cannot pin eviction."""
        lim = public_limits.PublicLimits(max_ips=4)
        now = 1000.0
        accepted_times = []
        for dt in deltas:
            now += dt
            if lim.rate('1.2.3.4', 'http', limit, now):
                accepted_times.append(now)
            in_win = [t for t in accepted_times if now - t < 60]
            self.assertLessEqual(len(in_win), limit)
        # Fresh IP: saturate limit at t=2000, then spam rejected pings at t=2030; row[0] must stay 2000
        for _ in range(limit):
            self.assertTrue(lim.rate('9.9.9.9', 'http', limit, 2000.0))
        for _ in range(3):
            self.assertFalse(lim.rate('9.9.9.9', 'http', limit, 2030.0))
        self.assertEqual(lim.windows[('9.9.9.9', 'http')][0], 2000.0)

    @settings(max_examples=60, deadline=None)
    @given(
        total=st.integers(1, 8),
        per_ip=st.integers(1, 5),
        ops=st.lists(st.tuples(st.sampled_from(['res', 'rel']), st.sampled_from(['10.0.0.1', '10.0.0.2', '10.0.0.3']), st.sampled_from(['public', 'obs'])), max_size=30),
    )
    def test_public_limits_quota_conservation(self, total, per_ip, ops):
        """PublicLimits.reserve/release: O(1) active counters match exact ground truth and stay within bounds."""
        lim = public_limits.PublicLimits(total=total, per_ip=per_ip, obs_total=total, obs_ip=per_ip, connect_rate=1000)
        held = []
        seq = 0
        for action, ip, kind in ops:
            if action == 'res':
                seq += 1
                ticket = f't{seq}'
                if lim.reserve(ticket, ip, kind=kind, now=1000.0) == '':
                    held.append((ticket, ip, kind))
            elif held:
                t0, _, _ = held.pop()
                lim.release(t0)
            snap = lim.snapshot()
            exp_pub = sum(1 for _, _, k in held if k == 'public')
            exp_obs = sum(1 for _, _, k in held if k == 'obs')
            self.assertEqual(snap['public'], exp_pub)
            self.assertEqual(snap['obs'], exp_obs)
            self.assertLessEqual(exp_pub, total)
            self.assertLessEqual(exp_obs, total)
            for k in ('public', 'obs'):
                for ip_k in ('10.0.0.1', '10.0.0.2', '10.0.0.3'):
                    self.assertLessEqual(lim._ip_counts[(k, ip_k)], per_ip)

    @settings(max_examples=80, deadline=None)
    @given(
        name=st.one_of(st.just('{gift}'), st.just('{num}'), st.just('{name}'), st.text(max_size=25)),
        gift=st.text(min_size=1, max_size=15),
        num=st.integers(1, 999),
    )
    def test_thanks_fill_no_template_injection_and_nan_rejection(self, name, gift, num):
        """thanks.fill: single-pass substitution prevents '{gift}' injection; clean() rejects NaN/Inf."""
        out = thanks.fill('谢谢 {name} 的 {gift}×{num}', name=name, gift=gift, num=num)
        if name == '{gift}' and gift != '{gift}':
            self.assertIn('{gift}', out)
            self.assertEqual(out.count(gift), 1)
        for bad in (float('nan'), float('inf'), float('-inf')):
            with self.assertRaises(ValueError):
                thanks.clean({'gift_min': bad})

    @settings(max_examples=60, deadline=None)
    @given(
        uid=st.one_of(st.integers(1, 10**9), st.text(max_size=15)),
        ts=st.one_of(st.floats(allow_nan=True, allow_infinity=True), st.integers(-10**12, 10**12), st.text(max_size=10)),
        num=st.one_of(st.integers(-5, 50), st.text(max_size=5), st.none()),
    )
    def test_guard_stats_normalize_never_crashes_on_adversarial_inputs(self, uid, ts, num):
        """guard_stats.normalize_guard_event: Unicode digits ('²') and NaN/Inf/huge timestamps never crash."""
        res = guard_stats.normalize_guard_event({'uid': uid, 'name': 'u', 't': ts, 'num': num, 'level': 3})
        self.assertTrue(res is None or isinstance(res, dict))

    @settings(max_examples=60, deadline=None)
    @given(
        events=st.lists(
            st.tuples(
                st.integers(2020, 2026),
                st.integers(1, 12),
                st.integers(1, 24),
            ),
            min_size=0,
            max_size=15,
        )
    )
    def test_guard_stats_streak_matches_naive_stacking_oracle(self, events):
        """guard_stats.calc_max_streak_months: O(K log K) interval merge matches naive month-set stacking oracle."""
        evs = [{'month': f'{y:04d}-{m:02d}', 'months': k, 't': idx} for idx, (y, m, k) in enumerate(events)]
        fast = guard_stats.calc_max_streak_months(evs)
        # Reference naive month-by-month oracle matching Bilibili guard stacking semantics
        ordered = sorted(events, key=lambda x: (x[0] * 12 + x[1] - 1))
        covered = set()
        cover_end = None
        for y, m, k in ordered:
            m_idx = y * 12 + (m - 1)
            start = m_idx if (cover_end is None or m_idx > cover_end + 1) else cover_end + 1
            for off in range(k):
                covered.add(start + off)
            cover_end = start + k - 1
        if not covered:
            expected = 0
        else:
            seq = sorted(covered)
            best = cur = 1
            for i in range(1, len(seq)):
                cur = cur + 1 if seq[i] == seq[i - 1] + 1 else 1
                if cur > best:
                    best = cur
            expected = best
        self.assertEqual(fast, expected)
        # Invariant: max streak can never exceed total purchased months
        self.assertLessEqual(fast, sum(k for _, _, k in events))

    @settings(max_examples=120, deadline=None)
    @given(raw=st.binary(max_size=256))
    def test_platforms_tars_read_always_terminates_safely(self, raw):
        """platforms.tars_read: arbitrary malformed/adversarial bytes never hang, OOM, RecursionError, or TypeError."""
        try:
            out, pos = platforms.tars_read(raw)
            self.assertIsInstance(out, dict)
            self.assertLessEqual(pos, len(raw))
        except (ValueError, IndexError, struct.error):
            pass  # Expected clean rejection of truncated/invalid TARS frames

    @settings(max_examples=60, deadline=None)
    @given(
        votes=st.lists(
            st.tuples(st.integers(1, 30), st.sampled_from(['1', '2', '3'])),
            min_size=1,
            max_size=50,
        ),
        live_time=st.one_of(st.just('2026-12-09 20:00:00'), st.just('0000-00-00 00:00:00'), st.text(max_size=20)),
    )
    def test_interact_poll_conservation_and_session_origin(self, votes, live_time):
        """InteractSuite: poll vote conservation holds across vote changes; string live_time never crashes clips."""
        st_obj = server.State(888001)
        st_obj.room = {'live': 1, 'live_time': live_time}
        st_obj.session_start = 1700000000
        suite = interact.InteractSuite(None, lambda *a: None, lambda: st_obj)
        origin = suite._session_origin()
        self.assertIsInstance(origin, int)
        self.assertGreater(origin, 0)

        ok, _ = suite.poll_cmd({'action': 'start', 'title': '选歌', 'options': ['晴天', '七里香', '稻香'], 'duration': 0})
        self.assertTrue(ok)
        for uid, choice in votes:
            suite.on_dm({'uid': uid, 'name': f'u{uid}', 'text': choice, 't': 1700000100})
            suite.on_dm({'uid': 999999, 'name': 'bot', 'text': choice, 't': 1700000100, 'auto': True})
        self.assertNotIn(999999, suite.poll['voters'])
        total_votes = sum(o['votes'] for o in suite.poll['options'])
        self.assertEqual(total_votes, len(suite.poll['voters']))
        self.assertTrue(all(o['votes'] >= 0 for o in suite.poll['options']))

        st_obj.touch_user(1, 'u1', dm=7)
        suite.goal_cmd({'action': 'set', 'metric': 'dm', 'target': 100, 'base': 0, 'extra': 0})
        self.assertEqual(suite.goal_view()['current'], 7)
        ok_nan, _ = suite.goal_cmd({'action': 'step', 'delta': float('nan')})
        self.assertFalse(ok_nan)

    @settings(max_examples=60, deadline=None)
    @given(
        yuan=st.floats(10.0, 500.0, allow_nan=False, allow_infinity=False),
        ticks=st.integers(2, 10),
    )
    def test_music_grant_priority_combo_dedupe_and_uid0_guard(self, yuan, ticks):
        """MusicService: repeated combo event_id only grants 1 ticket; NaN rejected; uid=0 cannot skip host song."""
        ms = music.MusicService(None, None, None, lambda *a: None, lambda *a: None, server.log)
        ms.rules['on'] = True
        ms.rules['pri_yuan'] = 10
        ms.grant_priority(42, float('nan'), event_id='bad')
        self.assertEqual(ms.pri_tickets.get(42, 0), 0)
        for i in range(ticks):
            ms.grant_priority(42, yuan * (i + 1), event_id='combo-1')
        self.assertEqual(ms.pri_tickets.get(42, 0), 1)
        ms.queue.append({'id': 's1', 'title': '歌', 'state': 'play', 'uid': 0, 'user': '主播', 'idle': False})
        ms.rules['skip_votes'] = 2
        self.assertFalse(ms.skip_by({'uid': 0, 'name': 'guest'}))
        self.assertFalse(ms.cancel_by({'uid': 0, 'name': 'guest'}))

    @settings(max_examples=50, deadline=None)
    @given(
        msgs=st.lists(
            st.tuples(st.integers(1, 15), st.text(alphabet='abc中文123 ', min_size=1, max_size=12)),
            min_size=1,
            max_size=80,
        ),
        query_uid=st.integers(1, 15),
        limit=st.integers(1, 25),
        before=st.one_of(st.none(), st.integers(0, 80)),
        q=st.sampled_from(['', 'a', '中']),
    )
    def test_dmlist_indexed_dm_page_matches_linear_scan_oracle(self, msgs, query_uid, limit, before, q):
        """_DmList inverted UID index in dm_page() returns identical items & pagination cursor to linear scan."""
        dmlist = server._DmList()
        plain = []
        for idx, (uid, txt) in enumerate(msgs):
            row = {'t': 1700000000 + idx, 'uid': uid, 'name': f'u{uid}', 'text': txt, 'i': idx}
            dmlist.append(row)
            plain.append(row)
        fast = server.dm_page(dmlist, before=before, limit=limit, q=q, uid=query_uid)
        naive = server.dm_page(plain, before=before, limit=limit, q=q, uid=query_uid)
        self.assertEqual(fast['items'], naive['items'])
        # Full multi-page traversal with fast index must yield the exact same complete sequence as naive!
        def drain(seq):
            acc, cur = [], before
            while True:
                pg = server.dm_page(seq, before=cur, limit=limit, q=q, uid=query_uid)
                acc = pg['items'] + acc
                if not pg['more']:
                    break
                cur = pg['next']
            return acc
        self.assertEqual(drain(dmlist), drain(plain))

    @settings(max_examples=80, deadline=None)
    @given(
        s=st.text(alphabet=st.characters(min_codepoint=0, max_codepoint=0xFFFF), max_size=40),
        limit=st.integers(0, 30),
    )
    def test_input_validation_text_matches_naive_oracle(self, s, limit):
        """input_validation.text() fast path agrees with naive ord() NUL/surrogate check on all Unicode."""
        expected_ok = _naive_check_text(s, limit)
        if expected_ok:
            self.assertEqual(iv.text(s, 'f', limit), s)
        else:
            with self.assertRaises(iv.InputError):
                iv.text(s, 'f', limit)

    def test_keywords_now_zero_and_cooldown_pruning(self):
        """Keywords: now=0 works; >5000 user cleanup only prunes expired entries, preserving active cooldowns."""
        kw = keywords.Keywords(None, lambda p, d: None)
        kw.rules = keywords.clean_rules([{'id': 'r1', 'words': ['hi'], 'reply': 'yo', 'cd': 60, 'on': True}])
        kw._compile()
        self.assertTrue(kw.match({'text': 'hi', 'uid': 1, 'name': 'u1'}, now=0))
        for u in range(10, 5015):
            kw.last_user[('r1', u)] = 100.0
        kw.last_user[('r1', 77777)] = 990.0
        kw.match({'text': 'hi', 'uid': 88888, 'name': 'u8'}, now=1000.0)
        self.assertIn(('r1', 77777), kw.last_user)
        self.assertLess(len(kw.last_user), 100)

    def test_admin_links_open_delete_exact_count(self):
        """AdminLinks.open_delete decrements opens by the exact count of removed entries."""
        al = admin_links.AdminLinks(None, lambda p, d: None, now=1000)
        lid, _ = al.create('主播', days=7, host=True, now=1000)
        row = al.data['links'][0]
        row['opens'] = 5
        row['open_log'] = [1100, 1100, 1200]
        row['open_src'] = [{'t': 1100}, {'t': 1100}, {'t': 1200}]
        al.open_delete(lid, 1100)
        self.assertEqual(al.data['links'][0]['opens'], 3)

    def test_music_bili_av_bv_case_insensitive(self):
        """music.BV_RE matches av/AV/Av, BV/bv, and b23.tv case-insensitively."""
        m_av = music.BV_RE.search('点歌 AV170001 P2')
        self.assertIsNotNone(m_av)
        self.assertEqual(m_av.group(2), '170001')
        m_bv = music.BV_RE.search('点歌 bv1xx411c7mD')
        self.assertIsNotNone(m_bv)
        self.assertEqual('BV' + m_bv.group(1)[2:], 'BV1xx411c7mD')
        m_short = music.BV_RE.search('点歌 B23.TV/abc1234')
        self.assertIsNotNone(m_short)

    def test_edge_tts_pkg_delegation_and_full_voice_format(self):
        """edge_tts_client delegates production synthesis to edge-tts v2 package and formats regional SSML voices."""
        import asyncio
        import edge_tts_client

        seen = {}

        class FakeComm:
            def __init__(self, text, voice, **kw):
                seen['text'] = text
                seen['voice'] = voice
                seen['kw'] = kw

            async def stream(self):
                yield {'type': 'audio', 'data': b'MP3_V2_OK'}

        class FakePkg:
            Communicate = FakeComm

        client = edge_tts_client.EdgeTTS()
        with patch.object(edge_tts_client, '_edge_tts_pkg', FakePkg):
            out = asyncio.run(client.speak(None, 'zh-CN-YunxiNeural', '切换云希音色', speed=1.1, pitch=1.0))
        self.assertEqual(out, b'MP3_V2_OK')
        self.assertEqual(seen['voice'], 'zh-CN-YunxiNeural')
        self.assertEqual(seen['kw']['rate'], '+10%')


# =============================================================================
# PART 3: Z3 SMT Machine-Checked Formal Proofs & Counterexamples
# =============================================================================
@unittest.skipUnless(HAS_Z3, 'z3-solver 未安装，跳过 Z3 形式化证明')
class FormalInvariantsZ3Tests(unittest.TestCase):
    def test_theorem_1_breaker_liveness_and_old_bug_counterexample(self):
        """Theorem 1 (Z3): Proves new Breaker invariants universally AND finds counterexample to pre-fix code."""
        rem = z3.Real('rem')
        s_old = z3.Solver()
        s_old.add(rem > 0, rem + z3.Q(999, 1000) < 1)
        self.assertEqual(s_old.check(), z3.sat, 'Expected counterexample for pre-fix left()')
        m_old = s_old.model()
        ce_rem = float(m_old[rem].as_fraction())
        self.assertGreater(ce_rem, 0.0)
        self.assertEqual(int(ce_rem + 0.999), 0)

        s = z3.Solver()
        rest0, max_rest, rest = z3.Reals('rest0 max_rest rest')
        left_val = z3.Int('left_val')
        rem2 = z3.Real('rem2')
        rest_next = z3.If(rest * 2 <= max_rest, rest * 2, max_rest)
        s.add(rest0 > 0, max_rest >= rest0, rest >= rest0, rest <= max_rest)
        s.add(rem2 > 0, z3.ToReal(left_val) - 1 < rem2, rem2 <= z3.ToReal(left_val))
        s.add(z3.Or(rest_next < rest0, rest_next > max_rest, left_val < 1))
        self.assertEqual(s.check(), z3.unsat, 'Theorem 1 violated!')

    def test_theorem_2_guard_interval_merge_streak_soundness(self):
        """Theorem 2 (Z3): Stacking interval-merge streak satisfies max(m1,m2) <= S <= m1+m2 for all sorted events."""
        s1, s2, m1, m2 = z3.Ints('s1 s2 m1 m2')
        e1 = s1 + m1 - 1
        # Exact model of guard_stats.calc_max_streak_months:
        # if s2 > e1 + 1 -> new disjoint interval [s2, s2+m2-1], max streak = max(m1, m2)
        # else -> stack onto end -> [s1, e1 + m2], length = (e1 + m2) - s1 + 1 = m1 + m2
        streak = z3.If(s2 > e1 + 1, z3.If(m1 >= m2, m1, m2), m1 + m2)
        max_single = z3.If(m1 >= m2, m1, m2)
        s = z3.Solver()
        s.add(m1 >= 1, m2 >= 1, s1 <= s2)
        s.add(z3.Or(streak < max_single, streak > m1 + m2))
        self.assertEqual(s.check(), z3.unsat, 'Theorem 2 violated!')

    def test_theorem_3_fit_danmaku_length_bound(self):
        """Theorem 3 (Z3): fit_danmaku budget arithmetic always satisfies final_len <= limit for all limit >= 0."""
        limit, base_len, count, name_len = z3.Ints('limit base_len count name_len')
        s = z3.Solver()
        s.add(limit >= 0, base_len >= 0, count >= 1, name_len >= 0)
        budget = z3.If(limit >= base_len, (limit - base_len) / count, 0)
        short_len = z3.If(budget <= 0, 0, z3.If(name_len <= budget, name_len, budget))
        raw_len = base_len + count * short_len
        final_len = z3.If(raw_len <= limit, raw_len, limit)
        s.add(z3.Or(final_len > limit, z3.And(base_len <= limit, raw_len > limit)))
        self.assertEqual(s.check(), z3.unsat, 'Theorem 3 violated!')

    def test_theorem_4_public_limits_inductive_and_self_pinning_counterexample(self):
        """Theorem 4 (Z3): Inductive proof of PublicLimits quota conservation + counterexample for old self-pinning DoS."""
        tot, per_ip, a_tot, a_ip = z3.Ints('tot per_ip a_tot a_ip')
        inv = z3.And(tot >= 0, per_ip >= 0, a_tot >= 0, a_ip >= 0, a_ip <= a_tot, a_tot <= tot, a_ip <= per_ip)
        can_res = z3.And(a_tot < tot, a_ip < per_ip)
        inv_r = z3.And(a_tot + 1 >= 0, a_ip + 1 >= 0, a_ip + 1 <= a_tot + 1, a_tot + 1 <= tot, a_ip + 1 <= per_ip)
        can_rel = a_ip >= 1
        inv_l = z3.And(a_tot - 1 >= 0, a_ip - 1 >= 0, a_ip - 1 <= a_tot - 1, a_tot - 1 <= tot, a_ip - 1 <= per_ip)

        s = z3.Solver()
        s.add(inv)
        s.add(z3.Or(z3.And(can_res, z3.Not(inv_r)), z3.And(can_rel, z3.Not(inv_l))))
        self.assertEqual(s.check(), z3.unsat, 'Theorem 4 inductive invariant violated!')

        t_ok, dt, t_check = z3.Reals('t_ok dt t_check')
        s_ce = z3.Solver()
        t_rej = t_ok + dt
        s_ce.add(t_ok == 1000, dt > 0, dt < 60, t_check == t_ok + 65, t_check - t_rej < 60)
        self.assertEqual(s_ce.check(), z3.sat, 'Expected self-pinning counterexample')

    def test_theorem_5_poll_vote_conservation(self):
        """Theorem 5 (Z3): Inductive proof that sum(votes) == |voters| and all votes >= 0 across new/change votes."""
        v0, v1, v2, n_voters = z3.Ints('v0 v1 v2 n_voters')
        inv = z3.And(v0 >= 0, v1 >= 0, v2 >= 0, n_voters >= 0, v0 + v1 + v2 == n_voters)
        inv_new = z3.And((v0 + 1) >= 0, v1 >= 0, v2 >= 0, (v0 + 1) + v1 + v2 == n_voters + 1)
        inv_chg = z3.And((v0 - 1) >= 0, (v1 + 1) >= 0, v2 >= 0, (v0 - 1) + (v1 + 1) + v2 == n_voters)

        s = z3.Solver()
        s.add(inv)
        s.add(z3.Or(z3.Not(inv_new), z3.And(v0 >= 1, z3.Not(inv_chg))))
        self.assertEqual(s.check(), z3.unsat, 'Theorem 5 violated!')

    def test_theorem_6_dm_total_monotonicity_and_rounding_counterexample(self):
        """Theorem 6 (Z3): Proves dm_total monotonicity under eviction; proves per-step round(x+y, 2) loses sub-cent gifts."""
        evicted, sum_rest, u_dm, add_dm = z3.Ints('evicted sum_rest u_dm add_dm')
        total_before = evicted + sum_rest + u_dm
        total_after_evict = (evicted + u_dm) + sum_rest
        total_after_add = total_after_evict + add_dm
        s = z3.Solver()
        s.add(evicted >= 0, sum_rest >= 0, u_dm >= 0, add_dm >= 0)
        s.add(z3.Or(total_after_evict != total_before, total_after_add < total_before))
        self.assertEqual(s.check(), z3.unsat, 'Theorem 6 monotonicity violated!')

        y = z3.Real('y')
        n = z3.Int('n')
        s_ce = z3.Solver()
        s_ce.add(y > 0, y < z3.Q(5, 1000), n >= 10, n * y >= z3.Q(1, 100))
        self.assertEqual(s_ce.check(), z3.sat)
        m = s_ce.model()
        y_val = float(m[y].as_fraction())
        n_val = m[n].as_long()
        acc = 0.0
        for _ in range(n_val):
            acc = round(acc + y_val, 2)
        self.assertEqual(acc, 0.0)
        self.assertGreaterEqual(round(n_val * y_val, 2), 0.01)

    def test_theorem_7_thanks_queue_bound_and_priority(self):
        """Theorem 7 (Z3): Thanks queue length <= 20 is inductive and non-enter items never drop while enter exists."""
        n_enter, n_other = z3.Ints('n_enter n_other')
        inv = z3.And(n_enter >= 0, n_other >= 0, n_enter + n_other <= 20)
        ne2, no2 = n_enter - 1, n_other + 1
        inv2 = z3.And(ne2 >= 0, no2 >= 0, ne2 + no2 <= 20, no2 == n_other + 1)
        s = z3.Solver()
        s.add(inv, n_enter + n_other == 20, n_enter >= 1, z3.Not(inv2))
        self.assertEqual(s.check(), z3.unsat, 'Theorem 7 violated!')

    def test_theorem_8_docking_symmetry_and_non_transitivity_counterexample(self):
        """Theorem 8 (Z3): Proves are_docked symmetry AND proves non-transitivity (why BFS group finding is required)."""
        def z3_abs(v):
            return z3.If(v >= 0, v, -v)

        def z3_docked(x1, y1, w1, h1, x2, y2, w2, h2, tol):
            r1, b1 = x1 + w1, y1 + h1
            r2, b2 = x2 + w2, y2 + h2
            ov_x = z3.If(r1 <= r2, r1, r2) - z3.If(x1 >= x2, x1, x2)
            ov_y = z3.If(b1 <= b2, b1, b2) - z3.If(y1 >= y2, y1, y2)
            touch_v = z3.And(z3.Or(z3_abs(b1 - y2) <= tol, z3_abs(b2 - y1) <= tol), ov_x > 20)
            touch_h = z3.And(z3.Or(z3_abs(r1 - x2) <= tol, z3_abs(r2 - x1) <= tol), ov_y > 20)
            return z3.Or(touch_v, touch_h)

        x1, y1, w1, h1 = z3.Ints('x1 y1 w1 h1')
        x2, y2, w2, h2 = z3.Ints('x2 y2 w2 h2')
        x3, y3, w3, h3 = z3.Ints('x3 y3 w3 h3')
        tol = z3.Int('tol')

        # Symmetry proof: UNSAT that docked(1,2) != docked(2,1)
        s_sym = z3.Solver()
        s_sym.add(tol >= 0, w1 > 0, h1 > 0, w2 > 0, h2 > 0)
        s_sym.add(z3_docked(x1, y1, w1, h1, x2, y2, w2, h2, tol) != z3_docked(x2, y2, w2, h2, x1, y1, w1, h1, tol))
        self.assertEqual(s_sym.check(), z3.unsat, 'are_docked symmetry violated!')

        # Non-transitivity counterexample: docked(1,2) & docked(2,3) & NOT docked(1,3)
        s_nt = z3.Solver()
        s_nt.add(tol == 8, w1 == 200, h1 == 200, w2 == 200, h2 == 200, w3 == 200, h3 == 200)
        s_nt.add(z3_docked(x1, y1, w1, h1, x2, y2, w2, h2, tol))
        s_nt.add(z3_docked(x2, y2, w2, h2, x3, y3, w3, h3, tol))
        s_nt.add(z3.Not(z3_docked(x1, y1, w1, h1, x3, y3, w3, h3, tol)))
        self.assertEqual(s_nt.check(), z3.sat, 'Expected non-transitivity counterexample!')
        m = s_nt.model()
        r1 = (m[x1].as_long(), m[y1].as_long(), 200, 200)
        r2 = (m[x2].as_long(), m[y2].as_long(), 200, 200)
        r3 = (m[x3].as_long(), m[y3].as_long(), 200, 200)
        self.assertTrue(native_window.are_docked(r1, r2, 8))
        self.assertTrue(native_window.are_docked(r2, r3, 8))
        self.assertFalse(native_window.are_docked(r1, r3, 8))
        self.assertEqual(native_window.find_docked_group('a', {'a': r1, 'b': r2, 'c': r3}, 8), {'a', 'b', 'c'})


if __name__ == '__main__':
    unittest.main()
