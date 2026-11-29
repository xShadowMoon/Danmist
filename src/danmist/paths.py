"""Centralized runtime path resolution for Danmist's src/ layout."""
import os

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
# Repo / install root: <root>/src/danmist -> <root>
APP_DIR = os.path.dirname(os.path.dirname(SRC_DIR))
DATA_DIR = os.path.join(APP_DIR, 'data')
STATIC_DIR = os.path.join(APP_DIR, 'static')
BLIVEDM_DIR = os.path.join(APP_DIR, 'third_party', 'blivedm')
