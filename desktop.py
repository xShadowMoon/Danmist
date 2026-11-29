"""Thin root entrypoint forwarding to src/danmist/desktop.py.

Keeps `Danmist.exe`, `start.bat`, desktop shortcuts, and in-app upgrades from v0.9.17 working seamlessly.
"""
import os
import runpy
import sys

_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src', 'danmist')
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

if __name__ == '__main__':
    runpy.run_path(os.path.join(_SRC, 'desktop.py'), run_name='__main__')
else:
    import importlib.util
    _spec = importlib.util.spec_from_file_location(__name__, os.path.join(_SRC, 'desktop.py'))
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules[__name__] = _mod
    _spec.loader.exec_module(_mod)
