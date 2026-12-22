"""Windows 内置系统语音合成后端（2026-11-29 独立客户端改造）。

通过 Windows 自带的 .NET System.Speech（SAPI）在单个常驻后台 PowerShell 进程里把文字合成 WAV 字节，
由 /api/tts 返回给页面用 <audio> 播放：
- 不依赖浏览器的 window.speechSynthesis（解决精简 Windows / WebView2 里语音列表为空或不出声的问题）
- 不需要联网、不增加任何第三方 Python 依赖
- 常驻单进程 + 内存 LRU 缓存，首句之外延迟仅几十毫秒；雾幕退出时自动关闭。
"""
import asyncio
import base64
import collections
import json
import logging
import os
import sys

log = logging.getLogger('sys_tts')

MAX_CHARS = 150
CACHE_ITEMS = 64
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0

PS_WORKER = r"""
[Console]::InputEncoding = [Text.Encoding]::UTF8
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voices = @()
foreach ($v in $synth.GetInstalledVoices()) {
  if ($v.Enabled) {
    $vi = $v.VoiceInfo
    $voices += @{ id = $vi.Name; name = $vi.Name; lang = $vi.Culture.Name }
  }
}
[Console]::Out.WriteLine((@{ voices = $voices } | ConvertTo-Json -Compress -Depth 4))
[Console]::Out.Flush()
while (($line = [Console]::In.ReadLine()) -ne $null) {
  if (-not $line.Trim()) { continue }
  try {
    $req = $line | ConvertFrom-Json
    if ($req.voice) {
      $target = [string]$req.voice
      try {
        $synth.SelectVoice($target)
      } catch {
        $matched = $null
        foreach ($iv in $synth.GetInstalledVoices()) {
          if ($iv.Enabled -and $iv.VoiceInfo.Name.Equals($target, [System.StringComparison]::OrdinalIgnoreCase)) {
            $matched = $iv.VoiceInfo.Name; break
          }
        }
        if ($matched) { $synth.SelectVoice($matched) } else { throw "找不到系统语音：$target" }
      }
    }
    $r = [int]$req.rate
    if ($r -lt -10) { $r = -10 } elseif ($r -gt 10) { $r = 10 }
    $synth.Rate = $r
    $ms = New-Object System.IO.MemoryStream
    $synth.SetOutputToWaveStream($ms)
    $synth.Speak([string]$req.text)
    $synth.SetOutputToNull()
    $b64 = [Convert]::ToBase64String($ms.ToArray())
    $ms.Dispose()
    [Console]::Out.WriteLine((@{ wav = $b64 } | ConvertTo-Json -Compress))
  } catch {
    [Console]::Out.WriteLine((@{ error = $_.Exception.Message } | ConvertTo-Json -Compress))
  }
  [Console]::Out.Flush()
}
"""


def speed_to_sapi_rate(speed):
    """网页语速（0.5~2.0，1.0 正常）换算成 SAPI Rate（-10~10）"""
    try:
        s = float(speed or 1.0)
    except (TypeError, ValueError):
        s = 1.0
    s = min(2.0, max(0.5, s))
    return max(-6, min(8, int(round((s - 1.0) * 6))))


def sort_voices(rows):
    """把中文语音排在前面，并去重清理字段"""
    out = []
    seen = set()
    for v in rows or []:
        if not isinstance(v, dict):
            continue
        vid = str(v.get('id') or v.get('name') or '').strip()
        if not vid or vid in seen:
            continue
        seen.add(vid)
        lang = str(v.get('lang') or '').strip()
        out.append({'id': vid, 'name': str(v.get('name') or vid).strip(), 'lang': lang})
    out.sort(key=lambda x: (0 if x['lang'].lower().startswith('zh') else 1, x['name']))
    return out


class SysTTS:
    """Windows 内置 SAPI 语音服务；非 Windows 下安全降级为空。"""

    def __init__(self, enabled=None):
        self.enabled = (sys.platform == 'win32') if enabled is None else bool(enabled)
        self.proc = None
        self.lock = asyncio.Lock()
        self._voices = []
        self._loaded = False
        self.cache = collections.OrderedDict()

    async def _ensure_started(self):
        if not self.enabled:
            return False
        if self.proc is not None and self.proc.returncode is None:
            return True
        self.close()
        try:
            import paths
            with paths.devnull_sink('ab') as sink:
                proc = await asyncio.create_subprocess_exec(
                    'powershell', '-NoProfile', '-NonInteractive', '-Command', PS_WORKER,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=sink,
                    limit=16 * 1024 * 1024,
                    creationflags=NO_WINDOW,
                )
            raw = await asyncio.wait_for(proc.stdout.readline(), timeout=15)
            if not raw:
                proc.terminate()
                return False
            data = json.loads(raw.decode('utf-8', 'replace'))
            self._voices = sort_voices(data.get('voices'))
            self._loaded = True
            self.proc = proc
            return True
        except Exception as e:
            log.info('Windows 内置语音未启用：%s', e)
            self._loaded = True
            self._voices = []
            return False

    async def voices(self):
        if not self.enabled:
            return []
        async with self.lock:
            if not self._loaded or (self.proc is not None and self.proc.returncode is not None):
                await self._ensure_started()
            return list(self._voices)

    async def speak(self, voice, text, speed=1.0):
        if not self.enabled:
            raise ValueError('当前系统不支持内置系统语音')
        text = ''.join(list(str(text or '').strip())[:MAX_CHARS])
        if not text:
            raise ValueError('没有文字')
        voice = str(voice or '').strip()[:120]
        rate = speed_to_sapi_rate(speed)
        key = (voice, text, rate)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        async with self.lock:
            if key in self.cache:
                return self.cache[key]
            if not await self._ensure_started():
                raise ValueError('内置系统语音启动失败')
            req = json.dumps({'voice': voice, 'text': text, 'rate': rate}, ensure_ascii=True) + '\n'
            try:
                self.proc.stdin.write(req.encode('utf-8'))
                await self.proc.stdin.drain()
                raw = await asyncio.wait_for(self.proc.stdout.readline(), timeout=15)
            except (OSError, asyncio.TimeoutError, ValueError) as e:
                self.close()
                raise ValueError(f'内置系统语音超时或断开：{e}')
            if not raw:
                self.close()
                raise ValueError('内置系统语音进程已退出')
            try:
                res = json.loads(raw.decode('utf-8', 'replace'))
            except ValueError:
                raise ValueError('内置系统语音返回格式不对')
            if res.get('error'):
                raise ValueError(str(res['error'])[:200])
            wav = base64.b64decode(res.get('wav') or '')
            if wav[:4] != b'RIFF':
                raise ValueError('内置系统语音没有返回有效音频')
            self.cache[key] = wav
            while len(self.cache) > CACHE_ITEMS:
                self.cache.popitem(last=False)
            return wav

    def close(self):
        proc = self.proc
        self.proc = None
        if proc is not None and proc.returncode is None:
            try:
                proc.terminate()
            except OSError:
                pass
