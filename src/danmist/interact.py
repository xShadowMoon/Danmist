"""0.9.25 直播间实用互动套件（零外部依赖）：
- 弹幕抽奖（Raffle）：口令/粉丝牌/大航海过滤、uid 去重、SystemRandom 公平开奖与补抽
- 弹幕投票（Poll）：2–6 选项、序号/口令/选项文字识别、倒计时与允许改票
- OBS 目标进度条（Goal）：大航海/流水/弹幕/关注自动联动 + 手动目标，供 /obs-goal 透明源展示
- 直播高能切片打点（Clips）：一键手动打点 + 15 秒弹幕飙升自动高能标记，记录开播相对时间轴
"""
import collections
import datetime
import itertools
import math
import os
import re
import secrets
import time
import uuid

_RNG = secrets.SystemRandom()
_BJ = datetime.timezone(datetime.timedelta(hours=8))

GOAL_METRICS = ('guard', 'yuan', 'dm', 'follow', 'manual')
GOAL_STYLES = ('frost', 'neon', 'minimal', 'candy')
GOAL_UNITS = {'guard': '艘', 'yuan': '元', 'dm': '条', 'follow': '人', 'manual': '次'}
HEX_COLOR_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
VOTE_NUM_RE = re.compile(r'^(?:[#＃]|投票?|选|选择)?\s*([1-6])\s*(?:号|项)?$')

MAX_RAFFLE_POOL = 5000
MAX_RAFFLE_HISTORY = 20
MAX_CLIPS = 300
AUTO_WINDOW_SEC = 15


def _safe_int(val, default):
    if isinstance(val, bool) or val is None:
        return default
    try:
        return int(val)
    except (TypeError, ValueError, OverflowError):
        return default


def _parse_live_time(val):
    if isinstance(val, bool) or not val:
        return 0
    if isinstance(val, (int, float)):
        return int(val) if math.isfinite(val) and val > 0 else 0
    s = str(val).strip()
    if s.isascii() and s.isdigit():
        return int(s)
    try:
        return int(datetime.datetime.strptime(s, '%Y-%m-%d %H:%M:%S').replace(tzinfo=_BJ).timestamp())
    except ValueError:
        return 0


def fmt_offset(sec):
    sec = max(0, _safe_int(sec, 0))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f'{h:02d}:{m:02d}:{s:02d}'


def _default_goal():
    return {
        'title': '今日大航海目标',
        'metric': 'guard',
        'target': 10,
        'unit': '艘',
        'offset': 0.0,
        'manual_val': 0.0,
        'style': 'frost',
        'color': '#4a8cc4',
        'show': True,
    }


def _default_clips_cfg():
    return {
        'auto_on': True,
        'auto_threshold': 25,
        'auto_cooldown': 90,
    }


class InteractSuite:
    """管理单个主直播间的弹幕抽奖、投票、OBS 目标进度条与高能切片打点。"""

    def __init__(self, path, write_json, get_state, emit_admin=None):
        self.path = path
        self.write_json = write_json
        self.get_state = get_state
        self.emit_admin = emit_admin or (lambda kind, data: None)

        self.raffle = {
            'status': 'idle',  # idle | open | closed | done
            'title': '直播间抽奖',
            'keyword': '',
            'exact': False,
            'count': 1,
            'min_medal': 0,
            'guard_only': False,
            'allow_repeat': False,
            'started_at': 0,
            'pool': {},        # uid -> entry dict
            'winners': [],     # list of winner dicts
            'history': [],     # recent draw logs
        }
        self.poll = {
            'status': 'idle',  # idle | open | closed
            'title': '',
            'options': [],     # [{id: 1, text: '...', votes: 0}]
            'duration': 0,
            'started_at': 0,
            'end_at': 0,
            'allow_change': True,
            'voters': {},      # uid -> option_id
        }
        self.goal = _default_goal()
        self.clips_cfg = _default_clips_cfg()
        self.clips = []

        self._dm_win = collections.deque()
        self._last_auto_clip = 0.0
        self._recent_dm = collections.deque(maxlen=3)
        self._last_emit = 0.0

        self._load()

    def _load(self):
        if not self.path:
            return
        try:
            import json
            with open(self.path, encoding='utf-8') as f:
                raw = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        g = raw.get('goal')
        if isinstance(g, dict):
            self._apply_goal_fields(g)
        cc = raw.get('clips_cfg')
        if isinstance(cc, dict):
            self.clips_cfg['auto_on'] = bool(cc.get('auto_on', True))
            self.clips_cfg['auto_threshold'] = max(10, min(200, _safe_int(cc.get('auto_threshold'), 25)))
            self.clips_cfg['auto_cooldown'] = max(30, min(600, _safe_int(cc.get('auto_cooldown'), 90)))
        if isinstance(raw.get('clips'), list):
            self.clips = [c for c in raw['clips'] if isinstance(c, dict) and c.get('id')][-MAX_CLIPS:]
        if isinstance(raw.get('raffle_history'), list):
            self.raffle['history'] = [h for h in raw['raffle_history'] if isinstance(h, dict)][:MAX_RAFFLE_HISTORY]

    def _save(self):
        if not self.path or not self.write_json:
            return
        try:
            os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
            self.write_json(self.path, {
                'goal': self.goal,
                'clips_cfg': self.clips_cfg,
                'clips': self.clips[-MAX_CLIPS:],
                'raffle_history': self.raffle['history'][:MAX_RAFFLE_HISTORY],
            })
        except OSError:
            pass

    def _push(self, force=False):
        now = time.time()
        if not force and now - self._last_emit < 0.25:
            return
        self._last_emit = now
        self.emit_admin('interact', self.view())

    def _apply_goal_fields(self, data):
        if 'title' in data:
            t = str(data.get('title') or '').strip()[:40]
            if t:
                self.goal['title'] = t
        if 'metric' in data and data.get('metric') in GOAL_METRICS:
            prev_metric = self.goal['metric']
            self.goal['metric'] = data['metric']
            if 'unit' not in data and prev_metric != self.goal['metric']:
                self.goal['unit'] = GOAL_UNITS.get(self.goal['metric'], '')
        if 'target' in data:
            try:
                tv = float(data['target'])
                if math.isfinite(tv) and tv > 0:
                    self.goal['target'] = round(min(1e8, tv), 2)
            except (TypeError, ValueError, OverflowError):
                pass
        if 'unit' in data:
            self.goal['unit'] = str(data.get('unit') or '').strip()[:10]
        if 'style' in data and data.get('style') in GOAL_STYLES:
            self.goal['style'] = data['style']
        if 'color' in data:
            c = str(data.get('color') or '').strip()
            if HEX_COLOR_RE.fullmatch(c):
                self.goal['color'] = c.lower()
        if 'show' in data:
            self.goal['show'] = bool(data['show'])
        if 'offset' in data:
            try:
                ov = float(data['offset'])
                if math.isfinite(ov):
                    self.goal['offset'] = round(max(-1e7, min(1e7, ov)), 2)
            except (TypeError, ValueError, OverflowError):
                pass
        if 'manual_val' in data:
            try:
                mv = float(data['manual_val'])
                if math.isfinite(mv):
                    self.goal['manual_val'] = round(max(0.0, min(1e8, mv)), 2)
            except (TypeError, ValueError, OverflowError):
                pass

    def _session_origin(self):
        st = self.get_state() if self.get_state else None
        if not st:
            return 0
        room = getattr(st, 'room', None) or {}
        if room.get('live') == 1:
            ls = _parse_live_time(getattr(st, 'live_start', 0))
            if ls > 0:
                return ls
            lt = _parse_live_time(room.get('live_time'))
            if lt > 0:
                return lt
        return _safe_int(getattr(st, 'session_start', 0), 0)

    def _goal_raw_metric(self):
        st = self.get_state() if self.get_state else None
        m = self.goal['metric']
        if m == 'manual':
            return float(self.goal.get('manual_val') or 0.0)
        if not st:
            return 0.0
        if m == 'guard':
            return float(sum(max(1, _safe_int(g.get('num'), 1)) for g in (getattr(st, 'guards', None) or [])))
        if m == 'yuan':
            flow = getattr(st, 'flow', None) or {}
            return round(float(flow.get('gift', 0)) + float(flow.get('sc', 0)) + float(flow.get('guard', 0)), 2)
        if m == 'dm':
            stats = getattr(st, 'stats', None) or {}
            if 'dm' in stats:
                return float(stats.get('dm', 0) or 0)
            dm_total_fn = getattr(st, 'dm_total', None)
            return float(dm_total_fn()) if callable(dm_total_fn) else 0.0
        if m == 'follow':
            stats = getattr(st, 'stats', None) or {}
            return float(stats.get('follows', 0) or 0)
        return 0.0

    def goal_view(self):
        m = self.goal['metric']
        base = self._goal_raw_metric()
        cur = base if m == 'manual' else max(0.0, round(base + float(self.goal.get('offset') or 0.0), 2))
        target = max(1.0, float(self.goal.get('target') or 10.0))
        if m != 'yuan' and cur == int(cur):
            cur_out = int(cur)
        else:
            cur_out = round(cur, 2)
        target_out = int(target) if target == int(target) else round(target, 2)
        pct = min(100.0, round(cur / target * 100.0, 1))
        return {
            'title': self.goal['title'],
            'metric': m,
            'current': cur_out,
            'target': target_out,
            'unit': self.goal['unit'],
            'offset': self.goal['offset'],
            'manual_val': self.goal['manual_val'],
            'pct': pct,
            'done': cur >= target,
            'style': self.goal['style'],
            'color': self.goal['color'],
            'show': self.goal['show'],
        }

    def _maybe_close_poll(self, now=None):
        now = time.time() if now is None else now
        if self.poll['status'] == 'open' and self.poll['end_at'] > 0 and now >= self.poll['end_at']:
            self.poll['status'] = 'closed'
            return True
        return False

    def raffle_view(self):
        r = self.raffle
        pool = r['pool']
        # dict 保序按入池时间单调递增，O(1) 取最近 40 条替代 O(N log N) 全量排序
        recent = list(itertools.islice(reversed(pool.values()), 40))
        return {
            'status': r['status'],
            'title': r['title'],
            'keyword': r['keyword'],
            'exact': r['exact'],
            'count': r['count'],
            'min_medal': r['min_medal'],
            'guard_only': r['guard_only'],
            'allow_repeat': r['allow_repeat'],
            'started_at': r['started_at'],
            'pool_count': len(pool),
            'recent_pool': recent,
            'winners': list(r['winners']),
            'history': list(r['history']),
        }

    def poll_view(self, now=None):
        self._maybe_close_poll(now)
        p = self.poll
        total = sum(o['votes'] for o in p['options'])
        opts = []
        for o in p['options']:
            pct = round(o['votes'] / total * 100.0, 1) if total > 0 else 0.0
            opts.append({'id': o['id'], 'text': o['text'], 'votes': o['votes'], 'pct': pct})
        return {
            'status': p['status'],
            'title': p['title'],
            'options': opts,
            'total': total,
            'duration': p['duration'],
            'started_at': p['started_at'],
            'end_at': p['end_at'],
            'allow_change': p['allow_change'],
        }

    def clips_view(self):
        return {
            'cfg': dict(self.clips_cfg),
            'items': list(reversed(self.clips)),
        }

    def clips_snapshot(self):
        return list(self.clips)

    def view(self, now=None):
        return {
            'raffle': self.raffle_view(),
            'poll': self.poll_view(now),
            'goal': self.goal_view(),
            'clips': self.clips_view(),
        }

    # ---------- 实时事件响应（挂载到 hub.bus） ----------

    def on_dm(self, item, now=None):
        if not isinstance(item, dict) or item.get('auto'):
            return
        now = time.time() if now is None else float(now)
        st = self.get_state() if self.get_state else None
        uid = item.get('uid')
        bot_uids = getattr(st, 'bot_uids', None) or ()
        if uid in bot_uids:
            return

        text = str(item.get('text') or '').strip()
        if not text:
            return
        name = str(item.get('name') or '')
        self._recent_dm.append(f'{name}: {text[:40]}')

        changed = False
        if self._handle_raffle_dm(item, text, now):
            changed = True
        if self._handle_poll_dm(item, text, now):
            changed = True
        if self._handle_auto_clip(now):
            changed = True
        if self.goal['metric'] == 'dm':
            changed = True

        if changed:
            self._push()

    def on_metric_event(self, kind):
        """礼物/SC/上舰/关注到达时，如目标条跟踪对应指标则刷新前端。"""
        m = self.goal['metric']
        if (kind == 'guard' and m in ('guard', 'yuan')) \
                or (kind in ('gift', 'sc') and m == 'yuan') \
                or (kind == 'follow' and m == 'follow'):
            self._push()

    def _handle_raffle_dm(self, item, text, now):
        r = self.raffle
        if r['status'] != 'open':
            return False
        uid = item.get('uid')
        if not uid or uid in r['pool'] or len(r['pool']) >= MAX_RAFFLE_POOL:
            return False
        guard = int(item.get('guard') or 0)
        medal_lv = int(item.get('medal_level') or 0)
        if r['guard_only'] and guard <= 0:
            return False
        if r['min_medal'] > 0 and medal_lv < r['min_medal']:
            return False
        kw = r['keyword']
        if kw:
            tl, kl = text.lower(), kw.lower()
            if r['exact']:
                if tl != kl:
                    return False
            else:
                if kl not in tl:
                    return False
        r['pool'][uid] = {
            'uid': uid,
            'name': str(item.get('name') or '')[:40],
            'face': str(item.get('face') or ''),
            'guard': guard,
            'medal_level': medal_lv,
            't': int(now),
        }
        return True

    def _handle_poll_dm(self, item, text, now):
        p = self.poll
        if p['status'] != 'open':
            return False
        if self._maybe_close_poll(now):
            return True
        uid = item.get('uid')
        if not uid or not p['options']:
            return False
        choice = None
        m = VOTE_NUM_RE.fullmatch(text)
        if m:
            idx = int(m.group(1))
            if 1 <= idx <= len(p['options']):
                choice = idx
        if choice is None:
            tl = text.lower()
            for o in p['options']:
                if tl == o['text'].lower():
                    choice = o['id']
                    break
        if choice is None:
            return False
        prev = p['voters'].get(uid)
        if prev == choice:
            return False
        if prev is not None and not p['allow_change']:
            return False
        if prev is not None:
            for o in p['options']:
                if o['id'] == prev and o['votes'] > 0:
                    o['votes'] -= 1
                    break
        p['voters'][uid] = choice
        for o in p['options']:
            if o['id'] == choice:
                o['votes'] += 1
                break
        return True

    def _handle_auto_clip(self, now):
        cfg = self.clips_cfg
        if not cfg.get('auto_on'):
            return False
        self._dm_win.append(now)
        cutoff = now - AUTO_WINDOW_SEC
        while self._dm_win and self._dm_win[0] < cutoff:
            self._dm_win.popleft()
        rate = len(self._dm_win)
        if rate >= cfg['auto_threshold'] and now - self._last_auto_clip >= cfg['auto_cooldown']:
            self._last_auto_clip = now
            self._add_clip('弹幕高能', f'{AUTO_WINDOW_SEC} 秒内 {rate} 条弹幕飙升', auto=True, dm_rate=rate, now=now)
            return True
        return False

    def _add_clip(self, label, note='', auto=False, dm_rate=0, now=None):
        now = time.time() if now is None else float(now)
        origin = self._session_origin()
        offset_sec = max(0, int(now - origin)) if origin > 0 else 0
        clip = {
            'id': uuid.uuid4().hex[:8],
            't': int(now),
            'offset_sec': offset_sec,
            'offset': fmt_offset(offset_sec),
            'label': str(label or '高能').strip()[:16] or '高能',
            'note': str(note or '').strip()[:120],
            'auto': bool(auto),
            'dm_rate': int(dm_rate or 0),
            'sample': ' / '.join(list(self._recent_dm)[-2:]),
        }
        self.clips.append(clip)
        if len(self.clips) > MAX_CLIPS:
            del self.clips[:-MAX_CLIPS]
        self._save()
        return clip

    def on_session_reset(self):
        self.clips.clear()
        self._dm_win.clear()
        self._recent_dm.clear()
        self._last_auto_clip = 0.0
        self._save()
        self._push(force=True)

    # ---------- 管理指令处理 ----------

    def raffle_cmd(self, c):
        action = str(c.get('action') or '')
        r = self.raffle
        if action == 'start':
            r['title'] = str(c.get('title') or '直播间抽奖').strip()[:40] or '直播间抽奖'
            r['keyword'] = str(c.get('keyword') or '').strip()[:30]
            r['exact'] = bool(c.get('exact', False))
            r['count'] = max(1, min(50, _safe_int(c.get('count'), 1)))
            r['min_medal'] = max(0, min(40, _safe_int(c.get('min_medal'), 0)))
            r['guard_only'] = bool(c.get('guard_only', False))
            r['allow_repeat'] = bool(c.get('allow_repeat', False))
            r['pool'] = {}
            r['winners'] = []
            r['started_at'] = int(time.time())
            r['status'] = 'open'
            self._push(force=True)
            tip = f'口令「{r["keyword"]}」' if r['keyword'] else '任意弹幕均可参与'
            return True, f'已开始抽奖「{r["title"]}」（{tip}）'

        if action == 'stop':
            if r['status'] == 'open':
                r['status'] = 'closed'
                self._push(force=True)
                return True, f'已停止收集，共 {len(r["pool"])} 人参与'
            return True, '当前未在收集抽奖名单'

        if action == 'draw':
            count = max(1, min(50, _safe_int(c.get('count'), r['count'] or 1)))
            r['count'] = count
            prev_uids = {w['uid'] for w in r['winners']} if not r['allow_repeat'] else set()
            candidates = [u for uid, u in r['pool'].items() if uid not in prev_uids]
            if not candidates:
                return False, '参与名单里没有可抽取的新观众'
            pick_n = min(count, len(candidates))
            picked = _RNG.sample(candidates, pick_n)
            now_i = int(time.time())
            drawn = [{
                'uid': u['uid'],
                'name': u['name'],
                'face': u.get('face', ''),
                'guard': u.get('guard', 0),
                't': now_i,
            } for u in picked]
            r['winners'].extend(drawn)
            r['status'] = 'done'
            r['history'].insert(0, {
                't': now_i,
                'title': r['title'],
                'pool_count': len(r['pool']),
                'winners': [w['name'] for w in drawn],
            })
            del r['history'][MAX_RAFFLE_HISTORY:]
            self._save()
            self._push(force=True)
            names = '、'.join(w['name'] for w in drawn)
            return True, f'恭喜中奖：{names}'

        if action == 'reset':
            r['status'] = 'idle'
            r['pool'] = {}
            r['winners'] = []
            r['started_at'] = 0
            if c.get('clear_history'):
                r['history'] = []
                self._save()
            self._push(force=True)
            return True, '抽奖已重置'

        return False, '未知的抽奖操作'

    def poll_cmd(self, c):
        action = str(c.get('action') or '')
        p = self.poll
        if action == 'start':
            title = str(c.get('title') or '').strip()[:40]
            raw_opts = c.get('options')
            if not isinstance(raw_opts, list):
                return False, '请至少填写 2 个不同的投票选项'
            clean_opts = []
            seen = set()
            for x in raw_opts:
                s = str(x or '').strip()[:24]
                if s and s.lower() not in seen:
                    seen.add(s.lower())
                    clean_opts.append(s)
            if len(clean_opts) < 2:
                return False, '请至少填写 2 个不同的投票选项'
            clean_opts = clean_opts[:6]
            duration = max(0, min(1800, _safe_int(c.get('duration'), 0)))
            now_i = int(time.time())
            p['title'] = title or '弹幕投票'
            p['options'] = [{'id': i + 1, 'text': txt, 'votes': 0} for i, txt in enumerate(clean_opts)]
            p['duration'] = duration
            p['started_at'] = now_i
            p['end_at'] = now_i + duration if duration > 0 else 0
            p['allow_change'] = bool(c.get('allow_change', True))
            p['voters'] = {}
            p['status'] = 'open'
            self._push(force=True)
            return True, f'投票「{p["title"]}」已开始，观众发 1–{len(clean_opts)} 即可投票'

        if action == 'stop':
            if p['status'] == 'open':
                p['status'] = 'closed'
                self._push(force=True)
                return True, '投票已结束'
            return True, '当前没有进行中的投票'

        if action == 'reset':
            p['status'] = 'idle'
            p['voters'] = {}
            for o in p['options']:
                o['votes'] = 0
            p['started_at'] = 0
            p['end_at'] = 0
            self._push(force=True)
            return True, '投票已清空'

        return False, '未知的投票操作'

    def goal_cmd(self, c):
        action = str(c.get('action') or 'set')
        if action == 'set':
            self._apply_goal_fields(c)
            self._save()
            self._push(force=True)
            return True, 'OBS 目标进度条已保存'
        if action == 'step':
            try:
                delta = float(c.get('delta') or 0)
            except (TypeError, ValueError, OverflowError):
                return False, '调整数值无效'
            if not math.isfinite(delta):
                return False, '调整数值无效'
            delta = max(-1e6, min(1e6, delta))
            if self.goal['metric'] == 'manual':
                self.goal['manual_val'] = round(max(0.0, min(1e8, float(self.goal['manual_val']) + delta)), 2)
            else:
                self.goal['offset'] = round(max(-1e7, min(1e7, float(self.goal['offset']) + delta)), 2)
            self._save()
            self._push(force=True)
            return True, '目标进度已更新'
        if action == 'reset':
            self.goal['manual_val'] = 0.0
            self.goal['offset'] = 0.0
            self._save()
            self._push(force=True)
            return True, '目标偏移与手动进度已清零'
        return False, '未知的目标条操作'

    def clip_cmd(self, c):
        action = str(c.get('action') or 'mark')
        if action == 'mark':
            clip = self._add_clip(c.get('label') or '高能', c.get('note') or '', auto=False)
            self._push(force=True)
            return True, f'已打点 {clip["offset"]} [{clip["label"]}]'
        if action == 'del':
            cid = str(c.get('id') or '')
            before = len(self.clips)
            self.clips = [x for x in self.clips if x.get('id') != cid]
            if len(self.clips) != before:
                self._save()
                self._push(force=True)
                return True, '已删除该打点'
            return False, '未找到该打点'
        if action == 'clear':
            self.clips.clear()
            self._save()
            self._push(force=True)
            return True, '本场打点已清空'
        if action == 'config':
            if 'auto_on' in c:
                self.clips_cfg['auto_on'] = bool(c['auto_on'])
            if 'auto_threshold' in c:
                self.clips_cfg['auto_threshold'] = max(10, min(200, _safe_int(c['auto_threshold'], self.clips_cfg['auto_threshold'])))
            if 'auto_cooldown' in c:
                self.clips_cfg['auto_cooldown'] = max(30, min(600, _safe_int(c['auto_cooldown'], self.clips_cfg['auto_cooldown'])))
            self._save()
            self._push(force=True)
            return True, '高能自动检测设置已保存'
        return False, '未知的打点操作'
