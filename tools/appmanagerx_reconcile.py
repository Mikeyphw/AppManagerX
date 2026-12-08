# SPDX-License-Identifier: GPL-3.0-or-later
"""Reconcile a retained upstream preview with an exact, already integrated checkout.

This is observation only. It never fetches, merges, rewrites pins, stages a
patch, publishes, or grants merge/build/release authorization. A report digest
binds the reviewed bytes, not their provenance: use the retained trusted CI
artifact and recheck remote refs before the separate native merge operation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

if __package__:
    from . import appmanagerx_dual_build as dual
    from . import appmanagerx_patch_compat as compat
    from . import appmanagerx_sync as sync
    from . import appmanagerx_ui_guard as guard
else:
    import appmanagerx_dual_build as dual
    import appmanagerx_patch_compat as compat
    import appmanagerx_sync as sync
    import appmanagerx_ui_guard as guard


def load_report(path, expected_sha256):
    dual.require(path.is_file() and not path.is_symlink(), 'Review report is not a regular file')
    raw = path.read_bytes()
    dual.require(hashlib.sha256(raw).hexdigest() == expected_sha256, 'Review report digest mismatch')
    value = json.loads(raw, object_pairs_hook=guard.unique_pairs)
    dual.require(isinstance(value, dict) and value.get('schema') == 'appmanagerx.upstream-review.v1',
                 'Unexpected review report schema')
    return value


def reconcile(source, head, report, patched=None):
    source = source.resolve(strict=True)
    dual.require(report.get('status') in ('MERGE_REVIEW_REQUIRED', 'ALREADY_INTEGRATED'),
                 'Blocked or unrecognized upstream review')
    dual.require(report.get('merge_authorized') is False and report.get('hosted_acceptance') == 'NOT_RUN',
                 'Unexpected authority or acceptance in preview')
    tips = report.get('tips')
    dual.require(isinstance(tips, dict) and set(tips) == set(sync.REFS), 'Missing exact review tips')
    for tip in tips.values():
        dual.require(isinstance(tip, dict) and set(tip) == {'commit', 'tree'}, 'Invalid review tip')
        sync.oid(tip['commit'])
        sync.oid(tip['tree'])
    current, incoming = tips['custom']['commit'], tips['upstream_custom']['commit']
    state = dual.source_state(source, sync.oid(head))
    # A mirror update is a distinct reviewed operation. Do not reuse an old
    # report after moving it, even if the candidate tree would be identical.
    dual.require(report.get('mirror') == 'CURRENT' and state['master'] == tips['master']['commit']
                 and state['master'] == tips['upstream_master']['commit'], 'Mirror changed or needs review; rescan')
    if report['status'] == 'ALREADY_INTEGRATED':
        dual.require(head == current, 'Already-integrated report is stale')
    else:
        parents = dual.out(source, 'rev-list', '--parents', '-n', '1', head).split()
        dual.require(parents == [head, current, incoming], 'Integrated commit must have exactly the reviewed ordered parents')
    dual.require(state['source_tree'] == sync.oid(report.get('candidate_tree')), 'Integrated tree differs from reviewed candidate')
    common = Path(dual.out(source, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
    objects = (common / 'objects').resolve(strict=True)
    dual.require('\n' not in str(objects) and '\r' not in str(objects), 'Unsafe object directory')
    with tempfile.TemporaryDirectory(prefix='appmanagerx-reconcile-') as tmp:
        repo = Path(tmp)
        sync.git(repo, 'init', '--bare', '--template=', '--object-format=sha1')
        (repo / 'objects/info/alternates').write_bytes(os.fsencode(objects) + b'\n')
        for name, tip in tips.items():
            dual.require(sync.commit(repo, tip['commit']) == tip['commit']
                         and sync.tree(repo, tip['commit']) == tip['tree'], 'Review tip object mismatch')
            sync.git(repo, 'update-ref', sync.REFS[name], tip['commit'])
        pins = sync.policy(source / 'tools/appmanagerx_upstream.json')
        replay = compat.protect_review(repo, guard.protect_review(repo, sync.inspect(repo, current, pins), sync.git))
        dual.require(replay == report, 'Retained review differs from independent exact Git replay')
    expected = replay['patch_compatibility']
    dual.require(expected['status'] == 'COMPATIBLE', 'Patch compatibility was not established')
    before = dual.variant_state(source, source, head, 'none')
    dual.require(before['tree'] == expected['unpatched_tree'], 'Unpatched tree mismatch')
    result = {'schema': 'appmanagerx.integration-reconciliation.v1', 'status': 'SOURCE_RECONCILED',
              'integrated_commit': head, 'unpatched': before, 'patched': None,
              'expected_patched_tree': expected['default']['patched_tree'],
              'merge_authorized': False, 'hosted_acceptance': 'NOT_RUN', 'release_authorized': False}
    if patched is not None:
        patched = patched.resolve(strict=True)
        dual.require(patched != source, 'Patched checkout must be isolated')
        after = dual.variant_state(source, patched, head, 'default')
        selection = expected['default']
        dual.require(after['tree'] == selection['patched_tree'] and after['patches'] == selection['patches']
                     and after['selected_features'] == selection['selected_features']
                     and after['catalog_sha256'] == expected['catalog_sha256'], 'Staged patch differs from reviewed selection')
        result.update(status='DUAL_SOURCE_RECONCILED', patched=after)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--head', required=True)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--report-sha256', required=True)
    parser.add_argument('--patched', type=Path)
    args = parser.parse_args()
    try:
        report = load_report(args.report, args.report_sha256)
        result = reconcile(args.source, args.head, report, args.patched)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps({'schema': 'appmanagerx.integration-reconciliation.v1', 'status': 'REFUSED',
                          'reason': str(exc) if isinstance(exc, (dual.BuildRefused, sync.Refused, guard.GuardRefused))
                          else type(exc).__name__, 'merge_authorized': False, 'hosted_acceptance': 'NOT_RUN',
                          'release_authorized': False}, sort_keys=True))
        return 1
    result['review_sha256'] = args.report_sha256
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
