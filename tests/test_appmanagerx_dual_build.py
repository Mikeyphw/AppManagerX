# SPDX-License-Identifier: GPL-3.0-or-later
"""Real Git staging and evidence failure paths; never invokes Gradle."""
import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tests import test_appmanagerx_patches as fixtures
from tools import appmanagerx_ci as ci
from tools import appmanagerx_dual_build as dual
from tools import appmanagerx_sync as sync

ROOT = Path(__file__).resolve().parents[1]


class StageTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PatchTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.source = self.f.repo.resolve()
        self.dest_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.dest_tmp.cleanup)
        self.dest = Path(self.dest_tmp.name).resolve() / 'patched'
        self.f.write('tools/appmanagerx_upstream.json', json.dumps({
            'schema': 'appmanagerx.upstream-policy.v1', 'upstream': sync.UPSTREAM,
            'reviewed_custom': self.f.base, 'reviewed_master': self.f.base}).encode())
        self.f.write('.gitignore', b'build/\n')
        self.base = self.f.catalog()
        self.f.git('checkout', '--detach', self.base)
        self.f.git('branch', '-f', 'master', self.f.base)

    def stage(self):
        return dual.stage(self.source, self.dest, self.base)

    def test_exact_isolated_stage_and_original_unchanged(self):
        before = self.f.snapshot()
        result = self.stage()
        self.assertEqual(result['source'], self.base)
        self.assertEqual(result['version_base'], self.f.base)
        self.assertEqual(result['selected_features'], ['cleanup'])
        self.assertEqual(result['tree'], dual.out(self.dest, 'write-tree'))
        self.assertNotEqual(result['tree'], result['source_tree'])
        self.assertEqual((self.dest / fixtures.TARGET).read_bytes(), b'class Example { int value; }\n')
        self.assertTrue((self.dest / fixtures.NEW).is_file())
        self.assertEqual(dual.variant_state(self.source, self.dest, self.base, 'default'), result)
        self.assertEqual(dual.variant_state(self.source, self.source, self.base, 'none')['tree'], result['source_tree'])
        self.assertEqual(self.f.snapshot(), before)

    def test_refuse_existing_stage_preserves_it(self):
        self.dest.mkdir()
        (self.dest / 'keep').write_text('existing')
        with self.assertRaises(FileExistsError):
            self.stage()
        self.assertEqual((self.dest / 'keep').read_text(), 'existing')

    def test_dirty_source_refused_before_stage(self):
        self.f.write(fixtures.TARGET, b'drift')
        with self.assertRaisesRegex(dual.BuildRefused, 'Tracked file drift'):
            self.stage()
        self.assertFalse(self.dest.exists())

    def test_stage_source_mismatch(self):
        with self.assertRaisesRegex(dual.BuildRefused, 'HEAD mismatch'):
            dual.stage(self.source, self.dest, self.f.base)
        self.assertFalse(self.dest.exists())

    def test_index_and_worktree_drift(self):
        self.stage()
        (self.dest / fixtures.TARGET).write_bytes(b'drift')
        with self.assertRaisesRegex(dual.BuildRefused, 'Tracked file drift'):
            dual.variant_state(self.source, self.dest, self.base, 'default')
        dual.out(self.dest, 'add', '--', fixtures.TARGET)
        with self.assertRaisesRegex(dual.BuildRefused, 'Staged tree mismatch'):
            dual.variant_state(self.source, self.dest, self.base, 'default')

    def test_mode_and_untracked_drift(self):
        self.stage()
        path = self.dest / fixtures.TARGET
        path.chmod(0o755)
        with self.assertRaisesRegex(dual.BuildRefused, 'Executable mode drift'):
            dual.variant_state(self.source, self.dest, self.base, 'default')
        path.chmod(0o644)
        (self.dest / 'untracked').write_bytes(b'no')
        with self.assertRaisesRegex(dual.BuildRefused, 'untracked'):
            dual.variant_state(self.source, self.dest, self.base, 'default')

    def test_version_mirror_drift(self):
        self.stage()
        dual.out(self.dest, 'update-ref', 'refs/heads/master', self.base)
        with self.assertRaisesRegex(dual.BuildRefused, 'version mirror mismatch'):
            dual.variant_state(self.source, self.dest, self.base, 'default')

    def test_patch_conflict_cleans_only_new_stage(self):
        self.f.write(fixtures.TARGET, b'upstream drift\n')
        self.base = self.f.commit('drift')
        before = self.f.snapshot()
        with self.assertRaisesRegex(ValueError, 'before image drift'):
            self.stage()
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.f.snapshot(), before)

    def test_stage_overlap_refused(self):
        with self.assertRaisesRegex(dual.BuildRefused, 'overlaps'):
            dual.stage(self.source, self.source / 'stage', self.base)

    def test_real_submodule_clone_and_drift(self):
        # A genuine locally cloned submodule with a pinned Gitlink.
        sub = Path(self.dest_tmp.name).resolve() / 'sub'
        sub.mkdir()
        dual.out(sub, 'init', '--template=')
        dual.out(sub, 'config', 'user.name', 'Fixture')
        dual.out(sub, 'config', 'user.email', 'fixture@example.invalid')
        (sub / 'data').write_text('submodule bytes')
        dual.out(sub, 'add', 'data')
        dual.out(sub, 'commit', '-m', 'submodule')
        sha = dual.out(sub, 'rev-parse', 'HEAD')
        dual.out(self.source, '-c', 'protocol.file.allow=always', 'submodule', 'add', str(sub), 'scripts/module')
        self.base = self.f.commit('submodule')
        result = self.stage()
        self.assertEqual(result['submodules'], {'scripts/module': sha})
        self.assertEqual((self.dest / 'scripts/module/data').read_text(), 'submodule bytes')
        (self.dest / 'scripts/module/data').write_text('changed')
        with self.assertRaisesRegex(dual.BuildRefused, 'Tracked file drift'):
            dual.variant_state(self.source, self.dest, self.base, 'default')
        self.assertEqual((self.source / 'scripts/module/data').read_text(), 'submodule bytes')

    def test_missing_submodule_refused(self):
        # Record a gitlink without materializing its checkout.
        self.f.git('update-index', '--add', '--cacheinfo', f'160000,{self.f.base},scripts/missing')
        self.f.git('commit', '-m', 'gitlink')
        self.base = dual.out(self.source, 'rev-parse', 'HEAD')
        with self.assertRaisesRegex(dual.BuildRefused, 'Submodule not checked out'):
            self.stage()
        self.assertFalse(self.dest.exists())

    def test_qualification_requires_hosted_identity(self):
        self.stage()
        output = self.dest.parent / 'receipt.json'
        with patch.dict(os.environ, {'GITHUB_SHA': self.base, 'GITHUB_REPOSITORY': 'wrong/repo',
                                    'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '1'}), self.assertRaises(ValueError):
            dual.qualify(self.source, self.dest, self.base, 'lint', output)
        self.assertFalse(output.exists())

    def test_dual_tests_receipt_binds_both_apks_and_rosters(self):
        self.stage()
        signer = self.dest.parent / 'fixture-signer'
        signer.write_text('#!/bin/sh\nexit 0\n')
        signer.chmod(0o755)
        apks = []
        for root, classes in ((self.source, ['p.BaseTest']),
                              (self.dest, ['p.BaseTest', 'p.PatchTest'])):
            for variant in ('Debug', 'Release'):
                for cls in classes:
                    report = root / f'app/build/test-results/test{variant}UnitTest/TEST-{cls}.xml'
                    report.parent.mkdir(parents=True, exist_ok=True)
                    report.write_text(f'<testsuite tests="1" failures="0" errors="0"><testcase classname="{cls}" name="test"/></testsuite>')
            folder = root / 'app/build/outputs/apk/debug'
            folder.mkdir(parents=True)
            apk = folder / 'fixture.apk'
            apks.append(apk)
            jar = io.BytesIO()
            with zipfile.ZipFile(jar, 'w') as z:
                z.writestr('classes.dex', b'fixture')
            with zipfile.ZipFile(apk, 'w') as z:
                for name in ('AndroidManifest.xml', 'classes.dex', 'lib/arm64-v8a/libam.so', 'lib/arm64-v8a/librun_server.so'):
                    z.writestr(name, str(len(classes)).encode())
                for name in ('assets/am.jar', 'assets/main.jar'):
                    z.writestr(name, jar.getvalue())
            (folder / 'output-metadata.json').write_text(json.dumps({'version': 3, 'artifactType': {'type': 'APK', 'kind': 'Directory'},
                'variantName': 'debug', 'applicationId': 'io.github.muntashirakon.AppManager.appmanagerx.debug',
                'elements': [{'type': 'SINGLE', 'filters': [], 'outputFile': apk.name}]}))
        output = self.dest.parent / 'tests-receipt.json'
        def roster(root):
            return [('app', 'p.BaseTest')] + ([('app', 'p.PatchTest')] if root == self.dest else [])
        with patch.object(ci, 'roster', side_effect=roster), patch.dict(os.environ, {
                'GITHUB_SHA': self.base, 'GITHUB_REPOSITORY': 'Mikeyphw/AppManagerX',
                'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '2'}):
            result = dual.qualify(self.source, self.dest, self.base, 'tests', output, signer)
            self.assertEqual(result, json.loads(output.read_text()))
            self.assertEqual(result['unpatched']['jvm']['classes_per_variant'], 1)
            self.assertEqual(result['patched']['jvm']['classes_per_variant'], 2)
            self.assertEqual(result['patched']['apk']['sha256'], hashlib.sha256(apks[1].read_bytes()).hexdigest())
            for apk in apks:
                metadata = apk.parent / 'output-metadata.json'
                original = metadata.read_bytes()
                stale = json.loads(original)
                stale['applicationId'] = 'shiroikuma.oyokanri.appmanagerx.debug'
                metadata.write_text(json.dumps(stale))
                try:
                    with self.assertRaises(ValueError):
                        dual.qualify(self.source, self.dest, self.base, 'tests', output.with_name('stale.json'), signer)
                    self.assertFalse(output.with_name('stale.json').exists())
                finally:
                    metadata.write_bytes(original)
            apks[1].write_bytes(apks[0].read_bytes())
            with self.assertRaisesRegex(dual.BuildRefused, 'APK bytes identical'):
                dual.qualify(self.source, self.dest, self.base, 'tests', output.with_name('bad.json'), signer)
            self.assertFalse(output.with_name('bad.json').exists())

    def test_real_dual_lint_receipt_and_new_error_refusal(self):
        self.stage()
        for root in (self.source, self.dest):
            report = root / 'app/build/reports/lint-results-debug.xml'
            report.parent.mkdir(parents=True)
            report.write_text('<issues/>')
        output = self.dest.parent / 'receipt.json'
        with patch.dict(os.environ, {'GITHUB_SHA': self.base, 'GITHUB_REPOSITORY': 'Mikeyphw/AppManagerX',
                                    'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '2'}):
            result = dual.qualify(self.source, self.dest, self.base, 'lint', output)
            self.assertEqual(json.loads(output.read_text()), result)
            self.assertEqual(result['attempt'], '2')
            self.assertFalse(result['device_qualified'])
            with self.assertRaises(FileExistsError):
                dual.qualify(self.source, self.dest, self.base, 'lint', output)
            report.write_text('<issues><issue id="Error" severity="Error" message="new"/></issues>')
            with self.assertRaisesRegex(dual.BuildRefused, 'introduced lint'):
                dual.qualify(self.source, self.dest, self.base, 'lint', output.with_name('bad.json'))
            self.assertFalse(output.with_name('bad.json').exists())


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write_report(self, variant, cls='p.ExampleTest', failed=False):
        path = self.root / f'app/build/test-results/test{variant}UnitTest/TEST-{cls}.xml'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'<testsuite tests="1" failures="{int(failed)}" errors="0"><testcase classname="{cls}" name="test"/></testsuite>')
        return path

    def test_both_jvm_variants_required(self):
        with patch.object(ci, 'roster', return_value=[('app', 'p.ExampleTest')]):
            self.write_report('Debug')
            with self.assertRaisesRegex(dual.BuildRefused, 'Release JVM roster mismatch'):
                dual.test_evidence(self.root)
            path = self.write_report('Release')
            evidence = dual.test_evidence(self.root)
            self.assertEqual(evidence['classes_per_variant'], 1)
            self.assertEqual(evidence['reports'][path.relative_to(self.root).as_posix()], hashlib.sha256(path.read_bytes()).hexdigest())
            self.write_report('Release', failed=True)
            with self.assertRaisesRegex(ValueError, 'JUnit suite failed'):
                dual.test_evidence(self.root)

    def test_jvm_roster_rejects_extra_report(self):
        with patch.object(ci, 'roster', return_value=[('app', 'p.ExampleTest')]):
            self.write_report('Debug')
            self.write_report('Release')
            self.write_report('Debug', 'p.StaleTest')
            with self.assertRaisesRegex(dual.BuildRefused, 'Debug JVM roster mismatch'):
                dual.test_evidence(self.root)

    def test_lint_requires_xml_and_comparable_inventory(self):
        with self.assertRaisesRegex(dual.BuildRefused, 'Missing app lint XML'):
            dual.lint_evidence(self.root)
        with self.assertRaisesRegex(dual.BuildRefused, 'inventory differs'):
            dual.compare_lint({'reports': {'a': ''}}, {'reports': {'b': ''}})

    def test_lint_normalizes_checkout_path_and_counts_errors(self):
        records = []
        for name in ('unpatched', 'patched'):
            root = self.root / name
            path = root / 'app/build/reports/lint-results-debug.xml'
            path.parent.mkdir(parents=True)
            path.write_text(f'<issues><issue id="Known" severity="Error" message="existing"><location file="{root}/app/src/File.java" line="42"/></issue></issues>')
            records.append(dual.lint_evidence(root))
        dual.compare_lint(*records)
        error = next(iter(records[1]['error_fingerprints']))
        records[1]['error_fingerprints'][error] += 1
        with self.assertRaisesRegex(dual.BuildRefused, 'introduced lint'):
            dual.compare_lint(*records)

    def test_lint_xml_rejects_doctype(self):
        path = self.root / 'app/build/reports/lint-results.xml'
        path.parent.mkdir(parents=True)
        path.write_text('<!DOCTYPE issues [<!ENTITY x "unsafe">]><issues/>')
        with self.assertRaisesRegex(dual.BuildRefused, 'Unsafe lint XML'):
            dual.lint_evidence(self.root)

    def test_apk_actual_archive_and_signer_exit(self):
        directory = self.root / 'app/build/outputs/apk/debug'
        directory.mkdir(parents=True)
        apk = directory / 'preview.apk'
        jar = io.BytesIO()
        with zipfile.ZipFile(jar, 'w') as z:
            z.writestr('classes.dex', b'dex')
        with zipfile.ZipFile(apk, 'w') as z:
            for name in ('AndroidManifest.xml', 'classes.dex', 'lib/arm64-v8a/libam.so', 'lib/arm64-v8a/librun_server.so'):
                z.writestr(name, b'fixture')
            for name in ('assets/am.jar', 'assets/main.jar'):
                z.writestr(name, jar.getvalue())
        (directory / 'output-metadata.json').write_text(json.dumps({'version': 3, 'artifactType': {'type': 'APK', 'kind': 'Directory'},
            'variantName': 'debug', 'applicationId': 'io.github.muntashirakon.AppManager.appmanagerx.debug',
            'elements': [{'type': 'SINGLE', 'filters': [], 'outputFile': apk.name}]}))
        signer = self.root / 'fixture-signer'
        signer.write_text('#!/bin/sh\nexit 0\n')
        signer.chmod(0o755)
        self.assertEqual(dual.apk_evidence(self.root, signer)['sha256'], hashlib.sha256(apk.read_bytes()).hexdigest())
        signer.write_text('#!/bin/sh\nexit 17\n')
        with self.assertRaises(dual.subprocess.CalledProcessError):
            dual.apk_evidence(self.root, signer)

    def test_required_workflows_both_variants_and_preserved_gates(self):
        for name, kind in (('tests', 'tests'), ('lint', 'lint')):
            body = (ROOT / f'.github/workflows/{name}.yml').read_text()
            self.assertEqual(body.count('appmanagerx_dual_build.py stage'), 1)
            commands = [line for line in body.splitlines() if 'appmanagerx_dual_build.py qualify' in line]
            self.assertEqual(len(commands), 2 if name == 'tests' else 1)
            self.assertEqual(sum(f'--kind {kind} ' in line for line in commands), 1)
            self.assertEqual(sum('--kind release ' in line for line in commands), int(name == 'tests'))
            self.assertEqual(body.count('working-directory: ${{ runner.temp }}/amx-patched'), 2 if name == 'tests' else 1)
            self.assertEqual(body.count('./gradlew --no-daemon --no-parallel --no-build-cache'), 2)
            self.assertLess(body.index('appmanagerx_dual_build.py stage'), body.index('./gradlew'))
            self.assertLess(body.rindex('./gradlew'), body.index('appmanagerx_dual_build.py qualify'))
            self.assertNotIn('continue-on-error:', body)
        body = (ROOT / '.github/workflows/tests.yml').read_text()
        self.assertIn('name: AppManagerX-preview-arm64-v8a-unpatched', body)
        self.assertIn('name: AppManagerX-preview-arm64-v8a\n', body)
        self.assertLess(body.index('appmanagerx_dual_build.py qualify'), body.index('name: AppManagerX-preview-arm64-v8a'))


if __name__ == '__main__':
    unittest.main()
