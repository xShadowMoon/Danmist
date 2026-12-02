"""机器人答谢（2026-12-02 用户要的，B 站评论区观众问能不能自动发弹幕谢礼物）：收到礼物、上舰、SC 时自动发一句感谢。

默认关。礼物要满多少钱才谢；连击的礼物等送完（最后一下之后 3 秒）再按总数谢一次；
两句之间至少隔几秒（B 站发弹幕太快会被风控）；排着的礼物感谢多了，合成一句「谢谢 A、B、C 的礼物」；
排太久（1 分钟）的就不发了，免得刷屏时谢得牛头不对马嘴。设置存在 data/thanks.json。
"""
import asyncio
import json
import os
import time

DEFAULTS = {
    'on': False, 'gift_on': True, 'guard_on': True, 'sc_on': True, 'offline': False,
    'gift_min': 1.0, 'gap': 5, 'maxlen': 20,
    'gift': '谢谢 {name} 的{gift}×{num}', 'guard': '感谢 {name} 开通{level}！', 'sc': '谢谢 {name} 的醒目留言～',
}
COMBO_WAIT = 3.0
STALE = 60


def clean(conf, old=None):
    out = dict(old or DEFAULTS)
    if not isinstance(conf, dict):
        raise ValueError('设置格式不对')
    for k in ('on', 'gift_on', 'guard_on', 'sc_on', 'offline'):
        if k in conf:
            out[k] = bool(conf[k])
    try:
        if 'gift_min' in conf:
            out['gift_min'] = max(0.0, min(100000.0, round(float(conf['gift_min']), 2)))
        if 'gap' in conf:
            out['gap'] = max(3, min(120, int(conf['gap'])))
        if 'maxlen' in conf:
            out['maxlen'] = 40 if int(conf['maxlen']) >= 40 else 30 if int(conf['maxlen']) >= 30 else 20
    except (TypeError, ValueError):
        raise ValueError('数字填得不对')
    for k in ('gift', 'guard', 'sc'):
        if k in conf:
            v = str(conf[k] or '').strip()[:60]
            if not v:
                raise ValueError('感谢的话不能空着')
            out[k] = v
    return out


def fill(tpl, **kw):
    text = tpl
    for k, v in kw.items():
        text = text.replace('{' + k + '}', str(v))
    return text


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
        self.wake = asyncio.Event()
        self.sent = 0

    def set(self, conf):
        self.conf = clean(conf, self.conf)
        if self.path:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            self.write_json(self.path, self.conf)
        if not self.conf['on']:
            self.queue.clear()
        return self.conf

    def ready(self, kind):
        c = self.conf
        return c['on'] and c.get(kind + '_on', True) and (c['offline'] or self.is_live())

    def short(self, text):
        n = self.conf['maxlen']
        return text if len(text) <= n else text[:n - 1] + '…'

    def push(self, kind, name, text):
        self.queue.append((time.time(), kind, name, self.short(text)))
        del self.queue[:-20]
        self.wake.set()

    # ---------- 订阅（server.py 接到事件总线上） ----------
    def on_gift(self, item):
        if not self.ready('gift') or item.get('source') == '下播' or item.get('plat'):
            return
        key = item.get('id')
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
        if not self.ready('guard') or item.get('source') == '下播':
            return
        self.push('guard', item.get('name', ''), fill(self.conf['guard'], name=item.get('name', ''), level=item.get('level_name', '舰长'),
                                                       num=item.get('num', 1), unit=item.get('unit', '月')))

    def on_sc(self, item):
        if not self.ready('sc') or item.get('source') or item.get('plat'):
            return  # 断线补录的 SC 不谢（早就过去了）
        self.push('sc', item.get('name', ''), fill(self.conf['sc'], name=item.get('name', ''), price=item.get('price', 0)))

    # ---------- 一句一句发 ----------
    def next_text(self):
        now = time.time()
        self.queue = [q for q in self.queue if now - q[0] < STALE]
        if not self.queue:
            return ''
        gifts = [q for q in self.queue if q[1] == 'gift']
        if len(gifts) >= 2 and self.queue[0][1] == 'gift':
            # 排着好几个礼物感谢：合成一句，放得下几个名字就放几个
            names, used = [], []
            for q in gifts:
                cand = '谢谢 ' + '、'.join(names + [q[2]]) + ' 的礼物～'
                if names and len(cand) > self.conf['maxlen']:
                    break
                names.append(q[2])
                used.append(q)
            for q in used:
                self.queue.remove(q)
            return self.short('谢谢 ' + '、'.join(names) + ' 的礼物～')
        return self.queue.pop(0)[3]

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
