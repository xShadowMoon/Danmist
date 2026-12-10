// 雾幕主页面 · 语音朗读、提示声
// 这几个文件按顺序加载，共用同一套全局变量。加载时只能直接用前面文件里的东西，用后面文件的函数要放进回调里
/* ---------- 语音朗读（浏览器自带语音 + AI 音色） ---------- */
const synth = window.speechSynthesis;
const tts = { queue: [], cur: null, startedAt: 0, utt: null, audio: null };
let voices = [];
function loadVoices() { voices = synth ? synth.getVoices() : []; fillVoices(); }
function fillVoices() {
  const sel = $('voicesel');
  const voiceRank = v => /Xiaoxiao|晓晓/i.test(v.name) ? 0 : /Natural/i.test(v.name) ? 1 : /Yunxi|云希|Xiaoyi|晓伊/i.test(v.name) ? 2 : /Huihui|慧慧|Yaoyao|瑶瑶/i.test(v.name) ? 3 : v.localService ? 4 : 5;
  const zh = voices.filter(v => /^zh|cmn/i.test(v.lang)).sort((a, b) => voiceRank(a) - voiceRank(b));
  const rest = voices.filter(v => !/^zh|cmn/i.test(v.lang));
  // AI 音色（GPT-SoVITS）：ai:名字；Edge 神经语音（微软云端）：edge:ID；内置系统语音（Windows SAPI）：sys:名字
  const cur = cfg.tts.voice, ais = AI.voices.map(v => [v.id, v.name + (AI.online ? '' : '（服务没开）')]);
  if (isAiVoice(cur) && !ais.some(([id]) => 'ai:' + id === cur)) ais.push([cur.slice(3), cur.slice(3) + '（暂时用不了）']);
  const edges = AI.edgeVoices.map(v => [v.id, v.name]);
  if (isEdgeVoice(cur) && !edges.some(([id]) => 'edge:' + id === cur)) edges.push([cur.slice(5), cur.slice(5) + '（暂时用不了）']);
  const syss = AI.sysVoices.map(v => [v.id, v.name]);
  if (isSysVoice(cur) && !syss.some(([id]) => 'sys:' + id === cur)) syss.push([cur.slice(4), cur.slice(4) + '（暂时用不了）']);
  const zhLabel = v => `${v.name}${/Xiaoxiao|晓晓|Natural/i.test(v.name) ? '（推荐）' : v.localService ? '' : '（联网）'}`;
  const hasOpt = cur && (
    isAiVoice(cur) || isEdgeVoice(cur) || isSysVoice(cur) ||
    zh.some(v => v.name === cur) || rest.some(v => v.name === cur)
  );
  sel.innerHTML = '<option value="">自动（推荐，优先自然中文）</option>' +
    (cur && !hasOpt ? `<option value="${esc(cur)}">${esc(cur)}（正在加载或不可用）</option>` : '') +
    (edges.length ? '<optgroup label="Edge 神经语音（联网 · 自然推荐）">' + edges.map(([id, n]) => `<option value="edge:${esc(id)}">${esc(n)}</option>`).join('') + '</optgroup>' : '') +
    (ais.length ? '<optgroup label="AI 音色">' + ais.map(([id, n]) => `<option value="ai:${esc(id)}">${esc(n)}</option>`).join('') + '</optgroup>' : '') +
    (syss.length ? '<optgroup label="内置系统语音（离线免浏览器）">' + syss.map(([id, n]) => `<option value="sys:${esc(id)}">${esc(n)}</option>`).join('') + '</optgroup>' : '') +
    (zh.length ? '<optgroup label="浏览器中文语音">' + zh.map(v => `<option value="${esc(v.name)}">${esc(zhLabel(v))}</option>`).join('') + '</optgroup>' : '') +
    (rest.length ? '<optgroup label="其它语言">' + rest.map(v => `<option value="${esc(v.name)}">${esc(v.name)}</option>`).join('') + '</optgroup>' : '');
  sel.value = cur;
  if (sel.value !== cur) sel.value = '';
  drawAiRows();
}
function setVoiceTip(msg) {
  const el = $('voicetip');
  if (!el) return;
  el.textContent = msg || '';
  el.style.display = msg ? '' : 'none';
}
/* AI 音色 / Edge 神经语音 / 内置系统语音：网页把要念的字发给服务器（/api/tts），拿到音频用 <audio> 播放。
   正在念这一句时就把后面两句先合成好；合成失败、太慢（AI_WAIT）就这一句改用备用语音，不会卡住。 */
const AI = { voices: [], sysVoices: [], edgeVoices: [], online: false, failAt: 0, edgeFailAt: 0, sysFailAt: 0 };
const AI_WAIT = 10000;
const isAiVoice = v => String(v || '').startsWith('ai:');
const isEdgeVoice = v => String(v || '').startsWith('edge:');
const isSysVoice = v => String(v || '').startsWith('sys:');
const aiId = () => isAiVoice(cfg.tts.voice) ? cfg.tts.voice.slice(3) : '';
// 浏览器语音的语速默认 1.15 倍，AI / Edge / 内置语音 1 倍就是正常说话的速度，所以按比例换算
const aiSpeed = () => Math.min(1.6, Math.max(0.6, Math.round(cfg.tts.rate / 1.15 * 100) / 100));
function applyServerVoices(j) {
  if (!j || typeof j !== 'object') return;
  const was = JSON.stringify([AI.voices, AI.sysVoices, AI.edgeVoices, AI.online]);
  AI.voices = Array.isArray(j.voices) ? j.voices : [];
  AI.sysVoices = Array.isArray(j.sys_voices) ? j.sys_voices : [];
  AI.edgeVoices = Array.isArray(j.edge_voices) ? j.edge_voices : [];
  AI.online = !!j.online;
  if (JSON.stringify([AI.voices, AI.sysVoices, AI.edgeVoices, AI.online]) !== was) fillVoices();
}
function loadAiVoices() {
  if (!S.admin) { if (AI.voices.length || AI.sysVoices.length || AI.edgeVoices.length) { AI.voices = []; AI.sysVoices = []; AI.edgeVoices = []; fillVoices(); } return Promise.resolve(null); }
  return fetch('api/tts/voices', { cache: 'no-store' }).then(r => r.json()).then(j => {
    applyServerVoices(j);
    return j;
  }).catch(() => null);
}
setTimeout(loadAiVoices, 1500); setTimeout(loadAiVoices, 6000);  // 刚打开时还不知道是不是管理身份，多问一次
setInterval(loadAiVoices, 60000);
// 弹幕和 SC 是观众自己写的字（free）；默认 AI 声音只念感谢礼物、上舰这些固定的话，免得有人借主播的声音说怪话
function useAi(it) {
  const id = aiId();
  if (!id || !AI.online || !AI.voices.some(v => v.id === id) || Date.now() - AI.failAt < 20000) return false;
  return cfg.tts.aiScope === 'all' || !it.free;
}
function serverTtsVoice(it) {
  if (useAi(it)) return aiId();
  if (isEdgeVoice(cfg.tts.voice) && Date.now() - AI.edgeFailAt >= 15000) return cfg.tts.voice;
  if (isSysVoice(cfg.tts.voice) && AI.sysVoices.length && Date.now() - AI.sysFailAt >= 20000) return cfg.tts.voice;
  // 浏览器自身没有任何语音时（部分精简 Windows / WebView2），自动退到内置系统语音或 Edge 神经语音
  if (!cfg.tts.voice && !voices.length && AI.sysVoices.length && Date.now() - AI.sysFailAt >= 20000) return 'sys:' + AI.sysVoices[0].id;
  if (!cfg.tts.voice && !voices.length && AI.edgeVoices.length && Date.now() - AI.edgeFailAt >= 15000) return 'edge:' + AI.edgeVoices[0].id;
  return '';
}
function aiFetch(it) {
  if (it.ai !== undefined) return;
  it.ai = false;
  const targetVoice = serverTtsVoice(it);
  if (!targetVoice) return;
  const ctl = new AbortController();
  it.abort = () => ctl.abort();
  const qs = new URLSearchParams({ voice: targetVoice, text: it.text, speed: aiSpeed() });
  if (isEdgeVoice(targetVoice)) qs.set('pitch', String(cfg.tts.pitch ?? 1));
  it.ai = fetch('api/tts?' + qs, { signal: ctl.signal })
    .then(async r => {
      if (!r.ok) {
        let msg = '';
        try { msg = (await r.json()).msg || ''; } catch {}
        const err = new Error(msg || String(r.status));
        err.status = r.status;
        throw err;
      }
      return r.blob();
    })
    .then(b => {
      if (it.dropped) return null;
      setVoiceTip('');
      return (it.url = URL.createObjectURL(b));
    })
    .catch(e => {
      if (e.name !== 'AbortError') {
        if (isEdgeVoice(targetVoice)) AI.edgeFailAt = Date.now();
        else if (isSysVoice(targetVoice)) AI.sysFailAt = Date.now();
        else AI.failAt = Date.now();
        if (e.status === 403 || String(e.message) === '403') { AI.voices = []; AI.sysVoices = []; AI.edgeVoices = []; }
        const label = isEdgeVoice(targetVoice) ? 'Edge 神经语音' : isSysVoice(targetVoice) ? '内置系统语音' : 'AI 音色';
        setVoiceTip(`${label}合成失败（${e.message || '网络异常'}），已临时改用浏览器语音`);
      }
      return null;
    });
}
const prefetch = () => tts.queue.slice(0, 2).forEach(aiFetch);
function dropItem(it) { it.dropped = true; it.abort?.(); if (it.url) URL.revokeObjectURL(it.url); it.url = null; }
function resetPrefetch() {
  AI.edgeFailAt = 0; AI.sysFailAt = 0; AI.failAt = 0;
  setVoiceTip('');
  tts.queue.forEach(it => {
    it.abort?.(); it.abort = null;
    if (it.url) URL.revokeObjectURL(it.url);
    it.url = null; it.ai = undefined; it.dropped = false;
  });
}
// 选了 AI 音色才显示「AI 声音念哪些」；音调对 AI 声音不起作用，Edge 神经语音支持语速与音调
function drawAiRows() {
  const on = isAiVoice(cfg.tts.voice);
  document.querySelectorAll('.ai-only').forEach(el => el.style.display = on ? '' : 'none');
  const n = $('ainote');
  if (n) n.textContent = !on ? '' : !AI.online ? 'AI 音色服务现在没开，会先用浏览器的声音念。'
    : cfg.tts.aiScope === 'all' ? '弹幕和 SC 也用 AI 声音念。观众写什么就会念什么，屏蔽词照样有用。'
    : '弹幕和 SC 是观众自己写的字，照常用浏览器的声音念；礼物、上舰、关注、进房的感谢用 AI 声音。';
}
document.addEventListener('change', e => {
  const k = e.target.dataset?.k;
  if (e.target.id === 'voicesel' || k === 'tts.aiScope') { resetPrefetch(); drawAiRows(); }
  else if (k === 'tts.rate' || k === 'tts.pitch') resetPrefetch();
});
if (synth) { loadVoices(); synth.onvoiceschanged = loadVoices; }
function pickVoice() {
  if (!voices.length && synth) voices = synth.getVoices() || [];
  if (cfg.tts.voice && !isAiVoice(cfg.tts.voice) && !isEdgeVoice(cfg.tts.voice) && !isSysVoice(cfg.tts.voice)) { const v = voices.find(x => x.name === cfg.tts.voice); if (v) return v; }
  const zh = voices.filter(v => /^zh[-_]CN|cmn/i.test(v.lang));
  return zh.find(v => /Xiaoxiao|晓晓/.test(v.name)) || zh.find(v => /Natural/.test(v.name)) || zh.find(v => /Huihui|慧慧|Yaoyao|瑶瑶/.test(v.name))
    || zh.find(v => v.localService) || zh[0] || voices.find(v => /^zh/i.test(v.lang)) || null;
}
const activated = () => !navigator.userActivation || navigator.userActivation.hasBeenActive;
function ttsUnlockHint() { $('ttshint').classList.toggle('show', cfg.tts.on && !activated()); }
document.addEventListener('pointerdown', () => setTimeout(() => { ttsUnlockHint(); pump(); }, 0), true);

// 自定义读音词典（谐音 / 直播梗 / 缩写替换），每行一条：原词=读音（支持 = / ＝ / -> / ：）
let pronCacheRaw = null, pronCacheRules = [];
function parsePronDict(raw) {
  const s = String(raw || '');
  if (s === pronCacheRaw) return pronCacheRules;
  pronCacheRaw = s;
  const rules = [];
  for (const line of s.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#') || trimmed.startsWith('//')) continue;
    const m = trimmed.match(/^(.+?)\s*(?:=|＝|->|=>|：)\s*(.*)$/);
    if (!m) continue;
    const src = m[1].trim(), dst = m[2].trim();
    if (!src) continue;
    rules.push([src, dst]);
  }
  rules.sort((a, b) => b[0].length - a[0].length);
  pronCacheRules = rules.slice(0, 120).map(([src, dst]) => {
    const escRe = src.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const ascii = /^[a-zA-Z0-9_]+$/.test(src);
    return [new RegExp(ascii ? `(?<![a-zA-Z0-9])${escRe}(?![a-zA-Z0-9])` : escRe, 'gi'), dst];
  });
  return pronCacheRules;
}
function applyPronDict(text) {
  const rules = parsePronDict(cfg.tts?.pronDict);
  if (!rules.length || !text) return text;
  let out = text;
  for (const [re, dst] of rules) out = out.replace(re, dst);
  return out;
}
const PRON_SAMPLE = '666=六六六\n233=哈哈哈\nww=哈哈\nsc=醒目留言\ndd=单推';
document.addEventListener('click', e => {
  if (!e.target.closest('#pronfill')) return;
  const ta = document.querySelector('textarea[data-k="tts.pronDict"]');
  if (!ta) return;
  const cur = ta.value.trim();
  const have = new Set(cur.split(/\r?\n/).map(x => x.split(/[=＝:：]|->|=>/)[0].trim().toLowerCase()).filter(Boolean));
  const add = PRON_SAMPLE.split('\n').filter(line => !have.has(line.split('=')[0].toLowerCase()));
  if (!add.length) { note('常用词都已经在词典里了', true); return; }
  ta.value = (cur ? cur + '\n' : '') + add.join('\n');
  ta.dispatchEvent(new Event('input', { bubbles: true }));
  note(`已填入 ${add.length} 条常用直播读音`, true);
});

// 朗读防复读：短时间内内容相同的刷屏弹幕（如 666、草、来了来了）不再重复朗读
const ttsRecent = new Map();
function isTtsDup(text) {
  const sec = Number(cfg.tts?.dedupeSec) || 0;
  if (sec <= 0) return false;
  const norm = String(text || '').toLowerCase().replace(/[\s!！?？~～。.、,，·…]+/g, '');
  if (!norm) return false;
  const now = Date.now(), prev = ttsRecent.get(norm) || 0;
  if (now - prev < sec * 1000) return true;
  ttsRecent.set(norm, now);
  if (ttsRecent.size > 200) {
    const cutoff = now - sec * 1000;
    for (const [k, t] of ttsRecent) if (t < cutoff) ttsRecent.delete(k);
    while (ttsRecent.size > 200) ttsRecent.delete(ttsRecent.keys().next().value);
  }
  return false;
}

function clean(text, maxLen, full) {
  let t = String(text ?? '')
    .replace(/https?:\/\/\S+/g, '链接')
    .replace(/\[([^\[\]]{1,10})\]/g, '$1')       // [牛] 这种小表情只读字
    .replace(/\s+/g, ' ').trim();
  // 先走自定义读音词典（如 233=哈哈哈、ww=哈哈、sc=醒目留言），再做长度截断与重复处理
  t = applyPronDict(t);
  // 连着重复很多的字：SC 原样全读；弹幕最多读 12 个，免得一条 wwww 刷屏读半分钟
  if (!full) t = t.replace(/(.)\1{12,}/gu, (m, c) => c.repeat(12));
  // 一串一样的字母（wwww、hhhh）语音会当成一个词只念一两声，中间加上停顿就会一个个念出来
  t = t.replace(/([a-zA-Z])\1{2,}/g, m => [...m].join(' '));
  const chars = [...t];
  if (maxLen && chars.length > maxLen) t = chars.slice(0, maxLen).join('');
  return t;
}
const shortName = n => { const c = [...String(n ?? '')]; return c.length > 12 ? c.slice(0, 12).join('') : c.join(''); };
const fill = (tpl, v) => String(tpl).replace(/\{(\w+)\}/g, (_, k) => v[k] ?? '');
let _ttsBlockRaw = null, _ttsBlockWords = [];
function blocked(text) {
  const raw = String(cfg.tts.block ?? '');
  if (raw !== _ttsBlockRaw) {
    _ttsBlockRaw = raw;
    _ttsBlockWords = raw.toLowerCase().split(/[\s,，、;；]+/).filter(Boolean);
  }
  if (!_ttsBlockWords.length) return false;
  const low = String(text).toLowerCase();
  return _ttsBlockWords.some(w => low.includes(w));
}
const hasAnyVoice = () => !!(synth || aiId() || isEdgeVoice(cfg.tts.voice) || isSysVoice(cfg.tts.voice) || AI.sysVoices.length || AI.edgeVoices.length);
// prio：2 = SC/上舰，1 = 礼物，0 = 弹幕/进房；free：里面有观众自己写的字（弹幕、SC）
function say(text, prio = 0, force = false, free = false) {
  if (!hasAnyVoice() || (!cfg.tts.on && !force) || !text) return;
  if (S.side && !force) return;  // 正在看别的直播间：不读（2026-11-21 用户要求；回到主播自动恢复，设置不变）
  const item = { text, prio, free };
  const i = tts.queue.findIndex(x => x.prio < prio);
  if (i < 0) tts.queue.push(item); else tts.queue.splice(i, 0, item);
  // 「只读最新」只丢读不过来的弹幕（观众写的字），进房、关注照常排队（2026-12-03：以前一起丢，弹幕一多进房就念不到）
  const lowDm = tts.queue.filter(x => x.prio === 0 && x.free), lowOther = tts.queue.filter(x => x.prio === 0 && !x.free);
  const drop = new Set([...lowDm.slice(0, Math.max(0, lowDm.length - (cfg.tts.zeroDelay ? 1 : 15))), ...lowOther.slice(0, Math.max(0, lowOther.length - 15))]);
  if (drop.size) { drop.forEach(dropItem); tts.queue = tts.queue.filter(x => !drop.has(x)); }
  if (tts.queue.length > 40) tts.queue.splice(40).forEach(dropItem);
  pump();
}
function pump() {
  updateTtsBar();
  if (tts.cur) prefetch();  // 正在念的时候，后面排着的先合成
  if (tts.cur || !tts.queue.length) return;
  if (!activated()) { ttsUnlockHint(); return; }
  const it = tts.queue.shift();
  tts.cur = it; tts.startedAt = Date.now();
  aiFetch(it);
  prefetch();
  if (it.ai) {
    // 等 AI / Edge / 内置系统语音合成好再念；等太久就这一句改用浏览器语音
    const late = setTimeout(() => { if (tts.cur === it && !it.started) { dropItem(it); speakBrowser(it); } }, AI_WAIT);
    it.ai.then(url => {
      clearTimeout(late);
      if (tts.cur !== it || it.started) return;
      if (url) playAi(it, url); else speakBrowser(it);
    });
  } else speakBrowser(it);
  updateTtsBar();
}
const ttsNext = it => { if (tts.cur !== it) return; dropItem(it); tts.cur = null; tts.utt = null; tts.audio = null; updateTtsBar(); setTimeout(pump, 80); };
function playAi(it, url) {
  it.started = true;
  const a = new Audio(url);
  sinkTo(a);
  a.volume = Math.min(1, Math.max(0, cfg.tts.volume));
  tts.audio = a; tts.startedAt = Date.now();
  a.onended = () => ttsNext(it);
  a.onerror = () => ttsNext(it);
  a.play().catch(() => { if (tts.cur === it && tts.audio === a) { tts.audio = null; dropItem(it); speakBrowser(it); } });
}
function speakBrowser(it) {
  it.started = true;
  if (!synth) return ttsNext(it);
  const u = new SpeechSynthesisUtterance(it.text);
  const v = pickVoice();
  if (v) u.voice = v;
  u.lang = v?.lang || 'zh-CN';
  u.volume = cfg.tts.volume; u.rate = cfg.tts.rate; u.pitch = cfg.tts.pitch;
  const done = () => { if (tts.utt === u) ttsNext(it); };
  u.onend = done; u.onerror = done;
  tts.utt = u; tts.startedAt = Date.now();  // 留着引用，不然 Chrome 有时不触发 onend
  synth.speak(u);
}
// 停掉正在念的这一句（不管是浏览器语音、AI / Edge 声音，还是还在等合成）
function stopCur() {
  const it = tts.cur;
  tts.cur = null; tts.utt = null;
  if (tts.audio) { tts.audio.onended = tts.audio.onerror = null; tts.audio.pause(); tts.audio = null; }
  if (it) dropItem(it);
  if (synth) synth.cancel();
}
setInterval(() => {
  if (!tts.cur) return;
  const v = tts.utt?.voice;
  // Chrome 的联网语音读太久会卡住，掐掉继续下一条；服务端音频一句最多 150 字，给 90 秒
  if (Date.now() - tts.startedAt > (tts.audio ? 90000 : tts.utt ? 30000 : AI_WAIT + 5000)) { stopCur(); pump(); }
  else if (tts.utt && v && !v.localService && synth.speaking) { synth.pause(); synth.resume(); }
}, 5000);
function ttsSkip() { stopCur(); setTimeout(pump, 50); }
function ttsClear() { tts.queue.forEach(dropItem); tts.queue = []; stopCur(); updateTtsBar(); }
function updateTtsBar() {
  const bar = $('ttsbar'), show = !!tts.cur;
  if (bar.classList.contains('show') !== show) bar.classList.toggle('show', show);
  if (tts.cur) { setText($('ttsnow'), tts.cur.text); $('ttsnow').title = tts.cur.text; }
  setText($('ttsq'), tts.queue.length ? `还有 ${tts.queue.length} 条` : '');
}
$('ttsskip').onclick = ttsSkip;
$('ttsclear').onclick = ttsClear;
// 插队马上读（试听、重听 SC 用）：朗读开关关着也读；正在读的那句先停掉
function sayNow(text, free = false) {
  if (!hasAnyVoice() || !text) return;
  tts.queue.filter(x => x.now).forEach(dropItem);
  tts.queue = tts.queue.filter(x => !x.now);
  tts.queue.unshift({ text, prio: 9, now: true, free });
  if (tts.cur) stopCur();
  setTimeout(pump, 50);
}
// 每种消息读出来的话：真实朗读和试听用同一套，试听听到的就是直播时会读的
const scText = s => fill(cfg.tts.tpl.sc, { name: shortName(s.name), price: s.price, text: clean(s.text, 0, true) });
const dmText = d => fill(cfg.tts.readName ? cfg.tts.tpl.dm : '{text}', { name: shortName(d.name), text: clean(d.text, cfg.tts.maxLen) });
const giftText = it => fill(cfg.tts.tpl.gift, { name: shortName(it.name), num: it.num, gift: it.blind ? `${it.blind}爆出的${it.gift}` : it.gift }) + (cfg.tts.readPrice && it.yuan != null ? `，${Math.round(it.yuan * 100) / 100}元` : '');
const guardText = g => fill(cfg.tts.tpl.guard, { name: shortName(g.name), level: g.level_name, num: g.num });
const SAMPLE = {
  dm: () => dmText({ name: '冬天的鱼', text: ANCHOR() + '晚上好～今天唱什么呀' }),
  sc: () => scText({ name: '雾里看花', price: 50, text: `${ANCHOR()}辛苦啦，今天的歌超好听，早点休息哦` }),
  gift: () => giftText({ name: '雪糕不化', num: 5, gift: '小花花', yuan: 0.5 }),
  guard: () => guardText({ name: '路过的舰长', level_name: '舰长', num: 1 }),
  enter: () => fill(cfg.tts.tpl.enter, { name: '晚安主播' }),
  follow: () => fill(cfg.tts.tpl.follow, { name: '今天也想听歌' }),
};
document.addEventListener('click', e => { const b = e.target.closest('[data-tryt]'); if (b) sayNow(SAMPLE[b.dataset.tryt](), ['dm', 'sc'].includes(b.dataset.tryt)); });

// 各种消息怎么读
function speakDm(d) {
  const T = cfg.tts;
  if (!T.on || !T.dm || isMuted(d.uid)) return;
  if (T.skipBot && (S.bot_uids || []).includes(d.uid)) return;
  if (d.auto) return;  // 雾幕自己发的答谢、回复、公告不再念一遍（2026-12-03）
  if (T.skipAnchor && isAnchorDm(d)) return;
  if (d.emoticon && !T.readEmoticon) return;
  if (blocked(d.text) || blocked(d.name)) return;
  const text = clean(d.text, T.maxLen);
  if (!text) return;
  if (isTtsDup(text)) return;
  say(fill(T.readName ? T.tpl.dm : '{text}', { name: shortName(d.name), text }), 0, false, true);
}
function speakSc(s) {
  const T = cfg.tts;
  if (!T.on || !T.sc || isMuted(s.uid) || blocked(s.text)) return;
  say(scText(s), 2, false, true);
}
const giftWait = new Map();
function speakGiftLater(g) {
  // 连击的礼物等停下来再读总数
  clearTimeout(giftWait.get(g.id));
  giftWait.set(g.id, setTimeout(() => {
    giftWait.delete(g.id);
    const T = cfg.tts, it = S.gifts.find(x => x.id === g.id) || g;
    if (!T.on || !T.gift || it.yuan < T.giftMin || isMuted(it.uid)) return;
    say(giftText(it), 1);
  }, 2500));
}
function speakGuard(g) {
  const T = cfg.tts;
  if (!T.on || !T.guard) return;
  say(guardText(g), 2);
}
function speakEnter(e) {
  const T = cfg.tts;
  if (!T.on || isMuted(e.uid)) return;
  if (e.kind === 'follow') { if (T.follow) say(fill(T.tpl.follow, { name: shortName(e.name) }), 0); return; }
  if (e.kind !== 'enter' || !T.enter) return;
  // 舰长进房的标记会晚一点到，等一下再看
  setTimeout(() => {
    const g = e.guard || userOf(e.uid)?.guard;
    if (T.enterGuardOnly && !g) return;
    say(fill(T.tpl.enter, { name: shortName(e.name) }), 0);
  }, 1500);
}

/* ---------- 提示音（2026-11-18）：每种事一个声音，在 设置 → 提醒 → 提示音 里分开开关，默认全关 ---------- */
const SND = { dm: [988], sc: [880, 1318.5], gift: [784, 1046.5], guard: [523.25, 659.25, 784, 1046.5], enterGuard: [659.25, 987.77], follow: [1174.7, 1568] };
const sndLast = {};
function sound(kind, force) {
  const C = cfg.snd;
  if (!force && (!C.on || !C[kind])) return;
  if (S.side && !force) return;  // 正在看别的直播间：提示音也不响
  const now = Date.now();
  if (!force && now - (sndLast[kind] || 0) < (kind === 'dm' ? 2000 : 500)) return;  // 刷屏时不连着响
  sndLast[kind] = now;
  ding(SND[kind], C.vol);
}
document.addEventListener('click', e => { const b = e.target.closest('[data-sndtry]'); if (b) sound(b.dataset.sndtry, true); });
// 总开关关着时，下面各项变淡（还能勾，打开总开关后才响）
const drawSnd = () => $('sndkinds')?.classList.toggle('off', !cfg.snd.on);
document.addEventListener('change', e => { if (e.target.dataset?.k === 'snd.on') drawSnd(); });
drawSnd();let actx;
let dingOff;
function ding(notes = [880, 1318.5], vol = 0.6) {
  if (!activated()) return;  // 浏览器规定点过页面才能出声
  try {
    if (!actx) { actx = new AudioContext(); if (outDev && typeof actx.setSinkId === 'function') actx.setSinkId(outDev).catch(() => {}); }
    if (actx.state === 'suspended') actx.resume();
    const peak = Math.max(0.01, Math.min(1, Number(vol) || 0.6)) * 0.3;
    notes.forEach((f, i) => {
      const o = actx.createOscillator(), g = actx.createGain(), t0 = actx.currentTime + i * .11;
      o.frequency.value = f; o.type = 'sine';
      g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(peak, t0 + .02); g.gain.exponentialRampToValueAtTime(.001, t0 + .6);
      o.connect(g).connect(actx.destination); o.start(t0); o.stop(t0 + .7);
    });
    // 响完就把声音通道停掉，不然它会一直在后台空转占 CPU
    clearTimeout(dingOff);
    dingOff = setTimeout(() => actx.suspend(), 1500 + notes.length * 110);
  } catch {}
}

// 设置 → 朗读 → AI 音色（2026-11-26）：填地址、选接口，保存时后台马上测一下连不连得上
async function drawAiBox() {
  if (!$('aiurl') || !S.admin) return;
  try {
    const j = await (await fetch('api/tts/voices', { cache: 'no-store' })).json();
    applyServerVoices(j);
    if (document.activeElement !== $('aiurl')) $('aiurl').value = j.url || '';
    $('aiapi').value = j.url ? (j.api || 'api_v2') : 'api_v2';  // 没设过的默认 GPT-SoVITS
    $('aitip').textContent = !j.url ? '没开' : j.online ? `连着，${(j.voices || []).length} 个音色` : '连不上';
  } catch {}
}
document.addEventListener('click', async e => {
  if (e.target.closest('[data-st="tts"], #setbtn')) drawAiBox();
  if (!e.target.closest('#aisave')) return;
  $('aitip').textContent = '正在测…';
  try {
    const j = await (await fetch('api/tts/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: $('aiurl').value.trim(), api: $('aiapi').value }) })).json();
    $('aitip').textContent = j.msg || (j.ok ? '好了' : '没成功');
    await loadAiVoices();
    await loadAiVoiceConfig();
  } catch { $('aitip').textContent = '没保存上'; }
});

// 声音从哪出（2026-11-26，Gemini 反馈）：AI 朗读、提示音、页面放歌可以单独走耳机或者虚拟声卡，不进直播的桌面音频。
// 浏览器自带的朗读声音（不是 AI 音色的）浏览器不让换设备，只能跟系统默认走。选的设备只记在这台电脑的这个浏览器里
let outDev = '';
try { outDev = localStorage.getItem('xw-outdev') || ''; } catch {}
function sinkTo(el) {
  if (!el || typeof el.setSinkId !== 'function') return;
  el.setSinkId(outDev).catch(() => {});  // 设备拔掉了就还是从默认的出
}
async function listOutDevs(ask) {
  const sel = $('outdev');
  if (!sel || !navigator.mediaDevices?.enumerateDevices) return;
  try {
    // 不给一次麦克风权限，浏览器不告诉设备名字；只为读名字，拿到马上关，不录音
    if (ask) { const s = await navigator.mediaDevices.getUserMedia({ audio: true }); s.getTracks().forEach(t => t.stop()); }
    const list = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === 'audiooutput' && d.deviceId && d.deviceId !== 'default');
    sel.innerHTML = '<option value="">跟系统默认一样</option>' + list.map(d => `<option value="${esc(d.deviceId)}">${esc(d.label || '没名字的设备')}</option>`).join('');
    if (outDev && !list.some(d => d.deviceId === outDev)) sel.insertAdjacentHTML('beforeend', `<option value="${esc(outDev)}">之前选的设备（现在没接上）</option>`);
    sel.value = outDev;
    $('outdevask').hidden = list.some(d => d.label);
  } catch { $('outdevtip').textContent = '没拿到设备列表（要允许一次麦克风才能看到名字）'; }
}
function applyOutDev() {
  sinkTo(tts.audio);
  if (typeof mplayer !== 'undefined' && mplayer) mplayer.setOutputDevice(outDev);
  if (actx && typeof actx.setSinkId === 'function') actx.setSinkId(outDev).catch(() => {});
}
document.addEventListener('change', e => {
  if (e.target.id !== 'outdev') return;
  outDev = e.target.value;
  try { outDev ? localStorage.setItem('xw-outdev', outDev) : localStorage.removeItem('xw-outdev'); } catch {}
  applyOutDev();
  sound('dm', true);
});
document.addEventListener('click', e => {
  if (e.target.closest('#outdevask')) listOutDevs(true);
  if (e.target.closest('[data-st="tts"], #setbtn')) listOutDevs(false);
});

// 设置 → 朗读 → AI 音色 → 音色列表（2026-11-26 桌面版：不用改 config.json）。
// 参考音频、模型文件是给这台电脑上的 GPT-SoVITS 读的，要的是文件路径：在本机打开的雾幕里点「选…」弹 Windows 的选文件窗口
let aiVoices = null, aiLocal = false;
const AI_LANGS = [['zh', '中文'], ['ja', '日语'], ['en', '英语'], ['ko', '韩语'], ['yue', '粤语']];
function drawAiVoices() {
  const box = $('aivlist');
  if (!box || !aiVoices) return;
  const pick = (i, f, kind, ph) => `<div class="aiv-f"><input data-av="${f}" value="${esc(aiVoices[i][f] || '')}" placeholder="${ph}" title="${esc(aiVoices[i][f] || '')}">${aiLocal ? `<button class="btn sm" data-avpick="${kind}" data-f="${f}">选…</button>` : ''}</div>`;
  box.innerHTML = aiVoices.length ? aiVoices.map((v, i) => `<div class="aiv" data-ai="${i}">
    <div class="aiv-h"><input data-av="name" value="${esc(v.name || '')}" placeholder="音色名字，比如 我的声音" maxlength="20"><button class="btn sm" data-avdel="${i}">删掉</button></div>
    <label>参考音频</label>${pick(i, 'ref_audio', 'audio', '3~10 秒的 wav 文件')}
    <label>它说的是</label><div class="aiv-f"><input data-av="ref_text" value="${esc(v.ref_text || '')}" placeholder="参考音频里说的话，一字不差" maxlength="200"><select data-av="ref_lang">${AI_LANGS.map(([k, n]) => `<option value="${k}"${(v.ref_lang || 'zh') === k ? ' selected' : ''}>${n}</option>`).join('')}</select></div>
    <label>GPT 模型</label>${pick(i, 'gpt', 'gpt', '可以不填（.ckpt）')}
    <label>SoVITS 模型</label>${pick(i, 'sovits', 'sovits', '可以不填（.pth）')}
  </div>`).join('') : '<div class="note">还没有音色，点「加一个音色」。</div>';
}
async function loadAiVoiceConfig() {
  if (!S.admin) return;
  try {
    const j = await (await fetch('api/tts/voices', { cache: 'no-store' })).json();
    applyServerVoices(j);
    aiLocal = !!j.local;
    $('aivoices').hidden = !(j.url && (j.api || 'api_v2') === 'api_v2');
    if (!$('aivlist').contains(document.activeElement)) { aiVoices = (j.conf_voices || []).map(v => ({ ...v })); drawAiVoices(); }
  } catch {}
}
document.addEventListener('input', e => {
  const r = e.target.closest('#aivlist .aiv'); if (!r || !aiVoices) return;
  aiVoices[Number(r.dataset.ai)][e.target.dataset.av] = e.target.value;
  $('aivtip').textContent = '有改动，记得点「保存音色」';
});
document.addEventListener('change', e => { if (e.target.closest('#aivlist') && e.target.tagName === 'SELECT') e.target.dispatchEvent(new Event('input', { bubbles: true })); });
document.addEventListener('click', async e => {
  if (e.target.closest('[data-st="tts"], #setbtn')) loadAiVoiceConfig();
  if (!e.target.closest('#aivoices') || !aiVoices) return;
  if (e.target.closest('#aivadd')) { aiVoices.push({ name: '', ref_audio: '', ref_text: '', ref_lang: 'zh', gpt: '', sovits: '' }); drawAiVoices(); $('aivlist').querySelector('.aiv:last-child [data-av="name"]')?.focus(); return; }
  const d = e.target.closest('[data-avdel]');
  if (d) { aiVoices.splice(Number(d.dataset.avdel), 1); drawAiVoices(); $('aivtip').textContent = '有改动，记得点「保存音色」'; return; }
  const p = e.target.closest('[data-avpick]');
  if (p) {
    const r = p.closest('.aiv'), i = Number(r.dataset.ai);
    $('aivtip').textContent = '在弹出来的窗口里选文件…';
    try {
      const j = await (await fetch('api/pick_file?kind=' + p.dataset.avpick, { method: 'POST' })).json();
      if (j.path) { aiVoices[i][p.dataset.f] = j.path; drawAiVoices(); $('aivtip').textContent = '有改动，记得点「保存音色」'; }
      else $('aivtip').textContent = j.msg || '没选';
    } catch { $('aivtip').textContent = '选文件的窗口没打开'; }
    return;
  }
  if (e.target.closest('#aivsave')) {
    $('aivtip').textContent = '正在保存…';
    try {
      const j = await (await fetch('api/tts/voices', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ voices: aiVoices }) })).json();
      $('aivtip').textContent = j.msg || (j.ok ? '已保存' : '没保存上');
      if (j.ok) { await loadAiVoices(); await loadAiVoiceConfig(); drawAiBox(); }
    } catch { $('aivtip').textContent = '没保存上'; }
  }
});

/* ---------- 训练自己的音色（2026-11-28）：设置 → 朗读 → AI 音色 → 训练自己的音色 ---------- */
const TR = { st: null, found: null };
const trSend = c => window._ws?.send(JSON.stringify(c));
function trCheck() { trSend({ cmd: 'train_check', folder: $('trdir').value.trim() }); }
function drawTrain(st) {
  TR.st = st;
  const g = st.gpus || [], best = g.reduce((m, x) => Math.max(m, x.mb), 0);
  const ok = (b, t) => `<div class="${b ? 'ok' : 'bad'}">${b ? '✓' : '✗'} ${t}</div>`;
  const root = st.root || st.saved_root;
  $('trstat').innerHTML = ok(st.gpu_ok, g.length ? `显卡：${esc(g.map(x => x.name).join('、'))}（显存 ${(best / 1024).toFixed(1)} GB${st.gpu_ok ? '' : `，不到 ${st.need_vram_gb} GB，可能训练不了`}）` : '没找到 N 卡（或者没装显卡驱动），训练不了')
    + ok(st.free_gb >= st.need_gb || !!root, `这个盘还剩 ${st.free_gb} GB${st.free_gb >= st.need_gb ? '' : `，要 ${st.need_gb} GB`}`)
    + (root ? ok(true, `GPT-SoVITS：${esc(root)}`) : '<div class="mid">○ 还没装 GPT-SoVITS</div>')
    + (root ? ok(st.api, st.api ? '合成服务开着' : '合成服务没开（导入音色时会自动开）') : '');
  if (!$('trdir').value) $('trdir').value = st.saved_root || 'D:\\GPT-SoVITS';
  const kind = st.rtx50 ? 'rtx50' : 'normal', pk = (st.packages || {})[kind];
  $('trinstall').textContent = root ? '重新下载安装' : `下载安装（约 ${pk ? pk.gb : 8.2} GB${st.rtx50 ? '，RTX 50 系专用版' : ''}）`;
  $('trinstall').dataset.kind = kind;
  $('trinstall').hidden = !!root;
  $('trsteps').hidden = $('trbtns').hidden = !root;
  $('trcancel').hidden = !st.busy;
  if (st.busy && st.progress) drawTrainProg(st.progress);
}
function drawTrainProg(p) {
  const box = $('trprog'); if (!box) return;
  box.hidden = false;
  const gb = n => (n / 1e9).toFixed(2) + ' GB', mmss = s => s > 3600 ? `${Math.floor(s / 3600)} 小时 ${Math.round(s % 3600 / 60)} 分` : s > 60 ? `${Math.round(s / 60)} 分钟` : `${s} 秒`;
  const msg = p.stage === 'download' ? `正在从${esc(p.src || '')}下载：${gb(p.done)} / ${gb(p.total)}，${(p.speed / 1048576).toFixed(1)} MB/s，还要 ${mmss(p.left)}`
    : p.stage === 'extract' ? `正在解压 ${p.pct}%` : esc(p.msg || '');
  box.querySelector('i').style.width = Math.max(0, Math.min(100, p.pct || 0)) + '%';
  box.querySelector('small').innerHTML = msg;
  box.classList.toggle('bad', p.stage === 'error');
  const running = ['tools', 'probe', 'download', 'extract'].includes(p.stage);
  $('trcancel').hidden = !running; $('trinstall').disabled = running;
  if (p.stage === 'done' || p.stage === 'error' || p.stage === 'stopped') { $('trinstall').disabled = false; trCheck(); }
}
function trainResult(d) {
  if (d.train) { drawTrain(d.train); return; }
  if (d.msg) note(d.msg, d.ok);
  if (d.cmd === 'train_use' && d.ok) trCheck();
  if (d.cmd === 'train_scan' && d.ok) drawTrainImport(d.found || {});
  if (d.cmd === 'train_import' && d.ok) { $('trimport').innerHTML = ''; loadAiVoices(); loadAiVoiceConfig(); drawAiBox(); trCheck(); }
  if (d.cmd === 'train_api') trCheck();
}
function drawTrainImport(f) {
  TR.found = f;
  const box = $('trimport');
  if (!(f.gpt || []).length && !(f.sovits || []).length) {
    box.innerHTML = '<div class="note">还没找到训练好的模型。在训练页面里把 SoVITS 和 GPT 都训练完再来点。</div>';
    return;
  }
  const opt = (rows, lab) => rows.map((r, i) => `<option value="${i}">${esc(lab ? lab(r) : r.name)}</option>`).join('');
  box.innerHTML = `<div class="trimp">
    <div class="opt r"><span>音色名字</span><div class="ctl"><input type="text" id="trname" maxlength="20" placeholder="比如：我的声音"></div><span></span></div>
    <div class="opt r"><span>GPT 模型</span><div class="ctl"><select id="trgpt">${opt(f.gpt)}</select></div><span></span></div>
    <div class="opt r"><span>SoVITS 模型</span><div class="ctl"><select id="trsov">${opt(f.sovits)}</select></div><span></span></div>
    <div class="opt r" title="从你训练用的录音里挑了几段 3~10 秒的，选一段说得最清楚的"><span>参考音频</span><div class="ctl">${(f.refs || []).length ? `<select id="trref">${opt(f.refs, r => `${r.sec} 秒：${r.text}`)}</select>` : '<small>没找到切好的录音，导入后在下面「音色」里自己选一段 3~10 秒的</small>'}</div><span></span></div>
    <div class="chips"><button class="btn sm go" id="trimpgo">导入</button><small class="mtip">新的模型排在最前面</small></div></div>`;
}
document.addEventListener('click', e => {
  const t = e.target;
  if (t.closest('#trainbox > summary')) setTimeout(trCheck, 50);
  if (t.id === 'trcheck') trCheck();
  if (t.id === 'trinstall') {
    const dir = $('trdir').value.trim();
    if (!/^[A-Za-z]:\\/.test(dir)) { note('先填一个完整的文件夹路径，比如 D:\\GPT-SoVITS', false); return; }
    trSend({ cmd: 'train_install', folder: dir, kind: t.dataset.kind || 'normal' });
  }
  if (t.id === 'truse') trSend({ cmd: 'train_use', folder: $('trdir').value.trim() });
  if (t.id === 'trcancel') trSend({ cmd: 'train_cancel' });
  if (t.id === 'trwebui') trSend({ cmd: 'train_webui' });
  if (t.id === 'trscan') trSend({ cmd: 'train_scan' });
  if (t.id === 'trapi') { note('正在开合成服务，第一次要等一两分钟', true); trSend({ cmd: 'train_api' }); }
  if (t.id === 'trimpgo') {
    const f = TR.found || {}, name = $('trname').value.trim();
    if (!name) { note('先给这个音色起个名字', false); return; }
    const ref = $('trref') ? (f.refs || [])[+$('trref').value] : null;
    if (!ref) { note('没有参考音频：在下面「音色」里加一个，自己选一段 3~10 秒的录音', false); return; }
    note('正在接进来，第一次开合成服务要等一两分钟', true);
    trSend({ cmd: 'train_import', name, gpt: (f.gpt[+$('trgpt').value] || {}).path || '', sovits: (f.sovits[+$('trsov').value] || {}).path || '',
      ref_audio: ref.path, ref_text: ref.text, ref_lang: ref.lang || 'zh' });
  }
});
