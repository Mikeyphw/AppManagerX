# SPDX-License-Identifier: GPL-3.0-or-later
"""Check exact patch compatibility on a disposable upstream merge-preview tree.

No fuzzy application, catalog refresh, patch retirement or merge authorization.
The caller owns the bare store and discards it after remote-ref readback.
"""
from __future__ import annotations

import hashlib

if __package__:
    from . import appmanagerx_patches as patches
    from . import appmanagerx_sync as sync
    from . import appmanagerx_ui_guard as guard
else:
    import appmanagerx_patches as patches
    import appmanagerx_sync as sync
    import appmanagerx_ui_guard as guard


def net_changes(features):
    """Compose the ordered manifest inventory; ambiguous chains refuse."""
    changes = {}
    for feature in features:
        for patch in feature['patches']:
            for path, pin in patch['changes'].items():
                if path in changes:
                    patches.require(changes[path]['after'] == pin['before'],
                                    'Inconsistent ordered patch image chain')
                    changes[path]['after'] = pin['after']
                else:
                    changes[path] = dict(pin)
    return changes


def matches(entries, path, pin):
    entry = guard.path_entry(entries, path)
    return (entry is None or entry['kind'] == 'blob') and guard.pin_entry(entry) == pin


def assess_selection(repo, base, catalog, features, selection):
    chosen = patches.select(features, selection)
    ids = [f['id'] for f in chosen]
    changes = net_changes(chosen)
    entries = guard.entries(repo, base, sync.git)
    drift = sorted(path for path, pin in changes.items() if not matches(entries, path, pin['before']))
    post = sorted(path for path, pin in changes.items()
                  if pin['before'] != pin['after'] and matches(entries, path, pin['after']))
    report = {'selected_features': ids, 'preimage_drift': drift, 'exact_postimages': post,
              'patched_tree': None, 'patches': []}
    if drift:
        # Full exact postimages are evidence of possible redundancy, not a
        # semantic proof or permission to retire a patch. Partial matches block.
        net = {path for path, pin in changes.items() if pin['before'] != pin['after']}
        redundant = bool(net) and set(post) == net and all(
            matches(entries, path, pin['after']) for path, pin in changes.items())
        report['status'] = 'EXACT_POSTIMAGE_REVIEW_REQUIRED' if redundant else 'PREIMAGE_REVIEW_REQUIRED'
        return report
    try:
        applied = patches.apply_in_store(repo, base, catalog, selection)
    except patches.PatchRefused as exc:
        report.update(status='PATCH_REFUSED', reason=str(exc))
        return report
    report.update(status='COMPATIBLE', patched_tree=applied['candidate_tree'], patches=applied['patches'])
    return report


def protect_review(repo, result):
    """Extend the P01/P02 review; fail closed without overriding earlier gates."""
    base = result['candidate_tree']
    catalog = result['tips']['custom']['commit']
    report = {'schema': 'appmanagerx.patch-compatibility.v1', 'catalog_commit': catalog,
              'unpatched_tree': None, 'default': None, 'optional': [], 'status': 'NO_CANDIDATE',
              'hosted_acceptance': 'NOT_RUN', 'merge_authorized': False}
    result['patch_compatibility'] = report
    if base is None:
        return result
    try:
        patches.require(sync.git(repo, 'rev-parse', '--is-bare-repository').stdout == b'true\n',
                        'Compatibility requires a disposable bare store')
        raw, features, _ = patches.validated_catalog(repo, catalog)
        # Even disabled payloads are verified. The selected default and every
        # explicitly selectable feature are reviewed against the same base.
        report['catalog_sha256'] = hashlib.sha256(raw).hexdigest()
        current_entries = guard.entries(repo, catalog, sync.git)
        candidate_entries = guard.entries(repo, base, sync.git)
        # The P02 control set protects today's files; verify the complete
        # catalog namespace too, including future declared/undeclared payloads.
        control_paths = {patches.CATALOG, 'patches'} | {
            path for path in set(current_entries) | set(candidate_entries) if path.startswith('patches/')}
        changed_controls = sorted(path for path in control_paths
                                  if guard.path_entry(current_entries, path) != guard.path_entry(candidate_entries, path))
        report['changed_patch_controls'] = changed_controls
        patches.require(not changed_controls, 'Candidate changes reviewed patch catalog or payload namespace')
        report['default'] = assess_selection(repo, base, catalog, features, 'default')
        report['optional'] = [assess_selection(repo, base, catalog, features, [f['id']]) for f in features]
        if all(x['status'] == 'COMPATIBLE' for x in [report['default'], *report['optional']]):
            report.update(status='COMPATIBLE', unpatched_tree=base)
            return result
        report['status'] = 'REVIEW_REQUIRED'
    except (patches.PatchRefused, guard.GuardRefused, sync.Refused) as exc:
        report.update(status='REFUSED', reason=str(exc))
    # No usable tree is advertised on any failed selection. Reports retain
    # diagnostic path evidence, not an independently publishable build input.
    for selection in [report['default'], *report['optional']]:
        if selection is not None:
            selection['patched_tree'] = None
            selection['patches'] = []
    result.update(status='PATCH_REVIEW_REQUIRED', candidate_tree=None)
    return result
