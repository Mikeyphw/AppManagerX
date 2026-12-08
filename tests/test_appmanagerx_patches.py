# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise real Git patch behavior without Android or remote access."""
import copy
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import appmanagerx_patches as patches
from tools import appmanagerx_sync as sync
from tools import appmanagerx_ui_guard as guard

TARGET = 'app/src/main/java/Example.java'
NEW = 'app/src/test/java/ExampleTest.java'
PAYLOAD = 'patches/cleanup/0001-cleanup.patch'


class PatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.git('init', '--template=', '--object-format=sha1')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.write(TARGET, b'class Example {}\n')
        self.write('other.txt', b'untouched\n')
        self.base = self.commit('base')
        self.write(TARGET, b'class Example { int value; }\n')
        self.write(NEW, b'class ExampleTest {}\n')
        self.git('add', '--', TARGET, NEW)
        self.payload = self.git('diff', '--cached', '--binary', '--full-index', '--no-renames')
        self.after_tree = self.git('write-tree').decode().strip()
        self.git('reset', '--hard', self.base)
        self.feature = {'id': 'cleanup', 'default': True, 'patches': [{'file': PAYLOAD,
                        'sha256': hashlib.sha256(self.payload).hexdigest(), 'changes': {
                            TARGET: {'before': self.pin(b'class Example {}\n'), 'after': self.pin(b'class Example { int value; }\n')},
                            NEW: {'before': None, 'after': self.pin(b'class ExampleTest {}\n')}}}]}

    def git(self, *args):
        return sync.git(self.repo, *args).stdout

    def write(self, name, data):
        p = self.repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def commit(self, msg):
        self.git('add', '-A')
        self.git('commit', '-m', msg)
        return self.git('rev-parse', 'HEAD').decode().strip()

    @staticmethod
    def pin(data):
        return {'mode': '100644', 'blob': guard.blob_id(data)}

    def catalog(self, features=None, data=None, extra=None):
        self.write(patches.CATALOG, json.dumps({'schema': 'appmanagerx.patch-catalog.v1',
                                               'features': [self.feature] if features is None else features}).encode())
        if features != []:
            self.write(PAYLOAD, self.payload if data is None else data)
        if extra:
            self.write(*extra)
        return self.commit('catalog')

    def review(self, catalog, selection='default', base=None):
        return patches.review(self.repo, base or self.base, catalog, selection)

    def snapshot(self):
        return (self.git('show-ref'), self.git('status', '--porcelain=v1'),
                (self.repo / '.git/index').read_bytes(),
                sorted((str(p.relative_to(self.repo)), hashlib.sha256(p.read_bytes()).hexdigest())
                       for p in (self.repo / '.git/objects').rglob('*') if p.is_file()))

    def test_real_apply_and_no_source_mutation(self):
        catalog = self.catalog()
        self.write(TARGET, b'local dirty change\n')
        before = self.snapshot()
        result = self.review(catalog)
        self.assertEqual(result['candidate_tree'], self.after_tree)
        self.assertEqual(result['status'], 'PATCHED')
        self.assertEqual(result['selected_features'], ['cleanup'])
        self.assertFalse(result['merge_authorized'])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual((self.repo / TARGET).read_bytes(), b'local dirty change\n')

    def test_unpatched_tree_and_explicit_selection(self):
        catalog = self.catalog()
        self.assertEqual(self.review(catalog, 'none')['candidate_tree'], sync.tree(self.repo, self.base))
        self.assertEqual(self.review(catalog, ['cleanup'])['candidate_tree'], self.after_tree)

    def test_empty_catalog(self):
        catalog = self.catalog([])
        self.assertEqual(self.review(catalog)['status'], 'UNPATCHED')

    def test_disabled_by_default(self):
        self.feature['default'] = False
        catalog = self.catalog()
        self.assertEqual(self.review(catalog)['status'], 'UNPATCHED')
        self.assertEqual(self.review(catalog, ['cleanup'])['status'], 'PATCHED')

    def test_changed_unrelated_file_is_compatible(self):
        catalog = self.catalog()
        self.write('other.txt', b'upstream changed\n')
        new_base = self.commit('upstream')
        result = self.review(catalog, base=new_base)
        self.assertEqual(result['status'], 'PATCHED')
        self.assertNotEqual(result['candidate_tree'], self.after_tree)

    def test_preimage_drift(self):
        catalog = self.catalog()
        self.write(TARGET, b'class Example { int other; }\n')
        before = self.commit('drift')
        with self.assertRaisesRegex(patches.PatchRefused, 'before image drift'):
            self.review(catalog, base=before)

    def test_postimage_drift(self):
        self.feature['patches'][0]['changes'][TARGET]['after'] = self.pin(b'wrong\n')
        catalog = self.catalog()
        before = self.snapshot()
        with self.assertRaisesRegex(patches.PatchRefused, 'after image drift'):
            self.review(catalog)
        self.assertEqual(self.snapshot(), before)

    def test_unlisted_change_refuses(self):
        del self.feature['patches'][0]['changes'][NEW]
        with self.assertRaisesRegex(patches.PatchRefused, 'Unexpected patch change inventory'):
            self.review(self.catalog())

    def test_payload_digest_checked_even_disabled(self):
        with self.assertRaisesRegex(patches.PatchRefused, 'digest mismatch'):
            self.review(self.catalog(data=self.payload + b'\n'), 'none')

    def test_extra_payload_refuses(self):
        with self.assertRaisesRegex(patches.PatchRefused, 'Unlisted or missing'):
            self.review(self.catalog(extra=('patches/extra.patch', b'garbage\n')))

    def test_unknown_or_duplicate_features(self):
        catalog = self.catalog()
        for selection in (['other'], ['cleanup', 'cleanup']):
            with self.subTest(selection=selection), self.assertRaises(patches.PatchRefused):
                self.review(catalog, selection)

    def test_duplicate_fields_and_bad_schema(self):
        for raw in (b'{"schema":"appmanagerx.patch-catalog.v1","features":[],"features":[]}',
                    b'{"schema":"other","features":[]}', b'[]'):
            with self.subTest(raw=raw), self.assertRaises(patches.PatchRefused):
                patches.load_catalog(raw)

    def test_forbidden_targets(self):
        for target in ('../escape', '.github/workflows/tests.yml', 'app/src/main/../evil',
                       'app/src/main/.git/config', 'app/src/main/a\\b', 'app/src/main//a'):
            feature = copy.deepcopy(self.feature)
            feature['patches'][0]['changes'][target] = {'before': None, 'after': self.pin(b'x')}
            with self.subTest(target=target), self.assertRaises(patches.PatchRefused):
                patches.load_catalog(json.dumps({'schema': 'appmanagerx.patch-catalog.v1', 'features': [feature]}).encode())

    def test_mode_change_refuses(self):
        self.feature['patches'][0]['changes'][TARGET]['after']['mode'] = '100755'
        with self.assertRaisesRegex(patches.PatchRefused, 'Only regular'):
            self.review(self.catalog())

    def test_symlink_payload_refuses(self):
        catalog = self.catalog()
        (self.repo / PAYLOAD).unlink()
        (self.repo / PAYLOAD).symlink_to('../../other.txt')
        changed = self.commit('symlink')
        self.assertNotEqual(catalog, changed)
        with self.assertRaisesRegex(patches.PatchRefused, 'Missing regular'):
            self.review(changed)

    def test_invalid_patch_refuses_without_candidate(self):
        payload = b'not a patch\n'
        self.feature['patches'][0]['sha256'] = hashlib.sha256(payload).hexdigest()
        catalog = self.catalog(data=payload)
        before = self.snapshot()
        with self.assertRaisesRegex(patches.PatchRefused, 'Git apply refused'):
            self.review(catalog)
        self.assertEqual(self.snapshot(), before)

    def test_cli_refusal_no_candidate(self):
        catalog = self.catalog()
        command = ['python3', '-B', str(Path(patches.__file__).resolve()), '--repo', str(self.repo),
                   '--base', self.base, '--catalog-commit', catalog, '--feature', 'missing']
        result = subprocess.run(command, capture_output=True, check=False)
        self.assertEqual(result.returncode, 2)
        report = json.loads(result.stdout)
        self.assertEqual(report['status'], 'REFUSED')
        self.assertIsNone(report['candidate_tree'])

    def test_sequence_success_uses_prior_postimage(self):
        self.write(TARGET, b'class Example { int value; }\n')
        self.write(NEW, b'class ExampleTest {}\n')
        interim = self.commit('interim')
        self.write(TARGET, b'class Example { int other; }\n')
        self.git('add', '--', TARGET)
        data = self.git('diff', '--cached', '--full-index', '--binary', '--no-renames')
        final_tree = self.git('write-tree').decode().strip()
        self.git('reset', '--hard', self.base)
        second = {'file': 'patches/cleanup/0002-update.patch', 'sha256': hashlib.sha256(data).hexdigest(),
                  'changes': {TARGET: {'before': self.pin(b'class Example { int value; }\n'),
                                       'after': self.pin(b'class Example { int other; }\n')}}}
        self.feature['patches'].append(second)
        report = self.review(self.catalog(extra=(second['file'], data)))
        self.assertEqual(report['candidate_tree'], final_tree)
        self.assertEqual(report['patches'][0]['after_tree'], sync.tree(self.repo, interim))
        self.assertEqual(report['patches'][1]['before_tree'], report['patches'][0]['after_tree'])

    def test_catalog_root_symlink_refused_even_empty(self):
        self.write(patches.CATALOG, b'{"schema":"appmanagerx.patch-catalog.v1","features":[]}')
        (self.repo / 'patches').symlink_to('other.txt')
        with self.assertRaisesRegex(patches.PatchRefused, 'root is not a directory'):
            self.review(self.commit('symlink root'))

    def test_catalog_parent_blob_is_not_catalog(self):
        self.write('tools', b'{"schema":"appmanagerx.patch-catalog.v1","features":[]}')
        with self.assertRaisesRegex(patches.PatchRefused, 'Missing regular catalog'):
            self.review(self.commit('malformed catalog path'))

    def test_symlink_target_refuses(self):
        catalog = self.catalog()
        (self.repo / TARGET).unlink()
        (self.repo / TARGET).symlink_to('Example2.java')
        with self.assertRaisesRegex(patches.PatchRefused, 'before image drift'):
            self.review(catalog, base=self.commit('symlink target'))

    def test_already_applied_source_requires_review(self):
        catalog = self.catalog()
        self.write(TARGET, b'class Example { int value; }\n')
        self.write(NEW, b'class ExampleTest {}\n')
        with self.assertRaisesRegex(patches.PatchRefused, 'before image drift'):
            self.review(catalog, base=self.commit('already applied'))

    def test_sequence_second_patch_failure_is_atomic(self):
        data = self.payload
        second = copy.deepcopy(self.feature['patches'][0])
        second['file'] = 'patches/cleanup/0002-repeat.patch'
        self.feature['patches'].append(second)
        catalog = self.catalog(extra=(second['file'], data))
        before = self.snapshot()
        with self.assertRaisesRegex(patches.PatchRefused, 'before image drift'):
            self.review(catalog)
        self.assertEqual(self.snapshot(), before)


if __name__ == '__main__':
    unittest.main()
