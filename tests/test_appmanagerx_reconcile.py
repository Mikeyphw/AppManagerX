# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end review, integration, staging and recovery with actual Git objects."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import test_appmanagerx_patches as fixtures
from tools import appmanagerx_dual_build as dual
from tools import appmanagerx_patch_compat as compat
from tools import appmanagerx_reconcile as reconcile
from tools import appmanagerx_sync as sync
from tools import appmanagerx_ui_guard as guard


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PatchTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        f = self.f
        self.master = f.base
        f.write('app/ui', b'our UI\n')
        m05 = f.commit('reviewed UI')
        f.catalog()
        pins = {'app/ui': guard.worktree_entry(f.repo, 'app/ui')}
        manifest = {'schema': 'appmanagerx.ui-pins.v1', 'upstream_base': f.base,
                    'inventory_commit': m05, 'paths': pins}
        controls = tuple(p for p in guard.CONTROLS if not p.startswith('patches/')) + (fixtures.PAYLOAD,)
        for key, value in [('BASE', f.base), ('M05', m05), ('CONTROLS', controls), ('IDENTITY_PATHS', ()), ('BRANDING_PATHS', ())]:
            ctx = patch.object(guard, key, value)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.policy = {'schema': 'appmanagerx.upstream-policy.v1', 'upstream': sync.UPSTREAM,
                       'reviewed_custom': f.base, 'reviewed_master': f.base}
        f.write('tools/appmanagerx_upstream.json', json.dumps(self.policy).encode())
        f.write(guard.MANIFEST, json.dumps(manifest).encode())
        for path in controls:
            if not (f.repo / path).exists():
                f.write(path, b'reviewed control\n')
        self.current = f.commit('all reviewed controls')
        f.git('checkout', '--detach', self.master)
        f.write('upstream.txt', b'new upstream\n')
        self.incoming = f.commit('upstream addition')
        f.git('branch', '-f', 'master', self.master)
        f.git('checkout', '--detach', self.current)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def preview(self, incoming=None):
        incoming = incoming or self.incoming
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            sync.git(store, 'init', '--bare', '--template=', '--object-format=sha1')
            (store / 'objects/info/alternates').write_text(str(self.f.repo / '.git/objects') + '\n')
            for name, tip in [('custom', self.current), ('master', self.master),
                              ('upstream_custom', incoming), ('upstream_master', self.master)]:
                sync.git(store, 'update-ref', sync.REFS[name], tip)
            return compat.protect_review(store, guard.protect_review(
                store, sync.inspect(store, self.current, self.policy), sync.git))

    def integrate(self):
        report = self.preview()
        self.assertEqual(report['status'], 'MERGE_REVIEW_REQUIRED')
        self.f.git('merge', '--no-edit', self.incoming)
        return report, self.f.git('rev-parse', 'HEAD').decode().strip()

    def test_complete_review_merge_stage_and_repeat_without_source_mutation(self):
        report, head = self.integrate()
        dest = self.root / 'patched'
        before = self.f.snapshot()
        result = reconcile.reconcile(self.f.repo, head, report)
        self.assertEqual(result['status'], 'SOURCE_RECONCILED')
        staged = dual.stage(self.f.repo, dest, head)
        result = reconcile.reconcile(self.f.repo, head, report, dest)
        self.assertEqual(result['status'], 'DUAL_SOURCE_RECONCILED')
        self.assertEqual(result['patched'], staged)
        self.assertEqual(result, reconcile.reconcile(self.f.repo, head, report, dest))
        self.assertEqual(result['unpatched']['tree'], report['candidate_tree'])
        self.assertEqual((dest / 'upstream.txt').read_bytes(), b'new upstream\n')
        self.assertEqual((dest / 'app/ui').read_bytes(), b'our UI\n')
        self.assertFalse(result['merge_authorized'])
        self.assertFalse(result['release_authorized'])
        self.assertEqual(result['hosted_acceptance'], 'NOT_RUN')
        self.assertEqual(self.f.snapshot(), before)

    def test_already_integrated_exact_head(self):
        report = self.preview(self.master)
        self.assertEqual(report['status'], 'ALREADY_INTEGRATED')
        self.assertEqual(reconcile.reconcile(self.f.repo, self.current, report)['status'], 'SOURCE_RECONCILED')

    def test_wrong_merge_parents_refuse_even_if_tree_equal(self):
        report, head = self.integrate()
        tree = sync.tree(self.f.repo, head)
        wrong = self.f.git('commit-tree', tree, '-p', self.incoming, '-p', self.current,
                           '-m', 'wrong order').decode().strip()
        self.f.git('checkout', '--detach', wrong)
        before = self.f.snapshot()
        with self.assertRaisesRegex(dual.BuildRefused, 'ordered parents'):
            reconcile.reconcile(self.f.repo, wrong, report)
        self.assertEqual(before, self.f.snapshot())

    def test_wrong_merge_tree_refuses(self):
        report, head = self.integrate()
        self.f.write('upstream.txt', b'different merge resolution')
        self.f.git('add', '--', 'upstream.txt')
        self.f.git('commit', '--amend', '--no-edit')
        new = self.f.git('rev-parse', 'HEAD').decode().strip()
        self.assertNotEqual(new, head)
        with self.assertRaisesRegex(dual.BuildRefused, 'Integrated tree differs'):
            reconcile.reconcile(self.f.repo, new, report)

    def test_stale_already_integrated_refuses(self):
        report = self.preview(self.master)
        self.f.write('later', b'later')
        with self.assertRaisesRegex(dual.BuildRefused, 'stale'):
            reconcile.reconcile(self.f.repo, self.f.commit('later'), report)

    def test_changed_mirror_refuses(self):
        report, head = self.integrate()
        self.f.git('branch', '-f', 'master', self.incoming)
        with self.assertRaisesRegex(dual.BuildRefused, 'Mirror changed'):
            reconcile.reconcile(self.f.repo, head, report)

    def test_tampered_patch_report_and_tip_tree_refuse(self):
        report, head = self.integrate()
        altered = copy.deepcopy(report)
        altered['patch_compatibility']['default']['patched_tree'] = report['candidate_tree']
        with self.assertRaisesRegex(dual.BuildRefused, 'independent exact Git replay'):
            reconcile.reconcile(self.f.repo, head, altered)
        altered = copy.deepcopy(report)
        altered['tips']['upstream_custom']['tree'] = report['candidate_tree']
        with self.assertRaisesRegex(dual.BuildRefused, 'tip object mismatch'):
            reconcile.reconcile(self.f.repo, head, altered)

    def test_refusal_reports_never_become_candidates(self):
        for status in ('REFUSED', 'CONFLICT_REVIEW_REQUIRED', 'UI_REVIEW_REQUIRED', 'PATCH_REVIEW_REQUIRED'):
            with self.subTest(status=status), self.assertRaisesRegex(dual.BuildRefused, 'Blocked'):
                reconcile.reconcile(self.f.repo, self.current, {'status': status})

    def test_stage_drift_requires_fresh_verified_stage(self):
        report, head = self.integrate()
        dest = self.root / 'patched'
        dual.stage(self.f.repo, dest, head)
        (dest / fixtures.TARGET).write_bytes(b'changed')
        with self.assertRaisesRegex(dual.BuildRefused, 'Tracked file drift'):
            reconcile.reconcile(self.f.repo, head, report, dest)
        # Existing failed stage remains inspectable; a fresh isolated stage is safe.
        fresh = self.root / 'recovered'
        dual.stage(self.f.repo, fresh, head)
        self.assertEqual(reconcile.reconcile(self.f.repo, head, report, fresh)['status'], 'DUAL_SOURCE_RECONCILED')
        self.assertEqual((dest / fixtures.TARGET).read_bytes(), b'changed')

    def test_report_digest_and_duplicate_key_refusal(self):
        path = self.root / 'report.json'
        raw = json.dumps(self.preview()).encode()
        path.write_bytes(raw)
        self.assertEqual(reconcile.load_report(path, hashlib.sha256(raw).hexdigest()), json.loads(raw))
        with self.assertRaisesRegex(dual.BuildRefused, 'digest mismatch'):
            reconcile.load_report(path, '0' * 64)
        raw = b'{"schema":"appmanagerx.upstream-review.v1","schema":"duplicate"}'
        path.write_bytes(raw)
        with self.assertRaisesRegex(guard.GuardRefused, 'Duplicate'):
            reconcile.load_report(path, hashlib.sha256(raw).hexdigest())


if __name__ == '__main__':
    unittest.main()
