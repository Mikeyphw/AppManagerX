# SPDX-License-Identifier: GPL-3.0-or-later
"""Actual Git fixture coverage for read-only upstream review."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import appmanagerx_patch_compat as compat
from tools import appmanagerx_sync as sync

ROOT = Path(__file__).resolve().parents[1]


class SyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / 'history'
        self.repo.mkdir()
        self.git('init', '-q', '-b', 'master')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.master = self.record('core', 'base')
        self.git('switch', '-qc', 'upstream-custom')
        self.baseline = self.record('ui', 'upstream baseline')
        self.git('switch', '-qc', 'local-custom')
        self.local = self.record('ui', 'our UI')
        self.git('switch', '-q', 'upstream-custom')
        self.incoming = self.record('new', 'new upstream feature')
        self.pins = {'reviewed_custom': self.baseline, 'reviewed_master': self.master}
        self.set_tips(custom=self.local, master=self.master,
                      upstream_custom=self.incoming, upstream_master=self.master)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args],
                                       env=sync.git_env(), stderr=subprocess.PIPE).decode().strip()

    def record(self, path, content):
        (self.repo / path).write_text(content)
        self.git('add', '--', path)
        self.git('commit', '-qm', content)
        return self.git('rev-parse', 'HEAD')

    def set_tips(self, **tips):
        for name, value in tips.items():
            self.git('update-ref', sync.REFS[name], value)

    def inspect(self):
        return sync.inspect(self.repo, self.local, self.pins)

    def test_clean_merge_preview_preserves_both_changes_and_refs(self):
        before = self.git('show-ref')
        head = self.git('rev-parse', 'HEAD')
        result = self.inspect()
        self.assertEqual(result['status'], 'MERGE_REVIEW_REQUIRED')
        self.assertEqual(result['upstream_commits'], 1)
        self.assertEqual(result['mirror'], 'CURRENT')
        self.assertEqual(result['local_changed_paths'], ['ui'])
        self.assertEqual(result['upstream_changed_paths'], ['new'])
        self.assertEqual(result['overlapping_paths'], [])
        self.assertEqual(self.git('show', result['candidate_tree'] + ':ui'), 'our UI')
        self.assertEqual(self.git('show', result['candidate_tree'] + ':new'), 'new upstream feature')
        self.assertEqual(result['tips']['custom']['commit'], self.local)
        self.assertEqual(self.git('show-ref'), before)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual(self.git('status', '--porcelain'), '')
        self.assertFalse(result['merge_authorized'])
        self.assertEqual(result['hosted_acceptance'], 'NOT_RUN')
        self.assertEqual(self.inspect(), result)

    def test_conflict_cannot_advertise_candidate(self):
        upstream = self.record('ui', 'conflicting upstream UI')
        self.set_tips(upstream_custom=upstream)
        result = self.inspect()
        self.assertEqual(result['status'], 'CONFLICT_REVIEW_REQUIRED')
        self.assertEqual(result['overlapping_paths'], ['ui'])
        self.assertIsNone(result['candidate_tree'])
        self.assertFalse(result['merge_authorized'])
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_already_integrated(self):
        self.set_tips(upstream_custom=self.baseline)
        result = self.inspect()
        self.assertEqual(result['status'], 'ALREADY_INTEGRATED')
        self.assertEqual(result['candidate_tree'], self.git('rev-parse', self.local + '^{tree}'))
        self.assertEqual(result['upstream_commits'], 0)

    def test_changed_origin_ref_refuses(self):
        self.set_tips(custom=self.baseline)
        with self.assertRaisesRegex(sync.Refused, 'Origin custom changed'):
            self.inspect()

    def test_upstream_rewind_refuses(self):
        self.set_tips(upstream_custom=self.master)
        with self.assertRaisesRegex(sync.Refused, 'rewound'):
            self.inspect()

    def test_wrong_origin_lineage_refuses(self):
        self.local = self.master
        self.set_tips(custom=self.master)
        with self.assertRaisesRegex(sync.Refused, 'lost reviewed Oyokanri ancestry'):
            self.inspect()

    def test_diverged_mirror_refuses(self):
        self.set_tips(master=self.local)
        with self.assertRaisesRegex(sync.Refused, 'non-upstream history'):
            self.inspect()

    def test_fast_forward_mirror_requires_review(self):
        self.git('switch', '-q', 'master')
        new_master = self.record('core2', 'new upstream master')
        self.git('switch', '-q', 'upstream-custom')
        self.git('merge', '--no-edit', 'master')
        self.set_tips(upstream_custom=self.git('rev-parse', 'HEAD'), upstream_master=new_master)
        result = self.inspect()
        self.assertEqual(result['mirror'], 'FAST_FORWARD_REVIEW_REQUIRED')
        self.assertEqual(result['tips']['master']['commit'], self.master)
        self.assertEqual(result['tips']['upstream_master']['commit'], new_master)
        self.assertFalse(result['merge_authorized'])

    def test_custom_missing_master_refuses(self):
        self.git('switch', '-q', 'master')
        new_master = self.record('core2', 'new upstream master')
        self.set_tips(upstream_master=new_master)
        with self.assertRaisesRegex(sync.Refused, 'does not contain current upstream master'):
            self.inspect()

    def test_non_commit_ref_refuses(self):
        self.set_tips(upstream_custom=self.git('rev-parse', 'HEAD^{tree}'))
        with self.assertRaisesRegex(sync.Refused, 'does not directly identify a commit'):
            self.inspect()

    def test_policy_and_sha_refusals(self):
        actual = sync.policy()
        self.assertEqual(actual['upstream'], 'https://github.com/ShiroiKuma0/shiroikuma-oyokanri.git')
        for bad in ('HEAD', 'abc', '0' * 40, '--help'):
            with self.subTest(bad=bad), self.assertRaises(sync.Refused):
                sync.oid(bad)
        candidate = self.root / 'policy.json'
        for value in ({**actual, 'upstream': sync.ORIGIN}, {**actual, 'extra': 'ignored'},
                      {**actual, 'reviewed_custom': 'HEAD'}):
            candidate.write_text(json.dumps(value))
            with self.assertRaises(sync.Refused):
                sync.policy(candidate)

    def test_bare_fetch_preview_and_remote_drift(self):
        # Substitute *only transport* with two local repos. All object review,
        # fetch/ref/readback/merge-tree commands really execute.
        remotes = {}
        for remote, custom, master in ((sync.ORIGIN, self.local, self.master),
                                        (sync.UPSTREAM, self.incoming, self.master)):
            dest = self.root / ('origin.git' if remote == sync.ORIGIN else 'upstream.git')
            subprocess.run(['git', 'clone', '--bare', '-q', str(self.repo), str(dest)], check=True)
            for branch, sha in (('custom', custom), ('master', master)):
                subprocess.run(['git', '-C', str(dest), 'update-ref', 'refs/heads/' + branch, sha], check=True)
            remotes[remote] = dest
        real_git = sync.git
        drift = False

        def transport(repo, *args, **kwargs):
            if 'fetch' in args or 'ls-remote' in args:
                action = 'fetch' if 'fetch' in args else 'ls-remote'
                index = args.index(action)
                translated = list(args[index:])
                for i, item in enumerate(translated):
                    if item in remotes:
                        if drift and item == sync.UPSTREAM and action == 'ls-remote':
                            subprocess.run(['git', '-C', str(remotes[item]), 'update-ref',
                                            'refs/heads/custom', self.baseline], check=True)
                        translated[i] = str(remotes[item])
                return real_git(repo, *translated, **kwargs)
            return real_git(repo, *args, **kwargs)

        with (patch.object(sync, 'policy', return_value=self.pins),
              patch.object(sync, 'git', side_effect=transport),
              patch.object(sync.ui_guard, 'protect_review', side_effect=lambda repo, result, git: result) as guard,
              patch.object(compat, 'protect_review', side_effect=lambda repo, result: result) as patch_guard):
            actual = sync.scan(self.local)
            self.assertEqual(actual, self.inspect())
            guard.assert_called_once()
            patch_guard.assert_called_once()
            drift = True
            with self.assertRaisesRegex(sync.Refused, 'Remote branch changed'):
                sync.scan(self.local)

    def test_workflow_is_read_only_and_pinned(self):
        body = (ROOT / '.github/workflows/appmanagerx-upstream-review.yml').read_text()
        self.assertIn('contents: read', body)
        self.assertNotIn('contents: write', body)
        self.assertNotIn('pull-requests: write', body)
        self.assertIn("github.repository == 'Mikeyphw/AppManagerX'", body)
        self.assertIn("github.ref == 'refs/heads/custom'", body)
        self.assertIn('workflow_dispatch:', body)
        self.assertIn('schedule:', body)
        self.assertIn('persist-credentials: false', body)
        self.assertIn('if: ${{ always() }}', body)
        self.assertIn('if-no-files-found: error', body)
        self.assertNotIn('git push', body)
        self.assertNotIn('gh pr', body)


if __name__ == '__main__':
    unittest.main()
