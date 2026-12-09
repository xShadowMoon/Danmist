"""阶段 3 直播互动增强（2026-11-29）：
1. CustomEmots：OBS / 控制台自定义表情包映射（参考 blivechat），无需开通 B 站官方表情包也能配置 [关键词] -> 图片；
   存在 data/custom-emots.json，支持本地 /art/文件名 或 https:// 图片地址。
2. Announcer：定时公告播报，按间隔分钟数 + 期间最少观众弹幕条数轮播发送（防空房刷屏）；
   存在 data/announce.json。
"""
import json
import os
import re
import time
from urllib.parse import urlsplit

MAX_EMOTS = 60
MAX_ANNOUNCE_LINES = 20
KEY_RE = re.compile(r'^\[[^\[\]\s]{1,12}\]$')
EMOT_FILE_RE = re.compile(r'^[A-Za-z0-9._-]{1,80}\.(?:png|webp|gif|jpg|jpeg)$', re.IGNORECASE)
LOCAL_EMOT_RE = re.compile(r'^/(?:emots|art)/[A-Za-z0-9._-]{1,80}\.(?:png|webp|gif|jpg|jpeg)$', re.IGNORECASE)


def normalize_emot_key(raw):
    k = str(raw or '').strip()
    if not k:
        return ''
    if not k.startswith('['):
        k = '[' + k
    if not k.endswith(']'):
        k = k + ']'
    return k if KEY_RE.fullmatch(k) else ''


def clean_emot_url(raw):
    u = str(raw or '').strip()
    if not u or len(u) > 400 or '\x00' in u:
        return ''
    if LOCAL_EMOT_RE.fullmatch(u):
        return u
    if (u.startswith('emots/') or u.startswith('art/')) and LOCAL_EMOT_RE.fullmatch('/' + u):
        return '/' + u
    if EMOT_FILE_RE.fullmatch(u):
        return '/emots/' + u
    if u.startswith('https://') and not any(c in u for c in ' \t\r\n"\'<>'):
        try:
            parsed = urlsplit(u)
            if parsed.scheme == 'https' and parsed.hostname and not parsed.username and not parsed.password:
                return u
        except ValueError:
            pass
    return ''


def clean_emots(items):
    """校验自定义表情列表：[{key: '[哈哈]', url: '/emots/haha.png'}]"""
    if not isinstance(items, list) or len(items) > MAX_EMOTS:
        raise ValueError(f'最多 {MAX_EMOTS} 个自定义表情')
    out = []
    seen = set()
    for row in items:
        if not isinstance(row, dict):
            raise ValueError('自定义表情格式不对')
        raw_k = str(row.get('key') or '').strip()
        raw_u = str(row.get('url') or '').strip()
        if not raw_k and not raw_u:
            continue
        k = normalize_emot_key(raw_k)
        if not k:
            raise ValueError(f'表情关键词「{raw_k[:16]}」不对（1~12 个非空白字符）')
        u = clean_emot_url(raw_u)
        if not u:
            raise ValueError(f'「{k}」的图片地址不对（填文件名如 haha.png、/emots/haha.png 或 https:// 网址）')
        if k in seen:
            continue
        seen.add(k)
        out.append({'key': k, 'url': u})
    return out


class CustomEmots:
    def __init__(self, path, write_json):
        self.path, self.write_json = path, write_json
        self.items = []
        try:
            with open(path, encoding='utf-8') as f:
                self.items = clean_emots(json.load(f).get('items', []))
        except (OSError, ValueError, AttributeError):
            self.items = []

    def as_map(self):
        return {x['key']: x['url'] for x in self.items}

    def set(self, items):
        self.items = clean_emots(items)
        if self.path:
            os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
            self.write_json(self.path, {'items': self.items})
        return self.items


ANNOUNCE_DEFAULTS = {
    'on': False,
    'interval': 20,    # 间隔分钟数（5~180）
    'min_dm': 5,       # 距离上次播报至少收到几条观众弹幕（0 = 不限，防空房自言自语）
    'only_live': True, # 仅在开播时发送
    'lines': [],       # 轮播文案（每条最多 40 字）
}


def clean_announce(cfg):
    if not isinstance(cfg, dict):
        raise ValueError('定时公告格式不对')
    on = bool(cfg.get('on', False))
    try:
        interval = int(cfg.get('interval', 20))
    except (TypeError, ValueError, OverflowError):
        interval = 20
    try:
        min_dm = int(cfg.get('min_dm', 5))
    except (TypeError, ValueError, OverflowError):
        min_dm = 5
    only_live = bool(cfg.get('only_live', True))
    raw_lines = cfg.get('lines', [])
    if isinstance(raw_lines, str):
        raw_lines = raw_lines.splitlines()
    if not isinstance(raw_lines, list):
        raise ValueError('公告内容格式不对')
    lines = [str(x).strip()[:40] for x in raw_lines if x is not None and str(x).strip()][:MAX_ANNOUNCE_LINES]
    if on and not lines:
        raise ValueError('开启定时公告前请先写至少一条公告文案')
    return {
        'on': on,
        'interval': max(5, min(180, interval)),
        'min_dm': max(0, min(200, min_dm)),
        'only_live': only_live,
        'lines': lines,
    }


class Announcer:
    """定时公告播报状态机：支持多条文案轮播、最小弹幕数门槛与开播状态检测。"""

    def __init__(self, path, write_json):
        self.path, self.write_json = path, write_json
        self.cfg = dict(ANNOUNCE_DEFAULTS)
        self.last_at = time.time()
        self.dm_since = 0
        self.idx = 0
        try:
            with open(path, encoding='utf-8') as f:
                self.cfg = clean_announce(json.load(f))
        except (OSError, ValueError, AttributeError):
            self.cfg = dict(ANNOUNCE_DEFAULTS)

    def set(self, cfg):
        self.cfg = clean_announce(cfg)
        if self.path:
            os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
            self.write_json(self.path, self.cfg)
        return dict(self.cfg)

    def on_dm(self):
        self.dm_since += 1

    def due(self, now=None, live=True):
        """到点且满足条件时返回下一条要发送的公告文案，否则返回 ''"""
        now = time.time() if now is None else now
        c = self.cfg
        if not c['on'] or not c['lines']:
            return ''
        if c['only_live'] and not live:
            return ''
        if now - self.last_at < c['interval'] * 60:
            return ''
        if self.dm_since < c['min_dm']:
            return ''
        text = c['lines'][self.idx % len(c['lines'])]
        self.idx = (self.idx + 1) % len(c['lines'])
        self.last_at = now
        self.dm_since = 0
        return text
