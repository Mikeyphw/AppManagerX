# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage and verify exact optional-patch Android CI build selections.

No Gradle or SDK installation here. Hosted workflows own build execution;
this module checks actual Git trees, submodules, APKs and report evidence.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import shutil
import stat
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__:
    from . import appmanagerx_ci as ci
    from . import appmanagerx_patches as patches
    from . import appmanagerx_release_identity as release_identity
    from . import appmanagerx_sync as sync
    from . import appmanagerx_ui_guard as guard
else:
    import appmanagerx_ci as ci
    import appmanagerx_patches as patches
    import appmanagerx_release_identity as release_identity
    import appmanagerx_sync as sync
    import appmanagerx_ui_guard as guard


class BuildRefused(ValueError):
    """Unsafe or inconsistent build source or evidence."""


def require(condition, reason):
    if not condition:
        raise BuildRefused(reason)


def out(repo, *args):
    return sync.git(repo, *args).stdout.decode('utf-8').strip()


def digest(path):
    require(path.is_file() and not path.is_symlink(), f'Not a regular evidence file: {path.name}')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def safe_path(root, name, *, leaf_symlink=False):
    parts = name.split('/')
    require(all(p not in ('', '.', '..', '.git') and '\\' not in p for p in parts), 'Unsafe Git path')
    path = root
    for i, part in enumerate(parts):
        path = path / part
        require(not path.is_symlink() or (leaf_symlink and i == len(parts) - 1), 'Symlink in path')
    return path


def check_tree(root, tree):
    """Verify actual tracked bytes, executable bits, index and recursive Gitlinks."""
    require(out(root, 'rev-parse', '--show-toplevel') == str(root), 'Not the exact checkout root')
    require(sync.git(root, 'diff-index', '--cached', '--quiet', tree, '--', allowed=(0, 1)).returncode == 0,
            'Staged tree mismatch')
    require(not sync.git(root, 'ls-files', '--others', '--exclude-standard', '-z').stdout,
            'Unexpected nonignored untracked files')
    submodules = {}
    for name, entry in guard.entries(root, tree, sync.git).items():
        if entry['kind'] == 'tree':
            continue
        mode = entry['mode']
        path = safe_path(root, name, leaf_symlink=mode == '120000')
        if mode == '160000':
            require(path.is_dir() and out(path, 'rev-parse', '--show-toplevel') == str(path), 'Submodule not checked out')
            require(sync.commit(path, 'HEAD') == entry['blob'], f'Submodule identity mismatch: {name}')
            nested = check_tree(path, sync.tree(path, entry['blob']))
            submodules[name] = entry['blob']
            submodules.update({f'{name}/{k}': v for k, v in nested.items()})
            continue
        if mode == '120000':
            require(path.is_symlink(), f'Expected tracked symlink: {name}')
            data = os.fsencode(os.readlink(path))
        else:
            require(mode in ('100644', '100755') and path.is_file() and not path.is_symlink(), f'Missing tracked file: {name}')
            require(bool(path.stat().st_mode & stat.S_IXUSR) == (mode == '100755'), f'Executable mode drift: {name}')
            data = path.read_bytes()
        require(guard.blob_id(data) == entry['blob'], f'Tracked file drift: {name}')
    return submodules


def source_state(source, base):
    require(sync.commit(source, 'HEAD') == sync.oid(base), 'Source checkout HEAD mismatch')
    master = sync.commit(source, 'refs/heads/master')
    require(sync.ancestor(source, sync.policy(source / 'tools/appmanagerx_upstream.json')['reviewed_master'], master),
            'Original upstream mirror lost reviewed ancestry')
    tree = sync.tree(source, base)
    submodules = check_tree(source, tree)
    return {'source': base, 'source_tree': tree, 'master': master,
            'version_base': out(source, 'merge-base', base, master), 'submodules': submodules}


def clone_submodules(source, dest, tree):
    for name, entry in guard.entries(dest, tree, sync.git).items():
        if entry['mode'] != '160000':
            continue
        original = safe_path(source, name)
        target = safe_path(dest, name)
        require(original.is_dir() and sync.commit(original, 'HEAD') == entry['blob'], 'Missing exact source submodule')
        require(not target.exists() or (target.is_dir() and not any(target.iterdir())), 'Submodule destination not empty')
        sync.git(dest, 'clone', '--shared', '--no-checkout', '--template=', '--', str(original), str(target))
        sync.git(target, 'config', 'core.hooksPath', os.devnull)
        sync.git(target, 'config', 'core.autocrlf', 'false')
        sync.git(target, 'checkout', '--detach', entry['blob'])
        sync.git(target, 'remote', 'remove', 'origin')
        clone_submodules(original, target, sync.tree(target, entry['blob']))


def variant_state(source, worktree, base, selection):
    require(selection in ('default', 'none'), 'Unsupported qualification selection')
    state = source_state(source, base)
    preview = patches.review(source, base, base, selection)
    require(selection != 'default' or bool(preview['patches']), 'Default variant lacks a feature patch')
    require(selection != 'none' or preview['candidate_tree'] == state['source_tree'], 'Unpatched tree differs')
    require(sync.commit(worktree, 'HEAD') == base and sync.commit(worktree, 'refs/heads/master') == state['master'],
            'Variant source or version mirror mismatch')
    require(out(worktree, 'merge-base', base, state['master']) == state['version_base'], 'Variant version ancestry mismatch')
    require(check_tree(worktree, preview['candidate_tree']) == state['submodules'], 'Variant Gitlink inventory mismatch')
    return {**state, 'selection': selection, 'tree': preview['candidate_tree'],
            'catalog_sha256': preview['catalog_sha256'], 'selected_features': preview['selected_features'],
            'patches': preview['patches']}


def stage(source, dest, base):
    """Create a fresh isolated checkout; HEAD stays at the real hosted source.

    The reviewed patched tree is the index and worktree, not a fabricated
    commit. All new Git objects and refs are local to the isolated checkout.
    Clone already verified submodules locally, at exact recorded Gitlinks.
    """
    source = source.resolve(strict=True)
    require(dest.is_absolute() and dest.parent.resolve(strict=True) == dest.parent, 'Stage parent must be canonical')
    require(not dest.is_relative_to(source) and not source.is_relative_to(dest), 'Stage overlaps source')
    state = source_state(source, base)
    common = Path(out(source, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
    objects = (common / 'objects').resolve(strict=True)
    require('\n' not in str(objects) and '\r' not in str(objects), 'Unsafe object directory')
    dest.mkdir(mode=0o700, exist_ok=False)
    try:
        store = dest / '.git'
        store.mkdir()
        sync.git(store, 'init', '--bare', '--template=', '--object-format=sha1')
        (store / 'objects/info/alternates').write_bytes(os.fsencode(objects) + b'\n')
        result = patches.apply_in_store(store, base, base, 'default')
        require(result['patches'] and result['candidate_tree'] != state['source_tree'], 'No patched build tree')
        sync.git(store, 'config', 'core.bare', 'false')
        sync.git(store, 'config', 'core.hooksPath', os.devnull)
        sync.git(store, 'config', 'core.autocrlf', 'false')
        sync.git(store, 'config', 'core.filemode', 'true')
        sync.git(dest, 'update-ref', '--no-deref', 'HEAD', base)
        sync.git(dest, 'update-ref', 'refs/heads/master', state['master'])
        sync.git(dest, 'read-tree', '--reset', '-u', result['candidate_tree'])
        clone_submodules(source, dest, result['candidate_tree'])
        return variant_state(source, dest, base, 'default')
    except BaseException:
        # Only the newly created, exclusively owned stage is removed.
        shutil.rmtree(dest)
        raise


def test_evidence(root):
    expected = ci.roster(root)
    reports = {}
    for variant in ('Debug', 'Release'):
        found = set()
        for module in ci.MODULES:
            folder = root / module / f'build/test-results/test{variant}UnitTest'
            for path in sorted(folder.glob('TEST-*.xml')):
                require(path.is_file() and not path.is_symlink(), 'Invalid test report')
                reports[path.relative_to(root).as_posix()] = digest(path)
                found.update((module, cls) for cls in ci.inspect_report(path.read_bytes()))
        require(found == set(expected), f'{variant} JVM roster mismatch: missing={sorted(set(expected)-found)}, extra={sorted(found-set(expected))}')
    return {'classes_per_variant': len(expected), 'reports': reports}


def lint_evidence(root):
    reports = {}
    errors = collections.Counter()
    severity = collections.Counter()
    for path in sorted(root.glob('**/build/reports/lint-results*.xml')):
        raw = path.read_bytes()
        require(b'<!DOCTYPE' not in raw.upper() and b'<!ENTITY' not in raw.upper(), 'Unsafe lint XML')
        report = ET.fromstring(raw)
        require(report.tag == 'issues', 'Malformed lint report')
        name = path.relative_to(root).as_posix()
        reports[name] = digest(path)
        for issue in report.findall('issue'):
            level = issue.get('severity')
            require(level and issue.get('id') and issue.get('message'), 'Malformed lint issue')
            severity[level] += 1
            if level.lower() in ('fatal', 'error'):
                locations = tuple(sorted(loc.get('file', '').replace(str(root) + '/', '')
                                         for loc in issue.findall('location')))
                message = issue.get('message').replace(str(root) + '/', '')
                errors[json.dumps([name, issue.get('id'), message, locations])] += 1
    require(any(name.startswith('app/build/reports/') for name in reports), 'Missing app lint XML')
    return {'reports': reports, 'severity': dict(severity), 'error_fingerprints': dict(errors)}


def compare_lint(unpatched, patched):
    require(set(unpatched['reports']) == set(patched['reports']), 'Lint report inventory differs between variants')
    added = collections.Counter(patched['error_fingerprints']) - collections.Counter(unpatched['error_fingerprints'])
    require(not added, f'Patched build introduced lint error/fatal findings: {dict(added)}')


def apk_evidence(root, signer):
    apk = ci.discover_preview_apk(root / 'app/build/outputs/apk/debug')
    ci.verify_apk(apk)
    require(signer.is_file() and os.access(signer, os.X_OK), 'Missing apksigner')
    subprocess.run([str(signer), 'verify', '--verbose', str(apk)], check=True, timeout=120)
    return {'path': apk.relative_to(root).as_posix(), 'sha256': digest(apk), 'size': apk.stat().st_size}


def qualify(source, patched, base, kind, output, signer=None, analyzer=None):
    require(kind in ('tests', 'lint', 'release'), 'Unknown qualification kind')
    identity = ci.source_identity(source)
    require(identity['source'] == base, 'Hosted source identity mismatch')
    before = variant_state(source, source, base, 'none')
    after = variant_state(source, patched, base, 'default')
    require(source != patched and before['tree'] != after['tree'], 'Variants are not distinct')
    if kind == 'tests':
        require(signer is not None, 'APK signer verifier missing')
        for root, state in ((source, before), (patched, after)):
            state['jvm'] = test_evidence(root)
            state['apk'] = apk_evidence(root, signer)
        require(before['apk']['sha256'] != after['apk']['sha256'], 'Patched and unpatched APK bytes identical')
    elif kind == 'release':
        require(analyzer is not None, 'Release manifest analyzer missing')
        for root, state in ((source, before), (patched, after)):
            state['release_manifest'] = release_identity.evidence(root, analyzer)
        require(before['release_manifest']['sha256'] != after['release_manifest']['sha256'],
                'Patched and unpatched release APK bytes identical')
    else:
        before['lint'] = lint_evidence(source)
        after['lint'] = lint_evidence(patched)
        compare_lint(before['lint'], after['lint'])
    # Bind the evidence to the same exact source and index after collection.
    for root, selection, state in ((source, 'none', before), (patched, 'default', after)):
        current = variant_state(source, root, base, selection)
        require(all(state[k] == v for k, v in current.items()), 'Build source changed during qualification')
    record = {'schema': 'appmanagerx.dual-build.v1', 'kind': kind, 'run_id': identity['run_id'],
              'attempt': identity['attempt'], 'status': 'PASS', 'unpatched': before, 'patched': after,
              'device_qualified': False, 'release_qualified': False}
    with output.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, indent=2, sort_keys=True)
        stream.write('\n')
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('stage', 'verify', 'qualify'))
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--patched', type=Path, required=True)
    parser.add_argument('--kind', choices=('tests', 'lint', 'release'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--signer', type=Path)
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    base = ci.source_identity(source)['source']
    if args.action == 'stage':
        result = stage(source, args.patched, base)
    elif args.action == 'verify':
        result = {'unpatched': variant_state(source, source, base, 'none'),
                  'patched': variant_state(source, args.patched.resolve(strict=True), base, 'default')}
    else:
        require(args.kind and args.output, 'Qualification kind and output required')
        require(not args.output.resolve().is_relative_to(source) and not args.output.resolve().is_relative_to(args.patched.resolve()),
                'Receipt must be outside both source checkouts')
        result = qualify(source, args.patched.resolve(strict=True), base, args.kind, args.output, args.signer,
                         release_identity.sdk_analyzer() if args.kind == 'release' else None)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
