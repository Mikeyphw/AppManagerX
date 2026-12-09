# SPDX-License-Identifier: GPL-3.0-or-later
"""Exact approved SVG source, native vector generation and crash regression contract."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / 'app/src/main/res'
BRAND = ROOT / 'app/branding'
A = '{http://schemas.android.com/apk/res/android}'


class BrandingTests(unittest.TestCase):
    def test_approved_svg_source_and_native_vector_generation(self):
        expected = json.loads((BRAND / 'source-sha256.json').read_text())
        for name, digest in expected.items():
            data = (BRAND / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
            self.assertNotIn(b'<image', data)
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            subprocess.run([sys.executable, '-B', str(BRAND / 'generate.py'), '--res', str(dest)], check=True)
            generated = list(dest.rglob('*.xml'))
            self.assertEqual(len(generated), 8)
            for path in generated:
                self.assertEqual(path.read_bytes(), (RES / path.relative_to(dest)).read_bytes())
                ET.parse(path)

    def test_android_routes_and_monochrome_status(self):
        for name in ('ic_launcher', 'ic_launcher_round'):
            adaptive = ET.parse(RES / f'mipmap-anydpi-v26/{name}.xml').getroot()
            self.assertEqual(adaptive.find('foreground').get(A+'drawable'), '@drawable/ic_launcher_foreground')
            self.assertEqual(adaptive.find('monochrome').get(A+'drawable'), '@drawable/ic_amx_launcher_monochrome')
        status = ET.parse(RES / 'drawable-anydpi-v24/ic_default_notification.xml').getroot()
        self.assertEqual(status.get(A+'viewportWidth'), '24')
        self.assertEqual(status.get(A+'viewportHeight'), '24')
        for path in status.iter('path'):
            self.assertIn(path.get(A+'fillColor'), ('#FFFFFF', '#00000000'))
            self.assertIn(path.get(A+'strokeColor'), (None, '#FFFFFF'))
        self.assertTrue((RES / 'drawable-nodpi/ic_amx_splash_artwork.png').is_file())
        for directory in ('mdpi', 'hdpi', 'xhdpi', 'xxhdpi', 'xxxhdpi'):
            for name in ('ic_launcher', 'ic_launcher_round'):
                self.assertTrue((RES / f'mipmap-{directory}/{name}.png').is_file())
        for directory in ('mdpi', 'hdpi', 'xhdpi', 'xxhdpi'):
            self.assertTrue((RES / f'drawable-{directory}/ic_default_notification.png').is_file())

    def test_splash_retains_runtime_content_and_identity(self):
        layout = ET.parse(RES / 'layout/activity_authentication.xml').getroot()
        ids = {e.get(A+'id') for e in layout.iter()}
        self.assertTrue({'@+id/icon', '@+id/state_name', '@+id/version'} <= ids)
        self.assertIn('@drawable/ic_amx_splash_artwork', (RES/'layout/activity_authentication.xml').read_text())
        self.assertIn('resValue "string", "app_name", "App Manager"', (ROOT/'app/build.gradle').read_text())
        self.assertIn("applicationId 'io.github.muntashirakon.AppManager'", (ROOT/'app/build.gradle').read_text())
        self.assertIn('974d5841ac52a3a65b0c6ee544c88dd029ecf58a6350765f2afc8284ae2ac33a',
                      (ROOT/'tools/appmanagerx_signing.py').read_text())

    def test_selection_color_lookup_handles_inline_and_selector_values(self):
        source = (ROOT/'libcore/ui/src/main/java/io/github/muntashirakon/multiselection/MultiSelectionActionsView.java').read_text()
        block = source.split('public ColorStateList createDefaultColorStateList(int baseColorThemeAttr)', 1)[1].split('private MaterialShapeDrawable', 1)[0]
        self.assertIn('obtainStyledAttributes', block)
        self.assertIn('colors.getColorStateList(0)', block)
        self.assertIn('colors.getColorStateList(1)', block)
        self.assertNotIn('value.resourceId', block)
        self.assertIn('colors.recycle()', block)
        self.assertIn('baseColor.getColorForState(DISABLED_STATE_SET, defaultColor)', block)
