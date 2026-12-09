# SPDX-License-Identifier: GPL-3.0-or-later
"""M06-P02: protect exact UI paths while allowing unrelated upstream changes."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import appmanagerx_sync as sync
from tools import appmanagerx_ui_guard as guard

ROOT = Path(__file__).resolve().parents[1]


def manifest(pins):
    return json.dumps({'schema': 'appmanagerx.ui-pins.v1', 'upstream_base': guard.BASE,
                       'inventory_commit': guard.M05, 'paths': pins})


class UiWorktreeTests(unittest.TestCase):
    def test_actual_ui_source_has_no_drift(self):
        self.assertEqual(guard.check_worktree(ROOT), [])
        pins = guard.load_manifest((ROOT / guard.MANIFEST).read_bytes())
        historical = guard.historical_inventory(ROOT, sync.git)
        self.assertEqual(len(historical), 128)
        required = guard.required_inventory(ROOT, sync.git, guard.entries(ROOT, 'HEAD', sync.git))
        self.assertEqual(set(pins), required)
        self.assertTrue(historical < required)
        self.assertTrue(guard.valid_build_identity((ROOT / 'app/build.gradle').read_bytes()))
        self.assertIn('app/src/debug/java/io/github/muntashirakon/AppManager/debug/R.java', pins)
        self.assertIsNone(pins['app/src/debug/java/io/github/muntashirakon/AppManager/debug/R.java'])

    def test_manifest_invalid_inputs(self):
        pin = {'mode': '100644', 'blob': 'a' * 40}
        for bad in ('app/../evil', 'app//a', '/app/a', 'app/./a', 'app/a\\b', 'README.md'):
            with self.subTest(bad=bad), self.assertRaises(guard.GuardRefused):
                guard.load_manifest(manifest({bad: pin}))
        for bad in ({'mode': '120000', 'blob': 'a' * 40}, {'mode': '100644', 'blob': 'HEAD'},
                    {'mode': '100644', 'blob': '0' * 40}, {'mode': '100644', 'blob': 'a' * 40, 'extra': True}, []):
            with self.subTest(bad=bad), self.assertRaises(guard.GuardRefused):
                guard.load_manifest(manifest({'app/a': bad}))
        with self.assertRaises(guard.GuardRefused):
            guard.load_manifest(manifest({'app/a': pin}).replace('"app/a":', '"app/a": null, "app/a":'))
        with self.assertRaises(guard.GuardRefused):
            guard.load_manifest('{}')

    def test_worktree_bytes_mode_absence_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'app').mkdir()
            (root / 'tools').mkdir()
            ui = root / 'app/ui'
            ui.write_bytes(b'our UI')
            (root / guard.MANIFEST).write_text(manifest({'app/ui': guard.worktree_entry(root, 'app/ui'), 'app/removed': None}))
            self.assertEqual(guard.check_worktree(root), [])
            ui.write_bytes(b'changed')
            self.assertEqual(guard.check_worktree(root), ['app/ui'])
            ui.write_bytes(b'our UI')
            ui.chmod(0o755)
            self.assertEqual(guard.check_worktree(root), ['app/ui'])
            ui.chmod(0o644)
            (root / 'app/removed').touch()
            self.assertEqual(guard.check_worktree(root), ['app/removed'])
            (root / 'app/removed').unlink()
            ui.unlink()
            ui.symlink_to('missing')
            with self.assertRaises(guard.GuardRefused):
                guard.check_worktree(root)
            ui.unlink()
            ui.mkdir()
            with self.assertRaises(guard.GuardRefused):
                guard.check_worktree(root)


class UiGitTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.write('app/ui', 'upstream')
        self.write('app/removed', 'old alias')
        base = self.record('base')
        self.write('app/ui', 'our UI')
        (self.repo / 'app/removed').unlink()
        m05 = self.record('m05')
        for key, value in (('BASE', base), ('M05', m05), ('IDENTITY_PATHS', ()), ('BRANDING_PATHS', ())):
            p = patch.object(guard, key, value)
            p.start()
            self.addCleanup(p.stop)
        self.pins = {'app/ui': guard.worktree_entry(self.repo, 'app/ui'), 'app/removed': None}
        for path in guard.CONTROLS:
            self.write(path, manifest(self.pins) if path == guard.MANIFEST else 'reviewed control')
        self.current = self.record('guard')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args],
                                       env=sync.git_env(), stderr=subprocess.PIPE).decode().strip()

    def write(self, path, data):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(data)

    def record(self, message):
        self.git('add', '-A')
        self.git('commit', '-qm', message)
        return self.git('rev-parse', 'HEAD')

    def review(self, candidate=None, current=None, conflict=False):
        current = current or self.current
        result = {'tips': {'custom': {'commit': current}}, 'candidate_tree': None if conflict else self.git('rev-parse', (candidate or current) + '^{tree}'),
                  'status': 'CONFLICT_REVIEW_REQUIRED' if conflict else 'MERGE_REVIEW_REQUIRED', 'merge_authorized': False}
        return guard.protect_review(self.repo, result, sync.git)

    def test_unrelated_change_is_allowed_and_review_is_read_only(self):
        self.write('docs/extra', 'new upstream documentation')
        candidate = self.record('unrelated')
        before = self.git('show-ref')
        result = self.review(candidate)
        self.assertEqual(result['ui_protection']['status'], 'UNCHANGED')
        self.assertEqual(result['candidate_tree'], self.git('rev-parse', candidate + '^{tree}'))
        self.assertFalse(result['merge_authorized'])
        self.assertEqual(result['ui_protection']['behavioral_acceptance'], 'NOT_RUN')
        self.assertEqual(self.git('show-ref'), before)
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_protected_change_blocks_candidate(self):
        self.write('app/ui', 'upstream changed our UI')
        result = self.review(self.record('changed UI'))
        self.assertEqual(result['status'], 'UI_REVIEW_REQUIRED')
        self.assertIsNone(result['candidate_tree'])
        self.assertEqual(result['ui_protection']['candidate_changes'], ['app/ui'])

    def test_restoring_deleted_path_as_directory_blocks_candidate(self):
        self.write('app/removed/alias', 'reintroduced alias')
        result = self.review(self.record('restore alias'))
        self.assertIsNone(result['candidate_tree'])
        self.assertEqual(result['ui_protection']['candidate_changes'], ['app/removed'])

    def test_deleted_path_cannot_be_hidden_by_ancestor_symlink(self):
        (self.repo / 'app/ui').unlink()
        (self.repo / 'app').rmdir()
        (self.repo / 'app').symlink_to('other')
        result = self.review(self.record('replace parent'))
        self.assertIsNone(result['candidate_tree'])
        self.assertEqual(result['ui_protection']['candidate_changes'], ['app/removed', 'app/ui'])

    def test_rewritten_history_refused(self):
        with self.assertRaisesRegex(guard.GuardRefused, 'lost reviewed M05 ancestry'):
            self.review(current=guard.BASE)

    def test_mode_change_blocks_candidate(self):
        (self.repo / 'app/ui').chmod(0o755)
        result = self.review(self.record('mode change'))
        self.assertIsNone(result['candidate_tree'])
        self.assertEqual(result['ui_protection']['candidate_changes'], ['app/ui'])

    def test_current_drift_not_mistaken_for_clean_candidate(self):
        self.write('app/ui', 'unreviewed drift')
        current = self.record('drift')
        result = self.review(current=current)
        self.assertEqual(result['ui_protection']['status'], 'CURRENT_PIN_DRIFT')
        self.assertEqual(result['ui_protection']['current_drift'], ['app/ui'])
        self.assertIsNone(result['candidate_tree'])

    def test_control_change_cannot_self_approve(self):
        self.write(guard.MANIFEST, manifest({'app/ui': self.pins['app/ui']}))
        candidate = self.record('candidate tries to drop inventory')
        result = self.review(candidate)
        self.assertEqual(result['ui_protection']['candidate_changes'], [guard.MANIFEST])
        self.assertIsNone(result['candidate_tree'])
        with self.assertRaisesRegex(guard.GuardRefused, 'inventory differs'):
            self.review(current=candidate)

    def test_missing_control_refuses(self):
        (self.repo / 'tests/test_appmanagerx_bootstrap.py').unlink()
        current = self.record('remove test')
        with self.assertRaisesRegex(guard.GuardRefused, 'review control'):
            self.review(current=current)

    def test_conflict_still_has_no_candidate(self):
        result = self.review(conflict=True)
        self.assertEqual(result['status'], 'CONFLICT_REVIEW_REQUIRED')
        self.assertEqual(result['ui_protection']['status'], 'NO_CANDIDATE')
        self.assertIsNone(result['candidate_tree'])

    def test_symlink_in_candidate_blocks(self):
        (self.repo / 'app/ui').unlink()
        (self.repo / 'app/ui').symlink_to('missing')
        result = self.review(self.record('symlink'))
        self.assertIsNone(result['candidate_tree'])
        self.assertEqual(result['ui_protection']['candidate_changes'], ['app/ui'])

    def test_new_manifest_overlay_blocks_candidate(self):
        self.write('libcore/compat/src/main/AndroidManifest.xml', '<manifest/>')
        result = self.review(self.record('new manifest'))
        self.assertIsNone(result['candidate_tree'])
        self.assertIn('libcore/compat/src/main/AndroidManifest.xml', result['ui_protection']['candidate_changes'])

    def test_new_build_inputs_block_candidate(self):
        paths = ('build.gradle.kts', 'gradle/extra.toml', 'buildSrc/src/main/kotlin/Identity.kt',
                 'build-logic/src/main/groovy/identity.gradle')
        for path in paths:
            self.write(path, 'new build input')
        result = self.review(self.record('new build inputs'))
        self.assertIsNone(result['candidate_tree'])
        self.assertEqual(set(result['ui_protection']['candidate_changes']), set(paths))

    def test_new_current_manifest_requires_pin(self):
        self.write('app/src/new/AndroidManifest.xml', '<manifest/>')
        current = self.record('unreviewed manifest')
        with self.assertRaisesRegex(guard.GuardRefused, 'inventory differs'):
            self.review(current=current)

    def test_identity_route_changes_and_deleted_manifest_block(self):
        route = 'app/integration/Caller.java'
        manifest_path = 'libcore/ui/src/main/AndroidManifest.xml'
        self.write(route, 'reviewed caller')
        self.write(manifest_path, '<manifest/>')
        with patch.object(guard, 'IDENTITY_PATHS', (route, manifest_path)):
            self.pins.update({p: guard.worktree_entry(self.repo, p) for p in (route, manifest_path)})
            self.write(guard.MANIFEST, manifest(self.pins))
            current = self.record('reviewed M07 routes')
            self.write(route, 'upstream caller change')
            (self.repo / manifest_path).unlink()
            result = self.review(self.record('identity regression'), current=current)
            self.assertIsNone(result['candidate_tree'])
            self.assertEqual(set(result['ui_protection']['candidate_changes']), {route, manifest_path})

    def test_repin_wrong_release_identity_still_blocks_current(self):
        path = 'app/build.gradle'
        self.write(path, "namespace 'io.github.muntashirakon.AppManager'\n"
                         "applicationId 'shiroikuma.oyokanri'\n"
                         "applicationIdSuffix '.appmanagerx.debug'\n")
        self.pins[path] = guard.worktree_entry(self.repo, path)
        self.write(guard.MANIFEST, manifest(self.pins))
        current = self.record('repin wrong identity')
        result = self.review(current=current)
        self.assertIsNone(result['candidate_tree'])
        self.assertEqual(result['ui_protection']['package_declarations'], 'MISMATCH')
        self.assertIn(path, result['ui_protection']['current_drift'])

    def test_correct_current_build_and_unrelated_change(self):
        path = 'app/build.gradle'
        self.write(path, f"namespace '{guard.APP_ID}'\napplicationId '{guard.APP_ID}'\n"
                         f"applicationIdSuffix '{guard.DEBUG_SUFFIX}'\n")
        self.pins[path] = guard.worktree_entry(self.repo, path)
        self.write(guard.MANIFEST, manifest(self.pins))
        current = self.record('reviewed build identity')
        self.write('docs/extra', 'unrelated')
        result = self.review(self.record('unrelated'), current=current)
        self.assertEqual(result['ui_protection']['package_declarations'], 'MATCH')
        self.assertIsNotNone(result['candidate_tree'])
        self.write(path, "applicationId 'shiroikuma.oyokanri'\n")
        result = self.review(self.record('wrong id'), current=current)
        self.assertIsNone(result['candidate_tree'])
        self.assertIn(path, result['ui_protection']['candidate_changes'])

    def test_reviewed_branding_path_cannot_be_removed_or_self_repinned(self):
        path = 'app/branding/app-icon.svg'
        self.write(path, 'approved robot')
        with patch.object(guard, 'BRANDING_PATHS', (path,)):
            self.pins[path] = guard.worktree_entry(self.repo, path)
            self.write(guard.MANIFEST, manifest(self.pins))
            current = self.record('reviewed branding')
            self.write(path, 'different artwork')
            candidate = self.record('unreviewed branding')
            self.assertIsNone(self.review(candidate, current=current)['candidate_tree'])
            self.pins.pop(path)
            self.write(guard.MANIFEST, manifest(self.pins))
            with self.assertRaisesRegex(guard.GuardRefused, 'inventory differs'):
                self.review(current=self.record('remove branding pin'))

    def test_literal_identity_check_rejects_ambiguous_declarations(self):
        raw = (f"namespace '{guard.APP_ID}'\napplicationId '{guard.APP_ID}'\n"
               f"applicationIdSuffix '{guard.DEBUG_SUFFIX}'\n").encode()
        self.assertTrue(guard.valid_build_identity(raw))
        for changed in (raw + b"applicationId 'other'\n", raw.replace(b'.appmanagerx.debug', b'.debug'),
                        raw.replace(guard.APP_ID.encode(), b'other', 1),
                        raw.replace(b'applicationId ', b'applicationId = ')):
            self.assertFalse(guard.valid_build_identity(changed))

    def test_explicit_reviewed_pin_update_preserves_inventory(self):
        self.write('app/ui', 'reviewed new UI')
        self.pins['app/ui'] = guard.worktree_entry(self.repo, 'app/ui')
        self.write(guard.MANIFEST, manifest(self.pins))
        current = self.record('reviewed update')
        result = self.review(current=current)
        self.assertEqual(result['ui_protection']['status'], 'UNCHANGED')
        self.assertIsNotNone(result['candidate_tree'])


if __name__ == '__main__':
    unittest.main()
