// 放歌（2026-11-25）：弹幕点歌直接放的播放器。雾幕自己的窗口和 OBS 的 /obs-music 页面都用它。
// 服务器说现在放哪首、从什么时候开始放；这里只管去拿地址、对上进度放出来。几个页面同时开着各放各的，进度一样。
// 2026-11-26：音量跟着点歌姬面板上的音量条（m.vol）；换歌时渐入、快放完和切歌时渐出；
//             响度均衡（m.norm）：一直量着这首歌有多响，太响的压一点、太小的抬一点（音频经雾幕转一手，同源才量得到）
class MusicPlayer {
  constructor(base = '') {
    this.base = base;
    this.audio = new Audio();
    this.audio.preload = 'auto';
    this.cur = '';
    this.curId = '';
    this.retriedKey = '';
    this.failedKey = '';
    this.seq = 0;
    this.vol = 0.8;     // 面板上的音量
    this.scale = 1;     // OBS 网址里的 vol（只在 OBS 放歌源上用，跟面板上的乘起来）
    this.fade = 1;      // 渐入渐出：0 ~ 1
    this.norm = true;
    this.on = false;
    this.fadeT = 0;
    this.goT = 0;
    this.goFn = null;
    this.fadingOut = false;
    this.needResume = false;
    this.ctx = null;    // 响度均衡用的 Web Audio（开启响度均衡时才建）
    this.audio.addEventListener('error', () => {
      if (!this.audio.getAttribute('src')) return;
      const failedKey = this.cur, failedId = this.curId, seq = this.seq;
      if (!failedKey || !failedId) return;
      const code = this.audio.error?.code || 0;
      if (code === 1) return;  // 切歌或停播触发的 MEDIA_ERR_ABORTED 不算失败
      if (this.retriedKey !== failedKey) {
        this.retriedKey = failedKey;
        this.cur = '';
        this.curId = '';
        this._load(failedId, failedKey, seq, false, true);
        return;
      }
      this.failedKey = failedKey;
      this.cur = '';
      this.curId = '';
      this._reportFail(failedId, code);
    });
    this.audio.addEventListener('timeupdate', () => {  // 最后 2 秒渐出（避开刚起播或时长异常时误静音）
      const a = this.audio, left = a.duration - a.currentTime;
      if (isFinite(a.duration) && a.duration > 5 && a.currentTime > 3 && left > 0 && left < 2 && this.fade > 0 && !this.fadingOut) {
        this.fadingOut = true;
        this.ramp(0, Math.max(200, left * 1000));
      }
    });
  }
  async _reportFail(id, code) {
    let detail = '';
    try {
      const r = await fetch(this.base + 'api/music/url?id=' + encodeURIComponent(id) + '&err=1', { cache: 'no-store' });
      const j = await r.json();
      detail = String(j?.stream_err || '').trim();
    } catch {}
    if (!detail) {
      detail = code === 3 ? '音频解码失败，可点「换」切其他版本'
        : code === 2 ? '音频流中断，请检查网络或代理'
        : '可能链接失效、平台限流或需重新登录音乐账号';
    }
    this.onFail?.(`这首歌的音频加载失败（${detail}）`);
  }
  graph() {
    if (this.ctx || !this.norm || !window.AudioContext) return;
    try {
      const c = new AudioContext();
      const src = c.createMediaElementSource(this.audio);
      this.an = c.createAnalyser(); this.an.fftSize = 2048;
      this.ng = c.createGain();                                   // 响度均衡的增益
      const comp = c.createDynamicsCompressor();                  // 抬上去以后别破音
      comp.threshold.value = -6; comp.ratio.value = 8; comp.attack.value = 0.003; comp.release.value = 0.25;
      this.mg = c.createGain();                                   // 音量 × 渐入渐出
      src.connect(this.an); src.connect(this.ng); this.ng.connect(comp); comp.connect(this.mg); this.mg.connect(c.destination);
      this.ctx = c; this.buf = new Float32Array(this.an.fftSize); this.loud = null;
      if (typeof outDev === 'string' && outDev && c.setSinkId) c.setSinkId(outDev).catch(() => {});  // 设置 → 朗读 → 声音从哪出
      setInterval(() => this.measure(), 250);
    } catch { this.ctx = null; }
  }
  setOutputDevice(id) {
    const dev = id || '';
    if (this.ctx && typeof this.ctx.setSinkId === 'function') this.ctx.setSinkId(dev).catch(() => {});
    else if (typeof this.audio.setSinkId === 'function') this.audio.setSinkId(dev).catch(() => {});
  }
  unlock() {
    if (!this.on || !this.cur) return;
    if (this.ctx?.state === 'suspended') this.ctx.resume().catch(() => {});
    if (this.needResume) {
      this.needResume = false;
      this.audio.play().then(() => {
        if (this.fade < 1 && !this.fadingOut) this.ramp(1, 500);
      }).catch(() => { this.needResume = true; });
    } else if (!this.audio.paused && this.fade === 0 && !this.fadingOut) {
      this.ramp(1, 400);
    }
  }
  clearPending() {
    clearTimeout(this.goT); this.goT = 0;
    if (this.goFn) { this.audio.removeEventListener('loadedmetadata', this.goFn); this.goFn = null; }
  }
  measure() {
    if (!this.ctx || this.audio.paused) return;
    this.an.getFloatTimeDomainData(this.buf);
    let s = 0; for (const x of this.buf) s += x * x;
    const db = 10 * Math.log10(s / this.buf.length + 1e-12);
    if (db < -50) return;  // 安静的地方不算
    const k = this.loud == null ? 1 : (this.audio.currentTime < 4 ? 0.25 : 0.03);  // 刚开始快点对上，之后慢慢跟
    this.loud = this.loud == null ? db : this.loud + (db - this.loud) * k;
    const want = this.norm ? Math.max(0.4, Math.min(2.5, Math.pow(10, (-18 - this.loud) / 20))) : 1;
    this.ng.gain.setTargetAtTime(want, this.ctx.currentTime, 0.6);
  }
  apply() {
    const v = Math.max(0, Math.min(1, this.vol * this.scale * this.fade));
    if (this.ctx) { this.audio.volume = 1; this.mg.gain.value = v; } else this.audio.volume = v;
  }
  setVolume(v) { this.vol = Math.max(0, Math.min(1, v)); this.apply(); }
  ramp(to, ms) {
    clearInterval(this.fadeT);
    if (this._fadeDone) { const d = this._fadeDone; this._fadeDone = null; d(); }
    const from = this.fade, t0 = performance.now();
    return new Promise(done => {
      this._fadeDone = done;
      this.fadeT = setInterval(() => {
        const k = Math.min(1, (performance.now() - t0) / Math.max(1, ms));
        this.fade = from + (to - from) * k; this.apply();
        if (k >= 1) { clearInterval(this.fadeT); this._fadeDone = null; done(); }
      }, 40);
    });
  }
  async stop() {
    const seq = ++this.seq;
    this.clearPending();
    this.needResume = false;
    this.fadingOut = false;
    this.retriedKey = '';
    this.failedKey = '';
    if (!this.audio.paused) await this.ramp(0, 500);
    if (seq !== this.seq) return;
    this.audio.pause(); this.audio.removeAttribute('src'); this.audio.load(); this.cur = ''; this.curId = '';
  }
  async _load(id, key, seq, switching, refresh) {
    this.clearPending();
    this.needResume = false;
    this.fadingOut = false;
    this.cur = key;
    this.curId = id;
    let j;
    try {
      const q = 'api/music/url?id=' + encodeURIComponent(id) + (refresh ? '&refresh=1' : '');
      j = await (await fetch(this.base + q, { cache: 'no-store' })).json();
    } catch {
      if (seq === this.seq) { this.cur = ''; this.curId = ''; }
      return;
    }
    if (seq !== this.seq || this.cur !== key) return;
    if (!j.url) {
      this.cur = '';
      this.curId = '';
      this.failedKey = key;
      if (j.err) this.onFail?.(j.err);
      return;
    }
    if (switching) await this.ramp(0, 500);  // 切歌：先把上一首渐出
    if (seq !== this.seq || this.cur !== key || !this.on) return;
    const a = this.audio;
    if (this.norm) this.graph();
    if (this.ctx?.state === 'suspended') {
      try { await this.ctx.resume(); } catch {}
    }
    this.loud = null;
    this.fadingOut = false;
    let src = /^https?:/.test(j.url) ? j.url : this.base + j.url;
    if (refresh) src += (src.includes('?') ? '&' : '?') + 'r=' + Date.now();
    a.src = src;
    this.fade = 0; this.apply();
    const t0 = performance.now();
    const go = async () => {
      if (seq !== this.seq || this.cur !== key || !this.on) return;
      const pos = j.now - j.start + (performance.now() - t0) / 1000;
      if (pos < 0) { this.goT = setTimeout(go, -pos * 1000); return; }
      try { if (pos > 0.3 && (!isFinite(a.duration) || pos < a.duration - 1)) a.currentTime = pos; } catch {}
      if (this.ctx?.state === 'suspended') {
        try { await this.ctx.resume(); } catch {}
      }
      if (seq !== this.seq || this.cur !== key || !this.on) return;
      try {
        await a.play();
        if (seq !== this.seq || this.cur !== key) return;
        if (this.ctx && this.ctx.state !== 'running') {
          this.needResume = true;
          this.blocked?.();
          return;
        }
        this.needResume = false;
        this.ramp(1, 1000);
      } catch {
        if (seq !== this.seq) return;
        this.needResume = true;
        this.blocked?.();
      }
    };
    this.goFn = go;
    if (a.readyState >= 1) { this.goFn = null; go(); }
    else a.addEventListener('loadedmetadata', go, { once: true });
  }
  async update(m) {
    if (m && typeof m.vol === 'number') this.setVolume(m.vol / 100);
    if (m && typeof m.norm === 'boolean') this.norm = m.norm;
    const now = m?.list?.find(x => x.state === 'play');
    if (!this.on || !m?.on || m.mode !== 'web' || !now) { if (this.cur || this.failedKey) this.stop(); return; }
    const key = `${now.id}:${now.sid || ''}:${Math.round((now.start || 0) * 10)}`;
    if (key === this.cur) {
      if (this.needResume) this.unlock();
      return;
    }
    if (key === this.failedKey) return;
    const seq = ++this.seq;
    const switching = !!this.cur && !this.audio.paused;
    this.failedKey = '';
    this._load(now.id, key, seq, switching, false);
  }
}
