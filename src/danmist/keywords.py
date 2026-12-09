"""关键词回应（2026-11-28，参考 DanmuFree）：观众弹幕里有某个词，就自动回一句（发弹幕）或者念出来。

每条规则：几个关键词、回复的话（{name} 换成观众名字）、发弹幕 / 念出来、冷却秒数。
同一条规则冷却时间内只回一次；同一个人同一条规则 2 分钟内只回一次，免得被刷。
规则存在 data/keywords.json。
"""
import json
import os
import random
import re
import time
import uuid

MAX_RULES = 50
MAX_REPLIES = 10
PER_USER_CD = 120
REPLY_SEP_RE = re.compile(r'[|｜\r\n]+')


def split_replies(raw):
    """把「回复的话」按 | / ｜ / 换行拆成多条候选文案（最多 10 条，每条最多 40 字）。"""
    if isinstance(raw, list):
        parts = [str(x or '').strip()[:40] for x in raw]
    else:
        parts = [p.strip()[:40] for p in REPLY_SEP_RE.split(str(raw or ''))]
    return [p for p in parts if p][:MAX_REPLIES]


def clean_rules(rules):
    """检查网页发来的规则，坏的直接报错（中文原因）"""
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        raise ValueError(f'最多 {MAX_RULES} 条规则')
    out, used_ids = [], set()
    for r in rules:
        if not isinstance(r, dict):
            raise ValueError('规则格式不对')
        words = r.get('words')
        if isinstance(words, str):
            words = [w for w in words.replace('，', ',').replace('、', ',').split(',')]
        if not isinstance(words, list):
            raise ValueError('关键词格式不对')
        words = [str(w).strip()[:20] for w in words if w is not None and str(w).strip()][:10]
        parts = split_replies(r.get('reply'))
        if not words:
            continue  # 没填关键词的那条直接不要
        if not parts:
            raise ValueError(f'「{words[0]}」这条还没写回复的话')
        reply = ' | '.join(parts) if len(parts) > 1 else parts[0]
        try:
            cd = int(r.get('cd', 30))
        except (TypeError, ValueError, OverflowError):
            cd = 30
        rid = str(r.get('id') or '')[:16]
        if not (rid and rid.isascii() and rid.isalnum()) or rid in used_ids:
            rid = uuid.uuid4().hex[:8]
            while rid in used_ids:
                rid = uuid.uuid4().hex[:8]
        used_ids.add(rid)
        out.append({'id': rid, 'words': words, 'exact': bool(r.get('exact')),
                    'reply': reply, 'say': bool(r.get('say')), 'read': bool(r.get('read', True)),
                    'on': bool(r.get('on', True)), 'cd': max(5, min(3600, cd))})
    return out


def fit_danmaku(template, name, limit=20):
    """拼出适合 B 站发弹幕的回复：优先缩短 {name}，尽量不超普通号 20 字上限"""
    if limit <= 0:
        return ''
    tpl = str(template or '')
    nm = str(name or '')
    full = tpl.replace('{name}', nm)
    if len(full) <= limit or '{name}' not in tpl:
        return full[:limit]
    count = tpl.count('{name}')
    base_len = len(tpl) - count * len('{name}')
    budget = max(0, (limit - base_len) // count)
    if budget <= 0:
        return tpl.replace('{name}', '')[:limit]
    short_name = nm if len(nm) <= budget else (nm[:budget - 1] + '…' if budget > 1 else nm[:1])
    return tpl.replace('{name}', short_name)[:limit]


class Keywords:
    def __init__(self, path, write_json):
        self.path, self.write_json = path, write_json
        self.rules = []
        self._compiled = []  # [(rule, tuple(lower_words), tuple(reply_parts))]
        self.last = {}       # 规则 id -> 上次回的时间
        self.last_user = {}  # (规则 id, uid) -> 上次回的时间
        self.last_pick = {}  # 规则 id -> 上次随机抽中的文案（避免连抽同一句）
        if path:
            try:
                with open(path, encoding='utf-8') as f:
                    self.rules = clean_rules(json.load(f).get('rules', []))
            except (OSError, ValueError, AttributeError):
                self.rules = []
        self._compile()

    def _compile(self):
        self._compiled = [
            (r, tuple(w.lower() for w in r['words']), tuple(split_replies(r.get('reply'))))
            for r in self.rules
        ]

    def set(self, rules):
        self.rules = clean_rules(rules)
        self._compile()
        if self.path:
            os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
            self.write_json(self.path, {'rules': self.rules})
        return self.rules

    def _pick_reply(self, r, parts=None):
        parts = split_replies(r.get('reply')) if parts is None else parts
        if not parts:
            return ''
        if len(parts) == 1:
            return parts[0]
        prev = self.last_pick.get(r['id'])
        pool = [p for p in parts if p != prev] or parts
        picked = random.choice(pool)
        self.last_pick[r['id']] = picked
        return picked

    def match(self, item, now=None):
        """这条弹幕触发了哪些规则：[(规则副本含 _picked, 要说的话)]"""
        now = time.time() if now is None else now
        text = str(item.get('text') or '').strip()
        if not text:
            return []
        low = text.lower()
        hits = []
        if len(self._compiled) != len(self.rules):
            self._compile()
        for r, low_words, reply_parts in self._compiled:
            if not r['on'] or not (r['say'] or r['read']):
                continue
            ok = (low in low_words) if r['exact'] else any(w in low for w in low_words)
            if not ok:
                continue
            uk = (r['id'], item.get('uid'))
            if now - self.last.get(r['id'], float('-inf')) < r['cd'] or now - self.last_user.get(uk, float('-inf')) < PER_USER_CD:
                continue
            self.last[r['id']] = now
            self.last_user[uk] = now
            if len(self.last_user) > 5000:
                self.last_user = {k: t for k, t in self.last_user.items() if now - t < PER_USER_CD}
            picked = self._pick_reply(r, reply_parts)
            hits.append(({**r, '_picked': picked}, picked.replace('{name}', str(item.get('name') or ''))[:40]))
        return hits
