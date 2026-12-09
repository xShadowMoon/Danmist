"""大航海（舰长 / 提督 / 总督）月度统计与标准 CSV 导出。

只处理 B 站公开上舰事件，不读取也不输出粉丝备注、手机号、地址、邮箱等任何隐私信息。
数据来源合并：历史场次（data/history/<room>/*.json）、下播记录（data/offline/<room>/*.json）、
以及当前场次（state.guards），并按事件 ID 与 (uid, paid_at, guard_level, months) 自动去重。
"""
import csv
import datetime
import io
import json
import os
import re

BJ = datetime.timezone(datetime.timedelta(hours=8))
MONTH_RE = re.compile(r'^\d{4}-(0[1-9]|1[0-2])$')

LEVEL_NAMES = {1: '总督', 2: '提督', 3: '舰长'}
NAME_TO_LEVEL = {'总督': 1, '提督': 2, '舰长': 3}
CSV_HEADER = ('uid', 'username', 'guard_level', 'months', 'paid_at', 'month')


def normalize_level(level=None, level_name=''):
    """把 B 站数字代码（1/2/3）或中文名称统一为 (数字代码, 中文等级)。"""
    try:
        code = int(level)
    except (TypeError, ValueError):
        code = 0
    if code in LEVEL_NAMES:
        return code, LEVEL_NAMES[code]
    name = str(level_name or '').strip()
    if name in NAME_TO_LEVEL:
        return NAME_TO_LEVEL[name], name
    return 3, '舰长'


def normalize_months(num=None, unit='月'):
    """把单次上舰的 (num, unit) 换算为整数开通月数（默认 1）。"""
    try:
        n = int(num)
    except (TypeError, ValueError):
        n = 1
    if n < 1:
        n = 1
    u = str(unit or '月').strip()
    if u == '年':
        return n * 12
    return n


_FILE_GUARDS_CACHE = {}  # path -> (mtime_ns, size, list[dict])


def _cached_file_guards(path):
    try:
        st = os.stat(path)
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        return []
    hit = _FILE_GUARDS_CACHE.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    guards = list(data.get('guards') or []) if isinstance(data, dict) else []
    if len(_FILE_GUARDS_CACHE) > 2048:
        _FILE_GUARDS_CACHE.clear()
    _FILE_GUARDS_CACHE[path] = (sig, guards)
    return guards


def normalize_guard_event(raw, default_source='直播'):
    """把单条原始上舰 dict 清洗成只含公开字段的标准结构；无效条目返回 None。"""
    if not isinstance(raw, dict):
        return None
    raw_uid = raw.get('uid')
    if isinstance(raw_uid, bool):
        return None
    uid_str = str(raw_uid or '').strip()
    if not (uid_str.isascii() and uid_str.isdigit()) or int(uid_str) <= 0:
        return None
    raw_t = raw.get('t')
    if isinstance(raw_t, bool):
        return None
    try:
        ts = int(float(raw_t))
    except (TypeError, ValueError, OverflowError):
        return None
    if ts <= 0 or ts > 4102444800:
        return None

    try:
        dt = datetime.datetime.fromtimestamp(ts, BJ)
    except (OverflowError, OSError, ValueError):
        return None
    paid_at = dt.strftime('%Y-%m-%d %H:%M:%S')
    month = dt.strftime('%Y-%m')

    code, level_cn = normalize_level(raw.get('level'), raw.get('level_name', ''))
    months = min(1200, normalize_months(raw.get('num', raw.get('months', 1)), raw.get('unit', '月')))
    username = str(raw.get('name', raw.get('username', '')) or '').strip()
    op = str(raw.get('op') or '').strip()
    if op not in ('开通', '续费'):
        op = ''
    try:
        days = int(raw.get('days') or 0)
    except (TypeError, ValueError, OverflowError):
        days = 0
    source = '下播' if raw.get('source') == '下播' else default_source
    ev_id = str(raw.get('id') or '').strip()

    return {
        'id': ev_id,
        'uid': uid_str,
        'username': username,
        'guard_level': level_cn,
        'guard_level_code': code,
        'months': months,
        'paid_at': paid_at,
        'month': month,
        't': ts,
        'op': op,
        'days': days if 0 < days < 100000 else 0,
        'source': source,
    }


def _merge_event(existing, incoming):
    """同一条上舰事件在多份文件中出现时，合并保留更完整的公开元信息。"""
    if not existing['username'] and incoming['username']:
        existing['username'] = incoming['username']
    if not existing['op'] and incoming['op']:
        existing['op'] = incoming['op']
    if not existing['days'] and incoming['days']:
        existing['days'] = incoming['days']
    if existing['source'] == '下播' and incoming['source'] == '直播':
        existing['source'] = '直播'
    return existing


def deduplicate_events(raw_events):
    """清洗并去重上舰流水。

    1. 相同 event id 合并为一条；
    2. 按 (uid, paid_at, guard_level, months) 严格去重，防止重复写入或跨文件重复计入。
    """
    by_id = {}
    no_id = []
    for raw in raw_events:
        if isinstance(raw, tuple) and len(raw) == 2:
            ev = normalize_guard_event(raw[0], default_source=raw[1])
        else:
            ev = normalize_guard_event(raw)
        if ev is None:
            continue
        if ev['id']:
            if ev['id'] in by_id:
                _merge_event(by_id[ev['id']], ev)
            else:
                by_id[ev['id']] = ev
        else:
            no_id.append(ev)

    deduped = {}
    ordered = []
    for ev in list(by_id.values()) + no_id:
        key = (ev['uid'], ev['paid_at'], ev['guard_level'], ev['months'])
        if key in deduped:
            _merge_event(deduped[key], ev)
        else:
            deduped[key] = ev
            ordered.append(ev)

    ordered.sort(key=lambda x: (x['t'], x['uid'], x['guard_level_code'], x['months']))
    return ordered


def collect_guard_events(state, history, data_dir):
    """从当前场次、下播记录目录、历史场次汇总并去重所有公开上舰事件。"""
    raw = []
    # 1. 历史场次（按文件 mtime/size 缓存已解析的 guards，避免每次刷新都重读全部历史场次）
    if history is not None:
        hdir = getattr(history, 'dir', None)
        for brief in history.list():
            sid = brief.get('id') if isinstance(brief, dict) else None
            if not sid:
                continue
            if hdir:
                for g in _cached_file_guards(os.path.join(hdir, sid + '.json')):
                    raw.append((g, '直播'))
            else:
                row = history.get(sid) or {}
                for g in row.get('guards') or []:
                    raw.append((g, '直播'))

    # 2. 下播期间记录
    room_id = getattr(state, 'room_id', '')
    if data_dir and room_id:
        off_dir = os.path.join(data_dir, 'offline', str(room_id))
        try:
            names = sorted(os.listdir(off_dir))
        except OSError:
            names = []
        for n in names:
            if not n.endswith('.json'):
                continue
            for g in _cached_file_guards(os.path.join(off_dir, n)):
                raw.append((g, '下播'))

    # 3. 当前场次（含尚未结算或留存的下播上舰）
    for g in getattr(state, 'guards', None) or []:
        raw.append((g, '直播'))

    return deduplicate_events(raw)


def _month_index(ym):
    y, m = ym.split('-')
    return int(y) * 12 + (int(m) - 1)


def calc_max_streak_months(user_events):
    """计算单个 UID 的最长连续上舰月数（O(K log K) 区间合并，避免大 months 导致 O(months) 内存爆炸）。

    每次在月份 m 开通 k 个月时，按日历月覆盖连续 k 个月；
    若上次覆盖尚未结束即续费（如同月连开或提前续费），从上次覆盖末月的下一个月顺延。
    """
    if not user_events:
        return 0
    ordered = sorted(user_events, key=lambda x: (_month_index(x['month']), x.get('t', 0)))
    intervals = []  # [(start, end)] 闭区间，按合并后的连续段存储
    for ev in ordered:
        m = int(ev.get('months') or 0)
        if m <= 0:
            continue
        m_idx = _month_index(ev['month'])
        if not intervals:
            intervals.append([m_idx, m_idx + m - 1])
            continue
        cover_end = intervals[-1][1]
        if m_idx > cover_end + 1:
            intervals.append([m_idx, m_idx + m - 1])
        else:
            # 紧接上次覆盖末月的下一个月顺延，合并进同一连续区间
            intervals[-1][1] = cover_end + m
    return max((end - start + 1 for start, end in intervals), default=0)


def _bj_day(ts):
    """北京时间（UTC+8）的天数序号，与 server.py 的 complete_guard_days 口径一致。"""
    return int((ts + 8 * 3600) // 86400)


def _build_guardlist_days(guardlist):
    """从弹幕姬实时舰长名单（hub.guardlist）提取 {uid_str: 当前陪伴天数}。"""
    out = {}
    for row in guardlist or []:
        if not isinstance(row, dict):
            continue
        uid_s = str(row.get('uid') or '').strip()
        if not (uid_s.isascii() and uid_s.isdigit()):
            continue
        try:
            d = int(row.get('days') or 0)
        except (TypeError, ValueError, OverflowError):
            d = 0
        if 0 < d < 100000:
            out[uid_s] = max(out.get(uid_s, 0), d)
    return out


def _event_accompany_days(ev, now_ts, guardlist_days):
    """推算该条上舰事件发生当天的陪伴天数，返回 (days, is_estimated)。"""
    if ev.get('days', 0) > 0:
        return ev['days'], False
    now_d = guardlist_days.get(ev['uid'], 0)
    if now_d > 0:
        today = _bj_day(now_ts)
        ev_day = _bj_day(ev['t'])
        if ev_day <= today:
            d = now_d - (today - ev_day)
            if 0 < d < 100000:
                return d, True
    return 0, False


def _estimate_prior_months(earliest_buy_days):
    """根据系统录到的最早一笔上舰当天的陪伴天数，估算此前未被录到的历史月数。

    当购买当天陪伴天数 <= 7 天时，视为真正首开（此前 0 个月）；
    大于 7 天说明此前已是老舰长，按 30.44 天/月四舍五入且至少 1 个月。
    """
    if earliest_buy_days <= 7:
        return 0
    return max(1, int(round((earliest_buy_days - 1) / 30.44)))


def _is_new_user_in_scope(uid_scope_events, uid_all_events, target_month, now_ts, guardlist_days):
    """判断该 UID 在当前所选统计范围内属于「新增首开」还是「续费」。"""
    if target_month:
        # 在所选月份之前已有任何上舰记录，直接归类为续费
        if any(ev['month'] < target_month for ev in uid_all_events):
            return False
    first = min(uid_scope_events, key=lambda x: x['t'])
    first_days, _ = _event_accompany_days(first, now_ts, guardlist_days)
    if first_days > 7:
        # 购买当天陪伴天数已超过 7 天，即使曾断舰重开（B 站文案写「开通」）也属于老舰长续费/回舰
        return False
    if first['op'] == '续费':
        return False
    if first['op'] == '开通':
        return True
    return True


def _matches_query(uid, username, q):
    if not q:
        return True
    ql = q.casefold()
    return ql in uid.casefold() or ql in (username or '').casefold()


def build_guard_stats(events, month='', query='', now=None, guardlist=None):
    """构建大航海月度统计页面所需的数据结构。"""
    target_month = '' if (not month or month == 'all') else str(month).strip()
    q = str(query or '').strip()

    now_ts = int(now) if now is not None else int(datetime.datetime.now(BJ).timestamp())
    now_dt = datetime.datetime.fromtimestamp(now_ts, BJ)
    current_month = now_dt.strftime('%Y-%m')
    guardlist_days = _build_guardlist_days(guardlist)

    # 全量按 UID 分组，用于计算历史累计月数、最长连续月数、最新昵称、陪伴天数、首开/续费判定
    all_by_uid = {}
    months_set = {current_month}
    for ev in events:
        all_by_uid.setdefault(ev['uid'], []).append(ev)
        months_set.add(ev['month'])

    if target_month and MONTH_RE.fullmatch(target_month):
        months_set.add(target_month)

    profile = {}
    for uid, u_evs in all_by_uid.items():
        u_sorted = sorted(u_evs, key=lambda x: x['t'])
        latest_name = ''
        for ev in reversed(u_sorted):
            if ev['username']:
                latest_name = ev['username']
                break
        recorded_months = sum(ev['months'] for ev in u_sorted)
        earliest_days, _ = _event_accompany_days(u_sorted[0], now_ts, guardlist_days)
        prior_months = _estimate_prior_months(earliest_days)
        accompany_days = max(guardlist_days.get(uid, 0), max((ev['days'] for ev in u_sorted), default=0))
        profile[uid] = {
            'latest_name': latest_name,
            'recorded_months': recorded_months,
            'prior_months': prior_months,
            'total_months': recorded_months + prior_months,
            'total_months_est': prior_months > 0,
            'accompany_days': accompany_days,
            'max_streak_months': calc_max_streak_months(u_sorted),
        }

    # 按所选月份过滤
    scope_events = [ev for ev in events if (not target_month or ev['month'] == target_month)]

    # 按 UID 聚合当前所选范围
    scope_by_uid = {}
    for ev in scope_events:
        scope_by_uid.setdefault(ev['uid'], []).append(ev)

    items = []
    level_counts = {'总督': 0, '提督': 0, '舰长': 0}
    total_months_sum = 0
    new_users = 0
    renew_users = 0
    total_events_count = 0

    for uid, u_scope in scope_by_uid.items():
        prof = profile[uid]
        latest_name = prof['latest_name']
        if not _matches_query(uid, latest_name, q):
            continue
        u_scope_desc = sorted(u_scope, key=lambda x: (-x['t'], x['guard_level_code']))
        best_code = min(ev['guard_level_code'] for ev in u_scope_desc)
        best_level = LEVEL_NAMES[best_code]
        month_months = sum(ev['months'] for ev in u_scope_desc)
        is_new = _is_new_user_in_scope(u_scope_desc, all_by_uid[uid], target_month, now_ts, guardlist_days)

        level_counts[best_level] += 1
        total_months_sum += month_months
        total_events_count += len(u_scope_desc)
        if is_new:
            new_users += 1
        else:
            renew_users += 1

        rec_rows = []
        for ev in u_scope_desc:
            ev_days, ev_days_est = _event_accompany_days(ev, now_ts, guardlist_days)
            rec_rows.append({
                'paid_at': ev['paid_at'],
                'month': ev['month'],
                'guard_level': ev['guard_level'],
                'guard_level_code': ev['guard_level_code'],
                'months': ev['months'],
                'op': ev['op'],
                'days': ev_days,
                'days_est': ev_days_est,
                'source': ev['source'],
            })

        items.append({
            'uid': uid,
            'username': latest_name,
            'guard_level': best_level,
            'guard_level_code': best_code,
            'month_months': month_months,
            'recorded_months': prof['recorded_months'],
            'prior_months': prof['prior_months'],
            'total_months': prof['total_months'],
            'total_months_est': prof['total_months_est'],
            'accompany_days': prof['accompany_days'],
            'max_streak_months': prof['max_streak_months'],
            'last_paid_at': u_scope_desc[0]['paid_at'],
            'last_t': u_scope_desc[0]['t'],
            'is_new': is_new,
            'event_count': len(u_scope_desc),
            'records': rec_rows,
        })

    items.sort(key=lambda x: (-x['last_t'], x['guard_level_code'], x['uid']))

    return {
        'month': target_month or 'all',
        'current_month': current_month,
        'months': sorted(months_set, reverse=True),
        'query': q,
        'summary': {
            'total_users': len(items),
            'levels': level_counts,
            'total_months': total_months_sum,
            'new_users': new_users,
            'renew_users': renew_users,
            'total_events': total_events_count,
        },
        'items': items,
    }


def build_guards_csv(events, month='', query=''):
    """生成标准 UTF-8 with BOM CSV 字节流（用于导入舰礼管家与 Excel/WPS 直接打开）。

    固定 6 列：uid,username,guard_level,months,paid_at,month
    导出前严格按 (uid, paid_at, guard_level, months) 去重。
    """
    target_month = '' if (not month or month == 'all') else str(month).strip()
    q = str(query or '').strip()

    # 若有搜索词，先建立 UID -> 最新昵称映射，保证与页面搜索结果一致
    latest_names = {}
    for ev in sorted(events, key=lambda x: x['t']):
        if ev['username']:
            latest_names[ev['uid']] = ev['username']

    seen = set()
    rows = []
    for ev in sorted(events, key=lambda x: (-x['t'], x['uid'], x['guard_level_code'], x['months'])):
        if target_month and ev['month'] != target_month:
            continue
        uname = ev['username'] or latest_names.get(ev['uid'], '')
        if not _matches_query(ev['uid'], latest_names.get(ev['uid'], uname), q):
            continue
        dedup_key = (ev['uid'], ev['paid_at'], ev['guard_level'], ev['months'])
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        rows.append((
            ev['uid'],
            uname,
            ev['guard_level'],
            ev['months'],
            ev['paid_at'],
            ev['month'],
        ))

    buf = io.StringIO(newline='')
    writer = csv.writer(buf, lineterminator='\r\n')
    writer.writerow(CSV_HEADER)
    writer.writerows(rows)
    return buf.getvalue().encode('utf-8-sig')


def csv_filename(month='', now=None):
    """生成下载文件名：guards_YYYY-MM.csv（全部月份为 guards_all.csv）。"""
    m = str(month or '').strip()
    if m == 'all':
        return 'guards_all.csv'
    if MONTH_RE.fullmatch(m):
        return f'guards_{m}.csv'
    now_dt = datetime.datetime.fromtimestamp(now, BJ) if now is not None else datetime.datetime.now(BJ)
    return f"guards_{now_dt.strftime('%Y-%m')}.csv"
