# SPDX-License-Identifier: GPL-3.0-or-later
"""P04: verify the actual installer patch in disposable real Git stores.

These are SDK-free source and patch-contract tests, not Android acceptance.
The fixture deliberately reads worktree bytes: Devtool validates the staged
payload before committing, and hosted CI may use a shallow checkout.
"""
import hashlib
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tools import appmanagerx_patches as patches
from tools import appmanagerx_sync as sync
from tools import appmanagerx_ui_guard as guard

ROOT = Path(__file__).resolve().parents[1]
JAVA = 'app/src/main/java/io/github/muntashirakon/AppManager/'
INSTALL = JAVA + 'apk/installer/'
TEST = 'app/src/test/java/io/github/muntashirakon/AppManager/apk/installer/'
LAYOUT = 'app/src/main/res/layout/dialog_installer.xml'
STRINGS = 'app/src/main/res/values/strings.xml'
SETTINGS = 'app/src/main/res/xml/preferences_installer.xml'
PAYLOAD = 'patches/optional-apk-cleanup/0001-installer-cleanup.patch'
NATIVE = 'app/src/main/cpp/io_github_muntashirakon_compat_system_OsCompat.cpp'
FEATURE = 'optional-apk-cleanup'
EXPECTED = {NATIVE, JAVA + 'apk/CachedApkSource.java', JAVA + 'fm/FmProvider.java',
            JAVA + 'settings/Prefs.java', JAVA + 'utils/AppPref.java', LAYOUT, STRINGS, SETTINGS,
            TEST + 'InstallerOptionsTest.java', TEST + 'OriginalApkDeletionTest.java'} | {
                INSTALL + name + '.java' for name in ('ApkQueueItem', 'InstallerDialogHelper',
                    'InstallerOptions', 'OriginalApkDeletion', 'PackageInstallerActivity',
                    'PackageInstallerService', 'PackageInstallerViewModel')}
ANDROID = '{http://schemas.android.com/apk/res/android}'
APP = '{http://schemas.android.com/apk/res-auto}'


class InstallerPatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix='amx-installer-patch-')
        cls.addClassCleanup(tmp.cleanup)
        cls.repo = Path(tmp.name) / 'fixture'
        cls.repo.mkdir()
        cls.catalog = (ROOT / patches.CATALOG).read_bytes()
        features = patches.load_catalog(cls.catalog)
        selected = [f for f in features if f['id'] == FEATURE]
        if len(selected) != 1 or len(selected[0]['patches']) != 1:
            raise AssertionError('Expected the reviewed installer feature and atomic payload')
        cls.feature = selected[0]
        cls.patch = cls.feature['patches'][0]
        if set(cls.patch['changes']) != EXPECTED or cls.patch['file'] != PAYLOAD:
            raise AssertionError('Installer patch inventory drift')
        sync.git(cls.repo, 'init', '--template=', '--object-format=sha1')
        sync.git(cls.repo, 'config', 'user.name', 'Fixture')
        sync.git(cls.repo, 'config', 'user.email', 'fixture@example.invalid')
        for path, change in cls.patch['changes'].items():
            pin = guard.worktree_entry(ROOT, path)
            if pin != change['before']:
                raise AssertionError(f'Unpatched source pin drift: {path}')
            if pin is not None:
                target = cls.repo / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / path).read_bytes())
        for path in (patches.CATALOG, PAYLOAD):
            target = cls.repo / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / path).read_bytes() if path != patches.CATALOG else
                               json.dumps({'schema': 'appmanagerx.patch-catalog.v1', 'features': selected}).encode())
        (cls.repo / 'unrelated.txt').write_text('preserve\n')
        sync.git(cls.repo, 'add', '-A')
        sync.git(cls.repo, 'commit', '-qm', 'actual unpatched fixture')
        cls.base = sync.commit(cls.repo, 'HEAD')
        cls.store = Path(tmp.name) / 'isolated.git'
        sync.git(cls.repo, 'clone', '--bare', '--no-hardlinks', str(cls.repo), str(cls.store))
        cls.result = patches.apply_in_store(cls.store, cls.base, cls.base)
        cls.entries = guard.entries(cls.store, cls.result['candidate_tree'], sync.git)

    @classmethod
    def text(cls, path):
        return sync.git(cls.store, 'cat-file', 'blob', cls.entries[path]['blob']).stdout.decode('utf-8')

    def test_exact_reviewed_inventory_and_payload(self):
        self.assertEqual(len(EXPECTED), 17)
        self.assertTrue(self.feature['default'])
        self.assertEqual(hashlib.sha256((ROOT / PAYLOAD).read_bytes()).hexdigest(), self.patch['sha256'])
        self.assertEqual(set(sync.paths(self.store, self.result['base_tree'], self.result['candidate_tree'])), EXPECTED)
        for path, change in self.patch['changes'].items():
            self.assertEqual(guard.pin_entry(self.entries[path]), change['after'])
        self.assertEqual(self.text('unrelated.txt'), 'preserve\n')

    def test_default_and_explicit_select_same_tree(self):
        explicit = patches.apply_in_store(self.store, self.base, self.base, [FEATURE])
        self.assertEqual(explicit['candidate_tree'], self.result['candidate_tree'])
        self.assertEqual(explicit['selected_features'], [FEATURE])
        self.assertFalse(explicit['merge_authorized'])

    def test_unpatched_variant_is_exact_base(self):
        result = patches.review(self.repo, self.base, self.base, 'none')
        self.assertEqual(result['status'], 'UNPATCHED')
        self.assertEqual(result['candidate_tree'], sync.tree(self.repo, self.base))
        self.assertFalse((self.repo / INSTALL / 'OriginalApkDeletion.java').exists())
        self.assertEqual(sync.git(self.repo, 'status', '--porcelain').stdout, b'')
        self.assertEqual(guard.check_worktree(ROOT), [])

    def test_changed_preimage_refused(self):
        with tempfile.TemporaryDirectory(prefix='amx-installer-drift-') as tmp:
            repo = Path(tmp)
            sync.git(self.repo, 'clone', '--no-hardlinks', str(self.repo), str(repo))
            path = repo / INSTALL / 'InstallerOptions.java'
            path.write_bytes(path.read_bytes() + b'\n// upstream edit\n')
            sync.git(repo, 'add', '-A')
            sync.git(repo, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                     'commit', '-qm', 'upstream drift')
            changed = sync.commit(repo, 'HEAD')
            with self.assertRaisesRegex(patches.PatchRefused, 'before image drift'):
                patches.review(repo, changed, changed)
            self.assertEqual(sync.git(repo, 'status', '--porcelain').stdout, b'')

    def test_material_dialog_preserves_frame_and_hero(self):
        original = (ROOT / LAYOUT).read_text()
        original_root = ET.fromstring(original)
        patched = ET.fromstring(self.text(LAYOUT))
        self.assertEqual(patched[0].tag, 'FrameLayout')
        # Whitespace formatting is intentionally different, element semantics are unchanged.
        self.assertEqual([(el.tag, el.attrib) for el in original_root],
                         [(el.tag, el.attrib) for el in patched[0]])
        switch = patched[1]
        self.assertEqual(switch.tag, 'com.google.android.material.materialswitch.MaterialSwitch')
        self.assertEqual(switch.attrib['style'], '@style/Widget.AppTheme.MaterialSwitch')
        self.assertEqual(switch.attrib[ANDROID + 'visibility'], 'gone')
        dialog = self.text(INSTALL + 'InstallerDialogHelper.java')
        original_dialog = (ROOT / INSTALL / 'InstallerDialogHelper.java').read_text()
        start, end = '    private void showHero(', '    public void initProgress('
        self.assertEqual(dialog.split(start)[1].split(end)[0], original_dialog.split(start)[1].split(end)[0])
        self.assertIn('hideDeletionOption();', dialog.split('public void showInstallProgressDialog(')[1])
        self.assertIn('hideDeletionOption();', dialog.split('public void showInstallFinishedDialog(')[1])

    def test_runtime_default_and_serialization_contract(self):
        pref = self.text(JAVA + 'utils/AppPref.java')
        block = pref.split('case PREF_INSTALLER_DELETE_APK_AFTER_INSTALL_BOOL:')[1].split('return false;')[0]
        self.assertIn('case PREF_INSTALLER_DISABLE_VERIFICATION_BOOL:', block)
        self.assertIn('return false;', pref.split('case PREF_INSTALLER_DELETE_APK_AFTER_INSTALL_BOOL:')[1])
        opts = self.text(INSTALL + 'InstallerOptions.java')
        self.assertIn('mDeleteApkAfterInstall = Prefs.Installer.deleteApkAfterInstall();', opts)
        self.assertIn('mDeleteApkAfterInstall = options.mDeleteApkAfterInstall;', opts)
        self.assertIn('mDeleteApkAfterInstall = ParcelCompat.readBoolean(in);', opts)
        self.assertIn('mDeleteApkAfterInstall = jsonObject.optBoolean(', opts)
        settings = ET.fromstring(self.text(SETTINGS))
        self.assertEqual(len([el for el in settings.iter() if el.get(APP + 'key') == 'installer_delete_apk_after_install']), 1)
        strings = ET.fromstring(self.text(STRINGS))
        original = ET.fromstring((ROOT / STRINGS).read_text())
        before = {el.get('name'): ET.tostring(el).strip() for el in original if el.get('name')}
        after = {el.get('name'): ET.tostring(el).strip() for el in strings if el.get('name')}
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertEqual(set(after) - set(before), {'pref_delete_source_apk', 'pref_delete_source_apk_summary',
                         'installer_source_apk_deleted', 'installer_source_apk_retained'})

    def test_success_gate_and_replay_safety_source_contract(self):
        service = self.text(INSTALL + 'PackageInstallerService.java')
        engine = self.text(INSTALL + 'OriginalApkDeletion.java')
        item = self.text(INSTALL + 'ApkQueueItem.java')
        activity = self.text(INSTALL + 'PackageInstallerActivity.java')
        self.assertIn('queuedOptions != null && OriginalApkDeletion.shouldDelete(result, options, apkQueueItem)', service)
        self.assertIn('mDeletionAttemptedOperationIds.add(apkQueueItem.getOperationId())', service)
        self.assertIn('result == PackageInstallerCompat.STATUS_SUCCESS', engine)
        self.assertIn('options.isDeleteApkAfterInstall() && isEligible(item)', engine)
        self.assertIn('item.isInstallExisting() || !item.isDeleteSourceEligible()', engine)
        self.assertNotIn('Os.unlink(', engine)
        self.assertIn('return unlinkRegularFile(source.getPath());', engine)
        self.assertIn('StandardCharsets.UTF_8.newEncoder()', engine)
        self.assertIn('System.loadLibrary("am");', engine)
        self.assertIn('catch (LinkageError e)', engine)
        self.assertIn('@Keep\npublic final class OriginalApkDeletion', engine)
        native = self.text(NATIVE).split('Java_io_github_muntashirakon_AppManager_apk_installer_OriginalApkDeletion_nativeUnlinkRegularFile(')[1]
        self.assertIn('!S_ISREG(info.st_mode)', native)
        self.assertIn('memchr(path,', native)
        self.assertIn('return unlink(path) == 0 ? JNI_TRUE : JNI_FALSE;', native)
        self.assertNotIn('remove(path)', native)
        self.assertNotIn('rmdir(path)', native)
        self.assertIn('Os.lstat(uri.getPath())', engine)
        self.assertNotIn('Paths.get(', engine)
        self.assertNotIn('target.delete()', engine)
        self.assertIn('MIME_TYPE_DIR.equals(resolver.getType(uri))', engine)
        self.assertIn('mDeleteSourceEligible = false;', item.split('public void validateForReplay()')[1])
        self.assertIn('effective.setDeleteApkAfterInstall(false);', item)
        self.assertIn('OriginalApkDeletion.hasLaterSource(mCurrentItem, mModel.getPendingItems())', activity)

    def test_historical_mime_and_android_regressions_retained(self):
        cache = self.text(JAVA + 'apk/CachedApkSource.java')
        self.assertIn('JSONUtils.optString(jsonObject, "mime_type", null)', cache)
        self.assertIn('new CachedApkSource(uri, mOriginalUri, mMimeType)', cache)
        tests = self.text(TEST + 'OriginalApkDeletionTest.java')
        for name in ('cachedSourceHandlesMissingNullAndPresentMimeType', 'sameSourceQueueDefersDeletionUntilLastItem',
                     'successAndExplicitOptInAreRequired', 'neverDeletesInstalledAppOrIneligibleSource',
                     'duplicateUriAliasesAreRecognized', 'readableContentProviderDeletesOnlyWhenItsNameIsApk',
                     'historyReplayClearsDestructiveConsent'):
            self.assertIn('void ' + name + '(', tests)
