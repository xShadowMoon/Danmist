// 雾幕主页面 · 工作模式菜单、弹幕小窗、按钮、飘雪，最后开始连接
// 这几个文件按顺序加载，共用同一套全局变量。加载时只能直接用前面文件里的东西，用后面文件的函数要放进回调里
/* ---------- 工作模式菜单（画在顶栏；真正切换交给 workbench.js 里隐藏的 #workmode） ---------- */
const WM_ICON = {
  custom: '<svg viewBox="0 0 24 24"><path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/></svg>',
  sing: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6"/></svg>',
  chat: '<svg viewBox="0 0 24 24"><path d="M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-7l-4.5 3.5V17H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z"/><path d="M8 10h8M8 13h5"/></svg>',
  moderate: '<svg viewBox="0 0 24 24"><path d="M12 3 5 6v5c0 4.6 3 8.4 7 10 4-1.6 7-5.4 7-10V6z"/><path d="m9 12 2 2 4-4"/></svg>',
};
const WM_NAME = { custom: '我的布局', sing: '唱歌', chat: '聊天', moderate: '房管' };
function drawWorkMode() {
  const v = $('workmode').value || 'custom';
  $('workmodeico').innerHTML = WM_ICON[v];
  $('workmodelbl').textContent = ' ' + WM_NAME[v];
  $('workmodebtn').classList.toggle('on', v !== 'custom');
  $('workmenu').innerHTML = ['custom', 'sing', 'chat', 'moderate'].map((k, i) => `${i === 1 ? '<hr>' : ''}<button role="menuitemradio" aria-checked="${k === v}" data-wm="${k}"${k === v ? ' class="on"' : ''}><span class="wi">${WM_ICON[k]}</span>${WM_NAME[k]}<svg class="ck" viewBox="0 0 16 16"><path d="m3.5 8.5 3 3 6-7"/></svg></button>`).join('');
}
const wmOpen = on => { $('workmenu').hidden = !on; $('workmodebtn').setAttribute('aria-expanded', on); };
$('workmodebtn').onclick = e => { e.stopPropagation(); drawWorkMode(); wmOpen($('workmenu').hidden); };
$('workmenu').onclick = e => {
  const b = e.target.closest('[data-wm]');
  if (!b) return;
  wmOpen(false);
  if ($('workmode').value === b.dataset.wm) return;
  $('workmode').value = b.dataset.wm;
  $('workmode').dispatchEvent(new Event('change'));
};
$('workmode').addEventListener('change', drawWorkMode);
document.addEventListener('click', e => { if (!e.target.closest('.wmode')) wmOpen(false); });
addEventListener('keydown', e => { if (e.key === 'Escape') wmOpen(false); });
setTimeout(drawWorkMode, 0);  // workbench.js 读完上次的模式之后再画
/* ---------- 悬浮小窗：支持弹幕 / 礼物 / SC / 观众 / 点歌 / 进房多窗独立或连锁合体 ---------- */
const POP_SIZES = { dm: [360, 400], sc: [360, 175], gift: [360, 210], giftsc: [360, 220], users: [360, 360], req: [360, 380], enter: [360, 220], dock: [360, 610] };
const POP_TITLES = { dm: '弹幕', gift: '礼物', sc: 'SC', giftsc: '礼物 & SC', users: '观众', req: '点歌', enter: '进房', dock: '悬浮小窗' };
function defaultPopGroup() {
  if (popMerge.dmGift && popMerge.dmSc) return ['dm'];
  if (popMerge.giftSc) return ['gift', 'dm'];  // 小窗默认 SC 合入礼物栏 + 弹幕
  const list = [];
  if (!popMerge.dmSc) list.push('sc');
  if (!popMerge.dmGift) list.push('gift');
  list.push('dm');
  return list;
}
// 按钮在弹幕面板的标题栏里，面板搬进画中画后按 id 在主页面找不到它，先记下来
const popBtn = document.getElementById('dmpop');
function syncPop() {
  if (!pipWin) return;
  const d = pipWin.document;
  d.documentElement.dataset.theme = document.documentElement.dataset.theme;
  d.documentElement.style.cssText = document.documentElement.style.cssText;
  d.body.className = document.body.className + ' pip';
}
async function openPop(kind = 'dm') {
  let target = POP_KINDS.has(kind) && kind !== 'dock' ? kind : 'dm';
  if (target === 'sc' && popMerge.giftSc) target = 'gift';
  if (target === 'dm' && pipWin) { popBack(); return; }
  if (window.pywebview?.api?.popout) {
    // 点弹幕小窗按钮时默认把 礼物（含 SC）+ 弹幕 一起打开
    if (target === 'dm' && window.pywebview.api.popout_group) {
      window.pywebview.api.popout_group(defaultPopGroup());
      return;
    }
    window.pywebview.api.popout(target);
    return;
  }
  const [w, h] = POP_SIZES[target] || [360, 400];
  const fallback = () => window.open(`${location.pathname}?pop=${target}`, `xwpop_${target}`, `width=${w},height=${h}`);
  if (target !== 'dm' || !window.documentPictureInPicture) { fallback(); return; }
  try { pipWin = await documentPictureInPicture.requestWindow({ width: 360, height: 420 }); } catch { pipWin = null; fallback(); return; }
  const d = pipWin.document, p = $('p-dm');
  d.title = '💬 弹幕';
  document.querySelectorAll('style, link[rel=stylesheet]').forEach(s => { const c = s.cloneNode(true); if (s.href) c.href = s.href; d.head.appendChild(c); });
  p.style.flex = '';
  d.body.appendChild(p);
  syncPop(); renderLayout(); followNow();
  popBtn.classList.add('on'); popBtn.title = '收回主窗口';
  pipPanel = p;
  pipWin.addEventListener('pagehide', popBack);
}
// 收回主窗口：弹幕面板这时还在小窗的页面里，要先把它搬回来（按 id 在主页面找不到它）。
// 小窗已经被关掉、或者引用丢了，点「收回来」也一样能恢复
let pipPanel = null;
function popBack() {
  const w = pipWin, p = pipPanel || $('p-dm');
  pipWin = null; pipPanel = null;
  if (p && p.ownerDocument !== document) $('pool').appendChild(document.adoptNode(p));
  popBtn.classList.remove('on'); popBtn.title = '弹幕小窗：浮在最上面';
  renderLayout(); followNow();
  try { if (w && !w.closed) w.close(); } catch {}
}
setInterval(() => { if (pipWin && pipWin.closed) popBack(); }, 2000);
document.addEventListener('click', e => {
  const b = e.target.closest('[data-popout]');
  if (b) { e.stopPropagation(); openPop(b.dataset.popout || 'dm'); return; }
  const rm = e.target.closest('[data-dockrm]');
  if (rm) { e.stopPropagation(); window.pywebview?.api?.remove_dock_panel?.(rm.dataset.dockrm); return; }
  if (e.target.closest('[data-popback]')) popBack();
});
window.onDockPanels = list => {
  if (POP_KIND !== 'dock' || !Array.isArray(list)) return;
  dockPanels = list.filter(k => k && k !== 'dock' && POP_KINDS.has(k));
  if (!dockPanels.length) dockPanels = ['gift', 'dm'];
  renderLayout(); drawPopMergeUi(); renderDm(); renderGifts();
};
function drawPopMergeUi() {
  document.querySelectorAll('[data-pm]').forEach(el => { el.checked = !!popMerge[el.dataset.pm]; });
  const bar = $('popbar'), box = $('popmerge');
  if (!POP || !bar || !box) return;
  bar.hidden = false;
  const chips = [];
  if (popHasKind('gift') || popHasKind('sc')) {
    chips.push(`<label class="popchip" title="仅在小窗内把 SC 合并到礼物栏（有 SC 时置顶显示 + 单独 SC 页签，不影响主界面）"><input type="checkbox" data-pm="giftSc"${popMerge.giftSc ? ' checked' : ''}><span>SC合入礼物</span></label>`);
  }
  if (popHasKind('dm')) {
    chips.push(`<label class="popchip" title="把礼物和上舰直接混排显示在弹幕流里"><input type="checkbox" data-pm="dmGift"${popMerge.dmGift ? ' checked' : ''}><span>合礼物</span></label>`);
    chips.push(`<label class="popchip" title="把醒目留言（SC）直接混排显示在弹幕流里"><input type="checkbox" data-pm="dmSc"${popMerge.dmSc ? ' checked' : ''}><span>合SC</span></label>`);
  }
  box.innerHTML = chips.length ? chips.join('') : `<span class="popkindlbl">${esc(POP_TITLES[POP_KIND] || '小窗')}</span>`;
}
function onPopMergeChanged() {
  if (POP && POP_KIND === 'dock') {
    if (!popMerge.giftSc && dockPanels.includes('gift') && !dockPanels.includes('sc')) {
      dockPanels = ['sc', ...dockPanels];
      window.pywebview?.api?.set_dock_panels?.(dockPanels);
    } else if (popMerge.giftSc && dockPanels.includes('gift') && dockPanels.includes('sc')) {
      dockPanels = dockPanels.filter(k => k !== 'sc');
      window.pywebview?.api?.set_dock_panels?.(dockPanels);
    }
    renderLayout();
  }
  drawPopMergeUi();
  if (POP && popHasKind('dm')) renderDm();
  if (POP && (popHasKind('gift') || popHasKind('sc'))) renderGifts();
}
document.addEventListener('change', e => {
  const el = e.target.closest('[data-pm]');
  if (!el) return;
  savePopMerge({ [el.dataset.pm]: el.checked });
});
addEventListener('storage', e => {
  if (e.key !== 'xw-pop-merge') return;
  popMerge = loadPopMerge();
  onPopMergeChanged();
});
drawPopMergeUi();

/* ---------- 按钮 ---------- */
document.querySelectorAll('[data-g]').forEach(t => t.onclick = () => {
  giftTab = t.dataset.g; document.querySelectorAll('[data-g]').forEach(x => x.classList.toggle('on', x === t)); renderGifts();
});
document.querySelectorAll('[data-u]').forEach(t => t.onclick = () => {
  userTab = t.dataset.u; document.querySelectorAll('[data-u]').forEach(x => x.classList.toggle('on', x === t)); renderUsers();
  if (userTab === 'mute') { mutes = null; muteMsg = ''; renderUsers(); askMutes(); }
});
/* ---------- 飘雪：用 CSS 动画让显卡去挪雪花，不用每帧重画，几乎不占 CPU；设置里能关 ---------- */
let snowShown = false;
function snowOn(on) {
  if (POP) on = false;
  if (on === snowShown) return;
  snowShown = on;
  const box = $('snow');
  box.innerHTML = on ? Array.from({ length: 18 }, () => {
    const size = (Math.random() * 3 + 2).toFixed(1), dur = (Math.random() * 10 + 12).toFixed(1);
    return `<i style="left:${(Math.random() * 100).toFixed(1)}%;width:${size}px;height:${size}px;animation-duration:${dur}s;animation-delay:-${(Math.random() * dur).toFixed(1)}s;--dx:${Math.round(Math.random() * 80 - 40)}px"></i>`;
  }).join('') : '';
}

cfg.layout = fixLayout(cfg.layout);
renderLayout();
applyCfg();
ttsUnlockHint();
showCachedView();
connect();

/* ---------- 装到桌面（2026-11-18）：Chrome / Edge 会给一个安装提示，点按钮弹出；已经装了或浏览器不支持就说怎么装 ---------- */
let pwaPrompt = null;
const pwaInstalled = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone;
addEventListener('beforeinstallprompt', e => { e.preventDefault(); pwaPrompt = e; });
addEventListener('appinstalled', () => { pwaPrompt = null; note(`装好了，桌面和开始菜单里有「${BRAND_NAME()}」`); });
$('pwabtn').onclick = async () => {
  if (pwaInstalled()) return note('现在就是桌面应用的窗口');
  if (!pwaPrompt) return note(/Edg\//.test(navigator.userAgent) ? '点地址栏右边的「安装」小图标（或右上角 ⋯ → 应用 → 将此站点作为应用安装）' : '点地址栏右边的「安装」小图标（或右上角 ⋮ → 投放、保存和分享 → 将页面安装为应用）', false);
  pwaPrompt.prompt();
  try { await pwaPrompt.userChoice; } catch {}
  pwaPrompt = null;
};
if (pwaInstalled()) document.body.classList.add('pwa');
// 第一次打开就提示一次（2026-11-18 用户要求）：只给管理链接 / 主播专属链接，普通观众链接不弹；装过了、浏览器不支持（没有安装提示）也不弹。
// 等更新公告、新手引导这些都关了再出来，点「安装」或「以后再说」都不再弹（设置 → 显示 →「装到桌面」随时能装）
let pwaAsked = true; try { pwaAsked = !!localStorage.getItem('xw-pwa-asked'); } catch {}
const pwaDone = () => { $('pwatip').hidden = true; pwaAsked = true; try { localStorage.setItem('xw-pwa-asked', '1'); } catch {} };
if (!pwaAsked && !POP && !pwaInstalled()) setTimeout(() => {
  const t0 = Date.now();
  const tw = setInterval(() => {
    if (pwaAsked) return clearInterval(tw);
    // 浏览器的安装提示事件有时不来（Chrome 有冷却期、已经装过、不是 Chrome/Edge）：最多等 6 秒，之后照样弹卡片，点「安装」改成教怎么手动装
    if ((!pwaPrompt && Date.now() - t0 < 6000) || !S.admin || document.body.classList.contains('viewer')) return;
    if (S.desktop?.launcher) { clearInterval(tw); return; }  // 桌面版（双击「雾幕」打开的）：本来就有桌面快捷方式，不用再装（2026-11-26）
    if (!$('tour').hidden || document.querySelector('#guide.open, #settings.open, #card.open, #hist.open, #laydlg.open, #interactbox.open, #mask.show, dialog[open]')) return;
    clearInterval(tw); $('pwatip').hidden = false;
  }, 1000);
}, 4000);
$('pwalater').onclick = pwaDone;
$('pwayes').onclick = () => {
  if (pwaPrompt) { pwaDone(); $('pwabtn').click(); return; }
  // 没有安装提示：卡片里直接写怎么装，点「知道了」再关
  const edge = /Edg\//.test(navigator.userAgent);
  $('pwatip').querySelector('.pt').innerHTML = '<b>这样装到桌面</b><small>点地址栏最右边的「安装」小图标；没有的话：' + (edge ? '浏览器右上角 ⋯ → 应用 → 将此站点作为应用安装' : '浏览器右上角 ⋮ → 投放、保存和分享 → 将页面安装为应用') + '。已经装过的，那里会显示「在应用中打开」</small>';
  $('pwalater').hidden = true; $('pwayes').textContent = '知道了'; $('pwayes').onclick = pwaDone;
};

/* ---------- 新手引导：第一次打开时圈出最常用的三个按钮，可以跳过；设置 → 显示 → 引导 能再看 ---------- */
const TOUR = [
  ['#sayas', '没登录时观众名字会打码：点这里扫码登录 B 站号'],
  ['#xroombtn', '切换直播间：看别的直播间的弹幕'],
  ['#setbtn', '设置都在这里，顶上能搜索'],
  ['#layoutbtn', '布局：加减模块；按住面板标题能挪，缝隙能拖宽窄'],
  ['#newsbtn', '功能一览：每个功能在哪，点一下带你过去'],
];
/* ---------- 每个模块自己的教学（2026-11-19）：标题栏的「?」，一步步圈出真按钮，每步一句话 ----------
   [选择器, 一句话, 先做的事（比如切到某个页签）] —— 找不到的那步自动跳过 */
const tab = sel => () => document.querySelector(sel)?.click();
// 教学里圈列表里的东西：只圈现在看得见的（2026-11-19 修：以前圈第一条弹幕，直播时早滚出去了，圈圈跑到看不见的地方）
const inView = e => { const l = e.closest('.list, #dmlist'); if (!l) return true; const a = e.getBoundingClientRect(), b = l.getBoundingClientRect(); return a.height > 0 && a.top >= b.top - 1 && a.bottom <= b.bottom + 1; };
const lastName = () => [...document.querySelectorAll('#dmlist .dm .n')].reverse().find(inView) || null;  // 最新、看得见的那条弹幕的名字
const tq = s => typeof s === 'function' ? s() : ([...document.querySelectorAll(s)].find(e => e.getClientRects().length && inView(e)) || document.querySelector(s));
const MTOUR = {
  dm: [['#dmfilter', '只看哪些弹幕'], ['#dmsearch', '搜这一场的弹幕'], ['#dmpop', '弹幕单独开个小窗'],
    [lastName, '点名字：看记录、写备注、禁言'], ['#sayinput', '在这里发弹幕'], ['#sayas', '换成自己的号发'], ['#p-dm .pgear', '字号、颜色、进房提示在这里调']],
  sc: [['#sclist .sc', 'SC 会置顶，倒计时到了自动收起'], ['#sclist [data-saysc]', '▶ 再读一遍'], ['#sclist [data-read]', '✓ 标成已读'],
    ['#scmin', '只看多少元以上'], ['#screadall', '全部标已读']],
  gift: [['#p-gift [data-g="all"]', '礼物和上舰都在这', tab('#p-gift [data-g="all"]')], ['#giftlist .gthx', '✓ 标成已感谢'],
    ['#p-gift [data-g="guard"]', '只看上舰'], ['#p-gift [data-g="rank"]', '送礼榜：本场 / 本周 / 本月'],
    ['#p-gift .pgear', '大特效、动图在这里设置', tab('#p-gift [data-g="all"]')]],
  req: [['#songinput', '打歌名，回车加进歌单', tab('#p-req [data-r="list"]')], ['#reqlist [data-sq="song_now"]', '♪ 标成正在唱'],
    ['#reqlist [data-sq="song_done"]', '✓ 唱完了'], ['#songnext', '唱完点这里，自动换下一首'], ['#songlibrary', '曲库：歌手、标签、歌词'],
    ['#p-req [data-r="song"]', '观众发「点歌 歌名」会出现在这', tab('#p-req [data-r="song"]')], ['#reqlist [data-sq="song_add"]', '＋ 加进歌单'],
    ['#reqrules', '每人能点几首、要几级粉丝牌'], ['#p-req [data-r="list"]', '回到歌单', tab('#p-req [data-r="list"]')]],
  users: [['#p-users [data-u="top"]', '现在在线的人', tab('#p-users [data-u="top"]')], ['#p-users [data-u="all"]', '这场来过的人'],
    ['#p-users [data-u="guard"]', '舰长和到期时间'], ['#p-users [data-u="mute"]', '禁言名单，能解除'], ['#p-users [data-u="top"]', '点名字看这个人', tab('#p-users [data-u="top"]')]],
};
let TOUR_STEPS = TOUR, tourKey = '', tourFollow = 0;
// 先把每一步走一遍，看看哪些在页面上真的有（有的要先切页签），只留下有的 —— 这样「第几步 / 共几步」是准的（2026-11-19 修）
function tourPlan(steps) {
  const ok = steps.filter(st => { try { st[2]?.(); } catch {} return tq(st[0])?.getClientRects().length; });
  return ok;
}
function tourStart(steps, key) {
  closeAll(); tourKey = key || '';
  setTimeout(() => { TOUR_STEPS = tourPlan(steps); tourStep(0); }, 150);
}
function moduleTour(id) { if (MTOUR[id]) tourStart(MTOUR[id], id); }
let tourI = -1;
// 把说明框放在圈出来的东西旁边，不盖住它：下面放得下放下面，不然放上面，再不行放左右
function tourPlace(el) {
  const box = $('tour'), r = el.getBoundingClientRect(), bw = box.offsetWidth, bh = box.offsetHeight, gap = 16;
  let top, left = r.left + r.width / 2 - bw / 2;
  if (r.bottom + gap + bh < innerHeight - 8) top = r.bottom + gap;
  else if (r.top - gap - bh > 8) top = r.top - gap - bh;
  else { top = Math.max(8, Math.min(innerHeight - bh - 8, r.top)); left = r.right + gap + bw < innerWidth - 8 ? r.right + gap : r.left - gap - bw; }
  box.style.top = Math.max(8, top) + 'px';
  box.style.left = Math.max(8, Math.min(innerWidth - bw - 8, left)) + 'px';
}
function spotTo(el) {  // 只挪圈圈，不重放动画
  const r = el.getBoundingClientRect(), pad = 6;
  Object.assign($('spot').style, { left: r.left - pad + 'px', top: r.top - pad + 'px', width: r.width + pad * 2 + 'px', height: r.height + pad * 2 + 'px' });
}
function tourStep(i) {
  if (i >= TOUR_STEPS.length) return tourEnd();
  const st = TOUR_STEPS[i];
  try { st[2]?.(); } catch {}
  let el = tq(st[0]);
  if (!el?.getClientRects().length) return tourStep(i + 1);  // 这一步的东西刚好没了，跳过
  tourI = i;
  const box = $('tour');
  spotlight(el, '', true);
  $('tourtxt').textContent = st[1]; $('tourn').textContent = `${i + 1} / ${TOUR_STEPS.length}`;
  $('tournext').textContent = i === TOUR_STEPS.length - 1 ? '知道了' : '下一步';
  box.hidden = false; document.body.classList.add('touring');
  tourPlace(el);
  // 弹幕、礼物一直在刷新，按钮会挪位置：每 0.25 秒看一次，圈圈和说明框跟着走；
  // 圈住的那个还在、还看得见就一直圈它（不跟着新弹幕跳来跳去），没了或滚出去了才重新找
  clearInterval(tourFollow);
  tourFollow = setInterval(() => {
    if (!el.isConnected || !el.getClientRects().length || !inView(el)) { const e = tq(st[0]); if (!e?.getClientRects().length) return; el = e; }
    spotTo(el); tourPlace(el);
  }, 250);
}
function tourEnd() {
  clearInterval(tourFollow);
  tourI = -1; $('tour').hidden = true; $('spot').classList.remove('show'); document.body.classList.remove('touring');
  if (!tourKey) { try { localStorage.setItem('xw-tour', '1'); localStorage.setItem('xw-start', 'show'); } catch {} drawStart(); }
  TOUR_STEPS = TOUR; tourKey = '';
}
$('tournext').onclick = e => { e.stopPropagation(); tourStep(tourI + 1); };
$('tourskip').onclick = e => { e.stopPropagation(); tourEnd(); };
$('touropen').onclick = () => tourStart(TOUR, '');
document.addEventListener('click', e => { const b = e.target.closest('.phelp'); if (b) { e.stopPropagation(); moduleTour(b.dataset.help); } });
addEventListener('keydown', e => { if (e.key === 'Escape' && tourI >= 0) tourEnd(); });
let tourSeen = false; try { tourSeen = !!localStorage.getItem('xw-tour'); } catch {}
// 不再开局自动黑屏弹 5 步遮罩引导（可在「设置 → 软件 → 引导」随时查看），改为温和显示右下角「开始用」清单
if (!tourSeen && !POP) {
  try { localStorage.setItem('xw-tour', '1'); if (!localStorage.getItem('xw-start')) localStorage.setItem('xw-start', 'show'); } catch {}
  setTimeout(drawStart, 1800);
}

/* ---------- 复制弹幕 / SC 的文字：鼠标移到那一条上，右边出来一个小按钮，点一下就复制（手机上长按文字本来就能复制） ----------
   全页只有这一个按钮，移到哪条就挂到哪条上，不给每条弹幕都多加一个按钮 */
const cpBtn = document.createElement('button');
cpBtn.className = 'cpbtn'; cpBtn.title = '复制这条的文字'; cpBtn.innerHTML = icon('copy');
// 回复按钮（2026-11-21）：跟复制按钮一样全页只有一个，挂在鼠标所在的那条弹幕上（只给管理身份，看别的直播间时没有）
const rpBtn = document.createElement('button');
rpBtn.className = 'cpbtn rpbtn'; rpBtn.title = '回复这条弹幕'; rpBtn.innerHTML = icon('reply');
document.addEventListener('mouseover', e => {
  const row = e.target.closest?.('#dmlist .dm, #sclist .sc, #hdmlist .it');
  if (row && cpBtn.parentElement !== row) row.appendChild(cpBtn);
  const dm = e.target.closest?.('#dmlist .dm:not(.dmsys)');
  if (dm && S.admin && !S.side && rpBtn.parentElement !== dm && dm.dataset.uid) dm.appendChild(rpBtn);
});
rpBtn.addEventListener('click', e => {
  e.stopPropagation();
  const row = rpBtn.parentElement; if (!row) return;
  const uid = Number(row.dataset.uid), name = row.querySelector('.n')?.textContent || '';
  setReply({ uid, name, dmid: row.dataset.dmid || '', text: rowText(row) });
});
// 文字里的小表情按 [妙] 这种写法复制，表情包大图复制它的名字
const rowText = row => {
  const el = (row.querySelector('.txt, .m') || row.querySelector('span:last-of-type')).cloneNode(true);
  el.querySelectorAll('img').forEach(im => im.replaceWith(im.alt || im.title || ''));
  el.querySelectorAll('.rep, .cpbtn, .rpbtn').forEach(x => x.remove());
  return el.textContent.trim();
};
cpBtn.addEventListener('click', async e => {
  e.stopPropagation();
  const row = cpBtn.parentElement; if (!row) return;
  const text = rowText(row);
  try { await navigator.clipboard.writeText(text); note('已复制：' + (text.length > 24 ? text.slice(0, 24) + '…' : text), true); }
  catch { note('没复制上', false); }
});

/* ---------- 切换直播间（2026-11-20）：整页切过去，弹幕、礼物、SC、上舰、观众、数字、标题都换成那个直播间的；
   网址带 ?room=房间号，后台给那个房间单独开一套（只在内存里），主播的记录、统计、OBS 都不受影响 ---------- */
// 2026-11-26：也能切到斗鱼 / 虎牙 / 抖音的直播间，网址里是 room=douyu:9999 这样；B 站还是只写房间号
const SIDE_ROOM = (v => /^\d{1,12}$/.test(v) || /^(douyu|huya|douyin):\d{1,20}$/.test(v) ? v : '')(new URLSearchParams(location.search).get('room') || '');
const xrKey = x => x.plat ? `${x.plat}:${x.room}` : String(x.room);
const XR_PLATS = [['', 'B 站'], ['douyu', '斗鱼'], ['huya', '虎牙'], ['douyin', '抖音']];
// 2026-11-21 名单放到后台：管理链接里增删、开关「普通链接也能切」，普通链接只能切名单里的（最多 10 个）
// 名字都用 B 站用户名（2026-11-20 用户要求）；管理身份切过去一次就会换成那边最新的用户名
const XR_MAX = 10;
const mainName = () => S.room?.anchor_name || ANCHOR();
const xrList = () => (S.xrooms?.rooms || []).map(x => ({ room: x.room, plat: x.plat || '', name: x.name || String(x.room) }));
const xrSend = (open, rooms) => {
  if (!S.admin || window._ws?.readyState !== 1) { note('连接还没好，等一下再试', false); return; }
  window._ws.send(JSON.stringify({ cmd: 'xrooms_set', open: !!open, rooms: rooms.slice(0, XR_MAX).map(x => ({ room: Number(x.room), name: String(x.name || '').slice(0, 40), ...(x.plat ? { plat: x.plat } : {}) })) }));
};
// 普通链接：开关开着、名单里有直播间才出现切换按钮
function xrShow() {
  const w = document.querySelector('.xrwrap');
  if (w) w.hidden = !(S.admin || (S.xrooms?.open && S.xrooms.rooms?.length));
}
function xroomGo(room) {
  room = room && room !== '0' ? String(room) : '';
  const u = new URL(location.href);
  if (room) u.searchParams.set('room', room); else u.searchParams.delete('room');
  location.href = u.toString();
}
// 收到快照后：是别的直播间就在顶上挂一条提示，藏掉只对主播有用的按钮
function sideApply() {
  const sd = S.side;
  xrShow();
  document.body.classList.toggle('side', !!sd);
  $('xroomlbl').textContent = sd ? (sd.uname || sd.room) : mainName();
  $('sidebar').hidden = !sd;
  if (!sd) return;
  // 管理身份：名单里这个直播间的名字换成 B 站现在的用户名
  const a = xrList(), i = a.findIndex(x => xrKey(x) === String(sd.room) || xrKey(x) === SIDE_ROOM);
  if (S.admin && i >= 0 && sd.uname && !sd.plat && a[i].name !== sd.uname) { a[i].name = sd.uname; xrSend(S.xrooms.open, a); }
  $('sidebar').innerHTML = `${icon('tv')}<span>正在看 ${sd.plat ? platTag(sd.plat) + ' ' : ''}<b>${esc(sd.uname || '')}</b> 的直播间 ${esc(String(sd.room).replace(/^\w+:/, ''))}（只是看，朗读和提示音先停着，回到 ${mainName()} 自动恢复）</span><button class="btn sm" id="sideback">回到 ${mainName()}</button>`;
  $('sideback').onclick = () => xroomGo(0);
  document.title = `${sd.uname || sd.room} 的直播间 · ${BRAND_NAME()}`;
}
function xroomMenu() {
  const m = $('xroommenu'), a = xrList(), adm = !!S.admin && !S.host;
  // 2026-11-26 用户：做大一点，在这里就能选平台。每个房间前面标平台；新加的先选平台再填房间号
  const plats = XR_PLATS.filter(([k]) => k !== 'douyin' || S.platforms?.douyin);
  m.innerHTML = `<div class="xrhead"><span>切换直播间</span>${adm ? `<button type="button" class="xrset" id="xrset" title="打开房间与跨平台设置">${icon('gear')} 房间设置</button>` : ''}</div><button data-xr="0"${!SIDE_ROOM ? ' class="on"' : ''}>${icon('mic')}<span class="xrn">${esc(mainName())}</span>${S.main_plat && S.main_plat !== 'bili' ? platTag(S.main_plat) : '<span class="tag plat p-bili">B 站</span>'}<small>${S.room?.room_real || ''}</small></button>`
    + a.map(x => `<div class="xrrow"><button data-xr="${esc(xrKey(x))}"${SIDE_ROOM === xrKey(x) || String(S.side?.room) === xrKey(x) ? ' class="on"' : ''}>${icon('tv')}<span class="xrn">${esc(x.name)}</span>${x.plat ? platTag(x.plat) : '<span class="tag plat p-bili">B 站</span>'}<small>${x.room}</small></button>${adm ? `<button class="xrdel" data-xrdel="${esc(xrKey(x))}" title="从名单里删掉">${icon('close')}</button>` : ''}</div>`).join('')
    + (S.admin ? `<div class="xrnew"><select id="xrplat" title="哪个平台">${plats.map(([k, n]) => `<option value="${k}">${n}</option>`).join('')}</select><input id="xrinput" inputmode="numeric" placeholder="房间号" maxlength="20"><button class="btn sm" id="xrgo" title="只是自己看一下，不加进名单">看</button>${adm ? `<button class="btn sm" id="xradd" title="加进名单，普通链接也能切过去"${a.length >= XR_MAX ? ' disabled' : ''}>加到名单</button>` : ''}</div>`
      + `<div class="xrtip">抖音填 live.douyin.com/ 后面的数字；斗鱼、虎牙填房间号</div>` : '')
    + (adm ? `<div class="xrtip">名单 ${a.length}/${XR_MAX}，在「设置 → 直播间」里管</div>` : '');
  m.hidden = false;
  const r = $('xroombtn').getBoundingClientRect();  // 标题栏会裁掉超出的部分，菜单用 fixed 定位贴在按钮下面
  Object.assign(m.style, { position: 'fixed', left: Math.min(r.left, innerWidth - m.offsetWidth - 8) + 'px', top: r.bottom + 6 + 'px', right: 'auto' });
}
$('xroombtn').onclick = e => { e.stopPropagation(); if ($('xroommenu').hidden) xroomMenu(); else $('xroommenu').hidden = true; };
$('xroommenu').addEventListener('click', e => {
  e.stopPropagation();
  if (e.target.closest('#xrset')) { $('xroommenu').hidden = true; openSettings('room'); return; }
  const d = e.target.closest('[data-xrdel]');
  if (d) return xrSend(S.xrooms?.open, xrList().filter(x => xrKey(x) !== d.dataset.xrdel));
  const b = e.target.closest('[data-xr]');
  if (b) return xroomGo(b.dataset.xr);
  const v = ($('xrinput')?.value || '').replace(/\D/g, ''), pl = $('xrplat')?.value || '', k = v ? (pl ? `${pl}:${v}` : v) : '';
  if (e.target.closest('#xrgo') && k) xroomGo(k);
  if (e.target.closest('#xradd') && k) {
    const a = xrList();
    if (a.some(x => xrKey(x) === k)) { note('名单里已经有了', false); return; }
    if (a.length >= XR_MAX) { note(`名单最多 ${XR_MAX} 个`, false); return; }
    xrSend(S.xrooms?.open, [...a, { room: Number(v), name: pl ? `${XR_PLATS.find(p => p[0] === pl)[1]} ${v}` : '', plat: pl }]);
  }
});
$('xroommenu').addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'xrinput') { const v = e.target.value.replace(/\D/g, ''), pl = $('xrplat')?.value || ''; if (v) xroomGo(pl ? `${pl}:${v}` : v); } });
document.addEventListener('click', e => { if (!$('xroommenu').hidden && !e.target.closest('.xrwrap')) $('xroommenu').hidden = true; });

/* ---------- 半屏（2026-11-20）：顶栏一行放不下时，从后往前把按钮收进「⋯」菜单；设置、工作模式一直留在外面 ---------- */
(() => {
  const ORDER = ['newsbtn', 'histbtn', 'guardsbtn', 'interactbtn', 'obsbtn', 'preflightbtn', 'librarybtn', 'copylink', 'viewbtn', 'compactbtn', 'themebtn', 'layoutbtn', 'ttsbtn'];
  const top = document.querySelector('.top'), wrap = $('morewrap'), menu = $('moremenu'), brand = document.querySelector('.brand');
  // 每个按钮原来的位置放一个看不见的记号，收回来时放回记号后面，顺序不会乱
  const mark = new Map(ORDER.map(id => $(id)).filter(Boolean).map(el => { const c = document.createComment(el.id); el.before(c); return [el, c]; }));
  const wrapped = () => top.offsetHeight > brand.offsetHeight + 12;
  const pinTip = () => {  // 「更多」最下面：挑哪些放外面
    let tip = $('morepin');
    if (!tip) { tip = document.createElement('button'); tip.id = 'morepin'; tip.className = 'btn morepin'; tip.innerHTML = '<span class="lbl">挑哪些放到外面…</span>'; tip.onclick = () => goTo('set:view > #topbtns', '顶栏按钮'); }
    menu.appendChild(tip);
  };
  function fitTop() {
    for (const [el, c] of mark) if (el.parentNode === menu) c.after(el);
    menu.hidden = true; wrap.hidden = true; top.classList.remove('icons', 'narrow');
    // 2026-11-26：没勾「放外面」的按钮一直在「更多」里；外面的带字
    const pin = typeof topPinned === 'function' ? topPinned() : [];
    for (const id of ORDER) { const el = $(id); if (el && !pin.includes(id) && el.getClientRects().length) menu.appendChild(el); }
    if (menu.querySelector('.btn:not(#morepin)')) { pinTip(); wrap.hidden = false; } else $('morepin')?.remove();
    if (innerWidth <= 640) {  // 手机（2026-11-21）：按钮挤成两行太占地方，不常用的直接收进「⋯」
      top.classList.add('icons');
      for (const id of ORDER) { const el = $(id); if (el && !['themebtn', 'viewbtn'].includes(id) && el.getClientRects().length) menu.appendChild(el); }
      wrap.hidden = !menu.children.length;
      return;
    }
    if (!wrapped()) return;
    top.classList.add('narrow');  // 先让标题短一点、藏掉排名（2026-11-26：外面的按钮尽量带字）
    if (!wrapped()) return;
    top.classList.add('icons');  // 再去掉文字
    if (!wrapped()) return;
    wrap.hidden = false;
    for (const id of ORDER) {
      const el = $(id);
      if (!el || !el.getClientRects().length || el.parentNode === menu) continue;
      menu.insertBefore(el, $('morepin'));
      if (!wrapped()) break;
    }
    if (!$('morepin')) pinTip();
  }
  let t = 0;
  addEventListener('resize', () => { clearTimeout(t); t = setTimeout(fitTop, 120); });
  new ResizeObserver(() => { clearTimeout(t); t = setTimeout(fitTop, 120); }).observe(top);  // 按钮显示 / 隐藏、标题变长也会重排
  $('morebtn').onclick = e => { e.stopPropagation(); menu.hidden = !menu.hidden; };
  menu.addEventListener('click', () => setTimeout(() => { menu.hidden = true; }, 0));
  document.addEventListener('click', e => { if (!menu.hidden && !e.target.closest('#morewrap')) menu.hidden = true; });
  setTimeout(fitTop, 300);
  window.fitTop = fitTop;
  // 面板标题栏放不下：加 .tight，页签换到第二行
    const over = e => e && e.getClientRects().length && e.scrollWidth > e.clientWidth + 1;
  const fitHead = h => { if (!h) return; h.classList.remove('tight'); if (over(h) || [...h.querySelectorAll('.tabs, .ttl')].some(over)) h.classList.add('tight'); };
  const ro = new ResizeObserver(es => { for (const e of es) fitHead(e.target.querySelector(':scope > header')); });
  const watch = () => document.querySelectorAll('.panel > header').forEach(h => { if (!h._fit) { h._fit = 1; ro.observe(h.parentElement); } fitHead(h); });
  setTimeout(watch, 400); addEventListener('resize', () => setTimeout(watch, 150));
  window.fitHeads = watch;
})();

/* ---------- 每个模块自己的设置（2026-11-18）：标题栏右边一个齿轮，点开就是这一栏的设置；总设置只留整体的 ---------- */
// 设置项从总设置里原样搬过来（事件都还在），所以存法、默认值都不变
const MSET = {
  // 2026-11-19 分组：弹幕、SC、礼物的设置在 index.html 里各是一页（带小标题），整页搬进齿轮
  dm: { title: '弹幕设置', pick: [() => [...($q('[data-sp="dm"]')?.children || [])]] },
  sc: { title: 'SC 设置', pick: [() => [...($q('[data-sp="sc"]')?.children || [])]] },
  gift: { title: '礼物设置', pick: [() => [...($q('[data-sp="gift"]')?.children || [])]] },
  enter: { title: '进房设置', pick: [() => $q('[data-k="fs.enter"]')?.closest('.opt')] },
  users: { title: '观众设置', pick: [() => $q('[data-k="fs.users"]')?.closest('.opt')] },
  req: { title: '点歌设置', pick: [() => $q('[data-k="fs.req"]')?.closest('.opt')] },
};
function $q(sel) { return document.querySelector(sel); }
// 2026-11-21 改版：齿轮不再弹小窗，直接打开设置窗口里这一栏的那一页
for (const [id, m] of Object.entries(MSET)) {
  const head = $('p-' + id)?.querySelector(':scope > header');
  if (!head) continue;
  if (MTOUR[id]) { const h = document.createElement('button'); h.className = 'phelp'; h.title = '这个模块怎么用'; h.innerHTML = icon('help'); h.dataset.help = id; head.appendChild(h); }
  const b = document.createElement('button');
  b.className = 'pgear'; b.title = m.title; b.innerHTML = icon('gear'); b.dataset.mset = id;
  b.onclick = e => { e.stopPropagation(); openSettings(id); };
  head.appendChild(b);  // 齿轮一律放在标题栏最右边（2026-11-18 用户要求位置统一）
}

// 主播专属链接的样子（2026-11-18）：左上角图标和浏览器标签页图标换成主播的头像
function setHostLook() {
  const logo = document.querySelector('.brand .logo');
  if (logo && !logo.querySelector('img')) logo.innerHTML = '<img src="/art/icon-256.png" alt="">';
  const fav = document.querySelector('link[rel="icon"]');
  if (fav) fav.href = "/art/icon-32.png";
}

/* ---------- 手机：一次只看一栏，底下一排按钮切换（2026-11-21） ---------- */
const MOB = matchMedia('(max-width: 700px)');
let mobTab = ''; try { mobTab = localStorage.getItem('xw-mtab') || ''; } catch {}
function mobTabs() {
  const bar = $('mtabs');
  if (!bar) return;
  const panels = [...$('main').querySelectorAll('.panel[data-id]')].filter(p => p.style.display !== 'none');
  if (!panels.length) { bar.innerHTML = ''; return; }
  if (!panels.some(p => p.dataset.id === mobTab)) mobTab = panels[0].dataset.id;
  bar.innerHTML = panels.map(p => `<button type="button" data-mt="${p.dataset.id}"${p.dataset.id === mobTab ? ' class="on"' : ''}>${icon('p-' + p.dataset.id)}<span>${esc(PANELS[p.dataset.id] || p.dataset.id)}</span></button>`).join('');
  panels.forEach(p => p.classList.toggle('mon', p.dataset.id === mobTab));
}
$('mtabs').addEventListener('click', e => {
  const b = e.target.closest('[data-mt]');
  if (!b) return;
  mobTab = b.dataset.mt;
  try { localStorage.setItem('xw-mtab', mobTab); } catch {}
  b.querySelector('i.new')?.remove();
  mobTabs();
  if (mobTab === 'dm' && typeof stick !== 'undefined' && stick) toBottom();
});
// 别的栏有新东西：底下按钮上亮个小红点（只在手机上）
function mobPing(id) {
  if (!MOB.matches || id === mobTab) return;
  const b = $('mtabs').querySelector(`[data-mt="${id}"]`);
  if (b && !b.querySelector('i.new')) b.insertAdjacentHTML('beforeend', '<i class="new"></i>');
}
{
  const _rl = renderLayout;
  renderLayout = function () { _rl.apply(this, arguments); mobTabs(); };
  mobTabs();
  MOB.addEventListener?.('change', () => { mobTabs(); if (typeof stick !== 'undefined' && stick) toBottom(); });
}

/* ---------- 设置 → 直播间 → 切换直播间（2026-11-26 用户：多个直播间、切换都放到这里）：和弹幕栏标题上的菜单是同一份名单 ---------- */
function drawRoomList() {
  const box = $('rmlist');
  if (!box) return;
  const a = xrList(), adm = !!S.admin && !S.host, cur = SIDE_ROOM || String(S.side?.room || '');
  const row = (key, name, plat, room, del) => {
    const active = key === '0' ? !cur : cur === key;
    const dyBtn = (plat === 'douyin' && active && key !== '0')
      ? `<button class="btn sm" data-dywin="${esc(String(room))}" data-dyact="show" title="打开抖音窗口：登录或过验证">显示窗口</button><button class="btn sm" data-dywin="${esc(String(room))}" data-dyact="reload" title="刷新抖音直播间页面">刷新</button>`
      : '';
    return `<div class="lkrow"><div>${plat ? platTag(plat) : '<span class="tag plat p-bili">B 站</span>'} <b>${esc(name)}</b><small>${esc(String(room))}${active ? ' · 正在看' : ''}</small></div>${dyBtn}<button class="btn sm" data-rmgo="${esc(key)}">${key === '0' ? '回到这里' : '看'}</button>${del && adm ? `<button class="btn sm" data-rmdel="${esc(key)}">删掉</button>` : ''}</div>`;
  };
  box.innerHTML = row('0', mainName() + '（主直播间）', S.main_plat && S.main_plat !== 'bili' ? S.main_plat : '', S.room?.room_real || S.room_id || '', false)
    + a.map(x => row(xrKey(x), x.name, x.plat, x.room, true)).join('')
    + (a.length ? '' : '<div class="note">名单里还没有别的直播间。</div>');
  $('rmadd').disabled = !adm || a.length >= XR_MAX;
  $('rmadd').title = a.length >= XR_MAX ? `名单最多 ${XR_MAX} 个` : '加进名单，以后在这里或弹幕栏标题上点一下就切过去';
  $('rmopenrow').hidden = !adm;
  $('rmopen').checked = !!S.xrooms?.open;
  const dy = $('rmplat').querySelector('[value="douyin"]');
  if (dy) dy.hidden = !S.platforms?.douyin;
}
function rmKey() {
  const v = parseRoom($('rminput').value, $('rmplat')), pl = $('rmplat').value;
  if (v) $('rminput').value = v;
  return v ? { v, pl, k: pl ? `${pl}:${v}` : v } : null;
}
document.addEventListener('click', e => {
  if (e.target.closest('[data-st="room"], [data-st="link"]')) drawRoomList();
  const g = e.target.closest('[data-rmgo]');
  if (g) return xroomGo(g.dataset.rmgo);
  const d = e.target.closest('[data-rmdel]');
  if (d) return xrSend(S.xrooms?.open, xrList().filter(x => xrKey(x) !== d.dataset.rmdel));
  if (e.target.closest('#rmgo')) { const r = rmKey(); if (r) xroomGo(r.k); else note('先填房间号', false); }
  if (e.target.closest('#rmadd')) {
    const r = rmKey(), a = xrList();
    if (!r) return note('先填房间号', false);
    if (a.some(x => xrKey(x) === r.k)) return note('名单里已经有了', false);
    if (a.length >= XR_MAX) return note(`名单最多 ${XR_MAX} 个`, false);
    xrSend(S.xrooms?.open, [...a, { room: Number(r.v), name: r.pl ? `${XR_PLATS.find(p => p[0] === r.pl)[1]} ${r.v}` : '', plat: r.pl }]);
    $('rminput').value = '';
  }
});
document.addEventListener('change', e => { if (e.target.id === 'rmopen') xrSend(e.target.checked, xrList()); });
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'rminput') { const r = rmKey(); if (r) xroomGo(r.k); } });

/* ---------- 「开始用」清单（2026-11-26）：新用户看完引导后，右下角一张卡片，4 步做完一项勾一项 ----------
   只给第一次用的人（看过新手引导的老用户不弹）；点「先不用」或者 4 步都做完就不再出来 */
function startSteps() {
  const r = S.room || {}, p = S.main_plat || 'bili';
  const loginStep = p === 'douyin'
    ? ['login', '登录抖音窗口（名字不打码 / 进指定用户房）', !!(S.platforms?.main && !S.platforms.main.warn && S.platforms.main.state === '已连接'), ['去打开窗口', () => goTo('set:room > #accconn', '抖音窗口登录')]]
    : p !== 'bili'
      ? ['login', `${PLAT_NAME[p] || p}免登录直连`, true, null]
      : ['login', '扫码登录（观众名字不打码）', !!(S.login_readonly || (r.login_ok && r.bot_name)), ['去登录', () => goTo('set:acct > #accadd', '扫码登录')]];
  return [
    ['room', '选好直播间', !S.setup, null],
    loginStep,
    ['obs', 'OBS 里加上弹幕', !!S.obs_seen, ['复制网址', () => $('obsbtn').click()]],
    ['tts', '试一下朗读', !!(cfg.tts?.on || startTried()), ['试听', () => { try { localStorage.setItem('xw-start-tts', '1'); } catch {} goTo("set:tts > [data-tryt='dm']", '试听'); drawStart(); }]],
  ];
}
const startTried = () => { try { return !!localStorage.getItem('xw-start-tts'); } catch { return false; } };
function drawStart() {
  let want = ''; try { want = localStorage.getItem('xw-start') || ''; } catch {}
  let box = $('startcard');
  if (want !== 'show' || !S.admin || S.host || S.setup || S.side || POP || document.body.classList.contains('viewer')) { if (box) box.remove(); return; }
  const steps = startSteps(), done = steps.filter(s => s[2]).length;
  if (done === steps.length) {  // 都做完了：恭喜一下就收起来
    try { localStorage.setItem('xw-start', 'done'); } catch {}
    if (box) { note('都弄好了，可以开播了'); box.remove(); }
    return;
  }
  if (!box) { box = document.createElement('div'); box.id = 'startcard'; document.body.append(box); }
  box.innerHTML = `<h4>开始用${esc(BRAND_NAME())}</h4><div class="sub">做完这 ${steps.length} 步就能直播了 · ${done}/${steps.length}</div><div class="bar"><i style="width:${done / steps.length * 100}%"></i></div>`
    + steps.map(([k, n, ok, act]) => `<div class="step${ok ? ' done' : ''}"><span class="ck">${ok ? icon('check') : ''}</span><span>${esc(n)}</span>${!ok && act ? `<button class="btn sm" data-start="${k}">${act[0]}</button>` : ''}</div>`).join('')
    + '<div class="sfoot"><button class="btn sm" id="startoff">先不用</button></div>';
  box.querySelectorAll('[data-start]').forEach(b => b.onclick = () => startSteps().find(s => s[0] === b.dataset.start)?.[3]?.[1]());
  $('startoff').onclick = () => { try { localStorage.setItem('xw-start', 'off'); } catch {} box.remove(); };
}
setInterval(drawStart, 5000);  // 登录、开朗读这些在别处做完也能勾上

/* ---------- 设置页减字与精简/高级模式：不常用的几组按主题折进折叠区；说明小字收成标题旁的「?」 ---------- */
(() => {
  const FOLDS = [
    ['tts', '更多朗读设置', ['AI 音色', '改说法']],  // 2026-12-02 用户：声音从哪出、怎么读、不读（屏蔽词）常用，不藏
    ['dm', '排版、进房与表情细节', ['身份标签', '排版', '进场动画', '进房提示', '筛选', '自定义表情']],
    ['view', '更多外观设置', ['顶栏外面', '背景图']],  // 各栏字号常用，不藏（2026-12-02）
    ['room', '多房间与跨平台', ['切换直播间', '同时收其他平台']],
    ['more', '看板娘、数据与备份', ['看板娘', '数据', '备份']],
  ];
  for (const [page, title, names] of FOLDS) {
    const pg = document.querySelector(`#settings .spage[data-sp="${page}"]`);
    if (!pg) continue;
    const sets = [...pg.querySelectorAll(':scope > fieldset')].filter(f => names.some(n => (f.querySelector('legend')?.textContent || '').startsWith(n)));
    if (!sets.length) continue;
    const d = document.createElement('details');
    d.className = 'sfold';
    d.innerHTML = `<summary>${esc(title)}<small>${sets.map(f => esc(f.querySelector('legend').textContent.replace(/（.*$/, ''))).join('、')}</small></summary>`;
    sets.forEach(f => d.append(f));
    pg.append(d);
  }
  for (const f of document.querySelectorAll('#settings .spage fieldset')) {
    const notes = [...f.querySelectorAll(':scope > .note:not([id])')];
    const lg = f.querySelector('legend');
    if (!notes.length || !lg) continue;
    notes.forEach(n => n.classList.add('qhide'));
    const q = document.createElement('button');
    q.type = 'button'; q.className = 'qtip'; q.textContent = '?';
    q.title = notes.map(n => n.textContent.trim()).join('\n').slice(0, 300);
    q.onclick = e => { e.preventDefault(); const on = !f.classList.contains('qshow'); f.classList.toggle('qshow', on); };
    lg.append(q);
  }
  const advEl = $('setadv'), setBox = $('settings');
  if (advEl && setBox) {
    let adv = false;
    try { adv = localStorage.getItem('xw-set-adv') === '1'; } catch {}
    const applyAdv = on => {
      advEl.checked = on;
      setBox.classList.toggle('simple-set', !on);
      if (!on) {
        const cur = $('stabs')?.querySelector('button.on');
        if (cur?.classList.contains('sadv')) {
          const first = [...$('stabs').querySelectorAll('button[data-st]:not(.sadv)')].find(b => b.offsetParent !== null);
          if (first) first.click();
        }
      }
    };
    applyAdv(adv);
    advEl.onchange = () => {
      const on = advEl.checked;
      try { localStorage.setItem('xw-set-adv', on ? '1' : '0'); } catch {}
      applyAdv(on);
    };
  }
})();

/* ---------- 软件窗口更像软件（2026-11-26 / 2026-11-29 路线 A）：深色标题栏同步、置顶、游戏穿透弹幕小窗、可自定义全局快捷键、桌面右键菜单 ---------- */
let desktopTopmost = false;
let desktopHotkeys = { pop_toggle: 'Ctrl+Alt+P', pop_through: 'Ctrl+Alt+T', music_next: 'Ctrl+Alt+N', tts_toggle: 'Ctrl+Alt+M' };
let desktopHkFailed = [];
let hkRecording = '';
const HK_LABELS = [['pop_toggle', '悬浮弹幕窗'], ['pop_through', '小窗鼠标穿透'], ['music_next', '点歌姬切下一首'], ['tts_toggle', '暂停 / 恢复朗读']];
function drawHotkeys() {
  const box = $('dkhklist');
  if (!box) return;
  box.innerHTML = HK_LABELS.map(([act, name]) => {
    const val = desktopHotkeys[act] || '';
    const rec = hkRecording === act;
    const bad = desktopHkFailed.includes(act);
    return `<div class="hkrow"><span class="hkname">${esc(name)}</span>`
      + `<button type="button" class="btn sm hkbtn${rec ? ' rec' : ''}${bad ? ' bad' : ''}" data-hkrec="${act}" title="点一下，然后直接按下你想设的组合键（Esc 取消）">${esc(rec ? '请按下快捷键…' : (val || '未设置'))}</button>`
      + `<button type="button" class="btn sm" data-hkclr="${act}" title="关闭这项快捷键"${val ? '' : ' disabled'}>✕</button>`
      + (bad ? '<small class="hkbad">已被其他软件占用</small>' : '') + '</div>';
  }).join('');
}
function fmtHotkeyEvent(e) {
  const ignore = new Set(['Control', 'Alt', 'Shift', 'Meta', 'Dead', 'Process', 'Unidentified']);
  if (ignore.has(e.key)) return '';
  let k = '';
  if (/^F([1-9]|1[0-2])$/i.test(e.key)) k = e.key.toUpperCase();
  else if (/^Key[A-Z]$/.test(e.code)) k = e.code.slice(3);
  else if (/^Digit[0-9]$/.test(e.code)) k = e.code.slice(5);
  else if (e.code === 'Space') k = 'Space';
  else if ({ Tab: 1, Insert: 1, Delete: 1, Home: 1, End: 1, PageUp: 1, PageDown: 1 }[e.key]) k = e.key;
  else if (/^Arrow(Up|Down|Left|Right)$/.test(e.key)) k = e.key.slice(5);
  else if (['`', '-', '=', '[', ']', '\\', ';', "'", ',', '.', '/'].includes(e.key)) k = e.key;
  if (!k) return '';
  const mods = [];
  if (e.ctrlKey) mods.push('Ctrl');
  if (e.altKey) mods.push('Alt');
  if (e.shiftKey) mods.push('Shift');
  if (e.metaKey) mods.push('Win');
  if (!mods.length && !/^F([1-9]|1[0-2])$/.test(k)) return 'NEED_MOD';
  return [...mods, k].join('+');
}
async function saveDesktopHotkeys(next) {
  const tip = $('dkhktip');
  if (!window.pywebview?.api?.set_hotkeys) { if (tip) tip.textContent = '仅在桌面客户端窗口内生效'; return; }
  try {
    const r = await window.pywebview.api.set_hotkeys(next);
    if (!r?.ok) { if (tip) tip.textContent = r?.msg || '保存失败'; note(r?.msg || '快捷键保存失败', false); return; }
    desktopHotkeys = r.hotkeys || next;
    desktopHkFailed = r.failed || [];
    drawHotkeys();
    const warn = desktopHkFailed.length ? '（有快捷键被其他软件占用，请换一个组合）' : '';
    if (tip) tip.textContent = '已保存并立即生效' + warn;
    note('快捷键已更新' + warn, !desktopHkFailed.length);
  } catch { if (tip) tip.textContent = '保存失败'; }
}
let desktopPopLink = true;
window.onDesktopState = st => {
  if (!st) return;
  desktopTopmost = !!st.topmost;
  if (typeof st.pop_link === 'boolean') desktopPopLink = st.pop_link;
  else if (typeof st.pop_snap === 'boolean') desktopPopLink = st.pop_snap;
  const pin = $('pinbtn');
  if (pin) {
    pin.classList.toggle('on', desktopTopmost);
    pin.title = desktopTopmost ? '已置顶（点一下取消）' : '窗口置顶：钉在所有窗口最上面';
  }
  const dkSnap = $('dksnap');
  if (dkSnap) dkSnap.checked = desktopPopLink;
  const linkBtn = $('poplink');
  if (linkBtn) {
    linkBtn.classList.toggle('on', desktopPopLink);
    linkBtn.title = desktopPopLink
      ? '已开启连锁合体：全部小窗合为一体一起拖动（点一下拆回多个独立窗口）'
      : '已关闭连锁：点一下把所有已开小窗吸到一起合为一体';
  }
  const openKinds = new Set(Array.isArray(st.pop_kinds) ? st.pop_kinds : []);
  document.querySelectorAll('[data-popout]').forEach(b => {
    const k = b.dataset.popout;
    const on = openKinds.has(k) || ((k === 'gift' || k === 'sc') && openKinds.has('giftsc')) || (k === 'sc' && popMerge.giftSc && openKinds.has('gift'));
    if (!pipWin) b.classList.toggle('on', on);
  });
  const curOp = (POP_KIND && st.pop_opacity_map && typeof st.pop_opacity_map[POP_KIND] === 'number')
    ? st.pop_opacity_map[POP_KIND] : st.pop_opacity;
  const op = $('popop');
  if (op && typeof curOp === 'number' && document.activeElement !== op) op.value = String(Math.round(curOp * 100));
  const curThru = (POP_KIND && st.pop_through_map && POP_KIND in st.pop_through_map)
    ? !!st.pop_through_map[POP_KIND] : !!st.pop_through;
  const thru = $('popthru');
  if (thru) {
    thru.classList.toggle('on', curThru);
    thru.textContent = curThru ? '已穿透' : '穿透';
  }
  if (st.hotkeys && typeof st.hotkeys === 'object' && !Array.isArray(st.hotkeys)) desktopHotkeys = { ...desktopHotkeys, ...st.hotkeys };
  if (Array.isArray(st.hotkey_failed)) desktopHkFailed = st.hotkey_failed;
  drawHotkeys();
  if (POP) document.body.classList.toggle('pop-through', curThru);
};
window.desktopHotkey = action => {
  if (action === 'music_next') {
    window._ws?.send(JSON.stringify({ cmd: 'music_next' }));
    note('快捷键：已切下一首', true);
  } else if (action === 'tts_toggle') {
    $('ttsbtn')?.click();
  }
};
if (APPWIN) {
  document.documentElement.classList.add('appwin');
  drawHotkeys();
  document.addEventListener('click', e => {
    const rec = e.target.closest('[data-hkrec]');
    if (rec) { hkRecording = hkRecording === rec.dataset.hkrec ? '' : rec.dataset.hkrec; drawHotkeys(); return; }
    const clr = e.target.closest('[data-hkclr]');
    if (clr) { hkRecording = ''; saveDesktopHotkeys({ ...desktopHotkeys, [clr.dataset.hkclr]: '' }); return; }
    if (e.target.closest('#dkhkreset')) {
      hkRecording = '';
      if (window.pywebview?.api?.reset_hotkeys) {
        window.pywebview.api.reset_hotkeys().then(r => {
          if (r?.ok) { desktopHotkeys = r.hotkeys; desktopHkFailed = r.failed || []; drawHotkeys(); if ($('dkhktip')) $('dkhktip').textContent = '已恢复默认快捷键'; note('已恢复默认快捷键', true); }
        });
      }
    }
  });
  addEventListener('keydown', e => {
    if (!hkRecording) return;
    e.preventDefault(); e.stopPropagation();
    if (e.key === 'Escape') { hkRecording = ''; drawHotkeys(); return; }
    const combo = fmtHotkeyEvent(e);
    if (!combo) return;
    if (combo === 'NEED_MOD') { if ($('dkhktip')) $('dkhktip').textContent = '普通按键请配合 Ctrl / Alt / Shift（F1~F12 可单设）'; return; }
    const act = hkRecording;
    hkRecording = '';
    saveDesktopHotkeys({ ...desktopHotkeys, [act]: combo });
  }, true);
  const pinBtn = $('pinbtn');
  if (pinBtn && !POP) {
    pinBtn.hidden = false;
    pinBtn.onclick = () => window.pywebview?.api?.set_topmost?.(!desktopTopmost);
  }
  $('dksnap')?.addEventListener('change', e => (window.pywebview?.api?.set_pop_link || window.pywebview?.api?.set_pop_snap)?.(e.target.checked));
  if (POP) {
    const popCtl = $('popctl');
    if (popCtl) popCtl.hidden = false;
    $('popop')?.addEventListener('input', e => window.pywebview?.api?.set_pop_opacity?.(Number(e.target.value) / 100, POP_KIND));
    $('poplink')?.addEventListener('click', () => (window.pywebview?.api?.toggle_pop_link ? window.pywebview.api.toggle_pop_link() : window.pywebview?.api?.set_pop_link?.(!desktopPopLink)));
    $('popthru')?.addEventListener('click', () => window.pywebview?.api?.toggle_pop_through?.(POP_KIND));
  }
  const initNativeDesktop = () => {
    syncNativeTheme();
    try {
      const r = window.pywebview?.api?.get_desktop_state?.();
      if (r && typeof r.then === 'function') r.then(st => window.onDesktopState(st));
    } catch {}
  };
  addEventListener('pywebviewready', initNativeDesktop);
  if (window.pywebview?.api) initNativeDesktop();

  const BLOCK = new Set(['p', 's', 'u', 'o', 'n', 't', 'h', 'j', 'd', 'g']);
  addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && BLOCK.has(e.key.toLowerCase())) { e.preventDefault(); }
    if (e.key === 'F3' || e.key === 'F7' || (e.key === 'F5' && e.shiftKey)) e.preventDefault();
  }, true);
  let cm = null;
  const close = () => { if (cm) { cm.remove(); cm = null; } };
  addEventListener('contextmenu', e => {
    if (e.target.closest('input, textarea, [contenteditable="true"]')) return;  // 输入框里照旧（要粘贴）
    e.preventDefault(); close();
    const sel = String(getSelection() || '').trim();
    const items = [];
    if (sel) items.push(['复制', () => navigator.clipboard?.writeText(sel).then(() => note('已复制'))]);
    if (!POP && window.pywebview?.api?.set_topmost) items.push([desktopTopmost ? '取消窗口置顶' : '窗口置顶', () => window.pywebview.api.set_topmost(!desktopTopmost)]);
    if (!POP && window.pywebview?.api?.popout) {
      if (window.pywebview.api.popout_group) items.push(['一键打开 礼物(含SC) + 弹幕小窗', () => window.pywebview.api.popout_group(defaultPopGroup())]);
      items.push(['仅打开弹幕小窗', () => window.pywebview.api.popout('dm')]);
      items.push(['礼物小窗', () => window.pywebview.api.popout('gift')]);
      items.push(['SC 小窗', () => openPop('sc')]);
      items.push(['观众小窗', () => window.pywebview.api.popout('users')]);
      items.push(['点歌小窗', () => window.pywebview.api.popout('req')]);
    }
    if (POP && window.pywebview?.api?.toggle_pop_through) items.push(['切换鼠标穿透 (Ctrl+Alt+T)', () => window.pywebview.api.toggle_pop_through(POP_KIND)]);
    if (POP && (window.pywebview?.api?.toggle_pop_link || window.pywebview?.api?.set_pop_link)) {
      items.push([desktopPopLink ? '关闭连锁（拆回多个独立小窗）' : '开启连锁（把所有小窗合为一体）', () => (window.pywebview.api.toggle_pop_link ? window.pywebview.api.toggle_pop_link() : window.pywebview.api.set_pop_link(!desktopPopLink))]);
    }
    items.push(['设置', () => openSettings()]);
    items.push(['重新加载界面', () => location.reload()]);
    cm = document.createElement('div');
    cm.className = 'ctxmenu';
    cm.innerHTML = items.map(([n], i) => `<button data-i="${i}">${esc(n)}</button>`).join('');
    cm.onclick = ev => { const b = ev.target.closest('[data-i]'); if (b) { items[+b.dataset.i][1](); close(); } };
    document.body.append(cm);
    const w = cm.offsetWidth, h = cm.offsetHeight;
    Object.assign(cm.style, { left: Math.min(e.clientX, innerWidth - w - 6) + 'px', top: Math.min(e.clientY, innerHeight - h - 6) + 'px' });
  });
  addEventListener('click', close); addEventListener('blur', close); addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
}

/* ---------- 设置之间的依赖（2026-12-03 用户：开了一个以后，跟它冲突 / 没用的那个直接变灰、点不了） ---------- */
const DEPS = [
  { off: () => S.music_rules?.on && S.music_rules?.mode === 'app', sel: ['[data-mr="bili"]', '[data-mr="norm"]', '#mobsurl', '#mobscopy', '#mlogin', '#mvol'],
    why: '「怎么放」选了「音乐客户端」：B 站视频放不了，音量、响度、登录都在客户端里，这项用不上' },
  { off: () => Number(S.music_rules?.guard) > 0, sel: ['[data-mr="medal"]', '[data-mr="follow"]'],
    why: '「谁能点」选了舰长以上：舰长本来就不看粉丝牌和关注，这项设了也没用' },
  { off: () => String(cfg.tts.voice || '').startsWith('ai:'), sel: ['[data-k="tts.pitch"]'], why: '音调对 AI 音色不起作用' },
  { off: () => !cfg.tts.enter, sel: ['[data-k="tts.enterGuardOnly"]'], why: '先勾上「进房」' },
  { off: () => !cfg.tts.dm, sel: ['[data-k="tts.maxLen"]', '[data-k="tts.readEmoticon"]'], why: '先勾上「弹幕」' },
  { off: () => !cfg.tts.gift, sel: ['[data-k="tts.giftMin"]'], why: '先勾上「礼物」' },
  { off: () => !cfg.dm.avatar, sel: ['[data-k="frames"]'], why: '弹幕里关了「头像」，头像框没地方显示' },
  { off: () => !S.thanks?.on, sel: ['#thbox [data-th]:not([data-th="on"])'], why: '先打开「开启自动答谢 / 欢迎」' },
  { off: () => !S.thanks?.on || !S.thanks?.gift_on, sel: ['#thbox [data-th="gift_min"]', '#thbox [data-th="gift"]'], why: '先打开总开关并勾上「礼物答谢」' },
  { off: () => !S.thanks?.on || !S.thanks?.guard_on, sel: ['#thbox [data-th="guard"]'], why: '先打开总开关并勾上「上舰答谢」' },
  { off: () => !S.thanks?.on || !S.thanks?.sc_on, sel: ['#thbox [data-th="sc"]'], why: '先打开总开关并勾上「SC 答谢」' },
  { off: () => !S.thanks?.on || !S.thanks?.enter_on, sel: ['#thbox [data-th="enter_guard_only"]', '#thbox [data-th="enter"]'], why: '先打开总开关并勾上「自动欢迎进房」' },
  { off: () => !S.thanks?.on || !S.thanks?.follow_on, sel: ['#thbox [data-th="follow"]'], why: '先打开总开关并勾上「感谢新关注」' },
];
function applyDeps() {
  if (document.hidden) return;
  for (const d of DEPS) {
    let off = false;
    try { off = !!d.off(); } catch {}
    for (const sel of d.sel) document.querySelectorAll(sel).forEach(el => {
      const box = el.closest('.opt, label.chip, .chips, .mvol') || el;
      if (box.dataset.depTitle === undefined) box.dataset.depTitle = box.getAttribute('title') || '';
      box.classList.toggle('dep-off', off);
      box.setAttribute('title', off ? d.why : box.dataset.depTitle);
      const ctls = [...box.querySelectorAll('input, select, textarea, button')];
      if (box.matches('input, select, textarea, button')) ctls.push(box);
      ctls.forEach(x => { if (x.dataset.depKeep === undefined) x.dataset.depKeep = x.disabled ? '1' : ''; x.disabled = off || x.dataset.depKeep === '1'; });
    });
  }
  // 关键词回应：「发弹幕」「念出来」都没勾的那条什么都不会做
  document.querySelectorAll('#kwlist .kwrow').forEach(row => {
    const say = row.querySelector('[data-kf="say"]')?.checked, read = row.querySelector('[data-kf="read"]')?.checked;
    row.classList.toggle('dep-off-row', !say && !read);
    row.title = !say && !read ? '「发弹幕」「念出来」至少勾一个，不然这条什么都不会做' : '';
  });
}
let depT = 0;
const depsSoon = () => { clearTimeout(depT); depT = setTimeout(applyDeps, 30); };
['change', 'input', 'click'].forEach(t => document.addEventListener(t, depsSoon, true));
setInterval(applyDeps, 2000);  // 后台推过来的改动（点歌设置、答谢开关）也跟上
