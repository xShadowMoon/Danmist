// 雾幕主页面 · 0.9.25 直播间实用互动套件（弹幕抽奖 / 弹幕投票 / OBS 目标进度条 / 高能切片打点 / 下播战报卡片）
// 注意：所有顶层变量与函数统一以 ix / interact / openReportCard 命名，避免与其他 app/*.js 全局重名。

let ixTab = 'raffle';
let ixReportSrc = null;       // null = 当前本场；对象 = 某场历史记录
let ixReportOpts = { theme: 'frost', hideMoney: false, showClips: true, showBrand: true };
let ixPollTick = 0;

function ixData() {
  return S.interact || {
    raffle: { status: 'idle', title: '直播间抽奖', keyword: '', exact: false, count: 1, min_medal: 0, guard_only: false, allow_repeat: false, pool_count: 0, recent_pool: [], winners: [], history: [] },
    poll: { status: 'idle', title: '', options: [], total: 0, duration: 0, started_at: 0, end_at: 0, allow_change: true },
    goal: { title: '今日大航海目标', metric: 'guard', current: 0, target: 10, unit: '艘', offset: 0, manual_val: 0, pct: 0, done: false, style: 'frost', color: '#4a8cc4', show: true },
    clips: { cfg: { auto_on: true, auto_threshold: 25, auto_cooldown: 90 }, items: [] },
  };
}

function ixSend(payload) {
  if (!S.admin || window._ws?.readyState !== 1) {
    note('连接还没好，等一下再试', false);
    return false;
  }
  window._ws.send(JSON.stringify(payload));
  return true;
}

function ixGoalUrl() {
  const u = new URL('obs-goal', location.href);
  u.search = '';
  return u.toString();
}

function openInteract(tab) {
  if (!S.admin || document.body.classList.contains('viewer')) return;
  if (tab) ixTab = tab;
  closeAll();
  const box = $('interactbox');
  if (!box) return;
  box.classList.add('open');
  $('mask').classList.add('show');
  ixSyncTabs();
  drawInteract(true);
}

function openReportCard(histSession) {
  ixReportSrc = histSession || null;
  openInteract('report');
}

function ixSyncTabs() {
  const box = $('interactbox');
  if (!box) return;
  box.querySelectorAll('[data-ixt]').forEach(b => b.classList.toggle('on', b.dataset.ixt === ixTab));
  box.querySelectorAll('.ixpage').forEach(p => p.classList.toggle('on', p.dataset.ixp === ixTab));
}

function ixSetBtnBadge() {
  const b = $('interactbtn');
  if (!b) return;
  const d = ixData();
  const active = d.raffle?.status === 'open' || d.poll?.status === 'open';
  b.classList.toggle('on', active);
}

function drawInteract(forceInputs) {
  ixSetBtnBadge();
  const box = $('interactbox');
  if (!box || !box.classList.contains('open')) return;
  const d = ixData();
  ixDrawRaffle(d.raffle, forceInputs);
  ixDrawPoll(d.poll, forceInputs);
  ixDrawGoal(d.goal, forceInputs);
  ixDrawClips(d.clips, forceInputs);
  if (ixTab === 'report') ixDrawReport();
}

/* ---------- 1. 弹幕抽奖 ---------- */
function ixDrawRaffle(r, force) {
  if (!r || !$('ix-rf-stat')) return;
  if (force || (document.activeElement?.closest?.('[data-ixp="raffle"]') == null)) {
    if ($('ix-rf-title') && !$('ix-rf-title').value) $('ix-rf-title').value = r.title || '直播间抽奖';
    if (force) {
      if ($('ix-rf-title')) $('ix-rf-title').value = r.title || '直播间抽奖';
      if ($('ix-rf-kw')) $('ix-rf-kw').value = r.keyword || '';
      if ($('ix-rf-cnt')) $('ix-rf-cnt').value = r.count || 1;
      if ($('ix-rf-medal')) $('ix-rf-medal').value = r.min_medal || 0;
      if ($('ix-rf-exact')) $('ix-rf-exact').checked = !!r.exact;
      if ($('ix-rf-guard')) $('ix-rf-guard').checked = !!r.guard_only;
      if ($('ix-rf-repeat')) $('ix-rf-repeat').checked = !!r.allow_repeat;
    }
  }
  const st = $('ix-rf-stat');
  const stTxt = r.status === 'open'
    ? `收集弹幕中 · 当前已参与 ${r.pool_count} 人${r.keyword ? `（口令：${r.keyword}）` : '（任意弹幕）'}`
    : r.status === 'closed'
      ? `已停止收集 · 共 ${r.pool_count} 人参与，点击「立即开奖」`
      : r.status === 'done'
        ? `已开奖 · 本轮 ${r.pool_count} 人参与，已抽出 ${r.winners.length} 人（可继续补抽）`
        : '尚未开始抽奖 · 设好条件后点「开始收集」';
  st.className = 'ixstat' + (r.status === 'open' ? ' live' : r.status === 'done' ? ' ok' : '');
  st.textContent = stTxt;

  if ($('ix-rf-stop')) $('ix-rf-stop').disabled = r.status !== 'open';
  if ($('ix-rf-draw')) {
    $('ix-rf-draw').disabled = !r.pool_count;
    $('ix-rf-draw').textContent = r.status === 'done' ? '再补抽' : '立即开奖';
  }

  const wbox = $('ix-rf-winners');
  if (wbox) {
    if (r.winners?.length) {
      wbox.hidden = false;
      wbox.innerHTML = `<div class="ixsub"><b>🎉 中奖名单（${r.winners.length} 人）</b><button type="button" class="btn sm" id="ix-rf-copy">复制名单</button></div>`
        + `<div class="ixchips">${r.winners.map((w, i) => `<span class="ixwin"><small>#${i + 1}</small>${w.guard ? `<span class="tag g${w.guard}">${GS[w.guard] || '舰'}</span>` : ''}<b>${esc(w.name)}</b></span>`).join('')}</div>`;
    } else {
      wbox.hidden = true;
      wbox.innerHTML = '';
    }
  }

  const pbox = $('ix-rf-pool');
  if (pbox) {
    const list = r.recent_pool || [];
    pbox.innerHTML = list.length
      ? `<div class="ixsub"><span>最近参与（显示最新 ${list.length} / ${r.pool_count} 人）</span></div><div class="ixchips">${list.map(u => `<span class="ixtag">${u.guard ? `<span class="tag g${u.guard}">${GS[u.guard] || '舰'}</span>` : ''}${esc(u.name)}</span>`).join('')}</div>`
      : '<div class="empty sm">还没有观众入池</div>';
  }

  const hbox = $('ix-rf-hist');
  if (hbox) {
    const hist = r.history || [];
    hbox.innerHTML = hist.length
      ? `<div class="ixsub"><span>历史开奖记录</span><button type="button" class="btn sm" id="ix-rf-clrh">清空记录</button></div>`
        + hist.slice(0, 8).map(h => `<div class="ixhrow"><span><b>${esc(h.title)}</b> <small>${hhmm(h.t)} · ${h.pool_count}人</small></span><span class="ixhwin">${esc((h.winners || []).join('、'))}</span></div>`).join('')
      : '';
  }
}

/* ---------- 2. 弹幕投票 ---------- */
function ixDrawPoll(p, force) {
  if (!p || !$('ix-pl-stat')) return;
  if (force) {
    if ($('ix-pl-title') && p.title) $('ix-pl-title').value = p.title;
    if ($('ix-pl-opts') && p.options?.length) $('ix-pl-opts').value = p.options.map(o => o.text).join('\n');
    if ($('ix-pl-dur')) $('ix-pl-dur').value = String(p.duration || 0);
    if ($('ix-pl-chg')) $('ix-pl-chg').checked = p.allow_change !== false;
  }
  const nowSec = Math.floor(Date.now() / 1000);
  const left = p.status === 'open' && p.end_at > 0 ? Math.max(0, p.end_at - nowSec) : 0;
  const openNow = p.status === 'open' && !(p.end_at > 0 && left <= 0);
  const st = $('ix-pl-stat');
  st.className = 'ixstat' + (openNow ? ' live' : p.status === 'closed' || (p.status === 'open' && !openNow) ? ' ok' : '');
  st.textContent = openNow
    ? `投票进行中 · 共 ${p.total} 票${p.end_at > 0 ? ` · 剩余 ${left} 秒` : ' · 手动结束'}（观众发 1–${p.options.length} 或选项名即可投票）`
    : p.options?.length
      ? `投票已结束 · 共 ${p.total} 票`
      : '尚未发起投票 · 填写主题和 2–6 个选项后点「发起投票」';

  if ($('ix-pl-stop')) $('ix-pl-stop').disabled = !openNow;

  const rbox = $('ix-pl-res');
  if (rbox) {
    if (!p.options?.length) {
      rbox.innerHTML = '<div class="empty sm">发起投票后，这里会实时显示各选项票数与占比</div>';
    } else {
      const topVotes = Math.max(0, ...p.options.map(o => o.votes));
      rbox.innerHTML = `<div class="ixplhead"><b>${esc(p.title || '弹幕投票')}</b><small>共 ${p.total} 票</small></div>`
        + p.options.map(o => {
          const lead = topVotes > 0 && o.votes === topVotes;
          return `<div class="ixbar${lead ? ' lead' : ''}">
            <div class="ixbar-top"><span class="ixbar-n"><b>${o.id}.</b> ${esc(o.text)}</span><span class="ixbar-v">${o.votes} 票 <small>${o.pct}%</small></span></div>
            <div class="ixbar-trk"><i style="width:${Math.max(o.votes ? 2 : 0, o.pct)}%"></i></div>
          </div>`;
        }).join('');
    }
  }
}

/* ---------- 3. OBS 目标进度条 ---------- */
function ixDrawGoal(g, force) {
  if (!g || !$('ix-gl-pv')) return;
  const activeInGoal = document.activeElement?.closest?.('[data-ixp="goal"]');
  if (force || !activeInGoal) {
    if ($('ix-gl-title')) $('ix-gl-title').value = g.title || '';
    if ($('ix-gl-metric')) $('ix-gl-metric').value = g.metric || 'guard';
    if ($('ix-gl-target')) $('ix-gl-target').value = g.target ?? 10;
    if ($('ix-gl-unit')) $('ix-gl-unit').value = g.unit ?? '';
    if ($('ix-gl-style')) $('ix-gl-style').value = g.style || 'frost';
    if ($('ix-gl-color')) $('ix-gl-color').value = /^#[0-9a-f]{6}$/i.test(g.color || '') ? g.color : '#4a8cc4';
    if ($('ix-gl-show')) $('ix-gl-show').checked = g.show !== false;
  }
  if ($('ix-gl-url')) $('ix-gl-url').value = ixGoalUrl();

  const pv = $('ix-gl-pv');
  const col = /^#[0-9a-f]{6}$/i.test(g.color || '') ? g.color : '#4a8cc4';
  const pct = Math.max(0, Math.min(100, Number(g.pct) || 0));
  pv.style.setProperty('--gx', col);
  pv.className = `ixglpv gx-${g.style || 'frost'}${g.done ? ' done' : ''}${g.show === false ? ' dim' : ''}`;
  pv.innerHTML = `<div class="ixglpv-h"><b>${esc(g.title || '直播间目标')}${g.done ? ' <span class="ixglbadge">🎉 已达成</span>' : ''}${g.show === false ? ' <span class="ixglbadge off">已隐藏</span>' : ''}</b><span>${esc(g.current)} / ${esc(g.target)} ${esc(g.unit || '')}</span></div>
    <div class="ixglpv-trk"><i style="width:${pct}%"></i><em>${pct}%</em></div>`;
}

/* ---------- 4. 高能切片打点 ---------- */
function ixDrawClips(c, force) {
  if (!c || !$('ix-cl-list')) return;
  const cfgC = c.cfg || { auto_on: true, auto_threshold: 25, auto_cooldown: 90 };
  if (force) {
    if ($('ix-cl-auto')) $('ix-cl-auto').checked = !!cfgC.auto_on;
    if ($('ix-cl-thr')) $('ix-cl-thr').value = cfgC.auto_threshold ?? 25;
    if ($('ix-cl-cd')) $('ix-cl-cd').value = cfgC.auto_cooldown ?? 90;
  }
  const items = c.items || [];
  if ($('ix-cl-cnt')) $('ix-cl-cnt').textContent = `共 ${items.length} 个打点`;
  $('ix-cl-list').innerHTML = items.length
    ? items.map(x => `<div class="ixclip">
        <span class="ixcl-off">${esc(x.offset || '00:00:00')}</span>
        <span class="ixcl-tag${x.auto ? ' auto' : ''}">${esc(x.label || '高能')}</span>
        <div class="ixcl-body">
          <div class="ixcl-note">${esc(x.note || (x.auto ? '自动检测弹幕高能' : '手动高能标记'))}<small> · ${hhmm(x.t)}</small></div>
          ${x.sample ? `<div class="ixcl-smp">${esc(x.sample)}</div>` : ''}
        </div>
        <button type="button" class="btn sm" data-ixcldel="${esc(x.id)}" title="删除这个打点">✕</button>
      </div>`).join('')
    : '<div class="empty sm">还没有打点：点击上方按钮或按快捷键 <b>Alt+M</b> 随时记录高能瞬间</div>';
}

function ixClipsToText(items) {
  const asc = [...(items || [])].sort((a, b) => (a.offset_sec || 0) - (b.offset_sec || 0));
  return asc.map(x => `${x.offset || '00:00:00'} [${x.label || '高能'}] ${x.note || ''}${x.sample ? `（弹幕：${x.sample}）` : ''}`.trim()).join('\n');
}

function ixClipsToCsv(items) {
  // 兼容 Adobe Premiere Pro / DaVinci Resolve 标记导入的基础 CSV（UTF-8 BOM）
  const q = s => `"${String(s ?? '').replace(/"/g, '""')}"`;
  const asc = [...(items || [])].sort((a, b) => (a.offset_sec || 0) - (b.offset_sec || 0));
  const rows = [['Marker Name', 'Description', 'In', 'Out', 'Duration', 'Marker Type']];
  for (const x of asc) {
    const tc = (x.offset || '00:00:00') + ':00';
    rows.push([x.label || '高能', [x.note, x.sample ? '弹幕：' + x.sample : ''].filter(Boolean).join(' | '), tc, tc, '00:00:00:00', 'Comment']);
  }
  return '\ufeff' + rows.map(r => r.map(q).join(',')).join('\n');
}

function ixDownloadBlob(name, blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/* ---------- 5. 下播战报卡片（纯 Canvas 2x 高清出图） ---------- */
function ixBuildLiveReport() {
  const r = S.room || {}, f = S.flow || {}, st = S.stats || {};
  let start = S.session_start || Math.floor(Date.now() / 1000);
  if (r.live === 1 && r.live_time && r.live_time !== '0000-00-00 00:00:00') {
    const parsed = typeof r.live_time === 'number'
      ? r.live_time
      : Math.floor(Date.parse(String(r.live_time).replace(' ', 'T') + '+08:00') / 1000);
    if (Number.isFinite(parsed) && parsed > 0) start = parsed;
  }
  const end = Math.floor(Date.now() / 1000);
  const total = Math.round(((f.gift || 0) + (f.sc || 0) + (f.guard || 0)) * 100) / 100;
  const users = [...(S.users || [])].sort((a, b) => (b.spend || 0) - (a.spend || 0));
  const rank = users.filter(u => (u.spend || 0) > 0).slice(0, 5);
  return {
    source: 'live',
    anchor: r.anchor_name || ANCHOR(),
    title: r.title || '直播间战报',
    area: r.area || '',
    start,
    end: Math.max(start, end),
    dm_total: S.dmTotal || (S.dm || []).length,
    user_count: S.userCount || (S.users || []).length,
    peak_online: Math.max(r.online || 0, st.peak_online || 0),
    watched: r.watched || st.watched || 0,
    likes: r.likes || st.likes || 0,
    follows: st.follows || 0,
    sc_count: (S.scs || []).length,
    guard_count: (S.guards || []).length,
    flow: { gift: f.gift || 0, sc: f.sc || 0, guard: f.guard || 0 },
    total,
    rank,
    clips: [...(ixData().clips?.items || [])].reverse(),
  };
}

function ixBuildHistReport(d) {
  const f = d.flow || {}, st = d.stats || {};
  return {
    source: 'history',
    anchor: S.room?.anchor_name || ANCHOR(),
    title: d.title || '历史场次战报',
    area: d.area || '',
    start: d.start || 0,
    end: d.end || d.start || 0,
    dm_total: d.dm_total || 0,
    user_count: d.user_count || 0,
    peak_online: d.peak_online || 0,
    watched: st.watched || 0,
    likes: st.likes || 0,
    follows: st.follows || 0,
    sc_count: d.sc_count || (d.scs || []).length,
    guard_count: d.guard_count || (d.guards || []).length,
    flow: { gift: f.gift || 0, sc: f.sc || 0, guard: f.guard || 0 },
    total: d.total ?? Math.round(((f.gift || 0) + (f.sc || 0) + (f.guard || 0)) * 100) / 100,
    rank: (d.rank || []).slice(0, 5),
    clips: d.clips || [],
  };
}

const IX_THEMES = {
  frost: {
    bg1: '#eef5fc', bg2: '#d9e8f6', orb1: 'rgba(74,140,196,.18)', orb2: 'rgba(130,190,235,.22)',
    card: 'rgba(255,255,255,.88)', border: 'rgba(74,140,196,.20)',
    ink: '#1b2c3f', ink2: '#4f657c', accent: '#2f6ea8', badgeBg: 'rgba(74,140,196,.14)', badgeInk: '#24588a',
  },
  night: {
    bg1: '#0f172a', bg2: '#1e1b4b', orb1: 'rgba(99,102,241,.28)', orb2: 'rgba(56,189,248,.22)',
    card: 'rgba(30,41,59,.78)', border: 'rgba(148,163,184,.22)',
    ink: '#f8fafc', ink2: '#94a3b8', accent: '#60a5fa', badgeBg: 'rgba(96,165,250,.18)', badgeInk: '#93c5fd',
  },
  sakura: {
    bg1: '#fff4f7', bg2: '#fde2ec', orb1: 'rgba(244,114,182,.22)', orb2: 'rgba(251,191,36,.16)',
    card: 'rgba(255,255,255,.90)', border: 'rgba(236,72,153,.20)',
    ink: '#3b1d2e', ink2: '#7a4b63', accent: '#d9468f', badgeBg: 'rgba(236,72,153,.13)', badgeInk: '#be185d',
  },
};

function ixRoundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function ixClipText(ctx, text, maxW) {
  let s = String(text || '');
  if (ctx.measureText(s).width <= maxW) return s;
  while (s.length > 1 && ctx.measureText(s + '…').width > maxW) s = s.slice(0, -1);
  return s + '…';
}

function ixFmtDate(ts) {
  if (!ts) return '今日直播';
  const d = new Date(ts * 1000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function ixFmtDur(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60);
  if (h > 0) return `${h} 小时 ${m} 分钟`;
  if (m > 0) return `${m} 分钟`;
  return `${sec} 秒`;
}

function ixDrawReport() {
  const cv = $('ix-rp-cv');
  if (!cv) return;
  const data = ixReportSrc ? ixBuildHistReport(ixReportSrc) : ixBuildLiveReport();
  const th = IX_THEMES[ixReportOpts.theme] || IX_THEMES.frost;
  const font = '"HarmonyOS Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif';

  if ($('ix-rp-src')) {
    $('ix-rp-src').textContent = ixReportSrc ? `当前预览：历史场次（${ixFmtDate(data.start)}）` : '当前预览：本场实时数据';
  }
  if ($('ix-rp-backlive')) $('ix-rp-backlive').hidden = !ixReportSrc;

  const clips = ixReportOpts.showClips ? (data.clips || []).slice(0, 4) : [];
  const topRank = (data.rank || []).slice(0, 3);
  const W = 900;
  let H = 560;
  if (topRank.length) H += 155;
  if (clips.length) H += 72 + clips.length * 46;
  if (ixReportOpts.showBrand) H += 44;

  const dpr = 2;
  cv.width = W * dpr;
  cv.height = H * dpr;
  const ctx = cv.getContext('2d');
  ctx.scale(dpr, dpr);

  // 背景渐变与柔光圆
  const bg = ctx.createLinearGradient(0, 0, W, H);
  bg.addColorStop(0, th.bg1);
  bg.addColorStop(1, th.bg2);
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  ctx.fillStyle = th.orb1;
  ctx.beginPath(); ctx.arc(W - 90, 90, 210, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = th.orb2;
  ctx.beginPath(); ctx.arc(110, H - 80, 190, 0, Math.PI * 2); ctx.fill();

  // 头部卡片
  const pad = 42;
  ixRoundRect(ctx, pad, 36, W - pad * 2, 148, 22);
  ctx.fillStyle = th.card; ctx.fill();
  ctx.strokeStyle = th.border; ctx.lineWidth = 1.5; ctx.stroke();

  // 标签胶囊
  const badgeText = `${ixFmtDate(data.start)} · 直播时长 ${ixFmtDur(data.end - data.start)}`;
  ctx.font = `600 16px ${font}`;
  const bw = ctx.measureText(badgeText).width + 26;
  ixRoundRect(ctx, pad + 26, 58, bw, 32, 16);
  ctx.fillStyle = th.badgeBg; ctx.fill();
  ctx.fillStyle = th.badgeInk;
  ctx.fillText(badgeText, pad + 39, 80);

  ctx.font = `700 30px ${font}`;
  ctx.fillStyle = th.ink;
  ctx.fillText(ixClipText(ctx, data.title || '今日下播战报', W - pad * 2 - 52), pad + 26, 128);

  ctx.font = `500 17px ${font}`;
  ctx.fillStyle = th.ink2;
  const sub = `主播：${data.anchor}${data.area ? `  ·  分区：${data.area}` : ''}`;
  ctx.fillText(ixClipText(ctx, sub, W - pad * 2 - 52), pad + 26, 162);

  // 核心数据 6 宫格
  const kpis = [
    { k: '弹幕总数', v: num(data.dm_total), s: '条互动弹幕' },
    { k: '来过观众', v: num(data.user_count), s: `看过 ${num(data.watched)}` },
    { k: '新增关注', v: num(data.follows), s: `点赞 ${num(data.likes)}` },
    { k: '本场大航海', v: `${data.guard_count}`, s: '位新舰/续费' },
    { k: '醒目留言 SC', v: `${data.sc_count}`, s: '条留言' },
    ixReportOpts.hideMoney
      ? { k: '最高在线', v: num(data.peak_online || data.user_count), s: '场内人气峰值' }
      : { k: '本场总流水', v: `¥${Number(data.total || 0).toFixed(1)}`, s: `礼 ¥${(data.flow.gift || 0).toFixed(0)} · SC ¥${(data.flow.sc || 0).toFixed(0)}` },
  ];

  let y = 206;
  const cols = 3, gap = 16, cw = (W - pad * 2 - gap * (cols - 1)) / cols, ch = 118;
  kpis.forEach((item, idx) => {
    const col = idx % cols, row = Math.floor(idx / cols);
    const x = pad + col * (cw + gap), yy = y + row * (ch + gap);
    ixRoundRect(ctx, x, yy, cw, ch, 18);
    ctx.fillStyle = th.card; ctx.fill();
    ctx.strokeStyle = th.border; ctx.lineWidth = 1.5; ctx.stroke();

    ctx.font = `600 16px ${font}`;
    ctx.fillStyle = th.ink2;
    ctx.fillText(item.k, x + 20, yy + 34);

    ctx.font = `700 32px ${font}`;
    ctx.fillStyle = th.accent;
    ctx.fillText(ixClipText(ctx, String(item.v), cw - 40), x + 20, yy + 76);

    ctx.font = `500 14px ${font}`;
    ctx.fillStyle = th.ink2;
    ctx.fillText(ixClipText(ctx, item.s, cw - 40), x + 20, yy + 102);
  });
  y += 2 * (ch + gap) + 12;

  // 感谢榜 Top 3
  if (topRank.length) {
    ixRoundRect(ctx, pad, y, W - pad * 2, 132, 20);
    ctx.fillStyle = th.card; ctx.fill();
    ctx.strokeStyle = th.border; ctx.lineWidth = 1.5; ctx.stroke();

    ctx.font = `700 19px ${font}`;
    ctx.fillStyle = th.ink;
    ctx.fillText('🏆 本场特别感谢', pad + 24, y + 38);

    const medals = ['🥇', '🥈', '🥉'];
    const rw = (W - pad * 2 - 48 - 24) / 3;
    topRank.forEach((u, i) => {
      const rx = pad + 24 + i * (rw + 12), ry = y + 54;
      ixRoundRect(ctx, rx, ry, rw, 58, 12);
      ctx.fillStyle = th.badgeBg; ctx.fill();
      ctx.font = `700 18px ${font}`;
      ctx.fillStyle = th.ink;
      ctx.fillText(ixClipText(ctx, `${medals[i]} ${u.name || ''}`, rw - 24), rx + 12, ry + 27);
      ctx.font = `500 14px ${font}`;
      ctx.fillStyle = th.ink2;
      const subU = ixReportOpts.hideMoney ? (u.guard ? GN[u.guard] || '大航海支持' : '热情支持') : `支持 ¥${Number(u.spend || 0).toFixed(1)}`;
      ctx.fillText(ixClipText(ctx, subU, rw - 24), rx + 12, ry + 48);
    });
    y += 152;
  }

  // 本场高能时刻
  if (clips.length) {
    const chBox = 58 + clips.length * 44;
    ixRoundRect(ctx, pad, y, W - pad * 2, chBox, 20);
    ctx.fillStyle = th.card; ctx.fill();
    ctx.strokeStyle = th.border; ctx.lineWidth = 1.5; ctx.stroke();

    ctx.font = `700 19px ${font}`;
    ctx.fillStyle = th.ink;
    ctx.fillText('✂️ 本场高能时刻', pad + 24, y + 36);

    clips.forEach((cl, i) => {
      const cy = y + 66 + i * 44;
      ixRoundRect(ctx, pad + 24, cy - 18, 92, 28, 8);
      ctx.fillStyle = th.badgeBg; ctx.fill();
      ctx.font = `700 14px ui-monospace, Consolas, monospace`;
      ctx.fillStyle = th.badgeInk;
      ctx.fillText(cl.offset || '00:00:00', pad + 35, cy + 1);

      ctx.font = `600 16px ${font}`;
      ctx.fillStyle = th.ink;
      const desc = `[${cl.label || '高能'}] ${cl.note || cl.sample || '精彩瞬间'}`;
      ctx.fillText(ixClipText(ctx, desc, W - pad * 2 - 150), pad + 130, cy + 1);
    });
    y += chBox + 18;
  }

  // 底部水印
  if (ixReportOpts.showBrand) {
    ctx.font = `500 14px ${font}`;
    ctx.fillStyle = th.ink2;
    ctx.textAlign = 'center';
    ctx.fillText(`由 ${BRAND_NAME()} Danmist 生成 · 感谢每一条弹幕与陪伴`, W / 2, H - 20);
    ctx.textAlign = 'left';
  }
}

/* ---------- 事件绑定 ---------- */
$('interactbtn')?.addEventListener('click', () => openInteract());
$('interactclose')?.addEventListener('click', closeAll);

document.addEventListener('click', e => {
  const tb = e.target.closest('#interactbox [data-ixt]');
  if (tb) { ixTab = tb.dataset.ixt; ixSyncTabs(); drawInteract(true); return; }

  // 抽奖按钮
  if (e.target.closest('#ix-rf-start')) {
    ixSend({
      cmd: 'raffle_cmd', action: 'start',
      title: ($('ix-rf-title')?.value || '').trim() || '直播间抽奖',
      keyword: ($('ix-rf-kw')?.value || '').trim(),
      exact: !!$('ix-rf-exact')?.checked,
      count: Math.max(1, Math.min(50, parseInt($('ix-rf-cnt')?.value, 10) || 1)),
      min_medal: Math.max(0, Math.min(40, parseInt($('ix-rf-medal')?.value, 10) || 0)),
      guard_only: !!$('ix-rf-guard')?.checked,
      allow_repeat: !!$('ix-rf-repeat')?.checked,
    });
    return;
  }
  if (e.target.closest('#ix-rf-stop')) { ixSend({ cmd: 'raffle_cmd', action: 'stop' }); return; }
  if (e.target.closest('#ix-rf-draw')) {
    ixSend({ cmd: 'raffle_cmd', action: 'draw', count: Math.max(1, Math.min(50, parseInt($('ix-rf-cnt')?.value, 10) || 1)) });
    return;
  }
  if (e.target.closest('#ix-rf-reset')) { ixSend({ cmd: 'raffle_cmd', action: 'reset' }); return; }
  if (e.target.closest('#ix-rf-clrh')) { ixSend({ cmd: 'raffle_cmd', action: 'reset', clear_history: true }); return; }
  if (e.target.closest('#ix-rf-copy')) {
    const names = (ixData().raffle?.winners || []).map((w, i) => `${i + 1}. ${w.name}`).join('\n');
    if (names) navigator.clipboard?.writeText(names).then(() => note('已复制中奖名单', true)).catch(() => note('复制失败', false));
    return;
  }

  // 投票按钮
  const plTpl = e.target.closest('[data-ixpltpl]');
  if (plTpl) {
    const map = {
      game: ['今晚玩什么？', '瓦罗兰特\n永劫无间\n英雄联盟\n聊天杂谈'],
      song: ['下一首听什么风格？', '抒情慢歌\n燃曲快歌\n二次元动漫\n粤语经典'],
      stay: ['要不要加班再播半小时？', '加！继续播\n早点休息明天见'],
    };
    const t = map[plTpl.dataset.ixpltpl];
    if (t) { $('ix-pl-title').value = t[0]; $('ix-pl-opts').value = t[1]; }
    return;
  }
  if (e.target.closest('#ix-pl-start')) {
    const opts = ($('ix-pl-opts')?.value || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    if (opts.length < 2) { note('请每行写一个选项，至少填写 2 个选项', false); return; }
    ixSend({
      cmd: 'poll_cmd', action: 'start',
      title: ($('ix-pl-title')?.value || '').trim() || '弹幕投票',
      options: opts.slice(0, 6),
      duration: Math.max(0, Math.min(1800, parseInt($('ix-pl-dur')?.value, 10) || 0)),
      allow_change: !!$('ix-pl-chg')?.checked,
    });
    return;
  }
  if (e.target.closest('#ix-pl-stop')) { ixSend({ cmd: 'poll_cmd', action: 'stop' }); return; }
  if (e.target.closest('#ix-pl-reset')) { ixSend({ cmd: 'poll_cmd', action: 'reset' }); return; }

  // OBS 目标进度条按钮
  if (e.target.closest('#ix-gl-save')) {
    ixSend({
      cmd: 'goal_cmd', action: 'set',
      title: ($('ix-gl-title')?.value || '').trim() || '直播间目标',
      metric: $('ix-gl-metric')?.value || 'guard',
      target: Math.max(1, Number($('ix-gl-target')?.value) || 10),
      unit: ($('ix-gl-unit')?.value || '').trim(),
      style: $('ix-gl-style')?.value || 'frost',
      color: $('ix-gl-color')?.value || '#4a8cc4',
      show: !!$('ix-gl-show')?.checked,
    });
    return;
  }
  const stp = e.target.closest('[data-ixglstep]');
  if (stp) { ixSend({ cmd: 'goal_cmd', action: 'step', delta: Number(stp.dataset.ixglstep) || 0 }); return; }
  if (e.target.closest('#ix-gl-reset')) { ixSend({ cmd: 'goal_cmd', action: 'reset' }); return; }
  if (e.target.closest('#ix-gl-copy')) {
    const url = ixGoalUrl();
    navigator.clipboard?.writeText(url).then(() => note('已复制 OBS 目标条地址，在 OBS 浏览器源粘贴即可', true)).catch(() => $('ix-gl-url')?.select());
    return;
  }

  // 高能切片打点按钮
  const preset = e.target.closest('[data-ixcltag]');
  if (preset) {
    const n = ($('ix-cl-note')?.value || '').trim();
    if (ixSend({ cmd: 'clip_cmd', action: 'mark', label: preset.dataset.ixcltag, note: n })) {
      if ($('ix-cl-note')) $('ix-cl-note').value = '';
    }
    return;
  }
  if (e.target.closest('#ix-cl-mark')) {
    const n = ($('ix-cl-note')?.value || '').trim();
    if (ixSend({ cmd: 'clip_cmd', action: 'mark', label: '高能', note: n })) {
      if ($('ix-cl-note')) $('ix-cl-note').value = '';
    }
    return;
  }
  const clDel = e.target.closest('[data-ixcldel]');
  if (clDel) { ixSend({ cmd: 'clip_cmd', action: 'del', id: clDel.dataset.ixcldel }); return; }
  if (e.target.closest('#ix-cl-clear')) { ixSend({ cmd: 'clip_cmd', action: 'clear' }); return; }
  if (e.target.closest('#ix-cl-savecfg')) {
    ixSend({
      cmd: 'clip_cmd', action: 'config',
      auto_on: !!$('ix-cl-auto')?.checked,
      auto_threshold: Math.max(10, Math.min(200, parseInt($('ix-cl-thr')?.value, 10) || 25)),
      auto_cooldown: Math.max(30, Math.min(600, parseInt($('ix-cl-cd')?.value, 10) || 90)),
    });
    return;
  }
  if (e.target.closest('#ix-cl-copy')) {
    const txt = ixClipsToText(ixData().clips?.items || []);
    if (!txt) { note('当前没有可复制的打点', false); return; }
    navigator.clipboard?.writeText(txt).then(() => note('已复制切片时间轴', true)).catch(() => note('复制失败', false));
    return;
  }
  if (e.target.closest('#ix-cl-txt')) {
    const txt = ixClipsToText(ixData().clips?.items || []);
    if (!txt) { note('当前没有可导出的打点', false); return; }
    ixDownloadBlob(`danmist-clips-${ixFmtDate(Date.now() / 1000)}.txt`, new Blob([txt], { type: 'text/plain;charset=utf-8' }));
    return;
  }
  if (e.target.closest('#ix-cl-csv')) {
    const items = ixData().clips?.items || [];
    if (!items.length) { note('当前没有可导出的打点', false); return; }
    ixDownloadBlob(`danmist-markers-${ixFmtDate(Date.now() / 1000)}.csv`, new Blob([ixClipsToCsv(items)], { type: 'text/csv;charset=utf-8' }));
    return;
  }

  // 下播战报按钮
  const rpTh = e.target.closest('[data-ixrpth]');
  if (rpTh) {
    ixReportOpts.theme = rpTh.dataset.ixrpth;
    document.querySelectorAll('[data-ixrpth]').forEach(b => b.classList.toggle('on', b === rpTh));
    ixDrawReport();
    return;
  }
  if (e.target.closest('#ix-rp-backlive')) { ixReportSrc = null; ixDrawReport(); return; }
  if (e.target.closest('#ix-rp-dl')) {
    const cv = $('ix-rp-cv');
    if (!cv) return;
    cv.toBlob(blob => {
      if (blob) ixDownloadBlob(`danmist-report-${ixFmtDate((ixReportSrc?.start || Date.now() / 1000))}.png`, blob);
    }, 'image/png');
    return;
  }
  if (e.target.closest('#ix-rp-copy')) {
    const cv = $('ix-rp-cv');
    if (!cv) return;
    if (!window.ClipboardItem || !navigator.clipboard?.write) { note('当前浏览器不支持直接复制图片，请点「下载高清 PNG」', false); return; }
    cv.toBlob(async blob => {
      try {
        await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
        note('战报图片已复制到剪贴板，可直接粘贴发送！', true);
      } catch {
        note('浏览器拦截了图片复制，请点「下载高清 PNG」', false);
      }
    }, 'image/png');
    return;
  }
});

document.addEventListener('change', e => {
  if (e.target.id === 'ix-gl-metric') {
    const units = { guard: '艘', yuan: '元', dm: '条', follow: '人', manual: '次' };
    if ($('ix-gl-unit')) $('ix-gl-unit').value = units[e.target.value] ?? '';
  }
  if (e.target.id === 'ix-rp-nomoney') { ixReportOpts.hideMoney = e.target.checked; ixDrawReport(); }
  if (e.target.id === 'ix-rp-clips') { ixReportOpts.showClips = e.target.checked; ixDrawReport(); }
  if (e.target.id === 'ix-rp-brand') { ixReportOpts.showBrand = e.target.checked; ixDrawReport(); }
});

// 快捷键 Alt+M：直播中随时一键高能打点（不打断输入框打字）
addEventListener('keydown', e => {
  if (e.altKey && !e.ctrlKey && !e.metaKey && e.key.toLowerCase() === 'm') {
    if (!S.admin || S.side || document.body.classList.contains('viewer')) return;
    const el = document.activeElement;
    if (el?.matches?.('input, textarea, select')) return;
    e.preventDefault();
    ixSend({ cmd: 'clip_cmd', action: 'mark', label: '高能', note: '快捷键打点' });
  }
});

// 投票倒计时每秒刷新
ixPollTick = setInterval(() => {
  const box = $('interactbox');
  if (!box || !box.classList.contains('open') || ixTab !== 'poll') return;
  const p = ixData().poll;
  if (p && p.status === 'open' && p.end_at > 0) ixDrawPoll(p, false);
}, 1000);
