"""机器人答谢（2026-12-02 用户要的，B 站评论区观众问能不能自动发弹幕谢礼物）：收到礼物、上舰、SC 时自动发一句感谢。

默认关。礼物要满多少钱才谢；连击的礼物等送完（最后一下之后 3 秒）再按总数谢一次；
两句之间至少隔几秒（B 站发弹幕太快会被风控）；排着的礼物感谢多了，合成一句「谢谢 A、B、C 的礼物」；
排太久（1 分钟）的就不发了，免得刷屏时谢得牛头不对马嘴。设置存在 data/thanks.json。
"""
import asyncio
import json
import math
import os
import re
import time

_PLACEHOLDER_RE = re.compile(r'\{([a-z]+)\}')

DEFAULTS = {
    'on': False, 'gift_on': True, 'guard_on': True, 'sc_on': True,
    'enter_on': False, 'enter_guard_only': False, 'follow_on': False, 'offline': False,
    'gift_min': 1.0, 'gap': 5, 'maxlen': 20,
    'gift': '谢谢 {name} 的{gift}×{num}', 'guard': '感谢 {name} 开通{level}！', 'sc': '谢谢 {name} 的醒目留言～',
    'enter': '欢迎 {name} 来到直播间～', 'follow': '谢谢 {name} 的关注～',
}
COMBO_WAIT = 3.0
STALE = 60
ENTER_STALE = 25
WELCOME_CD = 600


def clean(conf, old=None):
    out = dict(old or DEFAULTS)
    if not isinstance(conf, dict):
        raise ValueError('设置格式不对')
    for k in ('on', 'gift_on', 'guard_on', 'sc_on', 'enter_on', 'enter_guard_only', 'follow_on', 'offline'):
        if k in conf:
            out[k] = bool(conf[k])
    try:
        if 'gift_min' in conf:
            gm = float(conf['gift_min'])
            if not math.isfinite(gm):
                raise ValueError('数字填得不对')
            out['gift_min'] = max(0.0, min(100000.0, round(gm, 2)))
        if 'gap' in conf:
            out['gap'] = max(3, min(120, int(conf['gap'])))
        if 'maxlen' in conf:
            out['maxlen'] = 40 if int(conf['maxlen']) >= 40 else 30 if int(conf['maxlen']) >= 30 else 20
    except (TypeError, ValueError, OverflowError):
        raise ValueError('数字填得不对')
    for k in ('gift', 'guard', 'sc', 'enter', 'follow'):
        if k in conf:
            v = str(conf[k] or '').strip()[:60]
            if not v:
                raise ValueError('回复的话不能空着')
            out[k] = v
    return out


def fill(tpl, **kw):
    """单遍替换占位符，防止观众名字里含 {gift}/{num} 等触发二次替换注入。"""
    return _PLACEHOLDER_RE.sub(lambda m: str(kw[m.group(1)]) if m.group(1) in kw else m.group(0), str(tpl or ''))


class Thanks:
    def __init__(self, path, write_json, send, is_live, log):
        self.path, self.write_json, self.send, self.is_live, self.log = path, write_json, send, is_live, log
        self.conf = dict(DEFAULTS)
        try:
            with open(path, encoding='utf-8') as f:
                self.conf = clean(json.load(f))
        except (OSError, ValueError, TypeError):
            pass
        self.queue = []        # [(时间, 种类, 名字, 要说的话)]
        self.timers = {}       # 礼物 id -> 等连击送完的计时器
        self.welcomed = {}     # uid -> 上次自动欢迎的时间（防重复欢迎）
        self.wake = asyncio.Event()
        self.sent = 0

    def set(self, conf):
        self.conf = clean(conf, self.conf)
        if self.path:
            os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
            self.write_json(self.path, self.conf)
        if not self.conf['on']:
            self.queue.clear()
        return self.conf

    def ready(self, kind):
        c = self.conf
        return c['on'] and c.get(kind + '_on', False) and (c['offline'] or self.is_live())

    def short(self, text):
        n = self.conf['maxlen']
        return text if len(text) <= n else text[:n - 1] + '…'

    def push(self, kind, name, text):
        self.queue.append((time.time(), kind, name, self.short(text)))
        # 队列满了优先丢掉最旧的进房欢迎，不挤掉礼物 / 上舰 / SC 答谢
        while len(self.queue) > 20:
            drop = next((i for i, q in enumerate(self.queue) if q[1] == 'enter'), 0)
            self.queue.pop(drop)
        self.wake.set()

    # ---------- 订阅（server.py 接到事件总线上） ----------
    def on_gift(self, item):
        if not self.ready('gift') or item.get('source') == '下播' or item.get('plat'):
            return
        key = item.get('id')
        if key is None:
            key = f"anon-{item.get('uid', 0)}-{item.get('gift', '')}"
        old = self.timers.pop(key, None)
        if old:
            old.cancel()

        def fire():
            self.timers.pop(key, None)
            if (item.get('yuan') or 0) < self.conf['gift_min'] or not self.ready('gift'):
                return
            self.push('gift', item.get('name', ''), fill(self.conf['gift'], name=item.get('name', ''), gift=item.get('gift', ''),
                                                          num=item.get('num', 1), yuan=item.get('yuan', 0)))
        self.timers[key] = asyncio.get_event_loop().call_later(COMBO_WAIT, fire)

    def on_guard(self, item):
        if not self.ready('guard') or item.get('source') == '下播' or item.get('plat'):
            return
        self.push('guard', item.get('name', ''), fill(self.conf['guard'], name=item.get('name', ''), level=item.get('level_name', '舰长'),
                                                       num=item.get('num', 1), unit=item.get('unit', '月')))

    def on_sc(self, item):
        if not self.ready('sc') or item.get('source') or item.get('plat'):
            return  # 断线补录的 SC 不谢（早就过去了）
        self.push('sc', item.get('name', ''), fill(self.conf['sc'], name=item.get('name', ''), price=item.get('price', 0)))

    def on_enter(self, item):
        if item.get('plat') or item.get('source') == '下播':
            return
        name = str(item.get('name') or '').strip()
        if not name:
            return
        kind = item.get('kind') or 'enter'
        if kind == 'enter':
            if not self.ready('enter'):
                return
            if self.conf.get('enter_guard_only') and not item.get('guard'):
                return
            uid = item.get('uid') or name
            now = time.time()
            if now - self.welcomed.get(uid, 0) < WELCOME_CD:
                return
            self.welcomed[uid] = now
            if len(self.welcomed) > 2000:
                self.welcomed = {k: t for k, t in self.welcomed.items() if now - t < WELCOME_CD}
            self.push('enter', name, fill(self.conf['enter'], name=name))
        elif kind == 'follow':
            if not self.ready('follow'):
                return
            self.push('follow', name, fill(self.conf['follow'], name=name))

    # ---------- 一句一句发 ----------
    def _batch(self, kind, prefix, suffix):
        items = [q for q in self.queue if q[1] == kind]
        names, used = [], []
        for q in items:
            nm = q[2]
            if nm in names:
                used.append(q)
                continue
            cand = prefix + '、'.join(names + [nm]) + suffix
            if names and len(cand) > self.conf['maxlen']:
                break
            names.append(nm)
            used.append(q)
        for q in used:
            self.queue.remove(q)
        if len(names) == 1 and used:
            return used[0][3]
        return self.short(prefix + '、'.join(names) + suffix)

    def next_text(self):
        now = time.time()
        self.queue = [q for q in self.queue if now - q[0] < (ENTER_STALE if q[1] == 'enter' else STALE)]
        if not self.queue:
            return ''
        # 礼物 / 上舰 / SC / 关注优先于进房欢迎，不让欢迎耽误答谢
        idx = next((i for i, q in enumerate(self.queue) if q[1] != 'enter'), 0)
        head = self.queue[idx]
        if head[1] == 'gift' and sum(1 for q in self.queue if q[1] == 'gift') >= 2:
            return self._batch('gift', '谢谢 ', ' 的礼物～')
        if head[1] == 'enter' and sum(1 for q in self.queue if q[1] == 'enter') >= 2:
            return self._batch('enter', '欢迎 ', ' 来到直播间～')
        if head[1] == 'follow' and sum(1 for q in self.queue if q[1] == 'follow') >= 2:
            return self._batch('follow', '谢谢 ', ' 的关注～')
        return self.queue.pop(idx)[3]

    async def run(self):
        while True:
            if not self.queue:
                self.wake.clear()
                await self.wake.wait()
            text = self.next_text()
            if not text:
                continue
            try:
                ok, why = await self.send(text)
                if ok:
                    self.sent += 1
                else:
                    self.log.info('机器人答谢没发出去：%s', why)
            except Exception as e:  # 发不出去不影响别的
                self.log.info('机器人答谢没发出去：%s', e)
            await asyncio.sleep(self.conf['gap'])
