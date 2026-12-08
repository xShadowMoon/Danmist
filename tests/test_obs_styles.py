"""OBS 弹幕样式与自由拼装设置页的一致性回归测试。"""
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OBS_HTML = os.path.join(ROOT, 'static', 'obs.html')
SETUP_HTML = os.path.join(ROOT, 'static', 'obs-setup.html')
ICONS_JS = os.path.join(ROOT, 'static', 'app', 'icons.js')

ALL_STYLES = ['breeze', 'cream', 'memo', 'minimal', 'bubble', 'ticket', 'moon', 'rime', 'clip', 'luna', 'custom']
CLEAN_STYLES = ['breeze', 'cream', 'memo', 'minimal', 'custom']
CUSTOM_PARAMS = [
    'card_mode', 'border_style', 'accent_pos', 'name_style',
    'av_pos', 'pad', 'cshadow', 'name_scale', 'colon', 'guard_tint',
]
UNIVERSAL_COLOR_PARAMS = ['theme_color', 'card_bg', 'border_color', 'light', 'bg', 'radius', 'width', 'layout']


class ObsStylesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(OBS_HTML, encoding='utf-8') as f:
            cls.obs = f.read()
        with open(SETUP_HTML, encoding='utf-8') as f:
            cls.setup = f.read()
        with open(ICONS_JS, encoding='utf-8') as f:
            cls.icons = f.read()

    def test_obs_registers_all_styles_and_scenes(self):
        for s in CLEAN_STYLES:
            self.assertIn(f"'{s}'", self.obs)
            self.assertIn(f'.xw-{s}', self.obs)
        for zh, key in [('晨雾', 'breeze'), ('奶泡', 'cream'), ('便签', 'memo'), ('简行', 'minimal'), ('自定义', 'custom')]:
            self.assertIn(f"{zh}: '{key}'", self.obs)

    def test_obs_supports_universal_and_custom_params(self):
        for k in UNIVERSAL_COLOR_PARAMS + CUSTOM_PARAMS:
            self.assertIn(f"'{k}'", self.obs, f'obs.html 缺少参数 {k}')
            self.assertIn(f"k: '{k}'", self.setup, f'obs-setup.html 缺少字段 {k}')

    def test_bubble_ticket_respect_user_text_shadow(self):
        self.assertNotIn('.xw-bubble .txt, .xw-ticket .txt, .xw-ticket .dm .name { text-shadow: none !important; }', self.obs)
        self.assertIn('body:not(.ts).xw-bubble .txt', self.obs)

    def test_clean_styles_do_not_shadow_theme_color_or_squash_guard_bar(self):
        for s in CLEAN_STYLES:
            self.assertIn(f'body:not(.has-th).xw-{s}', self.obs, f'{s} 不能直接覆写 body 上的 --th-rgb')
            self.assertNotRegex(self.obs, rf'^\.xw-{s}\s*\{{\s*--th-rgb:', f'{s} 会遮挡 :root 的 --th-rgb')
        self.assertIn('right: auto; top: 18%; bottom: 18%; width: 3.5px; height: auto;', self.obs)
        self.assertIn('right: auto; top: 16%; bottom: 16%; width: 3.5px; height: auto;', self.obs)
        self.assertIn('if (!saved._v2)', self.setup)

    def test_setup_looks_na_and_recipes_cover_all_styles(self):
        for s in ALL_STYLES:
            self.assertRegex(self.setup, rf'\b{s}:\s*\[', f'LOOKS 缺少 {s}')
            self.assertRegex(self.setup, rf'\b{s}:\s*\[[^\]]*\]', f'NA 缺少 {s}')
        for s in ALL_STYLES:
            if s == 'custom':
                continue
            self.assertRegex(self.setup, rf'\b{s}:\s*\{{', f'CUSTOM_RECIPES 缺少 {s}')
        self.assertIn('xw-obs-my-styles', self.setup)
        self.assertIn('forkcustom', self.setup)

    def test_inline_scripts_valid_js(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node not installed')
        script = r'''
const fs = require("fs");
for (const file of process.argv.slice(1)) {
  const html = fs.readFileSync(file, "utf8");
  for (const [, code] of html.matchAll(/<script(?:\s+[^>]*)?>([\s\S]*?)<\/script>/g)) {
    if (code.trim()) new Function(code);
  }
}
'''
        res = subprocess.run([node, '-e', script, OBS_HTML, SETUP_HTML], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == '__main__':
    unittest.main()
