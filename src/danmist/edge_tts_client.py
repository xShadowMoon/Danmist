"""Microsoft Edge 神经语音（Edge-TTS）纯 aiohttp 客户端（无需额外第三方依赖）。

直接复用雾幕已有的 aiohttp 与微软 Edge 朗读 WebSocket 接口通信，返回 MP3 字节流供前端 <audio> 播放：
- 支持中文（晓晓、晓伊、云希、云健、云夏、云扬、东北/陕西/粤语/台湾腔）及日/英常用神经音色
- 自动支持语速与音调调节、内存 LRU 缓存、并发保护与熔断降级（断网或接口波动时自动退回系统/浏览器语音）
- 若本机系统时间偏差导致 403，自动按响应 Date 头校准时钟偏移并重试一次
"""
import asyncio
import collections
import email.utils
import hashlib
import logging
import os
import re
import time
import urllib.request
import uuid
from xml.sax.saxutils import escape as xml_escape

import aiohttp

from breaker import Breaker

try:
    import edge_tts as _edge_tts_pkg
except ImportError:
    _edge_tts_pkg = None

log = logging.getLogger('edge_tts')

TRUSTED_CLIENT_TOKEN = '6A5AA1D4EAFF4E9FB37E23D68491D6F4'
CHROMIUM_FULL_VERSION = '143.0.3650.75'
CHROMIUM_MAJOR = CHROMIUM_FULL_VERSION.split('.')[0]
SEC_MS_GEC_VERSION = f'1-{CHROMIUM_FULL_VERSION}'
_DEFAULT_WSS_URL = 'wss://speech.platform.bing.com/consumer/speech/synthesize/readaloud/edge/v1'
WSS_URL = _DEFAULT_WSS_URL
WIN_EPOCH = 11644473600

MAX_CHARS = 150
CACHE_ITEMS = 64
MAX_WAITING = 6
TIMEOUT_SEC = 12.0

VOICE_ID_RE = re.compile(r'^[a-z]{2,3}-[A-Z]{2}(?:-[A-Za-z0-9]+)+Neural$')
_SHORT_VOICE_RE = re.compile(r'^([a-z]{2,}(?:-[A-Z][a-z]{3})?)-([A-Z]{2,})-(.+Neural)$')

# 精选高质量微软神经音色（中文优先，无需联网拉取全量列表，秒开即可选）
CURATED_VOICES = [
    {'id': 'zh-CN-XiaoxiaoNeural', 'name': '晓晓（女 · 温暖自然 · 推荐）', 'lang': 'zh-CN'},
    {'id': 'zh-CN-XiaoyiNeural', 'name': '晓伊（女 · 活泼二次元）', 'lang': 'zh-CN'},
    {'id': 'zh-CN-YunxiNeural', 'name': '云希（男 · 阳光青年）', 'lang': 'zh-CN'},
    {'id': 'zh-CN-YunjianNeural', 'name': '云健（男 · 沉稳播音）', 'lang': 'zh-CN'},
    {'id': 'zh-CN-YunxiaNeural', 'name': '云夏（少年 · 可爱）', 'lang': 'zh-CN'},
    {'id': 'zh-CN-YunyangNeural', 'name': '云扬（男 · 专业新闻）', 'lang': 'zh-CN'},
    {'id': 'zh-CN-liaoning-XiaobeiNeural', 'name': '晓北（女 · 东北方言）', 'lang': 'zh-CN'},
    {'id': 'zh-CN-shaanxi-XiaoniNeural', 'name': '晓妮（女 · 陕西方言）', 'lang': 'zh-CN'},
    {'id': 'zh-HK-HiuMaanNeural', 'name': '曉曼（女 · 粤语）', 'lang': 'zh-HK'},
    {'id': 'zh-TW-HsiaoChenNeural', 'name': '曉臻（女 · 台湾腔）', 'lang': 'zh-TW'},
    {'id': 'ja-JP-NanamiNeural', 'name': 'Nanami（女 · 日语）', 'lang': 'ja-JP'},
    {'id': 'en-US-JennyNeural', 'name': 'Jenny（女 · 英语）', 'lang': 'en-US'},
]


class EdgeTTSError(Exception):
    pass


class EdgeTTSBusy(Exception):
    pass


def format_voice_name(voice):
    """把短名（如 zh-CN-XiaoxiaoNeural / zh-CN-liaoning-XiaobeiNeural）转为微软 SSML 要求的完整音色名。"""
    v = str(voice or '').strip()
    m = _SHORT_VOICE_RE.fullmatch(v)
    if not m:
        return v
    lang, region, name = m.group(1), m.group(2), m.group(3)
    if '-' in name:
        sub, _, name = name.partition('-')
        region = f'{region}-{sub}'
    return f'Microsoft Server Speech Text to Speech Voice ({lang}-{region}, {name})'


def _system_http_proxy():
    """读取环境变量或 Windows 系统代理（仅返回 http/https 代理，避免 socks 协议导致 aiohttp 报错）。"""
    for k in ('HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy'):
        val = (os.environ.get(k) or '').strip()
        if val.startswith(('http://', 'https://')):
            return val
    try:
        proxies = urllib.request.getproxies()
        for k in ('https', 'http'):
            val = (proxies.get(k) or '').strip()
            if val.startswith(('http://', 'https://')):
                return val
    except Exception:
        pass
    return None


def sec_ms_gec(now=None, clock_skew=0.0):
    """生成微软 Edge Read Aloud 所需的 Sec-MS-GEC 令牌（5 分钟窗口 SHA-256）。"""
    ticks = (time.time() if now is None else float(now)) + float(clock_skew or 0.0) + WIN_EPOCH
    ticks -= ticks % 300
    ticks_100ns = int(ticks * 1e7)
    raw = f'{ticks_100ns}{TRUSTED_CLIENT_TOKEN}'.encode('ascii')
    return hashlib.sha256(raw).hexdigest().upper()


def speed_to_rate_str(speed):
    """语速倍率（0.5~2.0，1.0 正常）转为 SSML rate 百分比字符串，如 '+15%' / '-10%'。"""
    try:
        s = float(speed or 1.0)
    except (TypeError, ValueError):
        s = 1.0
    s = min(2.0, max(0.5, s))
    pct = int(round((s - 1.0) * 100))
    return f'{pct:+d}%'


def pitch_to_hz_str(pitch):
    """音调倍率（0.5~1.6，1.0 正常）转为 SSML pitch Hz 字符串，如 '+0Hz' / '+12Hz'。"""
    try:
        p = float(pitch if pitch not in (None, '') else 1.0)
    except (TypeError, ValueError):
        p = 1.0
    p = min(1.6, max(0.5, p))
    hz = int(round((p - 1.0) * 50))
    return f'{hz:+d}Hz'


def build_ssml(voice, text, rate_str='+0%', pitch_str='+0Hz'):
    safe_text = xml_escape(str(text or ''))
    full_voice = format_voice_name(voice)
    return (
        "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>"
        f"<voice name='{full_voice}'>"
        f"<prosody pitch='{pitch_str}' rate='{rate_str}' volume='+0%'>{safe_text}</prosody>"
        "</voice></speak>"
    )


def _rfc_date():
    return time.strftime('%a %b %d %Y %H:%M:%S GMT+0000 (Coordinated Universal Time)', time.gmtime())


def _clean_text(text):
    # 去掉 SSML 不允许的控制字符
    s = ''.join(ch for ch in str(text or '') if ch >= ' ' or ch in '\t\n')
    return ''.join(list(s.strip())[:MAX_CHARS])


class EdgeTTS:
    """Edge 神经语音合成器（线程安全单实例，配合 aiohttp.ClientSession 使用）。"""

    def __init__(self, enabled=True):
        self.enabled = bool(enabled)
        self.clock_skew = 0.0
        self.breaker = Breaker('Edge 神经语音')
        self.waiting = 0
        self.cache = collections.OrderedDict()

    def voices(self):
        return list(CURATED_VOICES) if self.enabled else []

    async def speak(self, session, voice, text, speed=1.0, pitch=1.0):
        if not self.enabled:
            raise EdgeTTSError('Edge 神经语音未启用')
        voice = str(voice or '').strip()
        if not VOICE_ID_RE.fullmatch(voice):
            raise EdgeTTSError('不支持的 Edge 音色')
        clean = _clean_text(text)
        if not clean:
            raise EdgeTTSError('没有文字')
        rate_str = speed_to_rate_str(speed)
        pitch_str = pitch_to_hz_str(pitch)
        key = (voice, clean, rate_str, pitch_str)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        if self.waiting >= MAX_WAITING:
            raise EdgeTTSBusy('Edge 语音排队过多，已自动切换备用语音')
        if not self.breaker.ready():
            raise EdgeTTSBusy(f'Edge 语音刚才连接失败，先歇 {self.breaker.left()} 秒')
        self.waiting += 1
        try:
            try:
                audio = await self._synth_with_retry(session, voice, clean, rate_str, pitch_str)
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                self.breaker.fail()
                raise EdgeTTSError(f'Edge 语音连接失败：{e or type(e).__name__}')
            except EdgeTTSError:
                self.breaker.fail()
                raise
            self.breaker.ok()
        finally:
            self.waiting -= 1
        if not audio:
            raise EdgeTTSError('Edge 语音未返回音频')
        self.cache[key] = audio
        while len(self.cache) > CACHE_ITEMS:
            self.cache.popitem(last=False)
        return audio

    async def _synth_via_pkg(self, voice, text, rate_str, pitch_str):
        proxy = _system_http_proxy()
        comm = _edge_tts_pkg.Communicate(
            text, voice, rate=rate_str, pitch=pitch_str,
            proxy=proxy, connect_timeout=10, receive_timeout=int(TIMEOUT_SEC),
        )
        chunks = []
        try:
            async with asyncio.timeout(TIMEOUT_SEC + 3):
                async for item in comm.stream():
                    if item.get('type') == 'audio' and item.get('data'):
                        chunks.append(item['data'])
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
            raise
        except Exception as e:
            raise EdgeTTSError(f'Edge 语音合成失败：{e or type(e).__name__}')
        return b''.join(chunks)

    async def _synth_with_retry(self, session, voice, text, rate_str, pitch_str):
        # 线上环境优先使用官方 edge-tts（已内置最新 v2 Sec-MS-GEC 令牌与时钟校准）；
        # 测试环境覆盖 WSS_URL 或未安装 edge-tts 时走内置直连客户端。
        if WSS_URL == _DEFAULT_WSS_URL and _edge_tts_pkg is not None:
            return await self._synth_via_pkg(voice, text, rate_str, pitch_str)
        try:
            return await self._synth_once(session, voice, text, rate_str, pitch_str)
        except aiohttp.WSServerHandshakeError as e:
            if e.status == 403 and e.headers and e.headers.get('Date'):
                try:
                    srv_ts = email.utils.parsedate_to_datetime(e.headers['Date']).timestamp()
                    self.clock_skew = srv_ts - time.time()
                    log.info('Edge 语音检测到时钟偏差 %.1f 秒，已自动校准重试', self.clock_skew)
                    return await self._synth_once(session, voice, text, rate_str, pitch_str)
                except Exception:
                    pass
            raise

    async def _synth_once(self, session, voice, text, rate_str, pitch_str):
        conn_id = uuid.uuid4().hex
        req_id = uuid.uuid4().hex
        muid = uuid.uuid4().hex.upper()
        gec = sec_ms_gec(clock_skew=self.clock_skew)
        url = (
            f'{WSS_URL}?TrustedClientToken={TRUSTED_CLIENT_TOKEN}'
            f'&Sec-MS-GEC={gec}&Sec-MS-GEC-Version={SEC_MS_GEC_VERSION}'
            f'&ConnectionId={conn_id}'
        )
        headers = {
            'Pragma': 'no-cache',
            'Cache-Control': 'no-cache',
            'Origin': 'chrome-extension://jdiccldimpdaibmpdkjnbmckianbfold',
            'Sec-WebSocket-Version': '13',
            'User-Agent': (
                f'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                f'(KHTML, like Gecko) Chrome/{CHROMIUM_MAJOR}.0.0.0 Safari/537.36 Edg/{CHROMIUM_MAJOR}.0.0.0'
            ),
            'Accept-Encoding': 'gzip, deflate, br',
            'Accept-Language': 'en-US,en;q=0.9',
            'Cookie': f'muid={muid};',
        }
        ts = _rfc_date()
        cfg_msg = (
            f'X-Timestamp:{ts}\r\n'
            'Content-Type:application/json; charset=utf-8\r\n'
            'Path:speech.config\r\n\r\n'
            '{"context":{"synthesis":{"audio":{"metadataoptions":{'
            '"sentenceBoundaryEnabled":"false","wordBoundaryEnabled":"false"},'
            '"outputFormat":"audio-24khz-48kbitrate-mono-mp3"}}}}\r\n'
        )
        ssml = build_ssml(voice, text, rate_str, pitch_str)
        ssml_msg = (
            f'X-RequestId:{req_id}\r\n'
            'Content-Type:application/ssml+xml\r\n'
            f'X-Timestamp:{ts}Z\r\n'
            'Path:ssml\r\n\r\n'
            f'{ssml}'
        )
        chunks = []
        ws_kwargs = {'headers': headers, 'compress': 15}
        if WSS_URL == _DEFAULT_WSS_URL:
            proxy = _system_http_proxy()
            if proxy:
                ws_kwargs['proxy'] = proxy
        if hasattr(aiohttp, 'ClientWSTimeout'):
            ws_kwargs['timeout'] = aiohttp.ClientWSTimeout(ws_receive=TIMEOUT_SEC)
        else:
            ws_kwargs['receive_timeout'] = TIMEOUT_SEC
        async with asyncio.timeout(TIMEOUT_SEC):
            async with session.ws_connect(url, **ws_kwargs) as ws:
                await ws.send_str(cfg_msg)
                await ws.send_str(ssml_msg)
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.BINARY:
                        data = msg.data
                        if len(data) < 2:
                            continue
                        hdr_len = int.from_bytes(data[:2], 'big')
                        hdr = data[2:2 + hdr_len]
                        if b'Path:audio' in hdr:
                            payload = data[2 + hdr_len:]
                            if payload:
                                chunks.append(payload)
                    elif msg.type == aiohttp.WSMsgType.TEXT:
                        if 'Path:turn.end' in msg.data:
                            break
                    elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                        break
        return b''.join(chunks)
