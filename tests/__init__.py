"""Bootstrap src/danmist and third_party/blivedm on sys.path for unittest discovery."""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(_ROOT, 'src', 'danmist'), os.path.join(_ROOT, 'third_party', 'blivedm'), _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
