# SPDX-License-Identifier: GPL-3.0-or-later
"""Real verifier and Git orchestration tests; decoded XML fixtures, no local SDK."""
import io
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest.mock import patch

from tests import test_appmanagerx_dual_build as dual_fixtures
from tools import appmanagerx_dual_build as dual
from tools import appmanagerx_release_identity as release

ROOT = Path(__file__).resolve().parents[1]


def merged_fixture():
    # Source-derived controlled fixture, not a claim of actual AGP output.
    manifest = ET.fromstring((ROOT / 'app/src/main/AndroidManifest.xml').read_text().replace('${applicationId}', release.APP_ID))
    manifest.set('package', release.APP_ID)
    return manifest


def write_apk(root, marker):
    directory = root / 'app/build/outputs/apk/release'
    directory.mkdir(parents=True)
    apk = directory / 'app-arm64-v8a-release-unsigned.apk'
    jar = io.BytesIO()
    with zipfile.ZipFile(jar, 'w') as z:
        z.writestr('classes.dex', b'fixture')
    with zipfile.ZipFile(apk, 'w') as z:
        for name in ('AndroidManifest.xml', 'classes.dex', 'lib/arm64-v8a/libam.so', 'lib/arm64-v8a/librun_server.so'):
            z.writestr(name, marker)
        for name in ('assets/am.jar', 'assets/main.jar'):
            z.writestr(name, jar.getvalue())
    (directory / 'output-metadata.json').write_text(json.dumps({'version': 3, 'artifactType': {'type': 'APK', 'kind': 'Directory'},
        'variantName': 'release', 'applicationId': release.APP_ID,
        'elements': [{'type': 'ONE_OF_MANY', 'filters': [{'filterType': 'ABI', 'value': 'arm64-v8a'}], 'outputFile': apk.name}]}))
    return apk


class ReleaseTests(unittest.TestCase):
    def test_source_derived_valid_manifest_and_library_provider(self):
        m = merged_fixture()
        p = ET.SubElement(m.find('application'), 'provider')
        p.set(release.A + 'name', 'androidx.startup.InitializationProvider')
        p.set(release.A + 'authorities', release.APP_ID + '.androidx-startup')
        p.set(release.A + 'exported', 'false')
        result = release.manifest_identity(ET.tostring(m))
        self.assertEqual(result['application_id'], release.APP_ID)
        self.assertEqual(result['reviewed_aliases'], 5)
        self.assertEqual(len(result['provider_authorities']), 4)

    def test_wrong_actual_package_even_with_correct_metadata(self):
        for value in (release.OLD_ID, release.APP_ID + '.appmanagerx.debug', 'wrong.package'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'Wrong actual release package'):
                m = merged_fixture()
                m.set('package', value)
                release.manifest_identity(ET.tostring(m))

    def test_debuggable_or_testonly(self):
        for key in ('debuggable', 'testOnly'):
            m = merged_fixture()
            m.find('application').set(release.A + key, 'true')
            with self.assertRaisesRegex(ValueError, 'debuggable or test-only'):
                release.manifest_identity(ET.tostring(m))

    def test_provider_and_legacy_authority_refusals(self):
        for key, value in (('authorities', release.OLD_ID + '.file'), ('authorities', release.APP_ID + '.other'), ('exported', 'true'), ('grantUriPermissions', 'false')):
            m = merged_fixture()
            p = m.find('application/provider')
            p.set(release.A + key, value)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                release.manifest_identity(ET.tostring(m))

    def test_duplicate_authority_and_alias_refusal(self):
        m = merged_fixture()
        providers = m.findall('application/provider')
        providers[1].set(release.A + 'authorities', providers[0].get(release.A + 'authorities'))
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            release.manifest_identity(ET.tostring(m))
        m = merged_fixture()
        m.find('application/activity-alias').set(release.A + 'targetActivity', '.main.MainActivity')
        with self.assertRaisesRegex(ValueError, 'Wrong alias'):
            release.manifest_identity(ET.tostring(m))

    def test_receiver_action_and_legacy_protocol_refusal(self):
        for action in (release.APP_ID + '.action.RECORD_OR_STOP', release.OLD_ID + '.action.VT_SCAN'):
            m = merged_fixture()
            el = next(a for a in m.iter('action') if a.get(release.A + 'name') == action)
            el.set(release.A + 'name', 'wrong.action')
            with self.assertRaises(ValueError):
                release.manifest_identity(ET.tostring(m))

    def test_unresolved_placeholder_and_old_permission(self):
        for name in ('${applicationId}.p', release.OLD_ID + '.permission.TEST'):
            m = merged_fixture()
            ET.SubElement(m, 'uses-permission').set(release.A + 'name', name)
            with self.assertRaises(ValueError):
                release.manifest_identity(ET.tostring(m))

    def test_dtd_refused(self):
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            release.manifest_identity(b'<!DOCTYPE manifest [<!ENTITY a "x">]><manifest/>')

    def test_real_archive_discovery_and_analyzer_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apk = write_apk(root, b'one')
            analyzer = root / 'fixture-analyzer'
            xml = root / 'decoded.xml'
            xml.write_bytes(ET.tostring(merged_fixture()))
            analyzer.write_text('#!/bin/sh\n[ "$1" = manifest ] && [ "$2" = print ] && cat "$(dirname "$0")/decoded.xml"\n')
            analyzer.chmod(0o755)
            self.assertEqual(release.evidence(root, analyzer)['sha256'], release.hash_file(apk))
            m = merged_fixture()
            m.set('package', release.OLD_ID)
            xml.write_bytes(ET.tostring(m))
            with self.assertRaisesRegex(ValueError, 'Wrong actual release package'):
                release.evidence(root, analyzer)
            analyzer.write_text('#!/bin/sh\nexit 17\n')
            with self.assertRaises(dual.subprocess.CalledProcessError):
                release.evidence(root, analyzer)
            (apk.parent / 'unexpected.apk').write_bytes(b'extra')
            with self.assertRaisesRegex(ValueError, 'ambiguous'):
                release.discover_release(apk.parent)

    def test_release_workflow_required_and_unsigned_not_published(self):
        workflow = (ROOT / '.github/workflows/tests.yml').read_text()
        self.assertEqual(workflow.count(':app:assembleRelease'), 2)
        self.assertEqual(workflow.count('--kind release'), 1)
        self.assertLess(workflow.index('Verify Android SDK'), workflow.index(':app:assembleRelease'))
        self.assertLess(workflow.rindex(':app:assembleRelease'), workflow.index('--kind release'))
        self.assertIn('AppManagerX-dual-release-identity-attempt-', workflow)
        self.assertNotIn('outputs/apk/release', workflow)
        self.assertNotIn('continue-on-error:', workflow)

    def test_actual_dual_git_receipt_and_failed_manifest_no_receipt(self):
        fixture = dual_fixtures.StageTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.stage()
        write_apk(fixture.source, b'plain')
        write_apk(fixture.dest, b'patched')
        analyzer = fixture.dest.parent / 'fixture-analyzer'
        xml = fixture.dest.parent / 'decoded.xml'
        xml.write_bytes(ET.tostring(merged_fixture()))
        analyzer.write_text('#!/bin/sh\ncat "$(dirname "$0")/decoded.xml"\n')
        analyzer.chmod(0o755)
        output = fixture.dest.parent / 'release.json'
        env = {'GITHUB_SHA': fixture.base, 'GITHUB_REPOSITORY': 'Mikeyphw/AppManagerX',
               'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '2'}
        with patch.dict(os.environ, env):
            result = dual.qualify(fixture.source, fixture.dest, fixture.base, 'release', output, analyzer=analyzer)
            self.assertEqual(json.loads(output.read_text()), result)
            self.assertFalse(result['release_qualified'])
            self.assertFalse(result['device_qualified'])
            self.assertNotEqual(result['unpatched']['tree'], result['patched']['tree'])
            self.assertEqual(result['patched']['release_manifest']['application_id'], release.APP_ID)
            m = merged_fixture()
            m.set('package', release.OLD_ID)
            xml.write_bytes(ET.tostring(m))
            bad = output.with_name('bad.json')
            with self.assertRaises(ValueError):
                dual.qualify(fixture.source, fixture.dest, fixture.base, 'release', bad, analyzer=analyzer)
            self.assertFalse(bad.exists())
