# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import appmanagerx_ci as ci
from tools import appmanagerx_robolectric_cache as robo_cache

ROOT = Path(__file__).resolve().parents[1]


def report(cls, *, failed=False):
    return (f'<testsuite tests="1" failures="{int(failed)}" errors="0">'
            f'<testcase classname="{cls}" name="testOne"/></testsuite>').encode()


class BootstrapTests(unittest.TestCase):
    def test_local_target_never_invokes_gradle(self):
        config = tomllib.loads((ROOT / '.devtool.toml').read_text())
        target = config['workspace']['default_target']
        self.assertEqual(config['targets'][target]['runner'], 'python')
        self.assertFalse(config['python']['install_project'])
        self.assertEqual(config['test'][0]['command'],
                         ['python3', '-B', '-m', 'unittest', 'tests.test_appmanagerx_bootstrap', '-v'])
        self.assertEqual(config['targets']['android']['android']['instrumentation']['policy'], 'disabled')

    def test_required_workflows_preserve_ids_and_unconditional_custom_pr(self):
        policy = json.loads((ROOT / 'config/delivery-required-ci.json').read_text())
        self.assertEqual(policy['repository'], 'Mikeyphw/AppManagerX')
        self.assertEqual(policy['base_branch'], 'custom')
        self.assertEqual(policy['event'], 'pull_request')
        self.assertEqual(policy['required_workflows'], [{'name': 'Tests', 'workflow_id': 422592734},
                                                       {'name': 'Lint', 'workflow_id': 422592735}])
        for name in ('tests', 'lint'):
            body = (ROOT / f'.github/workflows/{name}.yml').read_text()
            self.assertIn(f'name: {name.title()}\n', body)
            self.assertRegex(body, r"pull_request:\n    branches: \['custom', 'master', 'AppManager-\*'\]")
            self.assertNotIn('paths-ignore:', body)
            self.assertNotIn('paths:', body)
            self.assertIn('needs: source', body)
            self.assertIn('fetch-depth: 0', body)
            self.assertIn('git merge-base HEAD master', body)
            self.assertIn('persist-credentials: false', body)
        body = (ROOT / '.github/workflows/tests.yml').read_text()
        self.assertIn(':app:assembleDebug test', body)
        self.assertIn('apksigner', body)
        self.assertIn('tools/appmanagerx_ci.py preview', body)
        self.assertIn('id: preview', body)
        self.assertIn('path: ${{ steps.preview.outputs.apk_path }}', body)
        self.assertNotIn('app-arm64-v8a-debug.apk', body)
        self.assertIn('if-no-files-found: error', body)

    def test_source_checkout_retains_history_for_ui_inventory(self):
        for name in ('tests', 'lint', 'appmanagerx-ci24'):
            with self.subTest(workflow=name):
                body = (ROOT / f'.github/workflows/{name}.yml').read_text()
                source = re.search(r'^  source:\n(.*?)(?=^  [\w-]+:\n|\Z)', body,
                                   re.MULTILINE | re.DOTALL)
                self.assertIsNotNone(source)
                checkout = re.search(r'^      - uses: actions/checkout@[^\n]+\n(.*?)(?=^      - |\Z)',
                                     source.group(1), re.MULTILINE | re.DOTALL)
                self.assertIsNotNone(checkout)
                self.assertRegex(checkout.group(1), r'(?m)^          fetch-depth: 0$')
                self.assertRegex(checkout.group(1), r'(?m)^          persist-credentials: false$')

    def test_manual_ci24_matrix_and_exact_summary(self):
        body = (ROOT / '.github/workflows/appmanagerx-ci24.yml').read_text()
        self.assertIn('workflow_dispatch:', body)
        self.assertNotIn('pull_request:', body)
        self.assertNotIn('  push:', body)
        matrix = re.search(r'shard: (\[\d[^\n]+\])', body)
        self.assertIsNotNone(matrix)
        self.assertEqual(json.loads(matrix.group(1)), list(range(1, 25)))
        self.assertIn('fail-fast: false', body)
        self.assertIn('needs: [source, shards]', body)
        self.assertIn('test "$SOURCE_RESULT" = success && test "$SHARDS_RESULT" = success', body)
        self.assertIn('tools/appmanagerx_ci.py summary', body)

    def test_all_hosted_builds_provision_and_verify_sdk_before_gradle(self):
        for name in ('tests', 'lint', 'appmanagerx-ci24', 'codeql'):
            with self.subTest(workflow=name):
                body = (ROOT / f'.github/workflows/{name}.yml').read_text()
                self.assertEqual(body.count('uses: android-actions/setup-android@138b5fb1cf087fdb4c5f3c621466fe304d0cf2e3'), 1)
                self.assertIn("cmdline-tools-version: '14742923'", body)
                self.assertIn("accept-android-sdk-licenses: 'true'", body)
                self.assertIn("packages: 'platforms;android-36 build-tools;36.1.0 platform-tools'", body)
                self.assertNotIn('run: sdkmanager --install', body)
                self.assertLess(body.index('Provision Android SDK'), body.index('Verify Android SDK'))
                self.assertIn('run: python3 -B tools/appmanagerx_ci.py sdk', body)
                trigger = {'tests': './gradlew', 'lint': './gradlew',
                           'appmanagerx-ci24': 'tools/appmanagerx_ci.py shard',
                           'codeql': 'github/codeql-action/init@'}[name]
                self.assertLess(body.index('Verify Android SDK'), body.index(trigger))
                self.assertNotIn('continue-on-error:', body)
                self.assertNotRegex(body, r'uses: (?:actions/[^\s]+@v4|github/codeql-action/[^\s]+@v3)\b')

    def test_robolectric_cache_preserves_exact_runtime_and_compile_sdk_roster(self):
        sdk_values = set()
        for name in ('app', 'libcore/compat'):
            test_root = ROOT / name / 'src/test'
            for path in test_root.rglob('*.java'):
                sdk_values.update(int(x) for x in re.findall(r'@Config\(sdk\s*=\s*(\d+)', path.read_text()))
            for path in test_root.rglob('robolectric.properties'):
                sdk_values.update(int(x) for x in re.findall(r'(?m)^sdk\s*=\s*(\d+)$', path.read_text()))
        self.assertEqual(sdk_values, {27, 28, 30, 32, 33, 35})
        self.assertEqual(set(robo_cache.SDK_VERSIONS), sdk_values | {37})
        self.assertTrue(all(v.endswith('-i7') for v in robo_cache.SDK_VERSIONS.values()))
        self.assertEqual(robo_cache.ROBOLECTRIC_VERSION, '4.17')
        with tempfile.TemporaryDirectory() as tmp, patch.object(robo_cache, 'prepare_artifact') as prepare:
            robo_cache.prepare(Path(tmp))
            self.assertEqual([call.args[1] for call in prepare.call_args_list], list(robo_cache.SDK_VERSIONS.values()))

    def test_robolectric_cache_workflows_preserve_full_campaigns(self):
        tests = (ROOT / '.github/workflows/tests.yml').read_text()
        ci24 = (ROOT / '.github/workflows/appmanagerx-ci24.yml').read_text()
        verify = 'python3 -B tools/appmanagerx_robolectric_cache.py "$RUNNER_TEMP/amx-robolectric-maven"'
        prop = '-Dmaven.repo.local=${{ runner.temp }}/amx-robolectric-maven'
        self.assertEqual(tests.count('./gradlew --no-daemon --no-parallel --no-build-cache :app:assembleDebug test :app:assembleRelease'), 2)
        self.assertEqual(tests.count(prop), 2)
        self.assertLess(tests.index(verify), tests.index('./gradlew'))
        self.assertIn('needs: [source, robolectric_cache]', ci24)
        self.assertEqual(ci24.count(verify), 2)
        self.assertEqual(ci24.count(prop), 1)
        self.assertIn('fail-on-cache-miss: true', ci24)
        self.assertLess(ci24.rindex(verify), ci24.index('tools/appmanagerx_ci.py shard'))
        for body in (tests, ci24):
            self.assertIn('actions/cache/restore@cdf6c1fa76f9f475f3d7449005a359c84ca0f306', body)
            self.assertIn('actions/cache/save@cdf6c1fa76f9f475f3d7449005a359c84ca0f306', body)
            self.assertIn("hashFiles('versions.gradle', 'tools/appmanagerx_robolectric_cache.py')", body)
            self.assertNotIn('robolectric.offline', body)
            self.assertNotIn('robolectric.enabledSdks', body)

    def test_robolectric_cache_atomic_population_and_repair(self):
        version = robo_cache.SDK_VERSIONS[35]
        prefix = f'android-all-instrumented-{version}'
        payloads = {f'{prefix}.pom': b'<project/>', f'{prefix}.jar': b'jar content'}
        def fake_download(relative, destination):
            name = relative.name
            if name.endswith('.sha512'):
                destination.write_text(hashlib.sha512(payloads[name[:-7]]).hexdigest())
            else:
                destination.write_bytes(payloads[name])
        with tempfile.TemporaryDirectory() as tmp, patch.object(robo_cache, 'download', side_effect=fake_download) as download:
            cache = Path(tmp)
            target = cache / robo_cache.GROUP_PATH / version
            robo_cache.prepare_artifact(cache, version)
            self.assertEqual(download.call_count, 4)
            self.assertTrue(all(robo_cache.valid(target / name, target / f'{name}.sha512') for name in payloads))
            robo_cache.prepare_artifact(cache, version)
            self.assertEqual(download.call_count, 4)
            (target / f'{prefix}.jar').write_bytes(b'corrupt')
            robo_cache.prepare_artifact(cache, version)
            self.assertEqual(download.call_count, 8)
            self.assertEqual((target / f'{prefix}.jar').read_bytes(), payloads[f'{prefix}.jar'])
            self.assertEqual(len(list(target.iterdir())), 4)

    def test_robolectric_cache_bad_checksum_refuses_and_never_exposes_jar(self):
        version = robo_cache.SDK_VERSIONS[35]
        prefix = f'android-all-instrumented-{version}'
        def corrupt(relative, destination):
            if relative.name.endswith('.sha512'):
                content = b'pom' if '.pom.' in relative.name else b'good-jar'
                destination.write_text(hashlib.sha512(content).hexdigest())
            else:
                destination.write_bytes(b'pom' if relative.name.endswith('.pom') else b'bad-jar')
        with tempfile.TemporaryDirectory() as tmp, patch.object(robo_cache, 'download', side_effect=corrupt):
            cache = Path(tmp)
            target = cache / robo_cache.GROUP_PATH / version
            with self.assertRaisesRegex(RuntimeError, 'SHA-512 verification failed'):
                robo_cache.prepare_artifact(cache, version)
            self.assertFalse((target / f'{prefix}.jar').exists())
            self.assertEqual(list(target.iterdir()), [])

    def test_robolectric_cache_bounded_mirror_fallback_and_failed_cleanup(self):
        relative = robo_cache.GROUP_PATH / 'fixture'
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'fixture'
            def retry(argv, **kwargs):
                dest.write_bytes(b'partial')
                if argv[-1].startswith(robo_cache.REPOSITORIES[0]):
                    raise subprocess.CalledProcessError(22, argv)
                self.assertFalse(kwargs.get('shell', False))
                dest.write_bytes(b'complete')
            with patch.object(robo_cache.subprocess, 'run', side_effect=retry) as run:
                robo_cache.download(relative, dest)
                self.assertEqual(run.call_count, 2)
                self.assertEqual(dest.read_bytes(), b'complete')
                for call in run.call_args_list:
                    self.assertIn('--retry', call.args[0])
                    self.assertIn('--retry-max-time', call.args[0])
                    self.assertEqual(call.kwargs['timeout'], 280)
            def fail(argv, **kwargs):
                dest.write_bytes(b'partial')
                raise subprocess.TimeoutExpired(argv, kwargs['timeout'])
            with patch.object(robo_cache.subprocess, 'run', side_effect=fail) as run:
                with self.assertRaisesRegex(RuntimeError, 'All Maven repositories failed'):
                    robo_cache.download(relative, dest)
                self.assertEqual(run.call_count, 2)
                self.assertFalse(dest.exists())

    def test_robolectric_cache_rejects_symlink_and_unreviewed_sdk(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / 'cache'
            real = Path(tmp) / 'external'
            real.mkdir()
            cache.symlink_to(real, target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, 'Unsafe Maven cache directory'):
                robo_cache.prepare_artifact(cache, robo_cache.SDK_VERSIONS[35])
            self.assertEqual(list(real.iterdir()), [])
            with self.assertRaisesRegex(ValueError, 'Unreviewed SDK artifact'):
                robo_cache.prepare_artifact(cache, '../../bad')

    def test_sdk_probe_executes_tools_and_rejects_missing_or_broken_sdk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'sdk'
            marker = Path(tmp) / 'probes'
            platform = root / 'platforms/android-36/android.jar'
            platform.parent.mkdir(parents=True)
            with zipfile.ZipFile(platform, 'w') as jar:
                jar.writestr('fixture.class', b'fixture')
            manager = root / 'cmdline-tools/20.0/bin/sdkmanager'
            paths = [manager, root / 'platform-tools/adb',
                     *(root / 'build-tools/36.1.0' / tool for tool in ('aapt2', 'd8', 'apksigner'))]
            for tool in paths:
                tool.parent.mkdir(parents=True, exist_ok=True)
                tool.write_text('#!/bin/sh\nprintf "%s\\n" "$0 $*" >> "$PROBE_LOG"\nexit 0\n')
                tool.chmod(0o755)
            env = {'ANDROID_HOME': str(root), 'ANDROID_SDK_ROOT': str(root),
                   'PATH': str(manager.parent), 'PROBE_LOG': str(marker)}
            with patch.dict(os.environ, env, clear=True):
                ci.verify_sdk()
                lines = marker.read_text().splitlines()
                self.assertEqual(len(lines), len(paths))
                self.assertEqual(lines[0], f'{manager} --sdk_root={root} --version')
                marker.unlink()
                for key in ('ANDROID_HOME', 'PATH'):
                    with (self.subTest(missing=key), patch.dict(os.environ, {key: ''}),
                          self.assertRaises(ValueError)):
                        ci.verify_sdk()
                other = Path(tmp) / 'other'
                other.mkdir()
                with patch.dict(os.environ, {'ANDROID_SDK_ROOT': str(other)}), self.assertRaises(ValueError):
                    ci.verify_sdk()
                original = platform.read_bytes()
                platform.write_bytes(b'broken')
                with self.assertRaises(ValueError):
                    ci.verify_sdk()
                platform.write_bytes(original)
                self.assertFalse(marker.exists())
                paths[-1].chmod(0o644)
                with self.assertRaises(ValueError):
                    ci.verify_sdk()
                paths[-1].chmod(0o755)
                manager.write_text('#!/bin/sh\nexit 17\n')
                with self.assertRaises(subprocess.CalledProcessError) as err:
                    ci.verify_sdk()
                self.assertEqual(err.exception.returncode, 17)

    def test_removed_manual_has_no_stale_debug_resource_alias(self):
        # Oyokanri +139 intentionally stopped bundling :docs. The old debug-only
        # R alias therefore cannot compile against the app's dependency graph.
        app = ROOT / 'app'
        build = (app / 'build.gradle').read_text()
        self.assertNotRegex(build, r"(?m)^\s*\w+\s+project\(path:\s*['\"]:docs['\"]\)")
        alias = app / 'src/debug/java/io/github/muntashirakon/AppManager/debug/R.java'
        self.assertFalse(alias.exists())
        for source in (app / 'src').rglob('*'):
            if source.suffix in ('.java', '.kt'):
                body = source.read_text()
                with self.subTest(source=str(source.relative_to(app))):
                    self.assertNotIn('io.github.muntashirakon.AppManager.docs.R', body)
                    self.assertNotIn('io.github.muntashirakon.AppManager.debug.R', body)
        self.assertNotIn('io.github.muntashirakon.AppManager.debug.R$raw',
                         (app / 'proguard-rules.pro').read_text())

    def test_virus_total_upload_test_uses_current_stream_contract(self):
        package = 'io/github/muntashirakon/AppManager/scanner/vt'
        production = (ROOT / 'app/src/main/java' / package / 'VirusTotal.java').read_text()
        integration = (ROOT / 'app/src/test/java' / package / 'VirusTotalTest.java').read_text()
        self.assertRegex(production, r'uploadFile\(@NonNull String filename, @NonNull InputStream is,\s*long fileLength, @Nullable UploadProgressListener progress\)')
        self.assertIn('vt.uploadFile("dnsfilter.android", fis, fis.getChannel().size(), null)', integration)
        self.assertNotIn('vt.uploadFile("dnsfilter.android", fis)', integration)
        self.assertIn('vt.fetchFileReport(', integration)
        self.assertTrue((ROOT / 'app/src/test/resources/oandbackups/dnsfilter.android/base.apk').is_file())

    def test_backup_tests_use_per_package_v5_layout(self):
        backup = ROOT / 'app/src/test/java/io/github/muntashirakon/AppManager/backup'
        helper = (backup / 'BackupLayoutTestUtils.java').read_text()
        self.assertIn('base.findFile(packageName)', helper)
        self.assertIn('assertEquals("Expected exactly one committed backup", 1, paths.length)', helper)
        self.assertIn('assertEquals(relativeDir, item.getRelativeDir())', helper)
        self.assertIn('assertEquals(packageName, metadata.metadata.packageName)', helper)
        self.assertIn('assertEquals(backupName, metadata.metadata.backupName)', helper)
        self.assertIn('assertFalse("Unexpected legacy backup directory"', helper)
        expected = {'BackupManagerTest.java': 2, 'convert/OABConverterTest.java': 4,
                    'convert/SBConverterTest.java': 4, 'convert/TBConverterTest.java': 4}
        for name, count in expected.items():
            with self.subTest(file=name):
                body = (backup / name).read_text()
                active = '\n'.join(line for line in body.splitlines() if not line.lstrip().startswith('//'))
                self.assertEqual(active.count('BackupLayoutTestUtils.findSingleV5Backup('), count)
                self.assertNotIn('findFile(BackupItems.BACKUP_DIRECTORY)', active)
                self.assertNotIn('BackupUtils.getV5RelativeDir(', active)
                self.assertNotRegex(active, r'@(Ignore|Disabled)\b')
        production = (ROOT / 'app/src/main/java/io/github/muntashirakon/AppManager/backup/BackupItems.java').read_text()
        self.assertIn('getBaseDirectory().findOrCreateDirectory(packageName)', production)
        self.assertIn('BackupUtils.timestampBackupName()', production)

    def test_actual_jvm_roster_partition(self):
        items = ci.roster(ROOT)
        self.assertGreaterEqual(len(items), 24)
        partitions = [ci.assigned(items, n) for n in range(1,25)]
        self.assertTrue(all(partitions))
        flat = [x for group in partitions for x in group]
        self.assertEqual(sorted(flat), items)
        self.assertEqual(len(flat), len(set(flat)))
        self.assertEqual({mod for mod, _ in flat}, set(ci.MODULES))
        for value in (0, 25):
            with self.assertRaises(ValueError):
                ci.assigned(items, value)

    def test_report_negative_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'app'
            path.mkdir()
            f = path / 'TEST-A.xml'
            f.write_bytes(report('example.A'))
            self.assertEqual(ci.verify_reports(path.parent, [('app', 'example.A')]),
                             {'app/TEST-A.xml': ci.digest(f.read_bytes())})
            with self.assertRaises(ValueError):
                ci.verify_reports(path.parent, [('app', 'example.B')])
            f.write_bytes(report('example.A', failed=True))
            with self.assertRaises(ValueError):
                ci.verify_reports(path.parent, [('app', 'example.A')])
            with self.assertRaises(ValueError):
                ci.inspect_report(b'<!DOCTYPE testsuite><testsuite/>')
            with self.assertRaises(ValueError):
                ci.inspect_report(b'<testsuite tests="1"><testcase classname="p.T"><skipped/></testcase></testsuite>')
            with self.assertRaises(ValueError):
                ci.inspect_report(b'<testsuite tests="2"><testcase classname="p.T"/></testsuite>')

    def test_summary_all_24_and_tamper_refusal(self):
        ident = {'schema': ci.SCHEMA, 'source': 'a'*40, 'tree': 'b'*40, 'run_id': '123', 'attempt': '1'}
        items = [('app', f'p.T{i}') for i in range(30)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(ci, 'source_identity', return_value=ident), patch.object(ci, 'roster', return_value=items):
            root = Path(tmp)
            shards = root/'shards'
            for shard in range(1,25):
                target = shards/f'shard-{shard}-attempt-1'
                reports = target/'reports'/'app'
                reports.mkdir(parents=True)
                expected = ci.assigned(items, shard)
                for _, cls in expected:
                    (reports/f'TEST-{cls}.xml').write_bytes(report(cls))
                hashes = ci.verify_reports(target/'reports', expected)
                (target/'receipt.json').write_text(json.dumps({**ident, 'shard': shard,
                    'classes': [list(x) for x in expected], 'reports': hashes}))
            output = root/'summary.json'
            ci.summarize(ROOT, shards, output)
            result = json.loads(output.read_text())
            self.assertEqual(result['classes'], len(items))
            self.assertEqual(len(result['shards']), 24)
            self.assertFalse(result['release_qualified'])
            with self.assertRaises(FileExistsError):
                ci.summarize(ROOT, shards, output)
            bad = shards/'shard-1-attempt-1'/'receipt.json'
            original = bad.read_text()
            bad.write_text(original.replace('"attempt": "1"', '"attempt": "2"'))
            with self.assertRaises(ValueError):
                ci.summarize(ROOT, shards, root/'wrong-attempt.json')
            bad.write_text(original)
            (shards/'shard-24-attempt-1').rename(shards/'shard-25-attempt-1')
            with self.assertRaises(ValueError):
                ci.summarize(ROOT, shards, root/'missing.json')

    def test_shard_executes_only_its_modules_and_refuses_failure(self):
        items = [('app', f'p.T{i}') for i in range(24)]
        ident = {'schema': ci.SCHEMA, 'source': 'a'*40, 'tree': 'b'*40, 'run_id': '123', 'attempt': '1'}
        with tempfile.TemporaryDirectory() as tmp, patch.object(ci, 'source_identity', return_value=ident), patch.object(ci, 'roster', return_value=items):
            root = Path(tmp)
            def execute(argv, cwd, check):
                self.assertEqual(argv[-3:], [':app:testDebugUnitTest', '--tests', 'p.T0'])
                self.assertTrue(check)
                reports = cwd/'app/build/test-results/testDebugUnitTest'
                reports.mkdir(parents=True)
                (reports/'TEST-p.T0.xml').write_bytes(report('p.T0'))
            with patch.object(ci.subprocess, 'run', side_effect=execute):
                ci.run_shard(root, 1, root/'out')
            self.assertEqual(json.loads((root/'out/receipt.json').read_text())['classes'], [['app', 'p.T0']])
            with patch.object(ci.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, ['gradlew'])), self.assertRaises(subprocess.CalledProcessError):
                ci.run_shard(root, 2, root/'failed')
            self.assertFalse((root/'failed/receipt.json').exists())

    def test_apk_missing_empty_and_invalid_server_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = Path(tmp)/'preview.apk'
            inner = io.BytesIO()
            with zipfile.ZipFile(inner, 'w') as jar:
                jar.writestr('classes.dex', b'dex\n035\0sample')
            def write(server):
                with zipfile.ZipFile(apk, 'w') as z:
                    for path in ('AndroidManifest.xml','classes.dex','lib/arm64-v8a/libam.so','lib/arm64-v8a/librun_server.so'):
                        z.writestr(path, b'fixture')
                    z.writestr('assets/am.jar', inner.getvalue())
                    if server is not None:
                        z.writestr('assets/main.jar', server)
            write(inner.getvalue())
            ci.verify_apk(apk)
            for bad in (None, b'', b'invalid'):
                write(bad)
                with self.assertRaises((KeyError, ValueError, zipfile.BadZipFile)):
                    ci.verify_apk(apk)

    def test_preview_metadata_selection_and_signature_gate(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ci, 'ROOT', Path(tmp)):
            root = Path(tmp)
            directory = root / 'app/build/outputs/apk/debug'
            directory.mkdir(parents=True)
            apk = directory / 'AppManager-arm64-v8a-debug.apk'
            metadata = directory / 'output-metadata.json'
            output = root / 'github-output'
            log = root / 'signer.log'
            signer = root / 'apksigner'
            signer.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$SIGNER_LOG"\nexit "${SIGNER_EXIT:-0}"\n')
            signer.chmod(0o755)
            inner = io.BytesIO()
            with zipfile.ZipFile(inner, 'w') as jar:
                jar.writestr('classes.dex', b'dex\n035\0fixture')
            with zipfile.ZipFile(apk, 'w') as z:
                for name in ('AndroidManifest.xml', 'classes.dex', 'lib/arm64-v8a/libam.so',
                             'lib/arm64-v8a/librun_server.so'):
                    z.writestr(name, b'fixture')
                for name in ('assets/am.jar', 'assets/main.jar'):
                    z.writestr(name, inner.getvalue())
            valid = {'version': 3, 'artifactType': {'type': 'APK', 'kind': 'Directory'},
                     'applicationId': 'io.github.muntashirakon.AppManager.appmanagerx.debug', 'variantName': 'debug',
                     'elements': [{'type': 'ONE_OF_MANY', 'filters': [{'filterType': 'ABI', 'value': 'arm64-v8a'}],
                                   'outputFile': apk.name}]}
            metadata.write_text(json.dumps(valid))
            with patch.dict(os.environ, {'SIGNER_LOG': str(log), 'SIGNER_EXIT': '0'}):
                self.assertEqual(ci.verify_preview(directory, output, signer), apk)
                self.assertEqual(output.read_text(), f'apk_path={apk.relative_to(root).as_posix()}\n')
                self.assertEqual(log.read_text().splitlines(), ['verify', '--verbose', str(apk)])
                output.unlink()
                # AGP single output is also valid, but still must carry ARM64 code.
                single = {**valid, 'elements': [{'type': 'SINGLE', 'filters': [], 'outputFile': apk.name}]}
                metadata.write_text(json.dumps(single))
                self.assertEqual(ci.verify_preview(directory, output, signer), apk)
                output.unlink()
                renamed = apk.with_name('app-debug.apk')
                apk.rename(renamed)
                single['elements'][0]['outputFile'] = renamed.name
                metadata.write_text(json.dumps(single))
                self.assertEqual(ci.verify_preview(directory, output, signer), renamed)
                self.assertEqual(output.read_text(), f'apk_path={renamed.relative_to(root).as_posix()}\n')
                output.unlink()
                renamed.rename(apk)
                metadata.write_text(json.dumps(valid))
                with patch.dict(os.environ, {'SIGNER_EXIT': '17'}), self.assertRaises(subprocess.CalledProcessError):
                    ci.verify_preview(directory, output, signer)
                self.assertFalse(output.exists())
                for changed in ({'version': 2}, {'variantName': 'release'}, {'applicationId': 'other'},
                                {'applicationId': 'shiroikuma.oyokanri.appmanagerx.debug'},
                                {'applicationId': 'io.github.muntashirakon.AppManager'},
                                {'applicationId': 'io.github.muntashirakon.AppManager.debug'},
                                {'artifactType': {'type': 'AAB', 'kind': 'Directory'}}, {'elements': []},
                                {'elements': valid['elements'] * 2}):
                    with self.subTest(changed=changed):
                        metadata.write_text(json.dumps({**valid, **changed}))
                        with self.assertRaises(ValueError):
                            ci.verify_preview(directory, output, signer)
                        self.assertFalse(output.exists())
                for name in ('../escape.apk', '/tmp/outside.apk', 'missing.apk', 'glob*.apk', 'bad\n.apk'):
                    with self.subTest(filename=name):
                        metadata.write_text(json.dumps({**valid, 'elements': [{**valid['elements'][0], 'outputFile': name}]}))
                        with self.assertRaises(ValueError):
                            ci.verify_preview(directory, output, signer)
                        self.assertFalse(output.exists())
                metadata.write_text(json.dumps({**valid, 'elements': [{**valid['elements'][0],
                    'filters': [{'filterType': 'ABI', 'value': 'x86_64'}]}]}))
                with self.assertRaises(ValueError):
                    ci.verify_preview(directory, output, signer)
                metadata.write_text(json.dumps(valid))
                extra = directory / 'stale.apk'
                extra.write_bytes(apk.read_bytes())
                with self.assertRaises(ValueError):
                    ci.verify_preview(directory, output, signer)
                extra.unlink()
                original = apk.read_bytes()
                apk.unlink()
                target = root / 'outside.apk'
                target.write_bytes(original)
                apk.symlink_to(target)
                with self.assertRaises(ValueError):
                    ci.verify_preview(directory, output, signer)
                apk.unlink()
                apk.write_bytes(b'corrupt')
                with self.assertRaises(zipfile.BadZipFile):
                    ci.verify_preview(directory, output, signer)
                self.assertFalse(output.exists())
                apk.write_bytes(original)
                metadata.unlink()
                with self.assertRaises(ValueError):
                    ci.verify_preview(directory, output, signer)
                self.assertFalse(output.exists())

    def test_m07_original_release_id_and_isolated_debug_suffix(self):
        gradle = (ROOT / 'app/build.gradle').read_text()
        # Keep a single literal application ID and a single debug suffix.
        # No flavor or release override is permitted by this source contract.
        ids = re.findall(r"(?m)^\s*applicationId\s+['\"]([^'\"]+)['\"]\s*$", gradle)
        suffixes = re.findall(r"(?m)^\s*applicationIdSuffix\s+['\"]([^'\"]+)['\"]\s*$", gradle)
        self.assertEqual(ids, ['io.github.muntashirakon.AppManager'])
        self.assertEqual(suffixes, ['.appmanagerx.debug'])
        self.assertRegex(gradle, r"(?s)defaultConfig\s*\{\s*(?://[^\n]*\n\s*)*applicationId\s+'io\.github\.muntashirakon\.AppManager'")
        self.assertRegex(gradle, r"(?s)debug\s*\{\s*applicationIdSuffix\s+'\.appmanagerx\.debug'")
        self.assertIn("namespace 'io.github.muntashirakon.AppManager'", gradle)
        self.assertNotIn('productFlavors', gradle)
        self.assertNotIn('shiroikuma.oyokanri', gradle)

    def test_compact_row_preserves_binding_contract_and_identity(self):
        res = ROOT / 'app/src/main/res'
        android = '{http://schemas.android.com/apk/res/android}'
        def by_id(path):
            return {el.get(android + 'id').split('/')[-1]: el for el in ET.parse(path).iter()
                    if el.get(android + 'id')}
        old = by_id(res / 'layout/item_main.xml')
        compact = by_id(res / 'layout/item_main_compact.xml')
        self.assertLessEqual(old.keys(), compact.keys())
        for name, element in old.items():
            if name != 'main_center_column':
                self.assertEqual(element.tag, compact[name].tag, name)
        for name in ('main_right_column', 'compact_action_strip', 'app_pane'):
            self.assertEqual(compact[name].get(android + 'visibility'), 'gone')
        for name in ('compact_details_action', 'icon', 'kill_badge', 'exempt_icon'):
            self.assertEqual(compact[name].get(android + 'layout_width'), '48dp')
            self.assertEqual(compact[name].get(android + 'layout_height'), '48dp')
        self.assertEqual(compact['compact_freeze_action'].get(android + 'minWidth'), '48dp')
        self.assertEqual(compact['label'].get(android + 'layout_weight'), '1')
        self.assertEqual(compact['profile_add_pill'].get(android + 'layout_width'), '48dp')
        java = ROOT / 'app/src/main/java/io/github/muntashirakon/AppManager'
        adapter = (java / 'main/MainRecyclerAdapter.java').read_text()
        self.assertIn('R.layout.item_main_compact : R.layout.item_main', adapter)
        self.assertIn('key.equals(mCompactControlsKey)', adapter)
        self.assertIn('holder.rightColumn.setVisibility(controlsOpen || lens', adapter)
        self.assertIn('holder.compactActionStrip.setVisibility(controlsOpen', adapter)
        self.assertIn('if (!holder.compact) applyColumnProportions', adapter)
        self.assertIn('super.onBindViewHolder(holder, position)', adapter)
        prefs = (java / 'main/MainLayoutPrefs.java').read_text()
        self.assertIn('getBoolean(KEY_COMPACT, true)', prefs)
        self.assertIn('putBoolean(KEY_COMPACT, compact)', prefs)
        self.assertIn('action_compact_rows', (res / 'menu/activity_main_actions.xml').read_text())
        gradle = (ROOT / 'app/build.gradle').read_text()
        self.assertIn("applicationId 'io.github.muntashirakon.AppManager'", gradle)
        self.assertIn("applicationIdSuffix '.appmanagerx.debug'", gradle)
        manifest = (ROOT / 'app/src/main/AndroidManifest.xml').read_text()
        for authority in ('file', 'shizuku', 'automation'):
            self.assertIn('android:authorities="${applicationId}.' + authority + '"', manifest)
        self.assertIn('shiroikuma.oyokanri.action.VT_SCAN', manifest)
        self.assertIn('shiroikuma.oyokanri.action.VT_SCAN',
                      (java / 'scanner/vt/VtContract.java').read_text())
        self.assertIn('shiroikuma.oyokanri', (java / 'processreaper/ForkFix.java').read_text())
        test_path = 'app/src/test/java/io/github/muntashirakon/AppManager/main/CompactMainRowTest.java'
        source = (ROOT / test_path).read_text()
        self.assertTrue(ci.JAVA_TEST.search(source))
        self.assertEqual(ci.JAVA_PACKAGE.search(source).group(1),
                         'io.github.muntashirakon.AppManager.main')
        # Native overlay validation precedes the staging of new files. CI24,
        # by design, only admits committed tests; check membership once tracked.
        if ci.git(ROOT, 'ls-files', '--', test_path) or os.environ.get('GITHUB_ACTIONS') == 'true':
            self.assertIn(('app', 'io.github.muntashirakon.AppManager.main.CompactMainRowTest'),
                          ci.roster(ROOT))

    def test_material_toolbar_preserves_actions_and_search_contract(self):
        res = ROOT / 'app/src/main/res'
        java = ROOT / 'app/src/main/java/io/github/muntashirakon/AppManager'
        android = '{http://schemas.android.com/apk/res/android}'
        app = '{http://schemas.android.com/apk/res-auto}'
        menu = ET.parse(res / 'menu/activity_main_actions.xml').getroot()
        items = {el.get(android + 'id').split('/')[-1]: el for el in menu.iter('item')}
        self.assertEqual(len(items), len(list(menu.iter('item'))))
        self.assertEqual(items['action_compact_toolbar'].get(android + 'checkable'), 'true')
        self.assertEqual(items['action_process_monitor'].get(app + 'actionLayout'),
                         '@layout/view_toolbar_monitor')
        activity = (java / 'main/MainActivity.java').read_text()
        self.assertIn('mTopToolbarSkin.configureMenu(menu, budget)', activity)
        for name in items:
            self.assertIn('R.id.' + name, activity, name)
        host = ET.parse(res / 'layout/view_main_top_toolbar.xml').getroot()
        self.assertEqual(host.tag, 'FrameLayout')
        self.assertEqual(host.get(android + 'layout_width'), 'match_parent')
        self.assertEqual(host.find('HorizontalScrollView').get(android + 'fillViewport'), 'true')
        self.assertIn('view_main_top_toolbar', (res / 'layout/activity_main.xml').read_text())
        skin = (java / 'main/MainToolbarSkin.java').read_text()
        self.assertIn('host.addView(toolbar, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(56)))', skin)
        self.assertIn('scroller.addView(toolbar, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(40)))', skin)
        self.assertIn('size(mode, dp(48), dp(48))', skin)
        self.assertIn('size(close, dp(48), dp(48))', skin)
        self.assertIn('text.setMinWidth(0)', skin)
        self.assertIn('action.setShowAsAction(direct ? MenuItem.SHOW_AS_ACTION_ALWAYS : MenuItem.SHOW_AS_ACTION_NEVER)', skin)
        self.assertIn('menu.findItem(R.id.action_process_monitor).setActionView((View) null)', skin)
        prefs = (java / 'main/MainLayoutPrefs.java').read_text()
        self.assertIn('getBoolean(KEY_COMPACT_TOOLBAR, true)', prefs)
        self.assertIn('putBoolean(KEY_COMPACT_TOOLBAR, compact)', prefs)
        self.assertIn('viewModel.getSearchType()', activity)
        sync = activity.split('private void syncSearchFromModel()', 1)[1].split('\n    }', 1)[0]
        self.assertLess(sync.index('mSearchDebouncer.unbind()'), sync.index('setQueryAndTypeSilently'))
        model = (java / 'main/MainViewModel.java').read_text()
        self.assertEqual(model.count('AdvancedSearchView.normalizeSearchType(searchType)'), 2)
        search = (java / 'misc/AdvancedSearchView.java').read_text()
        self.assertIn('if (!mSuppressQueryCallbacks && mOnQueryTextListener != null)', search)
        self.assertIn('menu.setGroupCheckable(0, true, true)', search)
        self.assertIn('MenuPills.show(popupMenu, v)', search)
        self.assertIn('finally {\n            mSuppressQueryCallbacks = false;', search)
        test_path = 'app/src/test/java/io/github/muntashirakon/AppManager/main/MainToolbarSkinTest.java'
        source = (ROOT / test_path).read_text()
        self.assertTrue(ci.JAVA_TEST.search(source))
        if ci.git(ROOT, 'ls-files', '--', test_path) or os.environ.get('GITHUB_ACTIONS') == 'true':
            self.assertIn(('app', 'io.github.muntashirakon.AppManager.main.MainToolbarSkinTest'), ci.roster(ROOT))

    def test_material_pane_preserves_existing_dispatch_and_isolation(self):
        main = ROOT / 'app/src/main/java/io/github/muntashirakon/AppManager/main'
        binder = (main / 'AppPaneBinder.java').read_text()
        adapter = (main / 'MainRecyclerAdapter.java').read_text()
        prefs = (main / 'MainLayoutPrefs.java').read_text()
        style = (main / 'MaterialAppPane.java').read_text()
        drag = (main / 'PillDragReorder.java').read_text()
        activity = (main / 'MainActivity.java').read_text()
        self.assertIn('AppPanePrefs.loadVisibleOrder(context)', binder)
        self.assertIn('RowPills.actionPill(context, title', binder)
        self.assertIn('style.action(key, title, AppPanePrefs.iconForKey(key), active)', binder)
        self.assertIn('AppPanePolicy.mergeOrder(current, placed, reordered)', binder)
        self.assertIn('flow.getParent() == content', binder)
        self.assertIn('AppNotesManager.getNote(context, item.packageName)', binder)
        self.assertIn('TextUtils.join(" · ", profiles)', binder)
        self.assertIn('expectedKey.equals(keyOf(current))', adapter)
        self.assertIn('AppPaneBinder.isActionAvailable(holder.itemView.getContext(), key, current)', adapter)
        self.assertIn('MainRecyclerAdapter.this.onPaneAction(key, current)', adapter)
        self.assertIn('mActivity.onPaneToggled(RecyclerView.NO_POSITION, false)', adapter)
        self.assertIn('onCurrentListChanged', adapter)
        self.assertIn('view.setMinHeight(dp(48))', style)
        self.assertIn('view.setMinWidth(dp(48))', style)
        self.assertIn('view.setSingleLine(false)', style)
        self.assertIn('ViewCompat.setAccessibilityHeading(view, true)', style)
        self.assertIn('container.post(event.getResult()', drag)
        self.assertIn('putBoolean(KEY_MATERIAL_PANE, material)', prefs)
        self.assertIn('MainLayoutPrefs.setMaterialPane(this, material)', activity)
        android = '{http://schemas.android.com/apk/res/android}'
        menu = ET.parse(ROOT / 'app/src/main/res/menu/activity_main_actions.xml').getroot()
        entry = next(el for el in menu.iter('item') if el.get(android + 'id') == '@+id/action_material_pane')
        self.assertEqual(entry.get(android + 'checkable'), 'true')
        test_path = 'app/src/test/java/io/github/muntashirakon/AppManager/main/ExpandedAppPaneTest.java'
        source = (ROOT / test_path).read_text()
        self.assertTrue(ci.JAVA_TEST.search(source))
        if ci.git(ROOT, 'ls-files', '--', test_path) or os.environ.get('GITHUB_ACTIONS') == 'true':
            self.assertIn(('app', 'io.github.muntashirakon.AppManager.main.ExpandedAppPaneTest'), ci.roster(ROOT))

    def test_temporary_fixtures_have_no_shared_absolute_output_paths(self):
        root = ROOT / 'app/src/test/java'
        forbidden = re.compile(r'"(?:file://)?/tmp(?:/|")|"/private/tmp(?:/|")')
        for path in sorted(root.rglob('*.java')):
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertIsNone(forbidden.search(path.read_text()),
                                  'Mutable fixture paths must use a per-test workspace')
        for name in ('TarUtilsTest', 'TBConverterTest', 'PathTest', 'SplitInputStreamTest',
                     'SplitOutputStreamTest', 'TarArchiveInputStreamTest', 'TarArchiveOutputStreamTest',
                     'BZip2CompressorInputStreamTest', 'BZip2CompressorOutputStreamTest',
                     'GzipCompressorInputStreamTest', 'GzipCompressorOutputStreamTest',
                     'ZipFileSystemTest', 'ZipDocumentFileTest', 'DexDocumentFileTest', 'SsaidSettingsTest'):
            files = list(root.rglob(name + '.java'))
            self.assertEqual(len(files), 1, name)
            source = files[0].read_text()
            self.assertIn('@Rule', source, name)
            self.assertIn('TemporaryFolder.builder().assureDeletion().build()', source, name)
            if name == 'PathTest':
                self.assertIn('workspace.newFolder("tmp")', source)
            else:
                self.assertIn('workspace.getRoot()', source, name)
        witness = root / 'io/github/muntashirakon/AppManager/utils/TemporaryFixtureIsolationTest.java'
        self.assertIn('cleanupRunsAfterFixtureSetupFailure', witness.read_text())
        if ci.git(ROOT, 'ls-files', '--', str(witness.relative_to(ROOT))) or os.environ.get('GITHUB_ACTIONS') == 'true':
            self.assertIn(('app', 'io.github.muntashirakon.AppManager.utils.TemporaryFixtureIsolationTest'), ci.roster(ROOT))

    def test_material_dialogs_are_scoped_and_reversible(self):
        root = ROOT / 'libcore/ui/src/main/java/io/github/muntashirakon/dialog'
        java = ROOT / 'app/src/main/java/io/github/muntashirakon/AppManager'
        policy = (root / 'DialogAppearance.java').read_text()
        self.assertIn('appmanagerx_material_dialogs_menus', policy)
        self.assertIn('getBoolean(KEY, true)', policy)
        self.assertIn('style(context, R.attr.amxDialogLightTheme) != 0', policy)
        self.assertIn('if (!isEnabled(context) || isMaterialSurface(context)) return context;', policy)
        self.assertIn('overrideThemeResId == 0 && !fullScreenMode', (root / 'AlertDialogBuilder.java').read_text())
        for name in ('ScrollableDialogBuilder', 'SearchableItemsDialogBuilder',
                     'SearchableMultiChoiceDialogBuilder', 'SearchableSingleChoiceDialogBuilder',
                     'TextInputDialogBuilder', 'TextInputDropdownDialogBuilder'):
            with self.subTest(builder=name):
                self.assertIn('DialogAppearance.isEnabled', (root / (name + '.java')).read_text())
        self.assertIn('DialogAppearance.isEnabled', (java / 'utils/ForkDialog.java').read_text())
        self.assertIn('DialogAppearance.isMaterialSurface', (java / 'utils/ForkViewInflater.java').read_text())
        menu = ET.parse(ROOT / 'app/src/main/res/menu/activity_main_actions.xml').getroot()
        android = '{http://schemas.android.com/apk/res/android}'
        entry = next(el for el in menu.iter('item') if el.get(android + 'id') == '@+id/action_material_dialogs_menus')
        self.assertEqual(entry.get(android + 'checkable'), 'true')

    def test_material_dialog_palette_and_confirmation_routes(self):
        styles = ET.parse(ROOT / 'app/src/main/res/values/amx_dialogs_menus.xml').getroot()
        def luma(color):
            channels = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
            linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels]
            return sum(w * v for w, v in zip((.2126, .7152, .0722), linear))
        for mode in ('Light', 'Dark'):
            style = styles.find(f"style[@name='ThemeOverlay.AppManager.Dialog.{mode}']")
            values = {el.attrib['name']: el.text for el in style.findall('item')}
            self.assertEqual(values['forkDialogBorderDrawable'], '@null')
            for fg, bg in (('colorOnSurface', 'colorSurface'), ('colorOnSurfaceVariant', 'colorSurface'),
                           ('colorPrimary', 'colorSurface'), ('colorError', 'colorSurface'),
                           ('colorOnPrimary', 'colorPrimary'), ('colorOnPrimaryContainer', 'colorPrimaryContainer')):
                a, b = sorted((luma(values[fg]), luma(values[bg])))
                self.assertGreaterEqual((b + .05) / (a + .05), 4.5, (mode, fg, bg))
        java = ROOT / 'app/src/main/java/io/github/muntashirakon/AppManager'
        batch = (java / 'main/BatchConfirmDialog.java').read_text()
        self.assertIn('.setNegativeButton(R.string.cancel, null)', batch)
        self.assertIn('if (!confirmed[0])', batch)
        self.assertIn('message.append("\\n").append(app[1])', batch)
        sort = (java / 'main/SortMenuPopup.java').read_text()
        self.assertIn('populateMaterialMenu', sort)
        self.assertIn('setGroupCheckable', sort)
        self.assertIn('mContent.setMinimumHeight(dp(48))', (java / 'utils/PillMenuItemView.java').read_text())
        witness = 'app/src/test/java/io/github/muntashirakon/AppManager/main/MaterialDialogsMenusTest.java'
        self.assertTrue(ci.JAVA_TEST.search((ROOT / witness).read_text()))
        if ci.git(ROOT, 'ls-files', '--', witness) or os.environ.get('GITHUB_ACTIONS') == 'true':
            self.assertIn(('app', 'io.github.muntashirakon.AppManager.main.MaterialDialogsMenusTest'), ci.roster(ROOT))

    def test_application_material_theme_resource_contract(self):
        root = ET.parse(ROOT / 'app/src/main/res/values/amx_app_theme.xml').getroot()
        styles = {e.attrib['name']: e for e in root.findall('style')}
        def values(name):
            e = styles[name]
            result = values(e.attrib['parent']) if e.attrib['parent'] in styles else {}
            result.update({item.attrib['name']: item.text for item in e.findall('item')})
            return result
        def luminance(color):
            channels = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
            return sum(w * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
                       for w, v in zip((.2126, .7152, .0722), channels))
        for mode in ('Light', 'Dark', 'Black'):
            name = 'AppTheme.AmxMaterial.' + mode
            theme = values(name)
            self.assertEqual(theme['materialFullScreenAlertDialogTheme'], '@style/' + name)
            self.assertEqual(theme['android:windowLightStatusBar'], 'true' if mode == 'Light' else 'false')
            self.assertEqual(theme['android:windowLightNavigationBar'], 'true' if mode == 'Light' else 'false')
            self.assertEqual(theme['forkBottomSheetBorderDrawable'], '@null')
            for fg, bg in (('colorOnSurface', 'colorSurface'), ('colorOnSurfaceVariant', 'colorSurface'),
                           ('colorPrimary', 'colorSurface'), ('colorOnPrimary', 'colorPrimary'),
                           ('colorOnPrimaryContainer', 'colorPrimaryContainer'), ('colorError', 'colorSurface'),
                           ('colorOnError', 'colorError'), ('colorOnErrorContainer', 'colorErrorContainer'),
                           ('colorOnSurfaceInverse', 'colorSurfaceInverse'), ('colorOnSurface', 'colorSurfaceContainer')):
                low, high = sorted((luminance(theme[fg]), luminance(theme[bg])))
                self.assertGreaterEqual((high + .05) / (low + .05), 4.5, (mode, fg, bg))
            self.assertEqual(values(name + '.Transparent')['android:windowBackground'], '@android:color/transparent')
            self.assertEqual(values(name + '.Floating')['android:windowIsTranslucent'], 'true')
            self.assertEqual(values('AppTheme.AmxSplash.' + mode)['postSplashScreenTheme'], '@style/' + name)
        self.assertEqual(values('AppTheme.AmxMaterial.Black')['colorSurface'], '#000000')
        java = ROOT / 'app/src/main/java/io/github/muntashirakon/AppManager'
        palette = (java / 'utils/appearance/MaterialPalette.java').read_text()
        attrs = set(re.findall(r'case "([^"\n]+)":', palette.split('Integer attribute', 1)[1]))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'generated'
            subprocess.run(['python3', '-B', str(ROOT / 'tools/fork_colour_roles.py'), '--out', str(out)],
                           cwd=ROOT, check=True, capture_output=True)
            generated = (out / 'java/io/github/muntashirakon/AppManager/utils/ForkItemRoles.java').read_text()
            mapped = re.findall(r'new ForkPalette.Item\([^\n]+, "([^"]+)"\)', generated)
            self.assertGreater(len(mapped), 50)
            self.assertFalse(set(mapped) - attrs, sorted(set(mapped) - attrs))

    def test_application_appearance_migration_and_original_preservation(self):
        java = ROOT / 'app/src/main/java/io/github/muntashirakon/AppManager'
        policy = (java / 'utils/appearance/MaterialAppearance.java').read_text()
        backup = (java / 'settings/SettingsBackupManager.java').read_text()
        self.assertIn('PREF_FILE = "shiroikuma_main_layout"', policy)
        self.assertIn('"shiroikuma_main_layout"', backup.split('APPEARANCE_PREFS =', 1)[1].split('MONITOR_PREFS', 1)[0])
        self.assertIn('"shiroikuma_colors"', backup.split('APPEARANCE_PREFS =', 1)[1].split('MONITOR_PREFS', 1)[0])
        migration = policy.split('public static void migrate', 1)[1].split('public static void setNightMode', 1)[0]
        for key in ('ORIGINAL', 'NIGHT', 'BLACK'):
            self.assertIn('if (!store.contains(' + key + '))', migration)
        self.assertNotIn('.clear()', migration)
        self.assertIn('MODE_NIGHT_FOLLOW_SYSTEM', policy)
        self.assertIn('MODE_NIGHT_AUTO_BATTERY', policy)
        self.assertIn('Build.VERSION_CODES.R && !sLoaderUnavailable', policy)
        fork = (java / 'utils/ForkPalette.java').read_text()
        self.assertIn('MaterialAppearance.markLoaderUnavailable()', fork)
        self.assertIn('res.removeLoaders((ResourcesLoader) old)', fork)
        self.assertNotIn('clearLoaders()', fork)
        colors = (java / 'fonts/ColorPrefs.java').read_text()
        self.assertIn('palette == null) return getStoredColor', colors)
        self.assertIn('ColorPrefs.getStoredColor', (java / 'fonts/FontsPreferences.java').read_text())
        settings = ET.parse(ROOT / 'app/src/main/res/xml/preferences_appearance.xml').getroot()
        app = '{http://schemas.android.com/apk/res-auto}'
        switch = next(e for e in settings.iter('SwitchPreferenceCompat') if e.get(app + 'key') == 'amx_original_skin')
        self.assertEqual(switch.get(app + 'persistent'), 'false')
        for name in ('MaterialPaletteTest', 'MaterialAppearanceTest'):
            witness = 'app/src/test/java/io/github/muntashirakon/AppManager/utils/appearance/' + name + '.java'
            self.assertTrue(ci.JAVA_TEST.search((ROOT / witness).read_text()))
            if ci.git(ROOT, 'ls-files', '--', witness) or os.environ.get('GITHUB_ACTIONS') == 'true':
                self.assertIn(('app', 'io.github.muntashirakon.AppManager.utils.appearance.' + name), ci.roster(ROOT))

    def test_role_generator_runs_on_source_without_mutating_it(self):
        src = ROOT/'app/src/main/res'
        def files_hash(root):
            return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in root.rglob('*') if p.is_file()}
        before = files_hash(src)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'generated'
            subprocess.run(['python3', '-B', str(ROOT/'tools/fork_colour_roles.py'), '--out', str(out)],
                           cwd=ROOT, check=True, capture_output=True)
            roles = ET.parse(out/'res/values/fork_item_roles.xml').getroot()
            names = [el.attrib['name'] for el in roles.findall('color')]
            self.assertGreater(len(names), 100)
            self.assertEqual(len(names), len(set(names)))
            java = (out/'java/io/github/muntashirakon/AppManager/utils/ForkItemRoles.java').read_text()
            self.assertEqual(set(names), set(re.findall(r'new ForkPalette.Item\("([^"]+)"', java)))
            for path in (out/'res/layout').glob('*.xml'):
                ET.parse(path)
        self.assertEqual(before, files_hash(src))


def load_tests(loader, tests, pattern):
    # Keep the existing Devtool and hosted test entry point, adding the
    # upstream review fixtures without changing required workflow IDs.
    from tests import (
        test_appmanagerx_branding,
        test_appmanagerx_dual_build,
        test_appmanagerx_identity,
        test_appmanagerx_installer_patch,
        test_appmanagerx_material_you,
        test_appmanagerx_patch_compat,
        test_appmanagerx_patches,
        test_appmanagerx_reconcile,
        test_appmanagerx_release_identity,
        test_appmanagerx_signing,
        test_appmanagerx_sync,
        test_appmanagerx_ui_guard,
    )
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_branding))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_sync))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_ui_guard))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_patches))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_installer_patch))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_material_you))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_patch_compat))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_dual_build))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_reconcile))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_identity))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_release_identity))
    tests.addTests(loader.loadTestsFromModule(test_appmanagerx_signing))
    return tests


if __name__ == '__main__':
    unittest.main()
