"""雾幕自己的软件窗口（2026-11-26 用户：要完整的独立软件，不靠 Edge）。

用 Windows 自带的 WebView2（Win10 / Win11 都有）显示雾幕的页面：窗口、标题栏、任务栏图标都是雾幕自己的，
不会再带上 Edge 的扩展、账号和地址栏。界面还是同一套网页，所以功能一样。

开不起来（没装 WebView2、缺组件）时 show() 返回 False，启动器就照旧用 Edge 的应用窗口。
"""
import json
import os
import shutil
import sys
import threading
import time

import paths

APP = paths.APP_DIR
DATA = os.path.join(APP, 'data')
STATE = os.path.join(DATA, 'window.json')     # 上次关窗口时的大小和位置
POP_PREFS = os.path.join(DATA, 'popouts.json')  # 悬浮小窗的吸附开关、透明度和各自位置
STORE = os.path.join(DATA, 'webview')         # 网页的设置、登录过的号（localStorage）存在这里

POP_SPECS = {
    'dm': ('弹幕', 360, 400),
    'sc': ('SC', 360, 175),
    'gift': ('礼物', 360, 210),
    'giftsc': ('礼物 & SC', 360, 220),
    'users': ('观众', 360, 360),
    'req': ('点歌', 360, 380),
    'enter': ('进房', 360, 220),
    'dock': ('悬浮小窗', 360, 610),
}
POP_ORDER = ('sc', 'gift', 'giftsc', 'dm', 'users', 'req', 'enter')
DEFAULT_POP_GROUP = ('gift', 'dm')
POP_PREFS_VERSION = 3


def available():
    if sys.platform != 'win32':
        return False
    try:
        import webview  # noqa: F401
        return True
    except Exception:
        return False


def icon_path():
    """换过看板娘就用换的图标"""
    try:
        mine = sorted(n for n in os.listdir(os.path.join(DATA, 'mascot')) if n.startswith('mascot-') and n.endswith('.ico'))
        if mine:
            return os.path.join(DATA, 'mascot', mine[-1])
    except OSError:
        pass
    return os.path.join(APP, 'static', 'art', 'icon.ico')


def load_state():
    try:
        with open(STATE, encoding='utf-8') as f:
            s = json.load(f)
        w, h = int(s.get('w', 1400)), int(s.get('h', 900))
        x, y = s.get('x'), s.get('y')
        return {'width': max(900, min(w, 7680)), 'height': max(600, min(h, 4320)),
                'x': int(x) if isinstance(x, int) and -10000 < x < 20000 else None,
                'y': int(y) if isinstance(y, int) and -10000 < y < 20000 else None}
    except (OSError, ValueError, TypeError):
        return {'width': 1400, 'height': 900, 'x': None, 'y': None}


def save_state(win):
    try:
        s = {'w': int(win.width), 'h': int(win.height), 'x': int(win.x), 'y': int(win.y)}
        if s['w'] < 300 or s['h'] < 200:  # 最小化的时候关的：不记
            return
        os.makedirs(DATA, exist_ok=True)
        with open(STATE, 'w', encoding='utf-8') as f:
            json.dump(s, f)
    except Exception:
        pass


def load_pop_prefs(path=None):
    """读取悬浮小窗偏好：是否连锁合体、默认透明度、每个小窗上次的位置尺寸"""
    p = path or POP_PREFS
    out = {'link': True, 'snap': True, 'opacity': 0.92, 'rects': {}}
    try:
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return out
        if isinstance(d.get('link'), bool):
            out['link'] = d['link']
            out['snap'] = d['link']
        elif isinstance(d.get('snap'), bool):
            out['link'] = d['snap']
            out['snap'] = d['snap']
        try:
            out['opacity'] = round(max(0.3, min(1.0, float(d.get('opacity', 0.92)))), 2)
        except (TypeError, ValueError):
            pass
        # v3 起支持连锁合体单窗与更紧凑默认尺寸，旧版尺寸不沿用
        if d.get('v', 1) >= POP_PREFS_VERSION:
            rects = d.get('rects')
            if isinstance(rects, dict):
                for k, r in rects.items():
                    if k not in POP_SPECS or not isinstance(r, dict):
                        continue
                    try:
                        w = max(200, min(int(r['w']), 3840))
                        h = max(120, min(int(r['h']), 2160))
                        x = int(r['x'])
                        y = int(r['y'])
                        if -10000 < x < 20000 and -10000 < y < 20000:
                            out['rects'][k] = {'x': x, 'y': y, 'w': w, 'h': h}
                    except (KeyError, TypeError, ValueError):
                        pass
    except (OSError, ValueError, TypeError):
        pass
    return out


def save_pop_prefs(prefs, path=None):
    try:
        p = path or POP_PREFS
        os.makedirs(os.path.dirname(p), exist_ok=True)
        linked = bool(prefs.get('link', prefs.get('snap', True)))
        with open(p, 'w', encoding='utf-8') as f:
            json.dump({
                'v': POP_PREFS_VERSION,
                'link': linked,
                'snap': linked,
                'opacity': round(max(0.3, min(1.0, float(prefs.get('opacity', 0.92)))), 2),
                'rects': prefs.get('rects') or {},
            }, f, ensure_ascii=False)
    except Exception:
        pass


def get_frame_insets(hwnd, bounds):
    """Win10/Win11 可调整大小窗口的左右底带约 7px 透明缩放阴影边框，用 DWM 拿到真实可见边框缩进 (l, t, r, b)。"""
    if sys.platform != 'win32' or not hwnd:
        return (0, 0, 0, 0)
    try:
        import ctypes
        from ctypes import wintypes
        rc = wintypes.RECT()
        res = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            ctypes.c_void_p(hwnd), 9, ctypes.byref(rc), ctypes.sizeof(rc)  # DWMWA_EXTENDED_FRAME_BOUNDS
        )
        if res != 0:
            return (0, 0, 0, 0)
        bx, by, bw, bh = (int(v) for v in bounds)
        il = max(0, min(24, int(rc.left) - bx))
        it = max(0, min(24, int(rc.top) - by))
        ir = max(0, min(24, (bx + bw) - int(rc.right)))
        ib = max(0, min(24, (by + bh) - int(rc.bottom)))
        return (il, it, ir, ib)
    except Exception:
        return (0, 0, 0, 0)


def are_docked(r1, r2, tol=8):
    """判断两个可见矩形是否已经贴边吸附在一起（上下贴边且横向重叠，或左右贴边且纵向重叠）。"""
    x1, y1, w1, h1 = (int(v) for v in r1)
    x2, y2, w2, h2 = (int(v) for v in r2)
    ov_x = min(x1 + w1, x2 + w2) - max(x1, x2)
    ov_y = min(y1 + h1, y2 + h2) - max(y1, y2)
    touch_v = (abs((y1 + h1) - y2) <= tol or abs((y2 + h2) - y1) <= tol) and ov_x > 20
    touch_h = (abs((x1 + w1) - x2) <= tol or abs((x2 + w2) - x1) <= tol) and ov_y > 20
    return touch_v or touch_h


def find_docked_group(seed_key, rects_by_key, tol=8):
    """从 seed_key 出发找出所有已贴边吸附在一起的小窗（支持 2 个、3 个及以上联动拖动）。"""
    if seed_key not in rects_by_key:
        return set()
    visited = {seed_key}
    queue = [seed_key]
    while queue:
        cur = queue.pop(0)
        rc = rects_by_key[cur]
        for k, rk in rects_by_key.items():
            if k not in visited and are_docked(rc, rk, tol=tol):
                visited.add(k)
                queue.append(k)
    return visited


def snap_group_rects(group_rects, others, work_area=None, threshold=16):
    """计算整组联动小窗拖动结束后的磁吸偏移量 (dx, dy)。"""
    best_dx, best_ax, best_xp = 0, threshold + 1, 2
    best_dy, best_ay, best_yp = 0, threshold + 1, 2

    def try_dx(delta, prio):
        nonlocal best_dx, best_ax, best_xp
        d = abs(delta)
        if d <= threshold and (d < best_ax or (d == best_ax and prio < best_xp)):
            best_dx, best_ax, best_xp = delta, d, prio

    def try_dy(delta, prio):
        nonlocal best_dy, best_ay, best_yp
        d = abs(delta)
        if d <= threshold and (d < best_ay or (d == best_ay and prio < best_yp)):
            best_dy, best_ay, best_yp = delta, d, prio

    for rect in (group_rects or ()):
        x, y, w, h = (int(v) for v in rect)
        L, R, T, B = x, x + w, y, y + h
        for other in (others or ()):
            ox, oy, ow, oh = (int(v) for v in other)
            oL, oR, oT, oB = ox, ox + ow, oy, oy + oh
            if B >= oT - threshold and T <= oB + threshold:
                try_dx(oR - L, 0)
                try_dx(oL - R, 0)
                try_dx(oL - L, 0)
                try_dx(oR - R, 0)
            if R >= oL - threshold and L <= oR + threshold:
                try_dy(oB - T, 0)
                try_dy(oT - B, 0)
                try_dy(oT - T, 0)
                try_dy(oB - B, 0)
        if work_area is not None:
            wx, wy, ww, wh = (int(v) for v in work_area)
            try_dx(wx - L, 1)
            try_dx((wx + ww) - R, 1)
            try_dy(wy - T, 1)
            try_dy((wy + wh) - B, 1)

    return best_dx, best_dy


def snap_rect(rect, others, work_area=None, threshold=16):
    """计算单个小窗的磁吸位置 (new_x, new_y)。"""
    x, y, w, h = (int(v) for v in rect)
    dx, dy = snap_group_rects([(x, y, w, h)], others, work_area=work_area, threshold=threshold)
    return x + dx, y + dy


def stack_pop_rects(kinds, work_area=(0, 0, 1920, 1040), specs=None, bottom_inset=0, margin=24):
    """为一组同宽小窗计算竖向无缝堆叠的初始位置，默认靠屏幕右侧居中排布。"""
    sp = specs or POP_SPECS
    wx, wy, ww, wh = (int(v) for v in work_area)
    valid = [k for k in kinds if k in sp and k != 'dock']
    if not valid:
        return {}
    w = max(sp[k][1] for k in valid)
    hs = [sp[k][2] for k in valid]
    vis_total = sum(hs) - max(0, len(hs) - 1) * int(bottom_inset)
    x = max(wx + 8, wx + ww - w - margin)
    y = max(wy + 16, wy + (wh - vis_total) // 2)
    out = {}
    cur_y = y
    for k, h in zip(valid, hs):
        out[k] = {'x': x, 'y': cur_y, 'w': w, 'h': h}
        cur_y += h - int(bottom_inset)
    return out


def merge_dock_bounds(rects_by_kind, work_area=(0, 0, 1920, 1040)):
    """把分散在屏幕各处的多个独立小窗合为一体：按顺序合进一个窗口，返回 (ordered_kinds, dock_rect)。"""
    wx, wy, ww, wh = (int(v) for v in work_area)
    valid = {k: r for k, r in (rects_by_kind or {}).items() if k in POP_SPECS and k != 'dock'}
    if not valid:
        return list(DEFAULT_POP_GROUP), {'x': max(wx + 8, wx + ww - 360 - 24), 'y': wy + 60, 'w': 360, 'h': 610}
    rank = {k: i for i, k in enumerate(POP_ORDER)}
    ordered = sorted(valid.keys(), key=lambda k: (int(valid[k]['y']), rank.get(k, 99)))
    anchor = valid[ordered[0]]
    w = max(240, min(ww - 16, max(int(r['w']) for r in valid.values())))
    total_h = sum(int(valid[k]['h']) for k in ordered)
    h = max(240, min(wh - 32, total_h))
    x = max(wx, min(wx + ww - w, int(anchor['x'])))
    y = max(wy, min(wy + wh - h, int(anchor['y'])))
    return ordered, {'x': x, 'y': y, 'w': w, 'h': h}


def split_dock_bounds(kinds, dock_rect, work_area=(0, 0, 1920, 1040), bottom_inset=0):
    """把连锁合体的一体窗口拆回多个独立窗口：保持相同宽度，按默认高度比例竖向原地展开。"""
    wx, wy, ww, wh = (int(v) for v in work_area)
    valid = [k for k in (kinds or ()) if k in POP_SPECS and k != 'dock']
    if not valid:
        return {}
    dx = int(dock_rect.get('x', wx + ww - 384))
    dy = int(dock_rect.get('y', wy + 60))
    dw = max(200, int(dock_rect.get('w', 360)))
    dh = max(120 * len(valid), int(dock_rect.get('h', 600)))
    weights = [POP_SPECS[k][2] for k in valid]
    wsum = sum(weights) or 1
    out = {}
    cur_y = max(wy, min(wy + wh - 160, dy))
    used = 0
    for idx, (k, wt) in enumerate(zip(valid, weights)):
        if idx == len(valid) - 1:
            h = max(140, dh - used)
        else:
            h = max(140, round(dh * wt / wsum))
            used += h
        out[k] = {
            'x': max(wx, min(wx + ww - dw, dx)),
            'y': max(wy, min(wy + wh - 120, cur_y)),
            'w': dw,
            'h': h,
        }
        cur_y += h - int(bottom_inset)
    return out


def carry_over_storage():
    """以前用 Edge 窗口时的设置（主题、布局、登录过的号）在 data/desktop-browser 里：第一次换成自己的窗口时搬过来"""
    old = os.path.join(DATA, 'desktop-browser', 'Default', 'Local Storage')
    new = os.path.join(STORE, 'EBWebView', 'Default', 'Local Storage')
    if os.path.isdir(old) and not os.path.exists(new):
        try:
            shutil.copytree(old, new, ignore=shutil.ignore_patterns('LOCK'))
        except OSError:
            pass


def set_app_id():
    """任务栏上单独一组、用雾幕的图标（不跟别的 Python 程序挤在一起）"""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('xShadowMoon.Danmist')
    except Exception:
        pass


SHOW_EVENT = 'Local\\Danmist-Show-{}'  # 再双击一次雾幕时，叫已经开着的那个窗口出来（2026-11-28）


def signal_running(port):
    """已经开着一个雾幕了：叫它把窗口拿出来。叫到了返回 True（这边就不用再开窗口）"""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.OpenEventW.restype = ctypes.c_void_p
        h = k32.OpenEventW(0x0002, False, SHOW_EVENT.format(port))  # EVENT_MODIFY_STATE
        if not h:
            return False
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # 让那边的窗口能跳到最前面
        ok = bool(k32.SetEvent(ctypes.c_void_p(h)))
        k32.CloseHandle(ctypes.c_void_p(h))
        return ok
    except Exception:
        return False


def wait_show_requests(port, on_show):
    """在后台等「再双击了一次雾幕」的信号"""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.CreateEventW.restype = ctypes.c_void_p
        h = k32.CreateEventW(None, False, False, SHOW_EVENT.format(port))
        if not h:
            return
    except Exception:
        return

    def loop():
        while True:
            if k32.WaitForSingleObject(ctypes.c_void_p(h), 0xFFFFFFFF) == 0:
                on_show()
    threading.Thread(target=loop, daemon=True).start()


def log(text):
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(os.path.join(DATA, 'desktop.log'), 'a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + text + '\n')
    except OSError:
        pass


def parse_colorref(hex_color):
    """把 '#RRGGBB' / '#RGB' 转成 Windows COLORREF (0x00BBGGRR)；无效返回 None"""
    s = str(hex_color or '').strip().lstrip('#')
    if len(s) == 3 and all(c in '0123456789abcdefABCDEF' for c in s):
        s = ''.join(c * 2 for c in s)
    if len(s) != 6 or not all(c in '0123456789abcdefABCDEF' for c in s):
        return None
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    return (b << 16) | (g << 8) | r


def hwnd_of(win):
    """从 pywebview 窗口拿 Win32 HWND 整数"""
    try:
        return int(str(win.native.Handle.ToInt64()))
    except Exception:
        return 0


def apply_titlebar_theme(hwnd, dark=True, bg_hex=''):
    """Win10/Win11 原生深色标题栏 + Win11 标题栏底色与主题同步，去掉刺眼白边"""
    if sys.platform != 'win32' or not hwnd:
        return False
    try:
        import ctypes
        dwm = ctypes.windll.dwmapi
        h = ctypes.c_void_p(hwnd)
        val = ctypes.c_int(1 if dark else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE: Win10 20H1+/Win11 用 20，旧版 Win10 1903/1909 用 19
        res = dwm.DwmSetWindowAttribute(h, 20, ctypes.byref(val), ctypes.sizeof(val))
        if res != 0:
            dwm.DwmSetWindowAttribute(h, 19, ctypes.byref(val), ctypes.sizeof(val))
        cref = parse_colorref(bg_hex)
        if cref is not None:
            cval = ctypes.c_uint(cref)
            dwm.DwmSetWindowAttribute(h, 35, ctypes.byref(cval), ctypes.sizeof(cval))  # DWMWA_CAPTION_COLOR (Win11)
        tval = ctypes.c_uint(0x00F3EBE3 if dark else 0x00241A12)
        dwm.DwmSetWindowAttribute(h, 36, ctypes.byref(tval), ctypes.sizeof(tval))      # DWMWA_TEXT_COLOR (Win11)
        return True
    except Exception:
        return False


def set_click_through(hwnd, on):
    """切换窗口鼠标穿透（游戏内悬浮弹幕窗：点下去直接穿透到游戏，不抢焦点）"""
    if sys.platform != 'win32' or not hwnd:
        return False
    try:
        import ctypes
        u32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_LAYERED = 0x00080000
        h = ctypes.c_void_p(hwnd)
        # 64 位 Windows 优先 GetWindowLongPtrW / SetWindowLongPtrW
        get_l = getattr(u32, 'GetWindowLongPtrW', u32.GetWindowLongW)
        set_l = getattr(u32, 'SetWindowLongPtrW', u32.SetWindowLongW)
        get_l.restype = ctypes.c_ssize_t
        ex = int(get_l(h, GWL_EXSTYLE))
        if on:
            ex = ex | WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            ex = ex & ~WS_EX_TRANSPARENT
        set_l(h, GWL_EXSTYLE, ctypes.c_ssize_t(ex))
        # SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
        u32.SetWindowPos(h, ctypes.c_void_p(0), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0004 | 0x0010 | 0x0020)
        return True
    except Exception:
        return False


# 默认全局快捷键：MOD_ALT(0x1) | MOD_CONTROL(0x2) | MOD_SHIFT(0x4) | MOD_WIN(0x8) | MOD_NOREPEAT(0x4000)
DEFAULT_HOTKEYS = {
    'pop_toggle': 'Ctrl+Alt+P',
    'pop_through': 'Ctrl+Alt+T',
    'music_next': 'Ctrl+Alt+N',
    'tts_toggle': 'Ctrl+Alt+M',
}
HOTKEY_META = (
    ('pop_toggle', '悬浮弹幕小窗'),
    ('pop_through', '小窗鼠标穿透（游戏模式）'),
    ('music_next', '点歌姬切下一首'),
    ('tts_toggle', '暂停 / 恢复朗读'),
)
# 保留旧常量名供兼容引用
HOTKEY_SPECS = tuple(
    (i + 1, 0x4003, ord(DEFAULT_HOTKEYS[a][-1]), a, DEFAULT_HOTKEYS[a], desc)
    for i, (a, desc) in enumerate(HOTKEY_META)
)

_MOD_MAP = {'CTRL': ('Ctrl', 0x0002), 'CONTROL': ('Ctrl', 0x0002), 'ALT': ('Alt', 0x0001),
            'SHIFT': ('Shift', 0x0004), 'WIN': ('Win', 0x0008), 'META': ('Win', 0x0008)}
_SPECIAL_VK = {
    'SPACE': ('Space', 0x20), 'TAB': ('Tab', 0x09), 'ENTER': ('Enter', 0x0D), 'BACKSPACE': ('Backspace', 0x08),
    'INSERT': ('Insert', 0x2D), 'DELETE': ('Delete', 0x2E), 'HOME': ('Home', 0x24), 'END': ('End', 0x23),
    'PAGEUP': ('PageUp', 0x21), 'PAGEDOWN': ('PageDown', 0x22),
    'UP': ('Up', 0x26), 'DOWN': ('Down', 0x28), 'LEFT': ('Left', 0x25), 'RIGHT': ('Right', 0x27),
    'ARROWUP': ('Up', 0x26), 'ARROWDOWN': ('Down', 0x28), 'ARROWLEFT': ('Left', 0x25), 'ARROWRIGHT': ('Right', 0x27),
    '`': ('`', 0xC0), '-': ('-', 0xBD), '=': ('=', 0xBB), '[': ('[', 0xDB), ']': (']', 0xDD),
    '\\': ('\\', 0xDC), ';': (';', 0xBA), "'": ("'", 0xDE), ',': (',', 0xBC), '.': ('.', 0xBE), '/': ('/', 0xBF),
}


def parse_hotkey(combo):
    """解析快捷键字符串（如 'Ctrl+Alt+P' / 'F9' / ''），返回 (mod_mask, vk, normalized) 或 None（关闭）。"""
    s = str(combo or '').strip()
    if not s:
        return None
    parts = [p.strip() for p in s.split('+') if p.strip()]
    if not parts:
        return None
    mods = []
    mod_mask = 0x4000  # MOD_NOREPEAT
    key_part = parts[-1]
    for p in parts[:-1]:
        hit = _MOD_MAP.get(p.upper())
        if not hit:
            raise ValueError(f'不支持的修饰键：{p}')
        name, bit = hit
        if name not in mods:
            mods.append(name)
            mod_mask |= bit
    ku = key_part.upper()
    if ku in _MOD_MAP:
        raise ValueError('快捷键缺少主键（不能只有 Ctrl/Alt/Shift）')
    vk = 0
    norm_key = ''
    if len(ku) == 1 and ('A' <= ku <= 'Z' or '0' <= ku <= '9'):
        vk, norm_key = ord(ku), ku
    elif ku.startswith('F') and ku[1:].isdigit() and 1 <= int(ku[1:]) <= 12:
        vk, norm_key = 0x6F + int(ku[1:]), ku
    elif ku in _SPECIAL_VK:
        norm_key, vk = _SPECIAL_VK[ku]
    else:
        raise ValueError(f'不支持的按键：{key_part}')
    # 非 F1~F12 至少要带一个修饰键，避免全局劫持普通字母/数字打字
    if not mods and not (0x70 <= vk <= 0x7B):
        raise ValueError('普通按键必须配合 Ctrl / Alt / Shift 使用（F1~F12 可单设）')
    order = ('Ctrl', 'Alt', 'Shift', 'Win')
    mods_sorted = [m for m in order if m in mods]
    normalized = '+'.join(mods_sorted + [norm_key])
    return mod_mask, vk, normalized


def clean_hotkeys(raw):
    """校验并规范化 4 项快捷键配置字典；禁止不同操作绑定同一个按键。"""
    if not isinstance(raw, dict):
        raise ValueError('快捷键配置格式不对')
    out = dict(DEFAULT_HOTKEYS)
    for action in DEFAULT_HOTKEYS:
        if action in raw:
            parsed = parse_hotkey(raw[action])
            out[action] = parsed[2] if parsed else ''
    seen = {}
    for action, val in out.items():
        if not val:
            continue
        if val in seen:
            raise ValueError(f'快捷键 {val} 不能重复绑定到多个操作')
        seen[val] = action
    return out


def load_hotkeys(config_path=None):
    path = config_path or os.path.join(APP, 'config.json')
    try:
        with open(path, encoding='utf-8-sig') as f:
            cfg = json.load(f)
        if isinstance(cfg, dict) and isinstance(cfg.get('hotkeys'), dict):
            return clean_hotkeys(cfg['hotkeys'])
    except (OSError, ValueError, TypeError):
        pass
    return dict(DEFAULT_HOTKEYS)


def save_hotkeys(bindings, config_path=None):
    cleaned = clean_hotkeys(bindings)
    path = config_path or os.path.join(APP, 'config.json')
    try:
        with open(path, encoding='utf-8-sig') as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            cfg = {}
    except (OSError, ValueError):
        cfg = {}
    cfg['hotkeys'] = cleaned
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cleaned


class GlobalHotkeys:
    """Windows 原生全局快捷键（RegisterHotKey）：支持在设置中自定义并即时热重载，无需重启软件。"""

    def __init__(self, on_action, bindings=None):
        self.on_action = on_action
        self.bindings = clean_hotkeys(bindings) if isinstance(bindings, dict) else dict(DEFAULT_HOTKEYS)
        self.tid = 0
        self.active = []
        self.failed = []
        self._thread = None
        self._ready = threading.Event()
        self._lock = threading.Lock()

    def start(self):
        if sys.platform != 'win32':
            return
        with self._lock:
            self._ready.clear()
            self.active = []
            self.failed = []
            self._thread = threading.Thread(target=self._run, args=(dict(self.bindings),), daemon=True)
            self._thread.start()
        self._ready.wait(1.5)

    def stop(self):
        if sys.platform != 'win32':
            return
        t = None
        with self._lock:
            tid, t = self.tid, self._thread
            self.tid = 0
            self._thread = None
        if tid:
            try:
                import ctypes
                ctypes.windll.user32.PostThreadMessageW(tid, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(1.5)

    def reload(self, new_bindings):
        self.bindings = clean_hotkeys(new_bindings)
        self.stop()
        self.start()
        return list(self.failed)

    def _run(self, bindings):
        try:
            import ctypes
            from ctypes import wintypes
            u32 = ctypes.windll.user32
            self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
            id_map = {}
            for idx, (action, desc) in enumerate(HOTKEY_META, 1):
                combo = bindings.get(action, '')
                parsed = parse_hotkey(combo) if combo else None
                if not parsed:
                    continue
                mod, vk, label = parsed
                if u32.RegisterHotKey(None, idx, mod, vk):
                    id_map[idx] = action
                    self.active.append({'action': action, 'keys': label, 'desc': desc})
                else:
                    self.failed.append(action)
            self._ready.set()
            if not id_map:
                self.tid = 0
                return
            msg = wintypes.MSG()
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312:  # WM_HOTKEY
                    act = id_map.get(int(msg.wParam))
                    if act:
                        try:
                            self.on_action(act)
                        except Exception:
                            pass
            for hid in id_map:
                try:
                    u32.UnregisterHotKey(None, hid)
                except Exception:
                    pass
        except Exception as e:
            self._ready.set()
            log(f'全局快捷键未启用：{e}')


def _configure_webview_settings(core):
    """去掉 WebView2 的浏览器味：禁缩放、禁左右滑动翻页、禁左下角网址状态栏、禁 F5/Ctrl+P 等浏览器快捷键"""
    s = core.Settings
    for k in ('IsZoomControlEnabled', 'IsPinchZoomEnabled', 'IsSwipeNavigationEnabled',
              'IsStatusBarEnabled', 'AreBrowserAcceleratorKeysEnabled'):
        try:
            setattr(s, k, False)
        except Exception:
            pass


def show(url, title="雾幕", port=None, hidden=False, status=None, close_mode=None, remember_close=None):
    """开窗口，一直到窗口关掉（退出雾幕）才返回。返回 True = 窗口正常开过；False = 开不起来（启动器换 Edge）
    2026-11-28：右下角托盘图标；关窗口缩到托盘（close_mode() 返回 'quit' 时直接退出）；hidden=True 开机自启时只放在托盘里；
    2026-11-29 路线 A：深色原生标题栏（主题联动）、主窗口置顶、游戏内透明鼠标穿透悬浮弹幕窗、全局热键、去除浏览器状态栏与快捷键。"""
    try:
        import webview
    except Exception:
        return False
    set_app_id()
    carry_over_storage()
    st = load_state()
    pop_prefs = load_pop_prefs()
    shown = threading.Event()
    box = {
        'tray': None, 'hooked': False, 'topmost': False,
        'dark': True, 'bg': '#0c131d',
        'pops': {}, 'pop_through': {}, 'pop_opacity': {}, 'pop_hooked': set(),
        'default_pop_opacity': pop_prefs['opacity'],
        'pop_link': pop_prefs['link'],
        'pop_snap': pop_prefs['link'],
        'dock_panels': [],
        'hotkeys': None,
    }
    # 点歌姬由雾幕自己出声（2026-11-26 用户：主播也要听到）：不用先点一下页面也能放
    os.environ.setdefault('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', '--autoplay-policy=no-user-gesture-required')
    try:
        webview.settings['ALLOW_DOWNLOADS'] = True                  # 导出诊断信息、导出设置这些要能下载
        webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True   # GitHub、B 站这些链接用平时的浏览器开
    except Exception:
        pass
    base = url.split('?')[0]

    def _ui(target, fn):
        try:
            from System import Action
            target.native.BeginInvoke(Action(fn))
        except Exception:
            try:
                fn()
            except Exception:
                pass

    def _eval(target, code):
        if target is None:
            return
        threading.Thread(target=lambda: _safe(lambda: target.evaluate_js(code)), daemon=True).start()

    def _safe(fn):
        try:
            return fn()
        except Exception:
            return None

    def _pops_alive():
        live_wins = set(webview.windows)
        alive = {}
        for k, p in list(box['pops'].items()):
            if p is not None and p in live_wins:
                alive[k] = p
            else:
                box['pops'].pop(k, None)
                box['pop_through'].pop(k, None)
                box['pop_opacity'].pop(k, None)
                box['pop_hooked'].discard(k)
                if k == 'dock':
                    box['dock_panels'] = []
        return alive

    def _active_kinds(alive):
        kinds = set()
        for k in alive:
            if k == 'dock':
                kinds.update(box['dock_panels'])
            else:
                kinds.add(k)
        return sorted(kinds)

    def _desktop_state_dict():
        hk = box['hotkeys']
        alive = _pops_alive()
        def_op = round(float(box['default_pop_opacity']), 2)
        return {
            'topmost': bool(box['topmost']),
            'pop_open': bool(alive),
            'pop_kinds': _active_kinds(alive),
            'pop_through': any(box['pop_through'].get(k) for k in alive),
            'pop_through_map': {k: bool(box['pop_through'].get(k)) for k in alive},
            'pop_opacity': def_op,
            'pop_opacity_map': {k: round(float(box['pop_opacity'].get(k, def_op)), 2) for k in alive},
            'pop_link': bool(box['pop_link']),
            'pop_snap': bool(box['pop_link']),
            'dock_panels': list(box['dock_panels']) if 'dock' in alive else [],
            'hotkeys': dict(hk.bindings) if hk is not None else load_hotkeys(),
            'hotkey_failed': list(hk.failed) if hk is not None else [],
        }

    def _push_desktop_state():
        payload = json.dumps(_desktop_state_dict())
        code = f'window.onDesktopState && window.onDesktopState({payload})'
        _eval(win, code)
        for p in _pops_alive().values():
            _eval(p, code)

    last_group = list(DEFAULT_POP_GROUP)
    link_lock = threading.Lock()

    def _vis_rect_and_insets(p):
        f = p.native
        b = (int(f.Left), int(f.Top), int(f.Width), int(f.Height))
        il, it, ir, ib = get_frame_insets(hwnd_of(p), b)
        vis = (b[0] + il, b[1] + it, max(1, b[2] - il - ir), max(1, b[3] - it - ib))
        return vis, (il, it, ir, ib)

    def _remember_pop_rect(kind, f, save=True):
        try:
            from System.Windows.Forms import FormWindowState
            if box['pop_through'].get(kind) or f.WindowState != FormWindowState.Normal:
                return
            w, h, x, y = int(f.Width), int(f.Height), int(f.Left), int(f.Top)
            if w >= 200 and h >= 120 and -10000 < x < 20000 and -10000 < y < 20000:
                pop_prefs['rects'][kind] = {'x': x, 'y': y, 'w': w, 'h': h}
                if save:
                    save_pop_prefs(pop_prefs)
        except Exception:
            pass

    def _on_pop_resize_end(kind, p):
        try:
            from System.Windows.Forms import FormWindowState
            f = p.native
            if f.WindowState == FormWindowState.Maximized:
                f.WindowState = FormWindowState.Normal
            if f.WindowState != FormWindowState.Normal:
                return
            _remember_pop_rect(kind, f, save=True)
        except Exception:
            pass

    def _on_pop_size_changed(kind, p):
        """兜底防止小窗被系统拖顶一键全屏 / 最大化"""
        try:
            from System.Windows.Forms import FormWindowState
            f = p.native
            if f.WindowState == FormWindowState.Maximized:
                f.WindowState = FormWindowState.Normal
        except Exception:
            pass

    def _apply_pop_mode(kind, p, through):
        box['pop_through'][kind] = bool(through)
        op = max(0.3, min(1.0, float(box['pop_opacity'].get(kind, box['default_pop_opacity']))))

        def do():
            try:
                from System.Windows.Forms import FormBorderStyle
                f = p.native
                if through:
                    _remember_pop_rect(kind, f)
                f.TopMost = True
                f.MaximizeBox = False
                f.FormBorderStyle = getattr(FormBorderStyle, 'None') if through else FormBorderStyle.Sizable
                f.ShowInTaskbar = not through
                f.Opacity = op
                set_click_through(hwnd_of(p), through)
                if not through:
                    apply_titlebar_theme(hwnd_of(p), box['dark'], box['bg'])
            except Exception as ex:
                log(f'切换小窗穿透出错：{ex}')
        _ui(p, do)

    def _hook_pop(kind, p):
        def do_init():
            try:
                import clr  # noqa: F401
                from System.Drawing import Icon
                f = p.native
                f.Icon = Icon(icon_path())
                f.TopMost = True
                f.MaximizeBox = False  # 禁止拖到屏幕最顶部触发 Windows 全屏最大化
                f.Opacity = max(0.3, min(1.0, float(box['pop_opacity'].get(kind, box['default_pop_opacity']))))
                apply_titlebar_theme(hwnd_of(p), box['dark'], box['bg'])
                if kind not in box['pop_hooked']:
                    box['pop_hooked'].add(kind)
                    f.ResizeEnd += lambda s, e, _k=kind, _p=p: _on_pop_resize_end(_k, _p)
                    f.SizeChanged += lambda s, e, _k=kind, _p=p: _on_pop_size_changed(_k, _p)
            except Exception:
                pass
            try:
                core = p.native.browser.webview.CoreWebView2
                if core is not None:
                    _configure_webview_settings(core)
            except Exception:
                pass
        _ui(p, do_init)

    def _primary_work_area():
        try:
            from System.Windows.Forms import Screen
            r = Screen.PrimaryScreen.WorkingArea
            return (int(r.Left), int(r.Top), int(r.Width), int(r.Height))
        except Exception:
            return (0, 0, 1920, 1040)

    def _clean_panel_list(kinds):
        out = []
        for k in (kinds or ()):
            if k in POP_SPECS and k != 'dock' and k not in out:
                out.append(k)
        return out or list(DEFAULT_POP_GROUP)

    def _dock_title(panels):
        names = [POP_SPECS[k][0] for k in panels if k in POP_SPECS]
        return ' · '.join(names) if names else '悬浮小窗'

    def _open_dock_window(panels, preset=None):
        seq = _clean_panel_list(panels)
        last_group[:] = seq
        alive = _pops_alive()
        p = alive.get('dock')
        box['dock_panels'] = list(seq)
        if p is not None:
            ttl = _dock_title(seq)
            _ui(p, lambda: (setattr(p.native, 'Text', ttl), p.native.Show(), p.native.Activate()))
            _eval(p, f'window.onDockPanels && window.onDockPanels({json.dumps(seq)})')
            _push_desktop_state()
            return True
        saved = preset or pop_prefs['rects'].get('dock')
        if saved:
            w, h, x, y = saved['w'], saved['h'], saved['x'], saved['y']
        else:
            wa = _primary_work_area()
            w = 360
            h = max(240, min(wa[3] - 48, sum(POP_SPECS[k][2] for k in seq)))
            x = max(wa[0] + 8, wa[0] + wa[2] - w - 24)
            y = max(wa[1] + 24, wa[1] + (wa[3] - h) // 2)
        q = ','.join(seq)
        p = webview.create_window(
            _dock_title(seq), base + f'?pop=dock&panels={q}&app=1',
            width=w, height=h, x=x, y=y, min_size=(200, 160),
            on_top=True, background_color=box['bg'], text_select=True, js_api=api,
        )
        box['pops']['dock'] = p
        box['pop_through']['dock'] = False
        box['pop_opacity']['dock'] = box['default_pop_opacity']
        try:
            p.events.loaded += lambda _p=p: (_hook_pop('dock', _p), _push_desktop_state())
            p.events.closing += lambda _p=p: _ui(_p, lambda: _remember_pop_rect('dock', _p.native))
            def _on_closed():
                if box['pops'].get('dock') is p:
                    box['pops'].pop('dock', None)
                    box['pop_through'].pop('dock', None)
                    box['pop_opacity'].pop('dock', None)
                    box['pop_hooked'].discard('dock')
                    box['dock_panels'] = []
                    _push_desktop_state()
            p.events.closed += _on_closed
        except Exception:
            pass
        _push_desktop_state()
        return True

    def _open_single_pop(kind='dm', preset=None):
        k = kind if (kind in POP_SPECS and kind != 'dock') else 'dm'
        alive = _pops_alive()
        p = alive.get(k)
        if p is not None:
            _ui(p, lambda: (p.native.Show(), p.native.Activate()))
            return True
        ttl, def_w, def_h = POP_SPECS[k]
        saved = preset or pop_prefs['rects'].get(k)
        w = saved['w'] if saved else def_w
        h = saved['h'] if saved else def_h
        x = saved['x'] if saved else None
        y = saved['y'] if saved else None
        if x is None and alive:
            try:
                ref_p = next(iter(alive.values()))
                rf = ref_p.native
                w = max(200, int(rf.Width))
                vis, ins = _vis_rect_and_insets(ref_p)
                wa = _primary_work_area()
                below_y = vis[1] + vis[3] - ins[1]
                if below_y + h <= wa[1] + wa[3]:
                    x = int(rf.Left)
                    y = below_y
                else:
                    x = vis[0] + vis[2] - ins[0]
                    y = int(rf.Top)
            except Exception:
                x, y = None, None
        kw = {'width': w, 'height': h, 'min_size': (200, 120),
              'on_top': True, 'background_color': box['bg'], 'text_select': True, 'js_api': api}
        if x is not None and y is not None:
            kw['x'] = x
            kw['y'] = y
        p = webview.create_window(ttl, base + f'?pop={k}&app=1', **kw)
        box['pops'][k] = p
        box['pop_through'][k] = False
        box['pop_opacity'][k] = box['default_pop_opacity']
        try:
            p.events.loaded += lambda _k=k, _p=p: (_hook_pop(_k, _p), _push_desktop_state())
            p.events.closing += lambda _k=k, _p=p: _ui(_p, lambda: _remember_pop_rect(_k, _p.native))
            def _on_closed(_k=k, _p=p):
                if box['pops'].get(_k) is _p:
                    box['pops'].pop(_k, None)
                    box['pop_through'].pop(_k, None)
                    box['pop_opacity'].pop(_k, None)
                    box['pop_hooked'].discard(_k)
                    _push_desktop_state()
            p.events.closed += _on_closed
        except Exception:
            pass
        _push_desktop_state()
        return True

    def _open_pop_group(kinds=None):
        seq = _clean_panel_list(kinds)
        last_group[:] = seq
        if box['pop_link']:
            # 连锁开启：如果已有零散独立窗，一并合进同一个连锁窗口
            alive = _pops_alive()
            extras = [k for k in alive if k != 'dock' and k not in seq]
            if extras:
                _close_all_pops(save=True)
            return _open_dock_window(seq + extras)
        alive = _pops_alive()
        if 'dock' in alive:
            _close_all_pops(save=True)
            alive = {}
        missing = [k for k in seq if k not in alive]
        if not missing:
            for k in seq:
                pk = alive.get(k)
                if pk is not None:
                    _ui(pk, lambda _p=pk: (_p.native.Show(), _p.native.Activate()))
            return True
        unsaved = [k for k in missing if k not in pop_prefs['rects']]
        presets = {}
        if unsaved and len(unsaved) == len(seq):
            wa = _primary_work_area()
            presets = stack_pop_rects(seq, work_area=wa, bottom_inset=7 if sys.platform == 'win32' else 0)
        for k in seq:
            _open_single_pop(k, preset=presets.get(k))
        return True

    def _close_all_pops(save=True):
        alive = _pops_alive()
        for k, p in list(alive.items()):
            if save:
                try:
                    _remember_pop_rect(k, p.native, save=False)
                except Exception:
                    pass
            try:
                p.destroy()
            except Exception:
                pass
        if save:
            save_pop_prefs(pop_prefs)
        box['pops'].clear()
        box['pop_through'].clear()
        box['pop_opacity'].clear()
        box['pop_hooked'].clear()
        box['dock_panels'] = []

    def _toggle_pop_group():
        alive = _pops_alive()
        if alive:
            _close_all_pops(save=True)
            _push_desktop_state()
            return False
        return _open_pop_group(last_group)

    def _apply_link_transition(on):
        with link_lock:
            alive = _pops_alive()
            if not alive:
                _push_desktop_state()
                return
            wa = _primary_work_area()
            if on:
                # 连锁 ON：不管分散在哪里，把全部独立小窗吸到一起合为一个整体窗口
                if 'dock' in alive and len(alive) == 1:
                    _push_desktop_state()
                    return
                rects = {}
                for k, p in alive.items():
                    if k == 'dock':
                        continue
                    try:
                        f = p.native
                        rects[k] = {'x': int(f.Left), 'y': int(f.Top), 'w': int(f.Width), 'h': int(f.Height)}
                    except Exception:
                        _, dw, dh = POP_SPECS[k]
                        rects[k] = {'x': wa[0] + wa[2] - dw - 24, 'y': wa[1] + 60, 'w': dw, 'h': dh}
                ordered, dock_rect = merge_dock_bounds(rects, work_area=wa)
                # 如果已经存在 dock 且又新开了独立窗，一并合入
                if 'dock' in alive:
                    for dk in box['dock_panels']:
                        if dk not in ordered:
                            ordered.insert(0, dk)
                _close_all_pops(save=True)
                pop_prefs['rects']['dock'] = dock_rect
                save_pop_prefs(pop_prefs)
                _open_dock_window(ordered, preset=dock_rect)
            else:
                # 连锁 OFF：把一体窗口拆成多个独立窗口
                dp = alive.get('dock')
                if dp is None:
                    _push_desktop_state()
                    return
                panels = list(box['dock_panels']) or list(DEFAULT_POP_GROUP)
                try:
                    f = dp.native
                    dock_rect = {'x': int(f.Left), 'y': int(f.Top), 'w': int(f.Width), 'h': int(f.Height)}
                except Exception:
                    dock_rect = pop_prefs['rects'].get('dock') or {'x': wa[0] + wa[2] - 384, 'y': wa[1] + 60, 'w': 360, 'h': 600}
                _close_all_pops(save=True)
                split = split_dock_bounds(panels, dock_rect, work_area=wa, bottom_inset=7 if sys.platform == 'win32' else 0)
                for k in panels:
                    r = split.get(k)
                    if r:
                        pop_prefs['rects'][k] = r
                    _open_single_pop(k, preset=r)
                save_pop_prefs(pop_prefs)

    def _set_pop_link(on):
        nxt = bool(on)
        box['pop_link'] = nxt
        box['pop_snap'] = nxt
        pop_prefs['link'] = nxt
        pop_prefs['snap'] = nxt
        save_pop_prefs(pop_prefs)
        # 异步执行拆/合窗口，让调用方的 WebView JS Promise 先正常返回，不会自杀卡死
        threading.Timer(0.05, lambda: _apply_link_transition(nxt)).start()
        return nxt

    def _toggle_pop_through(kind=''):
        alive = _pops_alive()
        if not alive:
            _open_pop_group(last_group)
            t = box['tray']
            if t is not None:
                t.ui(lambda: t.balloon('已打开悬浮小窗', '再按一次 Ctrl+Alt+T 开启游戏鼠标穿透', 4))
            return False
        if kind and kind in alive:
            nxt = not box['pop_through'].get(kind, False)
            _apply_pop_mode(kind, alive[kind], nxt)
            _push_desktop_state()
            return nxt
        nxt = not any(box['pop_through'].get(k, False) for k in alive)
        for k, p in alive.items():
            _apply_pop_mode(k, p, nxt)
        _push_desktop_state()
        t = box['tray']
        if t is not None:
            t.ui(lambda: t.balloon(
                '悬浮小窗：已开启鼠标穿透' if nxt else '悬浮小窗：已解除鼠标穿透',
                '现在鼠标可直接点穿打游戏，按 Ctrl+Alt+T 恢复拖动' if nxt else '现在可以拖动位置和调整大小',
                3,
            ))
        return nxt

    class Api:
        """页面里能叫的（window.pywebview.api.xxx）"""

        def popout(self, kind='dm'):
            """悬浮小窗：连锁开启时合进一体窗口，关闭时单独开独立小窗"""
            k = kind if (kind in POP_SPECS and kind != 'dock') else 'dm'
            if box['pop_link']:
                alive = _pops_alive()
                if 'dock' in alive:
                    cur = list(box['dock_panels'])
                    if k not in cur:
                        rank = {x: i for i, x in enumerate(POP_ORDER)}
                        cur = sorted(cur + [k], key=lambda x: rank.get(x, 99))
                    return _open_dock_window(cur)
                return _open_dock_window([k])
            return _open_single_pop(k)

        def popout_group(self, kinds=None):
            """打开悬浮小窗组合（默认礼物含SC + 弹幕；连锁开启时合为一体，关闭时分成多个窗口）"""
            return _open_pop_group(kinds)

        def set_dock_panels(self, panels):
            seq = _clean_panel_list(panels)
            if 'dock' in _pops_alive():
                return _open_dock_window(seq)
            return False

        def remove_dock_panel(self, kind):
            alive = _pops_alive()
            p = alive.get('dock')
            if p is None:
                return False
            cur = [k for k in box['dock_panels'] if k != kind]
            if not cur:
                threading.Timer(0.05, lambda: (_close_all_pops(save=True), _push_desktop_state())).start()
                return True
            return _open_dock_window(cur)

        def close_popout(self, kind='dm'):
            alive = _pops_alive()
            p = alive.get(kind)
            if p is None:
                return False
            try:
                p.destroy()
            except Exception:
                pass
            return True

        def set_theme(self, dark=True, bg_hex=''):
            box['dark'] = bool(dark)
            if bg_hex:
                box['bg'] = str(bg_hex)
            _ui(win, lambda: apply_titlebar_theme(hwnd_of(win), box['dark'], box['bg']))
            for k, p in _pops_alive().items():
                if not box['pop_through'].get(k):
                    _ui(p, lambda _p=p: apply_titlebar_theme(hwnd_of(_p), box['dark'], box['bg']))
            return True

        def set_topmost(self, on):
            box['topmost'] = bool(on)
            _ui(win, lambda: setattr(win.native, 'TopMost', box['topmost']))
            _push_desktop_state()
            return box['topmost']

        def set_pop_opacity(self, val, kind=''):
            try:
                op = max(0.3, min(1.0, float(val)))
            except (TypeError, ValueError):
                op = 0.92
            box['default_pop_opacity'] = op
            pop_prefs['opacity'] = round(op, 2)
            save_pop_prefs(pop_prefs)
            alive = _pops_alive()
            targets = [(kind, alive[kind])] if kind and kind in alive else list(alive.items())
            for k, p in targets:
                box['pop_opacity'][k] = op
                _ui(p, lambda _p=p, _op=op: setattr(_p.native, 'Opacity', _op))
            _push_desktop_state()
            return round(op, 2)

        def set_pop_through(self, on, kind=''):
            alive = _pops_alive()
            if not alive:
                return False
            targets = [(kind, alive[kind])] if kind and kind in alive else list(alive.items())
            for k, p in targets:
                _apply_pop_mode(k, p, bool(on))
            _push_desktop_state()
            return bool(on)

        def toggle_pop_through(self, kind=''):
            return _toggle_pop_through(kind or '')

        def set_pop_link(self, on):
            return _set_pop_link(on)

        def toggle_pop_link(self):
            return _set_pop_link(not box['pop_link'])

        def set_pop_snap(self, on):
            return _set_pop_link(on)

        def get_desktop_state(self):
            return _desktop_state_dict()

        def set_hotkeys(self, bindings):
            try:
                saved = save_hotkeys(bindings)
            except (ValueError, OSError) as e:
                return {'ok': False, 'msg': str(e)}
            failed = []
            if box['hotkeys'] is not None:
                failed = box['hotkeys'].reload(saved)
            if box['tray'] is not None:
                box['tray'].update_hotkeys(saved)
            _push_desktop_state()
            return {'ok': True, 'hotkeys': saved, 'failed': failed}

        def reset_hotkeys(self):
            return self.set_hotkeys(dict(DEFAULT_HOTKEYS))

    api = Api()
    win = webview.create_window(title, url, width=st['width'], height=st['height'], x=st['x'], y=st['y'],
                                min_size=(900, 600), background_color='#0c131d', text_select=True, hidden=hidden, js_api=api)

    def handle_hotkey(action):
        if action == 'pop_toggle':
            _toggle_pop_group()
        elif action == 'pop_through':
            _toggle_pop_through()
        elif action in ('music_next', 'tts_toggle'):
            _eval(win, f'window.desktopHotkey && window.desktopHotkey({json.dumps(action)})')
            t = box['tray']
            if t is not None:
                label = '已切下一首歌' if action == 'music_next' else '已切换弹幕朗读'
                t.ui(lambda: t.balloon('雾幕快捷键', label, 2))

    def tray_ok():
        return box['tray'] is not None and box['tray'].ni is not None

    def on_form_closing(sender, e):
        """点 ✕：默认弹窗问「缩到托盘 / 退出雾幕」，勾了「不再提醒」就按记下的来（关机、注销时照常关）"""
        try:
            from System.Windows.Forms import CloseReason
            t = box['tray']
            if not tray_ok() or t.quitting or e.CloseReason != CloseReason.UserClosing:
                return
            mode = close_mode() if close_mode else 'ask'
            if mode not in ('tray', 'quit'):
                import tray
                mode, remember = tray.ask_close(sender)
                if not mode:  # 取消：窗口留着
                    e.Cancel = True
                    return
                if remember and remember_close:
                    remember_close(mode)
            if mode == 'quit':
                t.quitting = True
                t.remove()
                try:
                    for w in list(webview.windows):
                        if w is not win:
                            w.destroy()
                except Exception:
                    pass
                return
            e.Cancel = True
            save_state(win)
            sender.Hide()
        except Exception as ex:
            log(f'缩到托盘出错：{ex}')

    def before_show(window=None):
        try:  # 窗口和任务栏的图标 + 原生深色标题栏
            import clr  # noqa: F401
            from System.Drawing import Icon
            win.native.Icon = Icon(icon_path())
            apply_titlebar_theme(hwnd_of(win), box['dark'], box['bg'])
        except Exception:
            pass
        try:
            import tray
            hk_cur = box['hotkeys'].bindings if box['hotkeys'] is not None else load_hotkeys()
            t = tray.Tray(win, title, icon_path(), actions={
                'pop_toggle': lambda: _open_pop_group(last_group),
                'pop_through': _toggle_pop_through,
                'music_next': lambda: handle_hotkey('music_next'),
                'tts_toggle': lambda: handle_hotkey('tts_toggle'),
            }, hotkeys=hk_cur)
            t.build()
            box['tray'] = t
            win.native.FormClosing += on_form_closing
        except Exception as ex:
            log(f'托盘图标没做起来：{ex}')

    def on_download(sender, args):
        """下载（导出诊断信息、导出设置）：保存窗口是 pywebview 弹的，这里把 Edge 自己的下载面板藏掉，存好了在雾幕里说一声"""
        try:
            if args.Cancel:
                return
            args.Handled = True
            op, path = args.DownloadOperation, str(args.ResultFilePath)

            def changed(s, e):
                try:
                    state = str(op.State)
                    if state == 'Completed':
                        code = f"typeof note === 'function' && note({json.dumps('已保存：' + path)}, true)"
                    elif state == 'Interrupted':
                        code = "typeof note === 'function' && note('没保存成功，换个文件夹再试', false)"
                    else:
                        return
                    threading.Thread(target=lambda: win.evaluate_js(code), daemon=True).start()
                except Exception:
                    pass
            op.StateChanged += changed
        except Exception as ex:
            log(f'下载处理出错：{ex}')

    def hook_webview():
        if box['hooked']:
            return
        core = win.native.browser.webview.CoreWebView2
        if core is None:
            return
        box['hooked'] = True
        _configure_webview_settings(core)
        core.DownloadStarting += on_download

    def loaded():
        shown.set()
        try:
            from System import Action
            win.native.BeginInvoke(Action(lambda: (apply_titlebar_theme(hwnd_of(win), box['dark'], box['bg']), hook_webview())))
        except Exception as ex:
            log(f'窗口设置没改上：{ex}')

    def closing():
        save_state(win)

    def bring_up():
        t = box['tray']
        if t is not None:
            t.ui(t.open)

    def watch_status():
        while status:
            try:
                time.sleep(5)
                t = box['tray']
                if t is not None and t.ni is not None:
                    t.update_status(status())
            except Exception:
                pass

    try:
        win.events.before_show += before_show
    except Exception:
        pass
    win.events.loaded += loaded
    win.events.closing += closing
    if port:
        wait_show_requests(port, bring_up)
    if status:
        threading.Thread(target=watch_status, daemon=True).start()
    hk = GlobalHotkeys(handle_hotkey, load_hotkeys())
    box['hotkeys'] = hk
    hk.start()
    try:
        webview.start(gui='edgechromium', private_mode=False, storage_path=STORE, debug=False)
    except Exception:
        return False
    finally:
        hk.stop()
        if box['tray'] is not None:
            box['tray'].remove()
    return shown.is_set() or hidden
