# SPDX-License-Identifier: GPL-3.0-or-later
"""Review actual Git trees; never mistake preview compatibility for acceptance."""
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import test_appmanagerx_patches as fixtures
from tools import appmanagerx_patch_compat as compat
from tools import appmanagerx_patches as patches
from tools import appmanagerx_sync as sync
from tools import appmanagerx_ui_guard as guard


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PatchTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.f = self.fixture

    def review(self, catalog, base=None, status='MERGE_REVIEW_REQUIRED'):
        before = self.f.snapshot()
        # Isolate new objects from the original repository. No candidate checkout.
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            sync.git(repo, 'init', '--bare', '--template=', '--object-format=sha1')
            (repo / 'objects/info/alternates').write_text(str(self.f.repo / '.git/objects') + '\n')
            tree = sync.tree(repo, base or catalog) if status not in ('UI_REVIEW_REQUIRED', 'CONFLICT_REVIEW_REQUIRED') else None
            result = {'status': status, 'candidate_tree': tree, 'tips': {'custom': {'commit': catalog}},
                      'merge_authorized': False, 'hosted_acceptance': 'NOT_RUN'}
            report = compat.protect_review(repo, result)
            for selection in [report['patch_compatibility']['default'], *report['patch_compatibility']['optional']]:
                if selection and selection['patched_tree']:
                    self.assertEqual(sync.git(repo, 'cat-file', '-t', selection['patched_tree']).stdout, b'tree\n')
            self.assertEqual(sync.git(repo, 'show-ref', allowed=(0, 1)).stdout, b'')
        self.assertEqual(self.f.snapshot(), before)
        self.assertFalse(report['merge_authorized'])
        self.assertEqual(report['patch_compatibility']['hosted_acceptance'], 'NOT_RUN')
        return report

    def assert_blocked(self, report, status):
        self.assertEqual(report['status'], 'PATCH_REVIEW_REQUIRED')
        self.assertIsNone(report['candidate_tree'])
        evidence = report['patch_compatibility']
        self.assertIsNone(evidence['unpatched_tree'])
        self.assertEqual(evidence['status'], status)
        for selection in [evidence['default'], *evidence['optional']]:
            if selection:
                self.assertIsNone(selection['patched_tree'])
                self.assertEqual(selection['patches'], [])
        return evidence

    def test_compatible_distinct_trees_and_determinism(self):
        catalog = self.f.catalog()
        result = self.review(catalog)
        evidence = result['patch_compatibility']
        self.assertEqual(evidence['status'], 'COMPATIBLE')
        self.assertEqual(evidence['unpatched_tree'], result['candidate_tree'])
        self.assertNotEqual(evidence['default']['patched_tree'], result['candidate_tree'])
        self.assertEqual(evidence['default'], evidence['optional'][0])
        self.assertEqual(evidence['catalog_commit'], catalog)
        self.assertEqual(result, self.review(catalog))

    def test_unrelated_upstream_change_is_compatible(self):
        catalog = self.f.catalog()
        self.f.write('other.txt', b'upstream change\n')
        base = self.f.commit('unrelated upstream')
        result = self.review(catalog, base)
        self.assertEqual(result['candidate_tree'], sync.tree(self.f.repo, base))
        self.assertEqual(result['patch_compatibility']['status'], 'COMPATIBLE')
        self.assertNotEqual(result['patch_compatibility']['default']['patched_tree'],
                            self.review(catalog)['patch_compatibility']['default']['patched_tree'])

    def test_changed_preimage_blocks_without_tree(self):
        catalog = self.f.catalog()
        self.f.write(fixtures.TARGET, b'class Example { int upstream; }\n')
        report = self.assert_blocked(self.review(catalog, self.f.commit('drift')), 'REVIEW_REQUIRED')
        self.assertEqual(report['default']['status'], 'PREIMAGE_REVIEW_REQUIRED')
        self.assertEqual(report['default']['preimage_drift'], [fixtures.TARGET])

    def test_all_exact_postimages_require_retirement_review(self):
        catalog = self.f.catalog()
        self.f.write(fixtures.TARGET, b'class Example { int value; }\n')
        self.f.write(fixtures.NEW, b'class ExampleTest {}\n')
        report = self.assert_blocked(self.review(catalog, self.f.commit('incorporated')), 'REVIEW_REQUIRED')
        self.assertEqual(report['default']['status'], 'EXACT_POSTIMAGE_REVIEW_REQUIRED')
        self.assertEqual(report['default']['exact_postimages'], sorted([fixtures.TARGET, fixtures.NEW]))

    def test_partial_postimage_is_not_redundant(self):
        catalog = self.f.catalog()
        self.f.write(fixtures.NEW, b'class ExampleTest {}\n')
        report = self.assert_blocked(self.review(catalog, self.f.commit('partial')), 'REVIEW_REQUIRED')
        self.assertEqual(report['default']['status'], 'PREIMAGE_REVIEW_REQUIRED')
        self.assertEqual(report['default']['exact_postimages'], [fixtures.NEW])

    def test_disabled_patch_still_checked(self):
        self.f.feature['default'] = False
        catalog = self.f.catalog()
        self.f.write(fixtures.TARGET, b'changed\n')
        report = self.assert_blocked(self.review(catalog, self.f.commit('drift')), 'REVIEW_REQUIRED')
        self.assertEqual(report['default']['status'], 'COMPATIBLE')
        self.assertEqual(report['optional'][0]['status'], 'PREIMAGE_REVIEW_REQUIRED')
        self.assertEqual(report['default']['selected_features'], [])

    def test_invalid_disabled_payload_refuses(self):
        self.f.feature['default'] = False
        catalog = self.f.catalog(data=self.f.payload + b'\n')
        report = self.assert_blocked(self.review(catalog), 'REFUSED')
        self.assertIn('digest mismatch', report['reason'])

    def test_wrong_postimage_refuses_even_when_preimages_match(self):
        self.f.feature['patches'][0]['changes'][fixtures.TARGET]['after'] = self.f.pin(b'not actual postimage\n')
        report = self.assert_blocked(self.review(self.f.catalog()), 'REVIEW_REQUIRED')
        self.assertEqual(report['default']['status'], 'PATCH_REFUSED')
        self.assertIn('after image drift', report['default']['reason'])

    def test_symlink_cannot_be_redundancy_evidence(self):
        catalog = self.f.catalog()
        (self.f.repo / fixtures.TARGET).unlink()
        (self.f.repo / fixtures.TARGET).symlink_to('Example.java')
        report = self.assert_blocked(self.review(catalog, self.f.commit('symlink')), 'REVIEW_REQUIRED')
        self.assertEqual(report['default']['status'], 'PREIMAGE_REVIEW_REQUIRED')

    def test_existing_ui_or_conflict_refusal_not_overridden(self):
        for status in ('UI_REVIEW_REQUIRED', 'CONFLICT_REVIEW_REQUIRED'):
            with self.subTest(status=status):
                # Missing catalog would refuse if read: earlier gates win.
                result = self.review(self.f.base, status=status)
                self.assertEqual(result['status'], status)
                self.assertEqual(result['patch_compatibility']['status'], 'NO_CANDIDATE')
                self.assertIsNone(result['candidate_tree'])

    def test_empty_catalog_compatible(self):
        result = self.review(self.f.catalog([]), status='ALREADY_INTEGRATED')
        report = result['patch_compatibility']
        self.assertEqual(report['status'], 'COMPATIBLE')
        self.assertEqual(report['default']['patched_tree'], report['unpatched_tree'])
        self.assertEqual(report['optional'], [])

    def test_inconsistent_sequence_refuses(self):
        second = dict(self.f.feature['patches'][0], file='patches/cleanup/0002-repeat.patch')
        self.f.feature['patches'].append(second)
        report = self.assert_blocked(self.review(self.f.catalog(extra=(second['file'], self.f.payload))), 'REFUSED')
        self.assertIn('Inconsistent ordered', report['reason'])

    def test_cli_patch_review_requires_nonzero_exit(self):
        with patch.object(sync, 'scan', return_value={'status': 'PATCH_REVIEW_REQUIRED'}), \
                patch('sys.argv', ['appmanagerx_sync.py', '--expected-custom', self.f.base]), \
                patch('builtins.print'):
            self.assertEqual(sync.main(), 1)

    def test_conflicting_default_features_refuse(self):
        second = json.loads(json.dumps(self.f.feature))
        second['id'] = 'other'
        second['patches'][0]['file'] = 'patches/other/0001-other.patch'
        catalog = self.f.catalog([self.f.feature, second], extra=(second['patches'][0]['file'], self.f.payload))
        report = self.assert_blocked(self.review(catalog), 'REFUSED')
        self.assertIn('Inconsistent ordered', report['reason'])

    def test_catalog_is_current_not_candidate(self):
        catalog = self.f.catalog()
        # This is also rejected by the P02 control guard in the actual scan.
        # Compatibility always reads the old committed catalog independently.
        self.f.write(patches.CATALOG, b'{"schema":"appmanagerx.patch-catalog.v1","features":[]}')
        new_base = self.f.commit('candidate replaces catalog')
        report = self.assert_blocked(self.review(catalog, new_base), 'REFUSED')
        self.assertEqual(report['catalog_commit'], catalog)
        self.assertEqual(report['changed_patch_controls'], [patches.CATALOG])
        self.assertEqual(report['catalog_sha256'], hashlib.sha256(self.f.git('show', catalog + ':' + patches.CATALOG)).hexdigest())

    def test_unlisted_candidate_payload_refuses(self):
        catalog = self.f.catalog()
        self.f.write('patches/new/0001-extra.patch', b'unreviewed patch')
        evidence = self.assert_blocked(self.review(catalog, self.f.commit('extra payload')), 'REFUSED')
        self.assertIn('patches/new/0001-extra.patch', evidence['changed_patch_controls'])

    def test_real_scan_with_both_guards_and_remote_readback(self):
        # Real fork ancestry, merge-tree, UI inventory, catalog and patch
        # execution; replace only the public remote transport with local Git.
        f = self.f
        master = f.base
        f.write('app/ui', b'custom UI\n')
        m05 = f.commit('reviewed UI')
        catalog = f.catalog()
        pins = {'app/ui': guard.worktree_entry(f.repo, 'app/ui')}
        manifest = {'schema': 'appmanagerx.ui-pins.v1', 'upstream_base': master,
                    'inventory_commit': m05, 'paths': pins}
        controls = tuple(p for p in guard.CONTROLS if not p.startswith('patches/')) + (fixtures.PAYLOAD,)
        for path in controls:
            if not (f.repo / path).exists():
                f.write(path, json.dumps(manifest).encode() if path == guard.MANIFEST else b'reviewed control')
        current = f.commit('complete reviewed controls')
        f.git('checkout', '--detach', master)
        f.write('new-upstream.txt', b'upstream addition\n')
        incoming = f.commit('unrelated upstream')
        f.write(fixtures.TARGET, b'class Example { int upstream; }\n')
        conflicting = f.commit('installer preimage drift')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remotes = {sync.ORIGIN: root / 'origin.git', sync.UPSTREAM: root / 'upstream.git'}
            for remote, head in [(sync.ORIGIN, current), (sync.UPSTREAM, incoming)]:
                dest = remotes[remote]
                subprocess.run(['git', 'clone', '--bare', '-q', str(f.repo), str(dest)], check=True)
                for branch, sha in [('custom', head), ('master', master)]:
                    subprocess.run(['git', '-C', str(dest), 'update-ref', 'refs/heads/' + branch, sha], check=True)
            real_git = sync.git

            def transport(repo, *args, **kwargs):
                if 'fetch' in args or 'ls-remote' in args:
                    action = 'fetch' if 'fetch' in args else 'ls-remote'
                    args = tuple(str(remotes.get(a, a)) for a in args[args.index(action):])
                return real_git(repo, *args, **kwargs)

            with (patch.object(sync, 'policy', return_value={'reviewed_custom': master, 'reviewed_master': master}),
                  patch.object(guard, 'BASE', master), patch.object(guard, 'M05', m05),
                  patch.object(guard, 'CONTROLS', controls), patch.object(guard, 'IDENTITY_PATHS', ()), patch.object(guard, 'BRANDING_PATHS', ()),
                  patch.object(sync, 'git', side_effect=transport)):
                good = sync.scan(current)
                self.assertEqual(good['status'], 'MERGE_REVIEW_REQUIRED', good)
                self.assertEqual(good['ui_protection']['status'], 'UNCHANGED')
                self.assertEqual(good['patch_compatibility']['status'], 'COMPATIBLE')
                self.assertEqual(good['patch_compatibility']['catalog_commit'], current)
                self.assertNotEqual(catalog, current)
                subprocess.run(['git', '-C', str(remotes[sync.UPSTREAM]), 'update-ref',
                                'refs/heads/custom', conflicting], check=True)
                bad = sync.scan(current)
                evidence = self.assert_blocked(bad, 'REVIEW_REQUIRED')
                self.assertEqual(evidence['default']['preimage_drift'], [fixtures.TARGET])
                self.assertEqual(bad['ui_protection']['status'], 'UNCHANGED')


if __name__ == '__main__':
    unittest.main()
