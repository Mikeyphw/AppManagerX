# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify both independently selectable feature trees in actual disposable Git stores."""
import hashlib
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tools import appmanagerx_patches as patches
from tools import appmanagerx_sync as sync
from tools import appmanagerx_ui_guard as guard

ROOT = Path(__file__).resolve().parents[1]
JAVA = 'app/src/main/java/io/github/muntashirakon/AppManager/'
RES = 'app/src/main/res/'
FEATURE = 'material-you'
INSTALLER = 'optional-apk-cleanup'


class MaterialYouPatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix='amx-material-you-')
        cls.addClassCleanup(tmp.cleanup)
        cls.repo = Path(tmp.name) / 'fixture'
        cls.repo.mkdir()
        sync.git(cls.repo, 'init', '--template=', '--object-format=sha1')
        sync.git(cls.repo, 'config', 'user.name', 'Fixture')
        sync.git(cls.repo, 'config', 'user.email', 'fixture@example.invalid')
        raw = (ROOT / patches.CATALOG).read_bytes()
        cls.features = patches.load_catalog(raw)
        cls.feature = next(f for f in cls.features if f['id'] == FEATURE)
        first = {}
        for f in cls.features:
            for patch in f['patches']:
                data = (ROOT / patch['file']).read_bytes()
                if hashlib.sha256(data).hexdigest() != patch['sha256']:
                    raise AssertionError('Payload digest mismatch')
                cls.write(patch['file'], data)
                for path, change in patch['changes'].items():
                    first.setdefault(path, change['before'])
        for path, pin in first.items():
            if guard.worktree_entry(ROOT, path) != pin:
                raise AssertionError('First preimage drift: ' + path)
            if pin is not None:
                cls.write(path, (ROOT / path).read_bytes())
        cls.write(patches.CATALOG, raw)
        cls.write('unrelated.txt', b'preserved\n')
        sync.git(cls.repo, 'add', '-A')
        sync.git(cls.repo, 'commit', '-qm', 'exact committed feature fixtures')
        cls.base = sync.commit(cls.repo, 'HEAD')
        cls.store = Path(tmp.name) / 'isolated.git'
        sync.git(cls.repo, 'clone', '--bare', '--no-hardlinks', str(cls.repo), str(cls.store))
        cls.result = patches.apply_in_store(cls.store, cls.base, cls.base)
        cls.entries = guard.entries(cls.store, cls.result['candidate_tree'], sync.git)

    @classmethod
    def write(cls, path, data):
        target = cls.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    @classmethod
    def text(cls, path):
        return sync.git(cls.store, 'cat-file', 'blob', cls.entries[path]['blob']).stdout.decode()

    def test_default_four_ordered_stages_and_independent_cleanup(self):
        self.assertTrue(self.feature['default'])
        self.assertEqual(len(self.feature['patches']), 4)
        self.assertEqual(self.result['selected_features'], [INSTALLER, FEATURE])
        self.assertEqual(len(self.result['patches']), 5)
        for previous, following in zip(self.result['patches'], self.result['patches'][1:]):
            self.assertEqual(previous['after_tree'], following['before_tree'])
        self.assertEqual(patches.apply_in_store(self.store, self.base, self.base, [FEATURE, INSTALLER])['candidate_tree'],
                         self.result['candidate_tree'])
        installer = patches.apply_in_store(self.store, self.base, self.base, [INSTALLER])
        material = patches.apply_in_store(self.store, self.base, self.base, [FEATURE])
        before = guard.entries(self.store, installer['candidate_tree'], sync.git)
        after = guard.entries(self.store, material['candidate_tree'], sync.git)
        for path in set(sync.paths(self.store, self.result['base_tree'], installer['candidate_tree'])):
            self.assertEqual(before[path], self.entries[path])
        for path in set(sync.paths(self.store, self.result['base_tree'], material['candidate_tree'])):
            self.assertEqual(after[path], self.entries[path])
        self.assertEqual(patches.review(self.repo, self.base, self.base, 'none')['candidate_tree'], self.result['base_tree'])
        self.assertEqual(self.text('unrelated.txt'), 'preserved\n')

    def test_resource_bridge_and_styles(self):
        colors = ET.fromstring(self.text(RES + 'values/amx_ux08_colors.xml'))
        names = {node.attrib['name'] for node in colors}
        self.assertEqual(len(names), len(colors))
        bridge = self.text(JAVA + 'utils/appearance/MaterialYouResources.java')
        self.assertEqual(names, set(re.findall(r'R\.color\.(amx_ux08_\w+)', bridge)))
        theme = ET.fromstring(self.text(RES + 'values/amx_app_theme.xml'))
        for name in ('Light', 'Dark', 'Black'):
            style = next(el for el in theme if el.attrib.get('name') == 'AppTheme.AmxMaterial.' + name)
            roles = {item.attrib['name']: item.text for item in style}
            for role in ('colorPrimary', 'colorSecondary', 'colorTertiary', 'colorSurface', 'colorError'):
                self.assertIn(roles[role].split('/')[-1], names)
            self.assertEqual(len({roles['colorPrimary'], roles['colorSecondary'], roles['colorTertiary']}), 3)
        components = ET.fromstring(self.text(RES + 'values/amx_ux08_components.xml'))
        for suffix in ('Light', 'Dark', 'Black'):
            overlay = next(el for el in components if el.attrib.get('name') == 'ThemeOverlay.AppManager.Ux08.Dialog.' + suffix)
            self.assertEqual(next(el.text for el in overlay if el.attrib.get('name') == 'forkDialogBorderDrawable'), '@null')
        self.assertIn('MaterialYouResources.apply(map, palette)', self.text(JAVA + 'utils/ForkPalette.java'))
        self.assertIn('return ForkDialog.builder(context)', self.text(JAVA + 'utils/UIUtils.java'))

    def test_preferences_and_status_indicators(self):
        source = self.text(JAVA + 'utils/appearance/MaterialAppearance.java')
        self.assertIn('"dynamic", "dynamic", "green", "blue", "neutral"', source)
        self.assertIn('"minimal", "minimal", "standard", "original"', source)
        self.assertIn('if (useOriginal(context)) return 2;', source)
        self.assertIn('Build.VERSION_CODES.S', source)
        self.assertIn('MaterialYouColors.readable(dynamic)', source)
        settings = ET.fromstring(self.text(RES + 'xml/preferences_appearance.xml'))
        app = '{http://schemas.android.com/apk/res-auto}'
        for key in ('amx_ux08_scheme', 'amx_ux08_borders'):
            node = next(el for el in settings.iter() if el.attrib.get(app + 'key') == key)
            self.assertEqual(node.attrib[app + 'persistent'], 'false')
        self.assertIn('PRIVILEGE_ALARM_FG', self.text(JAVA + 'main/MainActivity.java'))
        self.assertIn('return frozen ? dormant : surface;', self.text(JAVA + 'main/CompactRowPalette.java'))

    def test_audited_decorative_routes_and_input_defaults(self):
        for path, token in {
            'details/AppDetailsComponentsFragment.java': 'MaterialBorders.frameColor',
            'details/AppDetailsPermissionsFragment.java': 'MaterialBorders.frameColor',
            'details/AppDetailsOtherFragment.java': 'MaterialBorders.frameColor',
            'details/AppDetailsSnoopingFragment.java': 'MaterialBorders.frameColor',
            'details/info/AppInfoFragment.java': 'MaterialBorders.frameColor',
            'details/FolderTabBar.java': 'tab.setSelected(active)',
            'main/ProfileFilterPicker.java': 'palette.onErrorContainer',
            'main/MainSeparatorDecoration.java': 'borderMode == 0 ? 0',
            'processreaper/MonitorSeparatorDecoration.java': 'borderMode == 0 ? 0',
            'screens/ScreenAdapter.java': 'card.setCardBackgroundColor(palette.selected)',
            'scanner/vt/VtReportActivity.java': 'MaterialBorders.tonalFill',
            'settings/ModeOfOpsPreference.java': 'MaterialBorders.tonalFill',
        }.items():
            self.assertIn(token, self.text(JAVA + path), path)
        components = ET.fromstring(self.text(RES + 'values/amx_ux08_components.xml'))
        for style in ('Widget.AppTheme.TextInputLayout', 'Widget.AppTheme.TextInputLayout.ExposedDropdownMenu'):
            node = next(el for el in components if el.attrib.get('name') == style)
            self.assertIn('?attr/amxUx08InputMode', [item.text for item in node])
        for qualifier in ('values', 'values-night', 'values-v23', 'values-v27', 'values-v29'):
            defaults = ET.fromstring(self.text(RES + qualifier + '/amx_ux08_input_defaults.xml'))
            self.assertEqual(next(el.text for el in defaults.iter('item') if el.attrib.get('name') == 'amxUx08InputMode'), 'outline')
        self.assertIn('MaterialAppearance.invalidatePalette()', self.text(JAVA + 'utils/appearance/AppearanceUtils.java'))
        self.assertIn('--staged "$RUNNER_TEMP/amx-patched"', (ROOT / '.github/workflows/tests.yml').read_text())

    def test_dialog_and_menu_routes_preserve_legacy_and_opt_out(self):
        dialog = self.text(JAVA + 'utils/ForkDialog.java')
        policy = dialog.split('static MaterialPalette materialSurfacePalette(', 1)[1].split('public static MaterialAlertDialogBuilder builder(', 1)[0]
        self.assertIn('if (!DialogAppearance.isEnabled(context)) return null;', policy)
        self.assertIn('io.github.muntashirakon.ui.R.attr.amxDialogLightTheme', policy)
        self.assertIn('theme.resourceId != R.style.ThemeOverlay_AppManager_Ux08_Dialog_Light', policy)
        self.assertIn('MaterialPalette palette = materialSurfacePalette(context);', dialog)
        menu = self.text(JAVA + 'utils/MenuPills.java').split('public static int popupTheme(', 1)[1]
        self.assertLess(menu.index('DialogAppearance.isEnabled(context)'), menu.index('ForkDialog.materialSurfacePalette(context)'))
        legacy = next(el for el in ET.fromstring(self.text(RES + 'values/styles.xml'))
                      if el.attrib.get('name') == 'ThemeOverlay.AppTheme.MaterialAlertDialog.YellowOnBlack')
        self.assertEqual(next(el.text for el in legacy if el.attrib.get('name') == 'amxMaterialSurface'), 'false')
        test = 'app/src/test/java/io/github/muntashirakon/AppManager/main/MaterialDialogsMenusTest.java'
        before = (ROOT / test).read_text()
        after = self.text(test)
        original = before.split('public void appearanceIsOptOutAndDoesNotChangeOtherSkinPreferences()', 1)[1].split('    @Test', 1)[0]
        self.assertIn(original, after)
        self.assertIn('ux08DialogAndMenuRoutingRequiresActualHostAndOptIn', after)
        self.assertIn('UiUtils.applyForkDialogBorder(dialog);', self.text(JAVA + 'utils/UIUtils.java'))

    def test_preimage_and_payload_tampering_refuse(self):
        with tempfile.TemporaryDirectory(prefix='amx-material-drift-') as tmp:
            target = Path(tmp)
            sync.git(self.repo, 'clone', '--no-hardlinks', str(self.repo), str(target))
            path = target / JAVA / 'utils/appearance/MaterialPalette.java'
            path.write_bytes(path.read_bytes() + b'\n// upstream changed\n')
            sync.git(target, 'add', '-A')
            sync.git(target, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'drift')
            commit = sync.commit(target, 'HEAD')
            with self.assertRaisesRegex(patches.PatchRefused, 'before image drift'):
                patches.review(target, commit, commit)
            payload = target / self.feature['patches'][0]['file']
            payload.write_bytes(payload.read_bytes() + b'\n')
            sync.git(target, 'add', '-A')
            sync.git(target, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'tamper')
            commit = sync.commit(target, 'HEAD')
            with self.assertRaisesRegex(patches.PatchRefused, 'Patch digest mismatch'):
                patches.review(target, commit, commit, [INSTALLER])
            self.assertEqual(sync.git(target, 'status', '--porcelain').stdout, b'')
