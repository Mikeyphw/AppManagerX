# SPDX-License-Identifier: GPL-3.0-or-later
"""M07-P02: source identity audit, distinct from built APK acceptance."""
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JAVA = 'app/src/main/java/io/github/muntashirakon/AppManager/'
ANDROID = '{http://schemas.android.com/apk/res/android}'
APP_ID = 'io.github.muntashirakon.AppManager'
OLD_ID = 'shiroikuma.oyokanri'


def text(path):
    return (ROOT / path).read_text(encoding='utf-8')


class IdentityTests(unittest.TestCase):
    def test_provider_authorities_and_security(self):
        manifest = ET.parse(ROOT / 'app/src/main/AndroidManifest.xml')
        providers = {p.get(ANDROID + 'name'): p for p in manifest.findall('./application/provider')}
        expected = {
            '.fm.FmProvider': ('file', 'false', None),
            'rikka.shizuku.ShizukuProvider': ('shizuku', 'true', 'android.permission.INTERACT_ACROSS_USERS_FULL'),
            '.appdata.self.OwnDataProvider': ('automation', 'true', None),
        }
        self.assertEqual(set(expected), set(providers))
        for name, (suffix, exported, permission) in expected.items():
            with self.subTest(provider=name):
                p = providers[name]
                self.assertEqual(p.get(ANDROID + 'authorities'), '${applicationId}.' + suffix)
                self.assertEqual(p.get(ANDROID + 'exported'), exported)
                self.assertEqual(p.get(ANDROID + 'permission'), permission)
        self.assertEqual(providers['.fm.FmProvider'].get(ANDROID + 'grantUriPermissions'), 'true')
        self.assertEqual(providers['rikka.shizuku.ShizukuProvider'].get(ANDROID + 'multiprocess'), 'false')
        self.assertIn('AUTHORITY = BuildConfig.APPLICATION_ID + ".file"', text(JAVA + 'fm/FmProvider.java'))
        self.assertIn('AUTHORITY_SUFFIX = ".automation"', text(JAVA + 'appdata/AppDataContract.java'))
        self.assertIn('o.put("app_id", BuildConfig.APPLICATION_ID)', text(JAVA + 'appdata/self/OwnDataProvider.java'))

    def test_manifest_application_id_actions_match_runtime(self):
        manifest = ET.parse(ROOT / 'app/src/main/AndroidManifest.xml')
        actions = {a.get(ANDROID + 'name') for a in manifest.iter('action')
                   if a.get(ANDROID + 'name', '').startswith('${applicationId}.')}
        expected = {'RECORD_OR_STOP': 'logcat/RecordingWidgetProvider.java',
                    'EXPORT_STATE': 'settings/StateExportReceiver.java',
                    'LIST_CATEGORIES': 'settings/StateExportReceiver.java',
                    'CANCEL_EXPORT': 'settings/StateExportReceiver.java'}
        self.assertEqual(actions, {'${applicationId}.action.' + name for name in expected})
        for action, path in expected.items():
            self.assertIn(f'ACTION_{action} = BuildConfig.APPLICATION_ID + ".action.{action}"', text(JAVA + path))
        # The public VT protocol is intentionally not an application-owned action.
        self.assertIn(OLD_ID + '.action.VT_SCAN', {a.get(ANDROID + 'name') for a in manifest.iter('action')})
        self.assertIn('ACTION_VT_SCAN = "' + OLD_ID + '.action.VT_SCAN"', text(JAVA + 'scanner/vt/VtContract.java'))

    def test_permission_and_component_identity_boundaries(self):
        manifests = subprocess.check_output(['git', '-C', str(ROOT), 'ls-files', '-z', '--',
                                            '*AndroidManifest.xml']).decode().split('\0')
        self.assertIn('app/src/main/AndroidManifest.xml', manifests)
        for path in filter(None, manifests):
            manifest = ET.parse(ROOT / path)
            if path != 'app/src/main/AndroidManifest.xml':
                self.assertFalse(list(manifest.iter('provider')), path)
            for element in manifest.iter():
                for attr in ('permission', 'readPermission', 'writePermission'):
                    name = element.get(ANDROID + attr, '')
                    self.assertFalse(name.startswith((APP_ID + '.', OLD_ID + '.')), (path, attr, name))
                if element.tag in ('permission', 'permission-group', 'permission-tree', 'uses-permission',
                                   'uses-permission-sdk-23'):
                    name = element.get(ANDROID + 'name', '')
                    self.assertFalse(name.startswith((APP_ID + '.', OLD_ID + '.')), (path, name))
        # Component class names use the unchanged namespace, not the APK ID.
        for file, constant, suffix in (
                ('details/AppDetailsActivity.java', 'ALIAS_APP_INFO', '.details.AppInfoActivity'),
                ('editor/CodeEditorActivity.java', 'ALIAS_EDITOR', '.editor.EditorActivity'),
                ('fm/FmActivity.java', 'LAUNCHER_ALIAS', '.fm.FilesActivity'),
                ('intercept/ActivityInterceptor.java', 'ALIAS_BROWSER', '.intercept.BrowserInterceptor')):
            self.assertIn(f'{constant} = "{APP_ID}{suffix}"', text(JAVA + file))
        self.assertIn('mPackageName = BuildConfig.APPLICATION_ID', text(JAVA + 'settings/FeatureController.java'))
        self.assertIn('getAppName(), ServerActions.PACKAGE_NAME + ".servermanager.ServerStatusChangeReceiver"',
                      text('server/src/main/java/io/github/muntashirakon/AppManager/server/LifecycleAgent.java'))

    def test_self_identification_and_file_overlay(self):
        overlay = text('app/src/main/java/io/github/muntashirakon/io/LocalFileOverlay.java')
        self.assertIn(f'String appId = {APP_ID}.BuildConfig.APPLICATION_ID;', overlay)
        self.assertNotIn('Class.forName', overlay)
        self.assertNotIn('BuildConfig.DEBUG', overlay)
        for path in ('/data/data', '/data/misc/user', '/data/misc/profiles/cur'):
            self.assertIn(f'put("{path}", new String[]{{appId}})', overlay)
        self.assertIn('pkg.equals(BuildConfig.APPLICATION_ID)', text(JAVA + 'processreaper/ForkFix.java'))
        self.assertIn('BuildConfig.APPLICATION_ID', text(JAVA + 'profiles/ProtectedAppsProfile.java'))
        self.assertIn('BuildConfig.APPLICATION_ID.equals(packageName)', text(JAVA + 'appdata/self/AutomationCallers.java'))
        self.assertIn('depositApk(appContext, root, BuildConfig.APPLICATION_ID,', text(JAVA + 'appdata/self/MigrationKit.java'))

    def test_remaining_legacy_id_literals_are_reviewed(self):
        # A new occurrence must be classified, never mass-replaced. Keep the
        # reviewed occurrence counts, but do not treat docs as runtime paths.
        expected = {
            'app/src/main/AndroidManifest.xml': 1,
            JAVA + 'apk/installer/PackageInstallerCompat.java': 1,
            JAVA + 'appdata/self/MigrationKit.java': 1,
            JAVA + 'intercept/ActivityInterceptor.java': 1,
            JAVA + 'processreaper/ForkFix.java': 1,
            JAVA + 'processreaper/ProcessClassifier.java': 1,
            JAVA + 'scanner/vt/VtContract.java': 3,
            JAVA + 'settings/ShizukuOps.java': 1,
            JAVA + 'utils/HuaweiUtils.java': 1,
            'app/src/main/res/values/strings.xml': 1,
        }
        files = subprocess.check_output(['git', '-C', str(ROOT), 'ls-files', '-z', '--',
                                        'app/src/main', 'app/src/debug', 'server/src', 'libserver/src', 'libcore'])
        observed = {}
        for path in files.decode().split('\0'):
            if path.endswith(('.java', '.kt', '.xml', '.gradle', '.sh', '.properties', '.pro')):
                data = (ROOT / path).read_bytes().lower()
                count = sum(data.count(OLD_ID.encode(encoding))
                            for encoding in ('ascii', 'utf-16-le', 'utf-16-be'))
                if count:
                    observed[path] = count
        self.assertEqual(expected, observed)

    def test_companion_package_discovery_and_shizuku_permissions(self):
        manifest = ET.parse(ROOT / 'app/src/main/AndroidManifest.xml')
        queries = {el.get(ANDROID + 'name') for el in manifest.findall('./queries/package')}
        self.assertLessEqual({'shiroikuma.shizuku', 'moe.shizuku.privileged.api',
                              'shiroikuma.universalinstaller', 'shiroikuma.shoruikanri',
                              'shiroikuma.jiyusagyoban', 'shiroikuma.mahojutan'}, queries)
        permissions = {el.get(ANDROID + 'name') for el in manifest.findall('./uses-permission')}
        self.assertLessEqual({'af.shizuku.plus.permission.API_V23', 'moe.shizuku.manager.permission.API_V23'}, permissions)
        shizuku = text(JAVA + 'settings/ShizukuOps.java')
        self.assertIn('MANAGER_FORK = "shiroikuma.shizuku"', shizuku)
        self.assertIn('MANAGER_STOCK = "moe.shizuku.privileged.api"', shizuku)
        self.assertIn('new String[]{MANAGER_FORK, MANAGER_STOCK}', shizuku)
        self.assertIn('content://shiroikuma.shizuku.policy', text(JAVA + 'devicepolicy/PolicyApiClient.java'))

    def test_automation_discovery_and_reply_routing(self):
        manifest = ET.parse(ROOT / 'app/src/main/AndroidManifest.xml')
        meta = {el.get(ANDROID + 'name'): el.get(ANDROID + 'value')
                for el in manifest.findall('./application/meta-data')}
        for name, value in (('contract', '2'), ('format', '1'), ('min_format', '1')):
            self.assertEqual(meta['shiroikuma.automation.' + name], value)
        contract = text(JAVA + 'appdata/AppDataContract.java')
        self.assertIn('return packageName + AUTHORITY_SUFFIX;', contract)
        for key in ('REPLY', 'PROGRESS'):
            self.assertIn(f'ACTION_{key} = BuildConfig.APPLICATION_ID + ".action.APP_DATA_{key}"', contract)
        client = text(JAVA + 'appdata/AppDataClient.java')
        self.assertIn('AppDataContract.authorityFor(packageName)', client)
        self.assertIn('extras.putString(AppDataContract.EXTRA_REPLY_PACKAGE, mContext.getPackageName())', client)
        for key in ('REPLY', 'PROGRESS'):
            self.assertIn(f'extras.putString(AppDataContract.EXTRA_{key}_ACTION, AppDataContract.ACTION_{key})', client)

    def test_caller_security_and_self_signer_are_distinct(self):
        policy = text(JAVA + 'appdata/self/AutomationCallers.java')
        self.assertNotIn('9c585f4d118cb97ff653f949a8872875548403b9083ce6b9baa2e8f0c55ac6cc', policy)
        self.assertIn('put("shiroikuma.jiyusagyoban",', policy)
        self.assertIn('efd0d352192651593a92288ecdc64fc87262ec8648c24ed8f51a5587d46ac602', policy)
        self.assertLess(policy.index('packageName = resolve('), policy.index('checkSignatures(callingUid, Process.myUid())'))
        self.assertIn('== PackageManager.SIGNATURE_MATCH', policy)
        self.assertIn('getPackagesForUid(callingUid)', policy)
        self.assertIn('hasSigningCertificate(packageName, pin, PackageManager.CERT_INPUT_SHA256)', policy)
        provider = text(JAVA + 'appdata/self/OwnDataProvider.java')
        self.assertLess(provider.index('AutomationCallers.refuse('), provider.index('AutomationAuth.refuse('))
        self.assertLess(provider.index('AutomationAuth.refuse('), provider.index('switch (method)'))

    def test_shared_vetting_launch_and_backup_wire_routes(self):
        manifest = ET.parse(ROOT / 'app/src/main/AndroidManifest.xml')
        activity = next(a for a in manifest.findall('./application/activity')
                        if a.get(ANDROID + 'name') == '.scanner.vt.VtReportActivity')
        self.assertEqual(activity.get(ANDROID + 'exported'), 'true')
        self.assertIn(OLD_ID + '.action.VT_SCAN', {a.get(ANDROID + 'name') for a in activity.iter('action')})
        install = text(JAVA + 'apk/installer/PackageInstallerActivity.java')
        self.assertIn('new Intent(this, VtReportActivity.class)', install)
        self.assertIn('.setAction(VtContract.ACTION_VT_SCAN)', install)
        self.assertIn('FLAG_GRANT_READ_URI_PERMISSION', install)
        self.assertIn('JIYU_PACKAGE = "shiroikuma.jiyusagyoban"', text(JAVA + 'appstartup/AppLaunchContract.java'))
        launch = text(JAVA + 'appstartup/AppLaunchDelegate.java')
        self.assertIn('AppDataContract.authorityFor(AppLaunchContract.JIYU_PACKAGE)', launch)
        self.assertIn('result.startsWith("ERROR:")', launch)
        carrier = text(JAVA + 'main/ShareBackupHandler.java')
        self.assertIn('CARRIER_PACKAGE = "shiroikuma.mahojutan"', carrier)
        self.assertIn('.setPackage(CARRIER_PACKAGE)', carrier)
        self.assertIn('FmProvider.getContentUri(directory)', carrier)
        self.assertIn('FLAG_GRANT_READ_URI_PERMISSION', carrier)

    def test_java_caller_probe_is_required_for_both_build_selections(self):
        workflow = text('.github/workflows/tests.yml')
        first = 'python3 -B tests/probe_appmanagerx_automation.py --root "$GITHUB_WORKSPACE"'
        second = 'python3 -B tests/probe_appmanagerx_automation.py --root "$RUNNER_TEMP/amx-patched"'
        self.assertEqual(workflow.count(first), 1)
        self.assertEqual(workflow.count(second), 1)
        self.assertIn(first + ' &&\n', workflow)
        self.assertLess(workflow.index('Stage exact patched checkout'), workflow.index(first))
        self.assertLess(workflow.index(second), workflow.index('./gradlew'))
        self.assertNotIn('continue-on-error:', workflow)
