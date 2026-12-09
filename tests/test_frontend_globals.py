"""网页的脚本（static/app/*.js）是几个普通 <script> 共用一套全局名字：
两个文件顶层声明了同一个 const / let / class，后加载的那个文件整个跑不起来（2026-11-28：isAnchor 撞名，songs.js 没加载，
页面卡在「连接中…」）。这里把顶层声明的名字都找出来，不许重名。"""
import os
import re
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static', 'app')
DECL = re.compile(r'^(?:const|let|class|function\*?|async function)\s+([A-Za-z_$][\w$]*)', re.M)
DESTRUCT = re.compile(r'^(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=.*?,\s*([A-Za-z_$][\w$]*)\s*=', re.M)


def _extract_top_level_decls(src):
    names = []
    for line in src.splitlines():
        if not line or line[0].isspace():
            continue
        m = DECL.match(line)
        if not m:
            continue
        if line.startswith(('const ', 'let ')):
            # Walk top-level comma-separated declarators outside (), [], {}, quotes
            rest = line[line.index(' ') + 1:]
            depth = 0
            in_str = None
            esc_ch = False
            start = 0
            parts = []
            for idx, ch in enumerate(rest):
                if in_str:
                    if esc_ch:
                        esc_ch = False
                    elif ch == '\\':
                        esc_ch = True
                    elif ch == in_str:
                        in_str = None
                elif ch in ('"', "'", '`'):
                    in_str = ch
                elif ch in '([{':
                    depth += 1
                elif ch in ')]}':
                    depth = max(0, depth - 1)
                elif ch == ',' and depth == 0:
                    parts.append(rest[start:idx])
                    start = idx + 1
                elif ch == ';' and depth == 0:
                    parts.append(rest[start:idx])
                    start = len(rest)
                    break
                elif ch == '/' and idx + 1 < len(rest) and rest[idx + 1] == '/' and depth == 0:
                    parts.append(rest[start:idx])
                    start = len(rest)
                    break
            if start < len(rest):
                parts.append(rest[start:])
            for part in parts:
                pm = re.match(r'\s*([A-Za-z_$][\w$]*)', part)
                if pm:
                    names.append(pm.group(1))
        else:
            names.append(m.group(1))
    return names


class FrontendGlobalsTests(unittest.TestCase):
    def test_no_duplicate_top_level_names(self):
        seen = {}
        dups = []
        for name in sorted(os.listdir(APP)):
            if not name.endswith('.js'):
                continue
            with open(os.path.join(APP, name), encoding='utf-8') as f:
                src = f.read()
            raw_names = _extract_top_level_decls(src)
            local_seen = set()
            for n in raw_names:
                if n in local_seen:
                    dups.append(f'{n}：在 {name} 里重复声明了')
                elif n in seen:
                    dups.append(f'{n}：{seen[n]} 和 {name}')
                local_seen.add(n)
                seen.setdefault(n, name)
        self.assertEqual(dups, [], '这些顶层名字重复声明了：' + '；'.join(dups))


if __name__ == '__main__':
    unittest.main()
