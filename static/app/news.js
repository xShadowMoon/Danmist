// 雾幕主页面 · 功能一览和更新公告（内容在 static/news.json）、新版自动刷新
// 这几个文件按顺序加载，共用同一套全局变量。加载时只能直接用前面文件里的东西，用后面文件的函数要放进回调里
/* ---------- 功能一览 + 更新公告（内容在 static/news.json，上线新功能时改那个文件） ---------- */
let NEWS = null;
const newsSeen = () => { try { return localStorage.getItem('xw-news-seen') || ''; } catch { return ''; } };
// 每个功能可以带 go：点一下自动打开它所在的地方，再把那个位置圈出来。
// go 写法：几步用「 > 」隔开，最后一步是要圈出来的东西（CSS 选择器）。前面的步骤可以是：
//   set:页名（打开设置的某一页） lay（打开布局） hist（打开历史） obs（打开 OBS 设置） click:选择器（点一下，比如切到面板的某个标签）
let guideTab = 'feat', guideGrp = 0, newsMore = false;
// 分类图标用单色线条图标（原来是彩色 emoji，2026-11-19 换）
const GROUP_IC = { '直播工作台': 'mic', '弹幕': 'p-dm', '观众': 'p-users', 'SC': 'p-sc', '礼物': 'p-gift', '点歌': 'p-req', '朗读': 'volume', '数据': 'history', '界面': 'layers', 'OBS 弹幕': 'video', '直播间': 'tv' };
const gIcon = g => GROUP_IC[g.name] ? icon(GROUP_IC[g.name]) : esc(g.icon || '');
let featSeen = new Set();  // 看过的「新」功能（按功能名记），存在这个浏览器里
try { featSeen = new Set(JSON.parse(localStorage.getItem('xw-feat-seen') || '[]')); } catch {}
function newsDialog(tab, allowViewer) {
  if (!NEWS || (document.body.classList.contains('viewer') && !allowViewer)) return;
  guideTab = tab;
  closeAll();
  $('guide').querySelectorAll('[data-gt]').forEach(b => b.classList.toggle('on', b.dataset.gt === tab));
  $('gsearch').style.display = tab === 'feat' ? '' : 'none';
  drawGuide();
  const latest = NEWS.news[0];
  if (tab === 'news' && latest) { try { localStorage.setItem('xw-news-seen', latest.v); } catch {} $('newsbtn').classList.remove('dot'); }
  $('guide').classList.add('open'); $('mask').classList.add('show');
}
function drawCards(rail, body) {
  rail.style.display = 'none';
  const q = $('gsearch').value.trim().toLowerCase();
  const cards = NEWS.cards.filter(c => !q || `${c.n} ${c.d}`.toLowerCase().includes(q));
  const more = q ? NEWS.features.flatMap(g => g.items.filter(x => `${x.n} ${x.at} ${g.name}`.toLowerCase().includes(q))).slice(0, 30) : [];
  body.innerHTML = (cards.length ? `<div class="gcards">${cards.map(c => `<button class="gcard" data-go="${esc(c.go)}" data-n="${esc(c.n)}" title="点一下带你过去">
      <span class="gimg">${guideArt(c.id)}</span>
      <b>${esc(c.n)}</b><small>${esc(c.d)}</small></button>`).join('')}</div>` : '')
    + (more.length ? `<div class="ghead gmore"><h3>${icon('search')} 相关设置</h3></div><div class="ggrid">${more.map(x => `<button class="gtile${x.go ? '' : ' nogo'}" data-go="${esc(x.go || '')}" data-n="${esc(x.n)}"><span><b>${esc(x.n)}</b></span></button>`).join('')}</div>` : '')
    + (!cards.length && !more.length ? '<div class="gnone">没找到</div>' : '');
  body.scrollTop = 0;
  body.querySelectorAll('[data-go]').forEach(t => { if (t.dataset.go) t.onclick = () => goTo(t.dataset.go, t.dataset.n); });
}
const formatNewsVer = v => {
  const s = String(v || '').trim();
  if (/^v?\d+\.\d+\.\d+/.test(s) && !/^202\d\./.test(s)) return s.startsWith('v') ? s : 'v' + s;
  return s.slice(5).replace(/^(\d+)\.(\d+).*$/, '$1/$2');
};
function drawGuide() {
  const rail = $('grail'), body = $('gbody'), latestV = NEWS.news[0]?.v;
  if (guideTab === 'news') {
    rail.style.display = 'none';
    const curVer = S.app_version ? 'v' + S.app_version : '';
    const u = S.update, D = S.desktop;
    const updCard = (u && u.v && S.admin) ? `<div class="nupd"><div class="nupdh"><b>发现新版本 v${esc(u.v)}</b>${D ? `<button type="button" class="btn sm go" id="gupdgo">${D.staged === u.v ? '立即重启升级' : '一键升级'}</button>` : `<a class="btn sm go" href="${esc(/^https:\/\/github\.com\//.test(u.url) ? u.url : 'https://github.com/xShadowMoon/Danmist/releases/latest')}" target="_blank" rel="noopener">前往下载 ↗</a>`}</div>${u.body ? `<pre class="nupdbody">${esc(u.body)}</pre>` : '<div class="note" style="margin:4px 0 0">点击右侧按钮即可自动更新，存档和设置都会保留。</div>'}</div>` : '';
    const verBar = `<div class="nhead"><span>当前版本 <b>${esc(curVer || '未知')}</b></span><span class="sp"></span>${S.admin && D ? '<button type="button" class="btn sm" id="gchkupd">检查更新</button>' : ''}</div>`;
    const list = NEWS.news.slice(0, newsMore ? 200 : 12);
    body.innerHTML = `<div class="nlist">${verBar}${updCard}${list.map((n, i) => `<details class="nrel"${i === 0 ? ' open' : ''}><summary><b>${esc(n.title || '更新')}</b><small>${esc(formatNewsVer(n.v))}</small></summary>${n.items.map(x => {
      const m = String(x).match(/^([^\p{L}\p{N}\s]{1,3})\s+(.*)$/su);  // 开头的图标单独放一格（只认符号 / 表情）
      return `<div class="nline"><i>${m ? esc(m[1]) : '•'}</i><span>${esc(m ? m[2] : x)}</span></div>`;
    }).join('')}</details>`).join('')}${!newsMore && NEWS.news.length > 12 ? '<button class="btn sm nmore" id="nmore">查看更早版本</button>' : ''}</div>`;
    // 最新一版默认展示全部条目；较早版本超过 4 条先折叠
    body.querySelectorAll('.nrel').forEach((d, idx) => {
      if (idx === 0) return;
      const ls = d.querySelectorAll('.nline');
      if (ls.length <= 4) return;
      ls.forEach((l, i) => { if (i >= 4) l.hidden = true; });
      const b = document.createElement('button'); b.className = 'btn sm nmore'; b.textContent = `展开其余 ${ls.length - 4} 条`;
      b.onclick = () => { ls.forEach(l => { l.hidden = false; }); b.remove(); };
      d.append(b);
    });
    if ($('nmore')) $('nmore').onclick = () => { newsMore = true; drawGuide(); };
    if ($('gchkupd')) $('gchkupd').onclick = () => $('dkcheck')?.click();
    if ($('gupdgo')) $('gupdgo').onclick = () => {
      const cmd = D?.staged === u?.v ? 'update_restart' : 'update_download';
      if (cmd === 'update_download') { updPct = 0; drawUpd(); }
      window._ws?.send(JSON.stringify({ cmd }));
      closeAll();
    };
    return;
  }
  // 2026-11-26 用户：字太多。有 cards 就显示卡片：一张画的图（guide-art.js，跟着深浅色、主题色）+ 一句话，点了直接带过去；搜索时下面再列相关的小设置
  if (NEWS.cards?.length) return drawCards(rail, body);
  rail.style.display = '';
  // 一次只看一类（左边点哪类右边就只显示哪类）；搜索时跨所有分类找
  const q = $('gsearch').value.trim().toLowerCase();
  // 「新」：最新一版加的功能，鼠标移上去（或点过）就记成看过，不再标；一类里都看过了，左边的小红点也消失
  const isNew = x => x.v && x.v === latestV && !featSeen.has(x.n);
  const tile = (x, g) => `<button class="gtile${isNew(x) ? ' new' : ''}${x.go ? '' : ' nogo'}" data-go="${esc(x.go || '')}" data-n="${esc(x.n)}" title="${esc(x.at || '')}${x.go ? '（点一下带你过去）' : ''}">${g ? `<i>${gIcon(g)}</i>` : ''}<span><b>${esc(x.n)}</b><small>${esc(x.at || '')}</small></span></button>`;
  rail.innerHTML = NEWS.features.map((g, gi) => `<button data-gg="${gi}"${!q && gi === guideGrp ? ' class="on"' : ''}><i>${gIcon(g)}</i><span>${esc(g.name)}</span>${g.items.some(isNew) ? '<em></em>' : ''}</button>`).join('');
  if (q) {
    const hits = NEWS.features.flatMap(g => g.items.filter(x => `${x.n} ${x.at} ${g.name}`.toLowerCase().includes(q)).map(x => tile(x, g)));
    body.innerHTML = hits.length ? `<div class="ghead"><h3>${icon('search')} ${hits.length} 个</h3></div><div class="ggrid">${hits.join('')}</div>` : '<div class="gnone">没找到</div>';
  } else {
    const g = NEWS.features[guideGrp] || NEWS.features[0];
    body.innerHTML = `<div class="ghead"><i>${gIcon(g)}</i><h3>${esc(g.name)}</h3><small>${g.items.length}</small></div><div class="ggrid">${g.items.map(x => tile(x)).join('')}</div>`;
  }
  body.scrollTop = 0;
  rail.querySelectorAll('[data-gg]').forEach(b => b.onclick = () => { guideGrp = Number(b.dataset.gg); $('gsearch').value = ''; drawGuide(); });
  body.querySelectorAll('.gtile:not(.nogo)').forEach(t => t.onclick = () => goTo(t.dataset.go, t.dataset.n));
  body.querySelectorAll('.gtile.new').forEach(t => t.addEventListener('pointerenter', () => {
    featSeen.add(t.dataset.n);
    try { localStorage.setItem('xw-feat-seen', JSON.stringify([...featSeen].slice(-300))); } catch {}
    t.classList.remove('new');
    NEWS.features.forEach((g, gi) => { if (!g.items.some(isNew)) rail.querySelector(`[data-gg="${gi}"] em`)?.remove(); });
  }, { once: true }));
}
$('guide').querySelectorAll('[data-gt]').forEach(b => b.onclick = () => newsDialog(b.dataset.gt, true));
$('gsearch').oninput = drawGuide;
$('gclose').onclick = closeAll;
$('newsbtn').onclick = () => { if (NEWS) newsDialog('feat'); };
document.addEventListener('click', e => {
  const op = e.target.closest('[data-opennews]');
  if (op) { e.preventDefault(); if (NEWS) newsDialog('news', true); else note('更新日志正在加载，稍后再试', false); return; }
  if (e.target.closest('#updlink') && NEWS) { e.preventDefault(); newsDialog('news', true); }
});

// 跳到某个功能：一步步打开它所在的地方，然后圈出来
const sleepMs = ms => new Promise(r => setTimeout(r, ms));
async function goTo(go, name) {
  const steps = String(go).split(/\s*>\s*/).filter(Boolean), last = steps.pop();
  closeAll();
  for (const s of steps) {
    const [k, ...rest] = s.split(':'), v = rest.join(':');
    if (k === 'set') openSettings(v);
    else if (k === 'lay') setLay(true);
    else if (k === 'hist') openHist();
    else if (k === 'obs') $('obsbtn').click();
    else if (k === 'click') document.querySelector(v)?.click();
    else if (k === 'gear') {  // 2026-11-21：很多设置搬进了各模块标题栏的齿轮
      const panel = $('p-' + v);
      if (!panel || panel.closest('#pool')) {
        closeAll(); setLay(true); await sleepMs(320);
        const lm = document.querySelector(`[data-mon="${v}"]`)?.closest('.lmod');
        if (lm) { spotlight(lm, `先打开「${PANELS[v] || '这个模块'}」`); return; }
        note('没找到这个模块', false); return;
      }
      openSettings(v);  // 2026-11-21 齿轮 = 设置窗口里这一栏的那一页
    }
    await sleepMs(120);
  }
  await sleepMs(steps.length ? 320 : 60);  // 等抽屉滑出来
  let el = document.querySelector(last);
  // 在设置的另一页上：换到那一页（2026-11-21 设置改版后有些项换了页）
  const spg = el?.closest('#settings .spage');
  if (spg && !spg.classList.contains('on')) { $('stabs').querySelector(`[data-st="${spg.dataset.sp}"]`)?.click(); await sleepMs(120); }
  const fold = el?.closest('details:not([open])');  // 在折起来的「更多设置」里：先展开（2026-11-26）
  if (fold) { fold.open = true; await sleepMs(80); }
  // 这个功能所在的面板现在没摆出来：带去「布局」里打开它
  const pool = el?.closest('#pool');
  if (pool) {
    const id = el.closest('.panel')?.dataset.id;
    closeAll(); setLay(true); await sleepMs(320);
    el = document.querySelector(`[data-mon="${id}"]`)?.closest('.lmod');
    name = `先打开「${PANELS[id] || '这个模块'}」`;
  }
  if (el && !el.getClientRects().length) el = el.closest('label, .chip, .opt') || el;  // 勾选框本身是藏着的，圈它外面那个按钮
  if (last === '#tedit' && !el?.getClientRects().length) { note(`这个要先用${ANCHOR()}的号登录：发送框左边的头像 → 扫码`, false); return; }
  if (!el || !el.getClientRects().length) {
    note(el ? '这个功能在这里用不了（要管理身份，或者要先登录）' : '没找到这个位置', false);
    return;
  }
  el.closest('details')?.setAttribute('open', '');
  if (el.matches('input, select, textarea') || el.closest('.chip')) el = el.closest('.chip, .opt, .field, .lmod, .saybar, .songadd') || el;
  spotlight(el, name);
}
let spotT = 0;
function spotlight(el, tip, keep) {  // keep：模块教学时一直圈着，不自己消失
  el.scrollIntoView({ block: 'center', behavior: 'instant' });
  const r = el.getBoundingClientRect(), pad = 6, s = $('spot');
  Object.assign(s.style, { left: r.left - pad + 'px', top: r.top - pad + 'px', width: r.width + pad * 2 + 'px', height: r.height + pad * 2 + 'px' });
  s.classList.toggle('up', r.bottom + 60 > innerHeight);  // 太靠下：提示放上面
  $('spottip').textContent = tip || '';
  s.classList.remove('show'); void s.offsetWidth; s.classList.add('show');
  clearTimeout(spotT);
  if (!keep) spotT = setTimeout(() => s.classList.remove('show'), 3200);
}
addEventListener('pointerdown', () => { if ($('spot').classList.contains('show')) { clearTimeout(spotT); $('spot').classList.remove('show'); } }, true);
fetch('static/news.json', { cache: 'no-store' }).then(r => r.json()).then(j => {
  NEWS = j;
  const latest = j.news?.[0];
  if (!latest || newsSeen() === latest.v) return;
  $('newsbtn').classList.add('dot');
  // 有新版本：这个浏览器弹一次公告（别的弹窗开着就先不打扰，按钮上留个红点）
  setTimeout(() => { if (!POP && !document.querySelector('#card.open, #settings.open, #hist.open, #obsbox.open, #guardsbox.open, #laydlg.open, #guide.open, #interactbox.open')) newsDialog('news'); }, 1500);
}).catch(() => {});

// 上线了新版：页面自己刷新（2026-11-19 重做）
// 以前开着「更新公告」这类弹窗就一直不刷新，公告不关的话下一次更新永远等着 → 用户每次都要手动刷。现在：
// · 只有正在往输入框里打字（框里有字、光标在里面）才等，最多等 2 分钟；弹窗开着照样刷新（设置都是马上存的，不会丢）
// · 直播中不自己整页刷新（免得打断朗读、特效），顶上出一条「有新版本，点这里更新」，下播后自动刷新
// · 没在直播、页面在后台（切到别的窗口）时直接刷新
let myVer = 0, verWait = 0, verSince = 0;
function checkVer(v) {
  const n = v?.['index.html'] && Object.keys(v).filter(k => !k.startsWith('obs')).sort().map(k => v[k]).join('.');  // 主页面、app/ 下的文件、workbench 任何一个换了都算新版
  if (!n) return;
  if (!myVer) { myVer = n; return; }
  if (n === myVer || verWait) return;
  verSince = Date.now();
  const tick = () => {
    const el = document.activeElement;
    const typing = el?.matches?.('input:not([type=checkbox]):not([type=range]):not([type=number]), textarea') && String(el.value || '').trim() !== '';
    const live = S.room && S.room.live === 1;
    if (live) { $('verbar').hidden = false; return; }  // 直播中：只提示，不自己刷（页面在后台也不刷，免得打断朗读）
    if (typing && !document.hidden && Date.now() - verSince < 120000) return;  // 正在打字：先等等（最多 2 分钟）
    location.reload();
  };
  verWait = setInterval(tick, 3000);
  tick();
}
$('verbar').onclick = () => location.reload();
// GitHub 上出了新版本（0.9.1 起）：顶栏状态标签旁边一个小标签，点开发布页看更新内容、下载；✕ 之后这个版本不再提示。
// 只给管理身份看（主播专属链接、普通链接都不显示）。
const updSkipped = () => { try { return localStorage.getItem('xw-upd-skip') || ''; } catch { return ''; } };
// 桌面版（2026-11-25）：在运行雾幕的这台电脑上，可以直接「下载更新」→「重启生效」，不用自己解压覆盖
let updPct = null, updSrc = '';
function drawUpd() {
  const u = S.update, bar = $('updbar'), D = S.desktop;
  const ready = D?.staged && (!u || D.staged === u.v);
  const show = !!(((u && u.v) || ready) && S.admin && !S.host && (ready || updSkipped() !== u.v));
  bar.hidden = !show;
  drawDesktop();
  if (!show) return;
  const a = $('updlink'), v = ready ? D.staged : u.v;
  a.href = u && /^https:\/\/github\.com\//.test(u.url) ? u.url : 'https://github.com/xShadowMoon/Danmist/releases/latest';
  a.title = D ? `当前 v${S.app_version || '?'}；建议直接点右侧「一键升级」（自动升级不会丢记录），点这里可看更新日志` : `现在是 v${S.app_version || '?'}。点开看更新内容`;
  a.textContent = `新版本 v${v}`;
  let act = $('updact');
  if (!act) { act = document.createElement('button'); act.id = 'updact'; act.className = 'updact'; a.after(act); }
  act.hidden = !D;  // 不是这台电脑（远程链接）就只给链接
  if (ready) { act.textContent = '重启升级'; act.disabled = false; act.dataset.cmd = 'update_restart'; act.title = '立即重启完成升级，历史记录和设置都会保留'; }
  else if (updPct != null && updPct >= 0 && updPct < 100) { act.textContent = updSrc ? `升级中 ${updPct}%` : `正在自动下载…`; act.disabled = true; act.title = '会自动选最快的国内加速通道下载，记录不会丢'; }
  else { act.textContent = updPct === -1 ? '重试升级' : '一键升级'; act.disabled = false; act.dataset.cmd = 'update_download'; act.title = '软件内自动升级，不需要打开 GitHub，记录和设置不会丢'; }
}
document.addEventListener('click', e => {
  const b = e.target.closest('#updact'); if (!b || b.disabled) return;
  if (b.dataset.cmd === 'update_download') { updPct = 0; drawUpd(); }
  window._ws?.send(JSON.stringify({ cmd: b.dataset.cmd }));
});
function drawDesktop() {
  if ($('aboutver')) $('aboutver').textContent = S.app_version ? 'v' + S.app_version : '';
  const D = S.desktop, box = $('dkbox');
  if ($('pwabtn')) $('pwabtn').hidden = !!D?.launcher;  // 桌面版不需要「装到桌面」（那是网页版的）
  if (!box) return;
  box.hidden = !D;
  if (!D) return;
  $('dkmode').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.val === D.open));
  $('dkclose').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.val === (D.close || 'ask')));  // 2026-11-28 托盘
  $('dkauto').checked = !!D.autostart;
  box.querySelectorAll('.dkapp-only').forEach(r => { r.hidden = !(D.launcher && D.win && D.open !== 'web'); });
  $('dkshortcut').hidden = !D.win;
  $('dkapp').textContent = D.app_dir || ''; $('dkdata').textContent = D.data_dir || '';
  box.querySelectorAll('.dkdir').forEach(r => { r.hidden = !D.app_dir; r.querySelector('button').hidden = !D.win; });
  $('dkver').textContent = `现在是 v${S.app_version || '?'}${D.staged ? ` · v${D.staged} 已下载，重启生效` : S.update?.v ? ` · 有新版本 v${S.update.v}` : ''}`;
}
// 看板娘（2026-11-26）：换成自己的图。网页里把图从中间裁成正方形、缩成 5 个尺寸的 PNG 传给电脑，
// 软件里的图标、标签页 / 窗口 / 任务栏图标都走 /art/icon-{尺寸}.png，换完带上新的 ?v= 马上刷新
const MASCOT_SIZES = [512, 256, 192, 64, 32];
function applyMascot(v) {
  S.mascot = v || 0;
  if (window.BRAND?.pack) { $('mascotbox')?.remove(); return; }  // 有自己的包（图标在包里）就不用这个
  const q = S.mascot ? '?v=' + S.mascot : '';
  document.querySelectorAll('img[src*="/art/icon-"], link[href*="/art/icon-"]').forEach(el => {
    const a = el.tagName === 'LINK' ? 'href' : 'src';
    if (el.getAttribute(a).startsWith('/static/')) return;  // 「关于」里固定是雾幕自己的图标
    el.setAttribute(a, el.getAttribute(a).replace(/(\/art\/icon-\d+\.png)(\?v=\d+)?/, '$1' + q));
  });
  if ($('mascotreset')) $('mascotreset').hidden = !S.mascot;
  if ($('mascotname')) $('mascotname').textContent = S.mascot ? '现在用的是你换的图' : '默认图标';
}
// 大图一次缩到 32 像素会很糊、有锯齿：先对半对半地缩，最后一步再缩到目标大小
function squarePng(img, n) {
  const s = Math.min(img.naturalWidth, img.naturalHeight);
  let src = img, sx = (img.naturalWidth - s) / 2, sy = (img.naturalHeight - s) / 2, size = s;
  while (size / 2 >= n * 1.5) {
    const half = document.createElement('canvas');
    half.width = half.height = Math.round(size / 2);
    const h = half.getContext('2d');
    h.imageSmoothingQuality = 'high';
    h.drawImage(src, sx, sy, size, size, 0, 0, half.width, half.height);
    src = half; sx = sy = 0; size = half.width;
  }
  const c = document.createElement('canvas');
  c.width = c.height = n;
  const g = c.getContext('2d');
  g.imageSmoothingQuality = 'high';
  g.drawImage(src, sx, sy, size, size, 0, 0, n, n);
  return new Promise(ok => c.toBlob(ok, 'image/png'));
}
async function mascotPost(path, body) {
  const r = await fetch(path, body ? { method: 'POST', body, headers: { 'Content-Type': 'image/png' } } : { method: 'POST' });
  if (r.status === 403) throw new Error('要用管理链接，或者在电脑上直接打开才能换');
  if (!r.ok) throw new Error((await r.text()) || '电脑那边没收下');
  return (await r.json()).v;
}
$('mascotfile')?.addEventListener('change', async e => {
  const f = e.target.files[0], tip = $('mascottip');
  e.target.value = '';
  if (!f) return;
  if (f.size > 30 * 1024 * 1024) { tip.textContent = '图太大了，换一张 30 MB 以内的'; return; }
  const url = URL.createObjectURL(f), img = new Image();
  try {
    await new Promise((ok, bad) => { img.onload = ok; img.onerror = () => bad(new Error('这张图打不开')); img.src = url; });
    tip.textContent = '正在换…';
    let v = 0;
    for (const n of MASCOT_SIZES) v = await mascotPost('api/mascot?size=' + n + (n === MASCOT_SIZES.at(-1) ? '&last=1' : ''), await squarePng(img, n));
    applyMascot(v);
    tip.textContent = '换好了';
  } catch (err) {
    tip.textContent = '没换成：' + (err.message || '出错了');
  } finally {
    URL.revokeObjectURL(url);
  }
});
$('mascotreset')?.addEventListener('click', async () => {
  const tip = $('mascottip');
  try { applyMascot(await mascotPost('api/mascot/reset')); tip.textContent = '换回默认了'; }
  catch (err) { tip.textContent = '没换成：' + (err.message || '出错了'); }
});
$('dkmode')?.addEventListener('click', e => { const b = e.target.closest('button'); if (b) window._ws?.send(JSON.stringify({ cmd: 'open_mode', mode: b.dataset.val })); });
$('dkclose')?.addEventListener('click', e => { const b = e.target.closest('button'); if (b) window._ws?.send(JSON.stringify({ cmd: 'close_mode', mode: b.dataset.val })); });
$('dkauto')?.addEventListener('change', e => window._ws?.send(JSON.stringify({ cmd: 'autostart', on: e.target.checked })));
document.addEventListener('click', async e => {  // 打开程序 / 存档文件夹（2026-11-26）
  const b = e.target.closest('[data-opendir]'); if (!b) return;
  try { const r = await fetch('api/open_dir?d=' + b.dataset.opendir, { method: 'POST' }); if (!r.ok) note('打不开：只能在运行雾幕的这台电脑上打开', false); } catch {}
});
$('dkshortcut')?.addEventListener('click', () => window._ws?.send(JSON.stringify({ cmd: 'make_shortcut' })));
$('dkcheck')?.addEventListener('click', () => {  // 2026-11-28：点了马上去 GitHub 查，不再只看每天自动查的那次
  if (!window._ws || window._ws.readyState !== 1) { note('还没连上雾幕，等一下再点', false); return; }
  try { localStorage.removeItem('xw-upd-skip'); } catch {}  // 自己点的检查：之前点过「这版不更新」的也重新提示
  note('正在查…', true);
  window._ws.send(JSON.stringify({ cmd: 'update_check' }));
});
$('updclose').onclick = () => { try { localStorage.setItem('xw-upd-skip', S.update?.v || ''); } catch {} $('updbar').hidden = true; };
// 连接状态：网页 ↔ 电脑（wsOpen），电脑 ↔ B 站（S.room.bili_ok）
let wsOpen = false;
function drawConn() {
  if (!wsOpen) return;
  const c = $('conn'), down = S.room.bili_ok === false;
  const r = S.room, recent = r.up_at && r.down_at && Date.now() / 1000 - r.up_at < 1800;  // 半小时内断过就写出来
  setText(c, down ? `B 站重连中…${r.down_at ? '（' + hhmm(r.down_at) + ' 起）' : ''}` : recent ? `已连接（${hhmm(r.down_at)}–${hhmm(r.up_at)} 断过）` : '已连接');
  c.className = 'pill' + (down ? ' bad' : '');
  c.title = down ? '一般几十秒内自动恢复' : '';
  $('netbar').classList.toggle('on', down);  // B 站那头断了也在顶上走一条细线
}
// 机器人号登录失效：只给管理身份看提示（能处理的人）
// 一键备份 / 恢复（2026-11-26）：设置 → 更多 → 备份
async function drawBackups(rows) {
  const box = $('baklist');
  if (!box || !S.admin) return;
  let local = true;
  if (!rows) { try { const j = await (await fetch('api/backups', { cache: 'no-store' })).json(); rows = j.items; local = j.local; } catch { rows = []; } }
  $('bakopen').hidden = !local;
  const kb = n => n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';
  box.innerHTML = rows.length ? rows.slice(0, 20).map(r => `<div class="lkrow"><div><b>${esc(fmtMd(r.t))}</b><small>${esc((r.name.match(/-\d{6}-(.+)\.zip$/) || [, '每天自动'])[1])} · ${kb(r.size)}</small></div><button class="btn sm" data-bakr="${esc(r.name)}">从这份恢复</button></div>`).join('')
    : '<div class="empty" style="padding:8px">还没有备份</div>';
}
document.addEventListener('click', async e => {
  if (e.target.closest('[data-st="more"]')) drawBackups();
  const tip = $('baktip');
  if (e.target.closest('#baknow')) {
    tip.textContent = '正在备份…';
    try { const j = await (await fetch('api/backup', { method: 'POST' })).json(); tip.textContent = j.msg; if (j.items) drawBackups(j.items); } catch { tip.textContent = '没备份成功'; }
  }
  if (e.target.closest('#bakopen')) { try { await fetch('api/backup/open', { method: 'POST' }); } catch {} }
  const r = e.target.closest('[data-bakr]');
  if (r) {
    if (!r.classList.contains('sure')) { r.classList.add('sure', 'danger'); r.textContent = '确定恢复？'; setTimeout(() => { r.classList.remove('sure', 'danger'); r.textContent = '从这份恢复'; }, 4000); return; }
    try { const j = await (await fetch('api/backup/restore?' + new URLSearchParams({ name: r.dataset.bakr }), { method: 'POST' })).json(); note(j.msg, j.ok); } catch { note('没恢复成功', false); }
  }
});
// 数据管理（2026-11-28 用户：一键管理、更方便清理）：设置 → 更多 → 数据
const mb = n => n >= 1073741824 ? (n / 1073741824).toFixed(2) + ' GB' : n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(0, Math.round(n / 1024)) + ' KB';
function drawData(st) {
  const box = $('datalist');
  if (!box || !st) return;
  const rows = st.rows || [];
  const max = Math.max(1, ...rows.filter(r => r.key !== 'total').map(r => r.bytes));
  box.innerHTML = rows.map(r => {
    if (r.key === 'total') return `<div class="dtrow dttotal"><b>${esc(r.name)}</b><span class="dtsize">${mb(r.bytes)}</span></div>`;
    const opt = r.key === 'backup' ? `<label class="dtopt">只留最近 <input type="number" min="1" max="60" value="3" data-dkeep> 份</label>`
      : r.key === 'dm' ? `<label class="dtopt">清 <input type="number" min="0" max="3650" value="90" data-ddays> 天以前的</label>` : '';
    return `<div class="dtrow"><div class="dtmain"><div class="dthead"><b>${esc(r.name)}</b><span class="dtsize">${mb(r.bytes)}</span></div>`
      + `<div class="dtbar"><i style="width:${Math.max(r.bytes ? 2 : 0, r.bytes / max * 100)}%"></i></div><small>${esc(r.desc)}</small></div>`
      + (r.clean ? `<div class="dtact">${opt}<button class="btn sm" data-dclean="${r.key}"${r.bytes ? '' : ' disabled'}>清理</button></div>` : '') + '</div>';
  }).join('');
  if (document.activeElement !== $('datakeep')) $('datakeep').value = st.backup_keep;
  $('datawarn').value = String(st.warn_gb);
  if ($('datawarn').value === '' ) { $('datawarn').insertAdjacentHTML('beforeend', `<option value="${st.warn_gb}">超过 ${st.warn_gb} GB</option>`); $('datawarn').value = String(st.warn_gb); }
}
let dataT = 0;
const drawDataSoon = () => { clearTimeout(dataT); dataT = setTimeout(() => window._ws?.send(JSON.stringify({ cmd: 'storage_get' })), 200); };
document.addEventListener('click', e => {
  if (e.target.closest('[data-st="more"]') && S.admin) drawDataSoon();
  if (e.target.closest('[data-st="link"]') && S.admin) window._ws?.send(JSON.stringify({ cmd: 'event_api' }));
  const b = e.target.closest('[data-dclean]');
  if (!b) return;
  if (!b.classList.contains('sure')) {  // 点两下才清，免得点错
    b.classList.add('sure', 'danger'); b.textContent = '确定清理？';
    setTimeout(() => { b.classList.remove('sure', 'danger'); b.textContent = '清理'; }, 4000);
    return;
  }
  const row = b.closest('.dtrow'), c = { cmd: 'storage_clean', kind: b.dataset.dclean };
  const k = row.querySelector('[data-dkeep]'), d = row.querySelector('[data-ddays]');
  if (k) c.keep = Math.max(1, Math.min(60, parseInt(k.value, 10) || 3));
  if (d) c.days = Math.max(0, Math.min(3650, parseInt(d.value, 10) || 0));
  b.disabled = true; b.textContent = '正在清…';
  window._ws?.send(JSON.stringify(c));
});
document.addEventListener('change', e => {
  if (e.target.id === 'datakeep') window._ws?.send(JSON.stringify({ cmd: 'storage_set', backup_keep: Math.max(1, Math.min(60, parseInt(e.target.value, 10) || 14)) }));
  if (e.target.id === 'datawarn') window._ws?.send(JSON.stringify({ cmd: 'storage_set', warn_gb: Number(e.target.value) || 0 }));
  if (e.target.id === 'evon') window._ws?.send(JSON.stringify({ cmd: 'event_api', on: e.target.checked }));
});
// 关键词回应（2026-11-28）：设置 → 自动回复 → 关键词回应。支持用 | 隔开多句随机抽选
let kwDraft = null, kwDirty = false;
const kwReplyCount = s => String(s || '').split(/[|｜\r\n]+/).map(x => x.trim()).filter(Boolean).length;
function drawKw(force) {
  const box = $('kwlist');
  if (!box || !S.admin) return;
  if (!kwDraft || force || !kwDirty) kwDraft = JSON.parse(JSON.stringify(S.keywords || []));
  box.innerHTML = kwDraft.length ? kwDraft.map((r, i) => {
    const cnt = kwReplyCount(r.reply);
    return `<div class="kwrow" data-kw="${i}">
    <label class="chip" title="关掉就先不回"><input type="checkbox" data-kf="on"${r.on !== false ? ' checked' : ''}><span>开</span></label>
    <input type="text" data-kf="words" value="${esc((r.words || []).join('，'))}" placeholder="关键词，几个用逗号隔开" maxlength="200">
    <input type="text" data-kf="reply" value="${esc(r.reply || '')}" placeholder="回复的话（用 | 隔开多句可随机抽选）" maxlength="400">
    <span class="kwbadge"${cnt > 1 ? '' : ' hidden'}>随机 ${cnt} 句</span>
    <span class="kwopts"><label class="chip"><input type="checkbox" data-kf="say"${r.say ? ' checked' : ''}><span>发弹幕</span></label><label class="chip"><input type="checkbox" data-kf="read"${r.read !== false ? ' checked' : ''}><span>念出来</span></label><label class="chip" title="整句话一模一样才算，不勾就是包含这个词就算"><input type="checkbox" data-kf="exact"${r.exact ? ' checked' : ''}><span>整句一样</span></label>
    <label class="kwcd" title="这条回过以后，多少秒内不再回">冷却 <input type="number" data-kf="cd" min="5" max="3600" value="${r.cd || 30}"> 秒</label>
    <button class="btn sm" data-kwdel="${i}" title="删掉这条">✕</button></span></div>`;
  }).join('') : '<div class="empty" style="padding:8px">还没有规则，点「加一条」</div>';
}
document.addEventListener('input', e => {
  const f = e.target.closest('#kwlist [data-kf]'); if (!f) return;
  const row = f.closest('[data-kw]'), r = kwDraft[+row.dataset.kw]; if (!r) return;
  const k = f.dataset.kf;
  r[k] = f.type === 'checkbox' ? f.checked : k === 'cd' ? Math.max(5, Math.min(3600, parseInt(f.value, 10) || 30)) : k === 'words' ? f.value.split(/[,，、]/).map(x => x.trim()).filter(Boolean) : f.value;
  if (k === 'reply') {
    const b = row.querySelector('.kwbadge'), cnt = kwReplyCount(f.value);
    if (b) { b.hidden = cnt <= 1; b.textContent = `随机 ${cnt} 句`; }
  }
  kwDirty = true; $('kwtip').textContent = '改了还没保存';
});
document.addEventListener('change', e => { if (e.target.closest('#kwlist [data-kf]') && e.target.type === 'checkbox') e.target.dispatchEvent(new Event('input', { bubbles: true })); });
// B 站开放平台（身份码直连）配置
let olDirty = false;
function drawOpenLive(force) {
  const box = $('olbox');
  if (!box || !S.admin) return;
  const mp = S.main_plat || 'bili';
  box.hidden = mp !== 'bili';
  if (box.hidden || (olDirty && !force)) return;
  const ol = S.open_live || {};
  const st = $('olstat');
  if (st) {
    st.className = 'olstat' + (ol.active ? ' on' : '');
    st.textContent = ol.active
      ? '当前状态：已通过开放平台身份码连接（官方合规 · 免小号）'
      : ol.enabled ? '当前状态：已保存并开启，重启雾幕后切换为身份码连接'
      : '当前状态：未启用（使用扫码/游客连接）';
  }
  if ($('olon')) $('olon').checked = !!ol.enabled;
  if ($('olapp')) $('olapp').value = ol.app_id ? String(ol.app_id) : '';
  if ($('olak')) $('olak').value = ol.access_key_id || '';
  if ($('olcode')) {
    $('olcode').value = '';
    $('olcode').placeholder = ol.has_code ? `已保存（${ol.auth_code_mask || '已填写'}），留空则不改` : '在 B 站直播姬 / 开播设置里复制的身份码';
  }
  if ($('olsk')) {
    $('olsk').value = '';
    $('olsk').placeholder = ol.has_secret ? '已保存，留空则不改' : 'B 站开放平台 Access Key Secret';
  }
  if ($('olrestart')) $('olrestart').hidden = !(S.desktop?.launcher);
}
document.addEventListener('input', e => {
  if (e.target.closest('#olbox')) { olDirty = true; if ($('oltip')) $('oltip').textContent = '有改动，记得保存'; }
});
document.addEventListener('change', e => {
  if (e.target.closest('#olbox') && e.target.type === 'checkbox') { olDirty = true; if ($('oltip')) $('oltip').textContent = '有改动，记得保存'; }
});
function sendOpenLive(restart) {
  const payload = {
    cmd: 'open_live_set',
    enabled: !!$('olon')?.checked,
    auth_code: ($('olcode')?.value || '').trim(),
    app_id: ($('olapp')?.value || '').trim(),
    access_key_id: ($('olak')?.value || '').trim(),
    access_key_secret: ($('olsk')?.value || '').trim(),
    restart: !!restart,
  };
  if ($('oltip')) $('oltip').textContent = '正在保存…';
  window._ws?.send(JSON.stringify(payload));
}
document.addEventListener('click', e => {
  if (e.target.closest('[data-st="dm"], [data-st="reply"]')) { drawKw(); drawEmots(); drawAnn(); }
  if (e.target.closest('[data-st="room"]')) drawOpenLive();
  if (e.target.closest('#olsave')) sendOpenLive(false);
  if (e.target.closest('#olrestart')) sendOpenLive(true);
  if (e.target.closest('#kwadd')) { if (!kwDraft) kwDraft = []; kwDraft.push({ words: [], reply: '', say: false, read: true, exact: false, on: true, cd: 30 }); kwDirty = true; drawKw(); $('kwlist').querySelector('.kwrow:last-child [data-kf="words"]')?.focus(); }
  const d = e.target.closest('[data-kwdel]');
  if (d) { kwDraft.splice(+d.dataset.kwdel, 1); kwDirty = true; drawKw(); $('kwtip').textContent = '改了还没保存'; }
  if (e.target.closest('#kwsave')) window._ws?.send(JSON.stringify({ cmd: 'kw_set', rules: kwDraft || [] }));
  if (e.target.closest('#emoadd')) { if (!emoDraft) emoDraft = []; emoDraft.push({ key: '', url: '' }); emoDirty = true; drawEmots(); $('emolist').querySelector('.kwrow:last-child [data-ef="key"]')?.focus(); }
  const ed = e.target.closest('[data-emodel]');
  if (ed) { emoDraft.splice(+ed.dataset.emodel, 1); emoDirty = true; drawEmots(); $('emotip').textContent = '改了还没保存'; }
  if (e.target.closest('#emosave')) window._ws?.send(JSON.stringify({ cmd: 'emots_set', items: emoDraft || [] }));
  if (e.target.closest('#annsave')) {
    const lines = ($('annlines')?.value || '').split('\n').map(x => x.trim()).filter(Boolean);
    window._ws?.send(JSON.stringify({
      cmd: 'announce_set',
      on: !!$('annon')?.checked,
      only_live: !!$('annlive')?.checked,
      interval: Math.max(5, Math.min(180, parseInt($('annint')?.value, 10) || 20)),
      min_dm: Math.max(0, Math.min(200, parseInt($('annmin')?.value, 10) || 0)),
      lines,
    }));
  }
});
// 自定义表情（2026-11-29 阶段 3）
let emoDraft = null, emoDirty = false;
function drawEmots(force) {
  const box = $('emolist');
  if (!box || !S.admin) return;
  if (!emoDraft || force || !emoDirty) emoDraft = JSON.parse(JSON.stringify(S.custom_emots || []));
  box.innerHTML = emoDraft.length ? emoDraft.map((r, i) => `<div class="kwrow" data-em="${i}">
    <input type="text" data-ef="key" value="${esc(r.key || '')}" placeholder="[关键词]" maxlength="14" style="max-width:120px">
    <input type="text" data-ef="url" value="${esc(r.url || '')}" placeholder="haha.png 或 https://..." maxlength="400">
    ${r.url ? `<img class="emo" referrerpolicy="no-referrer" src="${emoSrc(r.url)}" alt="" style="height:24px">` : ''}
    <button class="btn sm" data-emodel="${i}" title="删掉这个">✕</button></div>`).join('') : '<div class="empty" style="padding:8px">还没有自定义表情，点「加一个」</div>';
}
document.addEventListener('input', e => {
  const f = e.target.closest('#emolist [data-ef]'); if (!f) return;
  const r = emoDraft[+f.closest('[data-em]').dataset.em]; if (!r) return;
  r[f.dataset.ef] = f.value;
  emoDirty = true; $('emotip').textContent = '改了还没保存';
});
// 定时公告播报（2026-11-29 阶段 3）
let annDirty = false;
function drawAnn(force) {
  const box = $('annbox');
  if (!box || !S.admin || (annDirty && !force)) return;
  const a = S.announce || { on: false, interval: 20, min_dm: 5, only_live: true, lines: [] };
  if ($('annon')) $('annon').checked = !!a.on;
  if ($('annlive')) $('annlive').checked = a.only_live !== false;
  if ($('annint')) $('annint').value = a.interval ?? 20;
  if ($('annmin')) $('annmin').value = a.min_dm ?? 5;
  if ($('annlines')) $('annlines').value = (a.lines || []).join('\n');
}
document.addEventListener('input', e => {
  if (e.target.closest('#annbox')) { annDirty = true; if ($('anntip')) $('anntip').textContent = '改了还没保存'; }
});
document.addEventListener('change', e => {
  if (e.target.closest('#annbox') && e.target.type === 'checkbox') { annDirty = true; if ($('anntip')) $('anntip').textContent = '改了还没保存'; }
});
// 事件接口（2026-11-28）：设置 → 链接 最下面
function drawEv(v) {
  if (!$('evbox')) return;
  $('evon').checked = !!v.on;
  $('evrow').hidden = !(v.on && v.url);
  $('evurl').value = v.url || '';
  $('evclients').textContent = v.on ? (!v.url ? '接口开着（地址只能在运行雾幕的电脑上看）' : v.clients ? `现在有 ${v.clients} 个程序连着` : '还没有程序连上') : '';
}
document.addEventListener('click', e => {
  if (e.target.id === 'evcopy') navigator.clipboard?.writeText($('evurl').value).then(() => note('已复制', true)).catch(() => $('evurl').select());
  if (e.target.id === 'evreset') window._ws?.send(JSON.stringify({ cmd: 'event_api', reset: true }));
});
// 直播间（2026-11-26）：第一次打开在这里选平台、填房间号；以后在 设置 → 直播间 里换
const PLAT_NAME = { bili: 'B 站', douyu: '斗鱼', huya: '虎牙', douyin: '抖音' };
function drawRoomSet() {
  if (!$('roomnow')) return;
  const p = S.main_plat || 'bili', r = S.room?.room_real || S.room_id || '';
  $('roomnow').textContent = S.setup ? '还没设置直播间' : `现在连的是：${PLAT_NAME[p] || p} ${r}` + (S.room_locked ? '（用启动命令指定的，这里改不了）' : '');
  if (document.activeElement !== $('roomnum')) { $('roomplat').value = p; $('roomnum').value = S.setup ? '' : r; }
  $('roomsave').disabled = !!S.room_locked;
  // 第一次打开：整页盖一张开箱向导卡片（支持 B 站扫码自动连自己的直播间 + 选主播场景）
  let card = $('setupcard');
  if (S.setup && S.admin && !card) {
    card = document.createElement('div');
    card.id = 'setupcard';
    card.innerHTML = `<div class="sc-box">
      <h2>欢迎使用${esc(BRAND_NAME())}</h2>
      <p>两步搞定，装完直接开播</p>
      <div class="sc-sec">
        <div class="sc-lbl">1. 你平时播什么？<small>（自动配好界面，随时可换）</small></div>
        <div class="sc-scenes" id="sc-scenes">
          <button type="button" class="on" data-scene="chat"><b>💬 聊天 / 杂谈</b><small>精简两栏 · 弹幕 + 礼物</small></button>
          <button type="button" data-scene="game"><b>🎮 游戏主播</b><small>大字高对比 · 方便余光看</small></button>
          <button type="button" data-scene="sing"><b>🎤 唱歌 / 点歌</b><small>开启点歌单 · 边唱边看</small></button>
        </div>
      </div>
      <div class="sc-sec">
        <div class="sc-lbl">2. 连接你的直播间</div>
        <button type="button" class="btn go sc-qrbtn" id="sc-qrbtn"><i class="ic" data-ic="phone"></i> B 站扫码，自动连我的直播间<small>免找房间号 · 顺便解除名字打码</small></button>
        <div class="sc-or"><span>或手动填房间号 / 粘网址</span></div>
        <div class="sc-row"><select id="sc-plat">${Object.entries(PLAT_NAME).filter(([k]) => k !== 'douyin' || S.platforms?.douyin).map(([k, n]) => `<option value="${k}">${n}</option>`).join('')}</select>
        <input id="sc-room" maxlength="200" placeholder="房间号，或直接粘贴直播间网址"><button class="btn go" id="sc-go">开始</button></div>
        <small>B 站填 live.bilibili.com/ 后面的数字（不是 UID），填错了随时可在「设置 → 连接与账号」修改。</small>
      </div>
      <div class="sc-tip" id="sc-tip"></div>
    </div>`;
    document.body.append(card);
    if (typeof fillIcons === 'function') fillIcons(card);
  }
  if (!S.setup && card) card.remove();
}
let setupScene = 'chat';
function applySetupScene() {
  if (setupScene === 'game' && typeof DM_PRESETS !== 'undefined') {
    cfg.dmSize = DM_PRESETS.game.dmSize;
    Object.assign(cfg.dm, DM_PRESETS.game.dm);
    saveCfg(); applyCfg();
  } else if (setupScene === 'sing' && $('workmode')) {
    $('workmode').value = 'sing';
    $('workmode').dispatchEvent(new Event('change'));
  }
}
window._setupQrDone = function (d) {
  window._setupQrBind = false;
  if (!$('setupcard')) return;
  const tip = $('sc-tip');
  if (d.room_id > 0) {
    $('sc-plat').value = 'bili';
    $('sc-room').value = String(d.room_id);
    applySetupScene();
    if (tip) tip.textContent = `已识别到 ${d.uname || '你'} 的直播间 ${d.room_id}，正在连接…`;
    sendRoom($('sc-plat'), $('sc-room'), tip, true);
  } else if (tip) {
    tip.textContent = `已登录 ${d.uname || 'B 站账号'}（名字不再打码），该账号尚未开通直播间，请在下方填房间号`;
  }
};
// 粘整段直播间网址也行（2026-11-26）：live.bilibili.com/373317?xx、douyu.com/9999、live.douyin.com/123 都认，顺便把平台选对
const ROOM_HOSTS = [['bilibili.com', 'bili'], ['douyu.com', 'douyu'], ['huya.com', 'huya'], ['douyin.com', 'douyin']];
function parseRoom(text, selEl) {
  text = String(text || '').trim();
  const host = ROOM_HOSTS.find(([h]) => text.includes(h));
  if (host && selEl && [...selEl.options].some(o => o.value === host[1])) selEl.value = host[1];
  const m = text.match(/\/(\d+)(?:[/?#]|$)/);
  return m ? m[1] : text.replace(/\D/g, '');
}
let roomAsk = null;  // B 站先问一下是谁的直播间，确认了再换
function sendRoom(sel, input, tipEl, sure = false) {
  const room = sure && roomAsk ? String(roomAsk.room) : parseRoom(input.value, sel);
  if (!room) { tipEl.textContent = '房间号只能填数字（也可以直接粘贴直播间网址）'; return; }
  if (!sure) input.value = room;
  if (sure && $('setupcard')) applySetupScene();
  roomTip = tipEl;
  tipEl.textContent = sure ? '正在保存…' : '正在查这个直播间…';
  window._ws?.send(JSON.stringify({ cmd: 'room_set', plat: sel.value, room: Number(room), sure: sure || sel.value !== 'bili' }));
}
let roomTip = null;
function roomSetResult(d) {  // 设置 → 直播间（不能叫 roomResult：songs.js 里改标题、开播的结果用了这个名字）
  const t = roomTip || $('sc-tip') || $('roomnow');
  if (d.ask) {
    roomAsk = d.ask;
    if (t) t.innerHTML = `是 <b>${esc(d.ask.uname || '（没查到名字）')}</b> 的直播间 ${esc(d.ask.room)}${d.ask.title ? `「${esc(d.ask.title)}」` : ''}，连这个？ <button class="btn sm go" data-roomsure>对，就是它</button>`;
    return;
  }
  roomAsk = null;
  if (t) t.textContent = d.msg;
  note(d.msg, d.ok);
}
document.addEventListener('click', e => {
  const card = !!e.target.closest('#setupcard');
  const sb = e.target.closest('#sc-scenes [data-scene]');
  if (sb) {
    setupScene = sb.dataset.scene;
    $('sc-scenes')?.querySelectorAll('[data-scene]').forEach(x => x.classList.toggle('on', x === sb));
    return;
  }
  if (e.target.closest('#sc-qrbtn')) {
    window._setupQrBind = true;
    if (typeof acctAdd === 'function') acctAdd();
    return;
  }
  if (e.target.closest('[data-roomsure]')) { card ? sendRoom($('sc-plat'), $('sc-room'), $('sc-tip'), true) : sendRoom($('roomplat'), $('roomnum'), $('roomnow'), true); return; }
  if (e.target.closest('#roomsave')) sendRoom($('roomplat'), $('roomnum'), $('roomnow'));
  if (e.target.closest('#sc-go')) sendRoom($('sc-plat'), $('sc-room'), $('sc-tip'));
  if (e.target.closest('[data-st="room"]')) { drawRoomSet(); if (typeof drawMainPlatCtl === 'function') drawMainPlatCtl(); if (typeof drawAcctPage === 'function') drawAcctPage(); }
});
document.addEventListener('keydown', e => {
  if (e.key === 'Enter' && e.target.id === 'sc-room') sendRoom($('sc-plat'), $('sc-room'), $('sc-tip'));
  if (e.key === 'Enter' && e.target.id === 'roomnum') sendRoom($('roomplat'), $('roomnum'), $('roomnow'));
});
// 换了平台或者改了号：之前问到的那个不算了
document.addEventListener('input', e => { if (['sc-room', 'roomnum', 'sc-plat', 'roomplat'].includes(e.target.id)) roomAsk = null; });

// 机器人答谢与自动欢迎（2026-12-02 / 2026-12-06）：设置 → 自动回复 → 机器人答谢与自动欢迎。改一项就存一项
function drawThanks() {
  const T = S.thanks, box = $('thbox');
  if (!box || !T) return;
  box.querySelectorAll('[data-th]').forEach(el => {
    if (document.activeElement === el) return;
    const v = T[el.dataset.th];
    if (el.type === 'checkbox') el.checked = !!v; else el.value = String(v ?? '');
  });
  const who = $('thwho');
  if (who) {
    if (!T.on) {
      who.textContent = '关着';
    } else {
      const parts = [];
      if (T.gift_on) parts.push('礼物');
      if (T.guard_on) parts.push('上舰');
      if (T.sc_on) parts.push('SC');
      if (T.enter_on) parts.push(T.enter_guard_only ? '舰长进房欢迎' : '进房欢迎');
      if (T.follow_on) parts.push('新关注');
      who.textContent = parts.length ? '开着：自动回复 ' + parts.join(' / ') : '开着（请在下方至少勾选一项）';
    }
  }
}
document.addEventListener('change', e => {
  const el = e.target.closest('#thbox [data-th]'); if (!el) return;
  const k = el.dataset.th;
  const v = el.type === 'checkbox' ? el.checked : ['gift_min', 'gap', 'maxlen'].includes(k) ? Number(el.value) || 0 : el.value;
  window._ws?.send(JSON.stringify({ cmd: 'thanks_set', [k]: v }));
});
document.addEventListener('click', e => { if (e.target.closest('[data-st="reply"], [data-st="dm"]')) drawThanks(); });
