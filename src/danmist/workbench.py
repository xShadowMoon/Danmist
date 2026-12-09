"""歌曲资料。与直播间数据分开保存，清零本场不会清空曲库。"""
from urllib.parse import urlsplit


def trusted_origin(origin, host, public_url, port):
    """浏览器来源只接受配置的站点或本机端口；不信任任意 Host 的同源声明。"""
    try:
        u = urlsplit(origin)
        public = urlsplit(public_url)
        allowed = {f'http://127.0.0.1:{port}', f'http://localhost:{port}', f'http://[::1]:{port}'}
        if public.scheme in ('http', 'https') and public.netloc:
            allowed.add(f'{public.scheme}://{public.netloc}'.lower())
        normalized = f'{u.scheme}://{u.netloc}'.lower()
        hosts = {urlsplit(x).netloc for x in allowed}
        return bool(origin and not u.path and not u.query and not u.fragment and
                    normalized in allowed and host.lower() in hosts)
    except (ValueError, AttributeError):
        return False


def clean_song(row):
    if not isinstance(row, dict):
        raise ValueError('每首歌需要包含歌名')
    name = str(row.get('name', '')).strip()[:80]
    if not name:
        raise ValueError('请填写歌名')
    tags = row.get('tags', [])
    if isinstance(tags, str):
        tags = tags.replace('，', ',').split(',')
    if not isinstance(tags, list):
        raise ValueError('标签请用逗号分隔')
    link = str(row.get('backing', '')).strip()[:1500]
    if link and urlsplit(link).scheme not in ('https', 'http'):
        raise ValueError('伴奏链接请填写 http 或 https 地址')
    level = str(row.get('level', '待整理'))
    if level not in ('待整理', '练习中', '熟悉', '拿手'):
        raise ValueError('请选择有效的熟练度')
    out = {'name': name, 'artist': str(row.get('artist', '')).strip()[:80],
            'tags': list(dict.fromkeys(str(t).strip()[:24] for t in tags if str(t).strip()))[:12],
            'level': level, 'key': str(row.get('key', '')).strip()[:24], 'backing': link,
            'available': row.get('available', True) is not False,
            'note': str(row.get('note', '')).strip()[:1000]}
    # 歌词 / 谱子链接：只有填了这一项才更新，导入表格没有这一列时不会把已填的歌词清掉
    if 'lyrics' in row:
        out['lyrics'] = str(row.get('lyrics') or '').strip()[:8000]
    return out
