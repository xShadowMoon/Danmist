"""数据管理（2026-11-28 用户：一键管理、更方便清理，别让数据越堆越多）。

- report()：data 和「备份」里每一类占多少（图片缓存、浏览器缓存、备份、整场弹幕、历史场次、其它）
- clean()：按类清理，只清缓存和用户点名要清的，历史场次的数字、送礼榜、观众档案都不动
- merge_sessions()：把被误切成两场的历史合成一场
都只在雾幕自己的文件夹里动，不跟链接（快捷方式、联接）走出去。
"""
import gzip
import json
import os
import re
import stat
import time

# 浏览器自己的缓存目录名（软件窗口 data/webview、抖音 / 网易云登录用的内置窗口或浏览器）：清掉不影响登录和设置
BROWSER_DIRS = ('webview', 'music-webview', 'douyin-webview', 'music-browser', 'douyin-browser', 'desktop-browser')
CACHE_NAMES = {'Cache', 'Code Cache', 'GPUCache', 'DawnCache', 'DawnGraphiteCache', 'DawnWebGPUCache', 'GrShaderCache',
               'ShaderCache', 'GraphiteDawnCache', 'CacheStorage', 'ScriptCache', 'Crashpad', 'BrowserMetrics',
               'component_crx_cache', 'extensions_crx_cache', 'Safe Browsing', 'optimization_guide_model_store', 'WasmTtsEngine',
               # 这几个浏览器打开时都带着 --disable-extensions，扩展和 Edge 自带的购物、钱包这些用不上（以前同步进来的能有几百 MB）
               'Extensions', 'Local Extension Settings', 'Extension State', 'ProvenanceData', 'Edge Shopping', 'Edge Wallet',
               'Edge Entity Extraction', 'Subresource Filter', 'Service Worker'}
SID_RE = re.compile(r'^\d{8}-\d{4}(?:-[0-9a-f]{12})?$')
DM_RE = re.compile(r'^(\d{8}-\d{4}(?:-[0-9a-f]{12})?)\.dm\.jsonl(?:\.gz)?$')
BACKUP_RE = re.compile(r'^data-\d{8}(?:-\d{6}-[\w-]{1,12})?\.zip$')


def plain(path, directory=False):
    """不是链接、不是联接（清理不会跨出雾幕的文件夹）"""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    if getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
        return False
    return stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)


def walk_size(root, only=None):
    """一个文件夹多大：(字节, 文件数)。only(相对路径的各段) 返回 True 的才算"""
    total = files = 0
    if not plain(root, directory=True):
        return 0, 0
    stack = [(root, ['.'])]
    while stack:
        base, rel = stack.pop()
        include = (only is None) or only(rel)
        try:
            with os.scandir(base) as it:
                for entry in it:
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        sub_rel = [entry.name] if rel == ['.'] else rel + [entry.name]
                        stack.append((entry.path, sub_rel))
                    elif include and stat.S_ISREG(info.st_mode):
                        total += info.st_size
                        files += 1
        except OSError:
            pass
    return total, files


def in_cache(parts):
    return any(p in CACHE_NAMES for p in parts)


def backups(app_dir):
    d = os.path.join(app_dir, '备份', '数据')
    try:
        names = [n for n in os.listdir(d) if BACKUP_RE.fullmatch(n) and plain(os.path.join(d, n))]
    except OSError:
        return d, []
    return d, sorted(names, key=lambda n: os.path.getmtime(os.path.join(d, n)), reverse=True)


def history_dirs(data):
    root = os.path.join(data, 'history')
    if not plain(root, directory=True):
        return []
    return [os.path.join(root, r) for r in os.listdir(root) if plain(os.path.join(root, r), directory=True)]


def report(app_dir):
    """每一类占多少。返回 [{key, name, bytes, files, desc, clean}]，再加一行合计"""
    data = os.path.join(app_dir, 'data')
    rows = []
    img = walk_size(os.path.join(data, 'imgcache'))
    rows.append({'key': 'img', 'name': '图片缓存', 'bytes': img[0], 'files': img[1], 'clean': True,
                 'desc': '头像、礼物图标存在电脑上，下次打开快。清掉以后用到会再下载'})
    br = [0, 0]
    for d in BROWSER_DIRS:
        s = walk_size(os.path.join(data, d), only=in_cache)
        br[0] += s[0]
        br[1] += s[1]
    rows.append({'key': 'browser', 'name': '浏览器缓存', 'bytes': br[0], 'files': br[1], 'clean': True,
                 'desc': '软件窗口、抖音、网易云登录用的浏览器自己存的缓存。清掉不影响登录和设置'})
    bdir, names = backups(app_dir)
    bsize = sum(os.path.getsize(os.path.join(bdir, n)) for n in names)
    rows.append({'key': 'backup', 'name': '数据备份', 'bytes': bsize, 'files': len(names), 'clean': True,
                 'desc': '每天自动备份一份，还有手动、更新前的。可以只留最近几份'})
    dm = [0, 0]
    oldest = 0
    for h in history_dirs(data):
        for n in os.listdir(h):
            m = DM_RE.match(n)
            if m and plain(os.path.join(h, n)):
                dm[0] += os.path.getsize(os.path.join(h, n))
                dm[1] += 1
                t = sid_time(m.group(1))
                oldest = min(oldest or t, t)
    rows.append({'key': 'dm', 'name': '历史里的整场弹幕', 'bytes': dm[0], 'files': dm[1], 'clean': True, 'oldest': oldest,
                 'desc': '每场的逐条弹幕。清掉以后那场的数字、送礼榜、SC、上舰都还在，只是看不到逐条弹幕'})
    hs = [0, 0]
    for h in history_dirs(data):
        s = walk_size(h)
        hs[0] += s[0]
        hs[1] += s[1]
    rows.append({'key': 'history', 'name': '历史场次', 'bytes': max(0, hs[0] - dm[0]), 'files': max(0, hs[1] - dm[1]), 'clean': False,
                 'desc': '每场的数字、送礼榜、上舰、SC。很小，一直留着；不要的场次可以在「历史」里删'})
    allsize = walk_size(data)
    other = max(0, allsize[0] - img[0] - br[0] - hs[0])
    rows.append({'key': 'other', 'name': '其它', 'bytes': other, 'files': 0, 'clean': False,
                 'desc': '设置、本场数据、观众备注、曲库、浏览器里的登录信息这些，都要留着'})
    rows.append({'key': 'total', 'name': '一共', 'bytes': allsize[0] + bsize, 'files': allsize[1] + len(names), 'clean': False, 'desc': ''})
    return rows


def sid_time(sid):
    try:
        return int(time.mktime(time.strptime(sid[:13], '%Y%m%d-%H%M')))
    except ValueError:
        return 0


def remove_tree_files(root, only):
    """删 root 下 only(相对路径各段) 为真的文件夹里的文件；自顶向下剪枝符号链接与 Windows 联接点，正在用的跳过。"""
    freed = n = skipped = 0
    if not plain(root, directory=True):
        return 0, 0, 0
    dirs_to_rmdir = []
    for base, dirs, names in os.walk(root, topdown=True, followlinks=False):
        dirs[:] = [d for d in dirs if plain(os.path.join(base, d), directory=True)]
        rel = os.path.relpath(base, root).split(os.sep)
        if not only(rel):
            continue
        for name in names:
            p = os.path.join(base, name)
            if not plain(p):
                continue
            try:
                size = os.path.getsize(p)
                os.remove(p)
                freed += size
                n += 1
            except OSError:
                skipped += 1
        if base != root:
            dirs_to_rmdir.append(base)
    for base in reversed(dirs_to_rmdir):
        try:
            os.rmdir(base)  # 空了的文件夹顺手删掉（不空就算了）
        except OSError:
            pass
    return freed, n, skipped


def clean(app_dir, key, keep=3, days=90, protect=()):
    """清一类。keep：备份留几份；days：多少天以前的整场弹幕；protect：现在这场的编号（不删）。返回 (腾出字节, 说明)"""
    data = os.path.join(app_dir, 'data')
    if key == 'img':
        freed, n, skipped = remove_tree_files(os.path.join(data, 'imgcache'), lambda rel: True)
        return freed, f'删了 {n} 张缓存的图' + (f'，{skipped} 张正在用没删' if skipped else '')
    if key == 'browser':
        freed = n = skipped = 0
        for d in BROWSER_DIRS:
            f, c, s = remove_tree_files(os.path.join(data, d), in_cache)
            freed, n, skipped = freed + f, n + c, skipped + s
        return freed, f'删了 {n} 个缓存文件' + (f'，{skipped} 个正在用没删（关掉雾幕再清能清干净）' if skipped else '')
    if key == 'backup':
        keep = max(1, int(keep))
        bdir, names = backups(app_dir)
        freed = 0
        for name in names[keep:]:
            p = os.path.join(bdir, name)
            try:
                freed += os.path.getsize(p)
                os.remove(p)
            except OSError:
                pass
        return freed, f'只留了最近 {min(keep, len(names))} 份备份'
    if key == 'dm':
        cutoff = time.time() - max(0, int(days)) * 86400
        freed = n = 0
        for h in history_dirs(data):
            for name in os.listdir(h):
                m = DM_RE.match(name)
                p = os.path.join(h, name)
                ts = sid_time(m.group(1)) if m else 0
                if not m or not ts or m.group(1) in protect or not plain(p) or ts > cutoff:
                    continue
                try:
                    freed += os.path.getsize(p)
                    os.remove(p)
                    n += 1
                except OSError:
                    pass
        return freed, f'清掉了 {n} 场的逐条弹幕（{int(days)} 天以前的）'
    raise ValueError('这一类不能清')


def total_size(app_dir):
    """data 加备份一共多大（占用提醒用）"""
    _, names = backups(app_dir)
    bdir = os.path.join(app_dir, '备份', '数据')
    return walk_size(os.path.join(app_dir, 'data'))[0] + sum(os.path.getsize(os.path.join(bdir, n)) for n in names)


# ---------- 两场合成一场 ----------
def _merge_by(rows_a, rows_b, key, add, keep_last=()):
    out = {}
    order = []
    for r in list(rows_a or []) + list(rows_b or []):
        if not isinstance(r, dict) or r.get(key) is None:
            continue
        k = r[key]
        if k not in out:
            out[k] = dict(r)
            order.append(k)
            continue
        cur = out[k]
        for f in add:
            if isinstance(r.get(f), (int, float)):
                cur[f] = round((cur.get(f) or 0) + r[f], 2)
        for f in keep_last:
            if r.get(f):
                cur[f] = r[f]
    return [out[k] for k in order]


def _viewer_row(v):
    """兼容老存档里少列的情况，补齐成 [uid, name, dm, spend, guard_or_cnt]"""
    return [v[0], v[1] if len(v) > 1 else '', v[2] if len(v) > 2 else 0,
            v[3] if len(v) > 3 else 0, v[4] if len(v) > 4 else 0]


def _dedupe_events(rows_a, rows_b):
    """合并两场事件列表：带 id 的按 id 去重，避免重叠时间段重复记两遍"""
    seen = set()
    out = []
    for r in list(rows_a or []) + list(rows_b or []):
        if isinstance(r, dict) and r.get('id') is not None:
            k = str(r['id'])
            if k in seen:
                continue
            seen.add(k)
        out.append(r)
    return out


def merge_summaries(a, b):
    """两场的总结合成一场（a 是先开始的那场，用它的编号）"""
    if b['start'] < a['start']:
        a, b = b, a
    flow = {k: round((a.get('flow') or {}).get(k, 0) + (b.get('flow') or {}).get(k, 0), 2)
            for k in set(a.get('flow') or {}) | set(b.get('flow') or {})}
    total = round(sum(flow.values()), 2)
    vm = {}
    for v in a.get('viewers') or ():
        if type(v) is list and v:
            vm[v[0]] = _viewer_row(v) if len(v) < 5 else [v[0], v[1], v[2], v[3], v[4]]
    overlap = 0
    seen_b = set()
    for v in b.get('viewers') or ():
        if type(v) is list and v:
            uid = v[0]
            y = _viewer_row(v) if len(v) < 5 else v
            x = vm.get(uid)
            if x is not None:
                if uid not in seen_b:
                    overlap += 1
                    seen_b.add(uid)
                if y[1]:
                    x[1] = y[1]
                x[2] = (x[2] or 0) + (y[2] or 0)
                x[3] = round((x[3] or 0) + (y[3] or 0), 2)
                x[4] = (x[4] or 0) + (y[4] or 0)
            else:
                vm[uid] = [y[0], y[1], y[2], y[3], y[4]]
                seen_b.add(uid)
    viewers = list(vm.values())
    rank = _merge_by(a.get('rank'), b.get('rank'), 'uid', ('spend', 'dm'), keep_last=('name', 'face'))
    best_guard = {}
    for x in (a.get('rank') or []) + (b.get('rank') or []):
        if isinstance(x, dict) and x.get('uid') is not None:
            g = x.get('guard') or 0
            if g:
                uid = x['uid']
                prev = best_guard.get(uid)
                best_guard[uid] = g if prev is None else min(prev, g)
    for r in rank:
        r['guard'] = best_guard.get(r['uid'], 0)
    rank = sorted(rank, key=lambda r: -(r.get('spend') or 0))[:100]
    gifts = sorted(_merge_by(a.get('gift_stats'), b.get('gift_stats'), 'name', ('num', 'yuan', 'count')),
                   key=lambda g: -(g.get('yuan') or 0))
    scs = _dedupe_events(a.get('scs'), b.get('scs'))
    guards = _dedupe_events(a.get('guards'), b.get('guards'))
    big_gifts = _dedupe_events(a.get('big_gifts'), b.get('big_gifts'))
    clips = _dedupe_events(a.get('clips'), b.get('clips'))
    sa, sb = a.get('stats') or {}, b.get('stats') or {}
    stats = {}
    for k in set(sa) | set(sb):
        va_s, vb_s = sa.get(k), sb.get(k)
        if isinstance(va_s, (int, float)) and not isinstance(va_s, bool) and (vb_s is None or (isinstance(vb_s, (int, float)) and not isinstance(vb_s, bool))):
            stats[k] = max(va_s or 0, vb_s or 0)
        elif isinstance(vb_s, (int, float)) and not isinstance(vb_s, bool) and va_s is None:
            stats[k] = vb_s
        else:
            stats[k] = vb_s if vb_s not in (None, '') else va_s
    brief = {'id': a['id'], 'title': a.get('title') or b.get('title') or '', 'start': a['start'], 'end': max(a.get('end', 0), b.get('end', 0)),
             'total': total, 'income': round(total / 2, 2), 'flow': flow,
             'dm_total': (a.get('dm_total') or 0) + (b.get('dm_total') or 0),
             'user_count': max(len(viewers), (a.get('user_count') or 0) + (b.get('user_count') or 0) - overlap),
             'sc_count': max(len(scs), (a.get('sc_count') or 0) + (b.get('sc_count') or 0) - (len(a.get('scs') or []) + len(b.get('scs') or []) - len(scs))),
             'guard_count': max(len(guards), (a.get('guard_count') or 0) + (b.get('guard_count') or 0) - (len(a.get('guards') or []) + len(b.get('guards') or []) - len(guards))),
             'peak_online': max(a.get('peak_online') or 0, b.get('peak_online') or 0), 'reason': b.get('reason') or a.get('reason') or ''}
    out = {**a, **brief, 'brief': brief, 'stats': stats,
           'outages': (a.get('outages') or []) + (b.get('outages') or []),
           'rank': rank, 'scs': scs, 'guards': guards,
           'gift_stats': gifts, 'big_gifts': big_gifts, 'viewers': viewers,
           'merged': sorted(set((a.get('merged') or []) + (b.get('merged') or []) + [b['id']]))}
    if clips:
        out['clips'] = clips
    if 'dm_log_count' in a or 'dm_log_count' in b:
        out['dm_log_count'] = (a.get('dm_log_count') or 0) + (b.get('dm_log_count') or 0)
    return out


def read_dm(folder, sid):
    """一场的逐条弹幕（.dm.jsonl 或压缩过的 .dm.jsonl.gz）；没有返回 []"""
    rows = []
    for path, opener in ((os.path.join(folder, sid + '.dm.jsonl'), open), (os.path.join(folder, sid + '.dm.jsonl.gz'), gzip.open)):
        if plain(path):
            with opener(path, 'rt', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            rows.append(json.loads(line))
                        except ValueError:
                            pass
            break
    return rows


def merge_sessions(folder, sid_a, sid_b, write_json):
    """把 folder（data/history/房间号）里的两场合成一场：总结合并、逐条弹幕接起来，留先开始那场的编号，另一场删掉。返回合好的总结"""
    if not (SID_RE.match(sid_a) and SID_RE.match(sid_b)) or sid_a == sid_b:
        raise ValueError('场次编号不对')
    with open(os.path.join(folder, sid_a + '.json'), encoding='utf-8') as f:
        a = json.load(f)
    with open(os.path.join(folder, sid_b + '.json'), encoding='utf-8') as f:
        b = json.load(f)
    if a.get('room_id') != b.get('room_id'):
        raise ValueError('不是同一个直播间的，不能合')
    m = merge_summaries(a, b)
    first, second = (a, b) if m['id'] == a['id'] else (b, a)
    rows = read_dm(folder, first['id']) + read_dm(folder, second['id'])
    if rows:
        # 重排逐条弹幕序号 i，避免两场拼接后序号从头重复
        reindexed = []
        for idx_i, r in enumerate(rows):
            if isinstance(r, dict) and 'i' in r:
                r = {**r, 'i': idx_i}
            reindexed.append(r)
        tmp = os.path.join(folder, first['id'] + '.dm.jsonl.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            for r in reindexed:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        os.replace(tmp, os.path.join(folder, first['id'] + '.dm.jsonl'))
        m['dm_log_count'] = len(reindexed)
        try:
            os.remove(os.path.join(folder, first['id'] + '.dm.jsonl.gz'))
        except OSError:
            pass
    write_json(os.path.join(folder, first['id'] + '.json'), m)
    index_file = os.path.join(folder, 'index.json')
    try:
        with open(index_file, encoding='utf-8') as f:
            idx = json.load(f)
    except (OSError, ValueError):
        idx = []
    idx = [x for x in idx if isinstance(x, dict) and x.get('id') not in (a['id'], b['id'])] + [m['brief']]
    write_json(index_file, idx)
    for p in (second['id'] + '.json', second['id'] + '.dm.jsonl', second['id'] + '.dm.jsonl.gz'):
        try:
            os.remove(os.path.join(folder, p))
        except OSError:
            pass
    return m


def _read_json_file(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            v = json.load(f)
        return v if isinstance(v, type(default)) else default
    except (OSError, ValueError):
        return default


class DataService:
    """数据管理、两场合一场、OBS 自定义样式与事件转发接口的服务层（从 server.main 拆出，便于单测）。"""

    def __init__(self, app_dir, port, demo, hub, history, history_lock,
                 write_json, get_limits, set_limits, log):
        self.app_dir = app_dir
        self.port = port
        self.demo = demo
        self.hub = hub
        self.history = history
        self.history_lock = history_lock
        self.write_json = write_json
        self.get_limits = get_limits
        self.set_limits = set_limits
        self.log = log
        self.obs_css_file = os.path.join(app_dir, 'data', 'obs-css.json')
        self.event_file = os.path.join(app_dir, 'data', 'event-api.json')
        self.event_cfg = _read_json_file(self.event_file, {})
        self.hub.event_socks = set()

    def event_token(self):
        return str(self.event_cfg.get('token') or '')

    def event_on(self):
        return bool(self.event_cfg.get('on'))

    def event_view(self, include_url=True):
        on = self.event_on()
        return {'on': on,
                'url': f"ws://127.0.0.1:{self.port}/api/events?token={self.event_token()}" if (on and include_url) else '',
                'clients': len(self.hub.event_socks)}

    def storage_extra(self, rows):
        keep, warn_gb = self.get_limits()
        return {'storage': {'rows': rows, 'backup_keep': keep, 'warn_gb': warn_gb}}

    def get_obs_css(self):
        return _read_json_file(self.obs_css_file, {}).get('css', '')

    def save_obs_css(self, css):
        css = str(css or '').replace('</', '<\\/')[:20000]  # 只是样式：不让它把 <style> 提前关掉
        try:
            self.write_json(self.obs_css_file, {'css': css, 't': int(time.time())})
        except OSError as e:
            return False, f'没存上：{e}'
        self.hub.emit('obs_css', {'css': css})
        return True, ('已保存，开着的 OBS 页面马上换上' if css.strip() else '已清空自定义样式')

    async def _close_event_socks(self):
        for ws in list(self.hub.event_socks):
            await ws.close()
        self.hub.event_socks.clear()

    async def handle_cmd(self, c, local=True):
        """返回 (ok, 说明, 额外数据)"""
        import asyncio
        import secrets
        cmd = c['cmd']
        if cmd == 'storage_get':
            return True, '', self.storage_extra(await asyncio.to_thread(report, self.app_dir))
        if cmd in ('storage_clean', 'storage_set', 'hist_merge'):
            if not local:
                return False, '只能在运行雾幕的这台电脑上操作', {}
            if self.demo:
                return False, {'storage_clean': '演示模式不清理', 'storage_set': '演示模式不改设置', 'hist_merge': '演示模式不改历史'}[cmd], {}
        if cmd == 'storage_clean':
            protect = (self.hub.state.archive_id,) if getattr(self.hub.state, 'archive_id', '') else ()
            kind = c['kind']
            keep = int(3 if c.get('keep') is None else c['keep'])
            days = int(90 if c.get('days') is None else c['days'])

            def run_clean():
                if kind == 'dm':
                    with self.history_lock:
                        return clean(self.app_dir, kind, keep, days, protect)
                return clean(self.app_dir, kind, keep, days, protect)
            try:
                freed, note = await asyncio.to_thread(run_clean)
            except (OSError, ValueError) as e:
                return False, f'没清成：{e}', {}
            if kind == 'dm':
                self.history._dm = (None, None)
            self.log.info('数据清理（%s）：%s，腾出 %.1f MB', kind, note, freed / 1048576)
            return True, f'{note}，腾出 {freed / 1048576:.1f} MB', self.storage_extra(await asyncio.to_thread(report, self.app_dir))
        if cmd == 'storage_set':
            keep, warn_gb = self.get_limits()
            try:
                if 'backup_keep' in c:
                    keep = int(c['backup_keep'])
                if 'warn_gb' in c:
                    warn_gb = float(c['warn_gb'])
                self.set_limits(keep, warn_gb)
            except (OSError, SystemExit, ValueError, TypeError) as e:
                return False, f'没存上：{e}', {}
            return True, f'备份留最近 {keep} 份；' + (f'超过 {warn_gb:g} GB 提醒' if warn_gb else '不提醒占用'), {}
        if cmd == 'hist_merge':
            def merge():
                with self.history_lock:
                    return merge_sessions(self.history.dir, c['a'], c['b'], self.write_json)
            try:
                m = await asyncio.to_thread(merge)
            except (OSError, ValueError, KeyError) as e:
                return False, f'没合成：{e}', {}
            self.history._viewers, self.history._dm = None, (None, None)
            self.log.info('历史：%s 和 %s 合成了一场', c['a'], c['b'])
            return True, '两场合成一场了', {'id': m['id']}
        if cmd == 'obs_css_set':
            ok, note = self.save_obs_css(c.get('css'))
            return ok, note, {}
        if cmd == 'event_api':
            mutating = 'on' in c or bool(c.get('reset'))
            if mutating and not local:
                return False, '只能在运行雾幕的这台电脑上操作', {'event_api': self.event_view(include_url=False)}
            if not local:
                return True, '', {'event_api': self.event_view(include_url=False)}
            if c.get('reset') or not self.event_cfg.get('token'):
                self.event_cfg['token'] = secrets.token_urlsafe(18)
                await self._close_event_socks()  # 换了口令：旧的连接断掉
            if 'on' in c:
                self.event_cfg['on'] = bool(c['on'])
                if not self.event_cfg['on']:
                    await self._close_event_socks()
            if mutating:
                try:
                    self.write_json(self.event_file, self.event_cfg)
                except OSError as e:
                    return False, f'没存上：{e}', {}
            note = '' if not mutating else ('事件接口已打开' if self.event_cfg.get('on') else '事件接口已关掉') + ('，口令换新了' if c.get('reset') else '')
            return True, note, {'event_api': self.event_view(include_url=True)}
        return False, '不支持', {}

