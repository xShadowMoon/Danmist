"""Centralized runtime path resolution for Danmist's src/ layout."""
import contextlib
import os
import subprocess
import tempfile

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
# Repo / install root: <root>/src/danmist -> <root>
APP_DIR = os.path.dirname(os.path.dirname(SRC_DIR))
DATA_DIR = os.path.join(APP_DIR, 'data')
STATIC_DIR = os.path.join(APP_DIR, 'static')
BLIVEDM_DIR = os.path.join(APP_DIR, 'third_party', 'blivedm')


@contextlib.contextmanager
def devnull_sink(mode='ab'):
    """返回可传给 subprocess / asyncio.create_subprocess_exec 的空设备目标：
    正常系统直接返回 subprocess.DEVNULL；若 Windows 的 Null.sys 停用或损坏（打开 'nul' 报 FileNotFoundError），
    自动回退到系统临时目录下的占位文件，并在子进程启动后安全关闭父进程句柄。"""
    try:
        fd = os.open(os.devnull, os.O_RDWR)
    except OSError:
        is_read = 'r' in mode
        path = os.path.join(tempfile.gettempdir(), 'danmist-null-in.tmp' if is_read else 'danmist-null-out.tmp')
        if is_read and not os.path.exists(path):
            try:
                open(path, 'ab').close()
            except OSError:
                pass
        elif not is_read:
            try:
                if os.path.exists(path) and os.path.getsize(path) > 1024 * 1024:
                    open(path, 'wb').close()
            except OSError:
                pass
        f = open(path, mode)
        try:
            yield f
        finally:
            try:
                f.close()
            except OSError:
                pass
        return
    os.close(fd)
    yield subprocess.DEVNULL
