# SPDX-License-Identifier: GPL-3.0-or-later
"""Review optional feature patches in an isolated Git object store and index.

Never change the source worktree, index, refs or objects. A reviewed patch tree
is not an authorized merge, native apply, hosted build or release.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

if __package__:
    from . import appmanagerx_sync as sync
    from . import appmanagerx_ui_guard as guard
else:
    import appmanagerx_sync as sync
    import appmanagerx_ui_guard as guard

CATALOG = 'tools/appmanagerx_patches.json'
FEATURE = re.compile(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z')
PAYLOAD = re.compile(r'[0-9]{4}-[a-z0-9][a-z0-9-]*\.patch\Z')
SHA256 = re.compile(r'[0-9a-f]{64}\Z')
SOURCE = re.compile(r'app/src/(?:main|test|androidTest)/[A-Za-z0-9_./+-]+\Z')
MAX_BLOB = 8 * 1024 * 1024


class PatchRefused(ValueError):
    """An invalid, conflicting or unreviewed optional patch."""


def require(condition, reason):
    if not condition:
        raise PatchRefused(reason)


def exact_fields(value, fields):
    require(isinstance(value, dict) and set(value) == set(fields), 'Unexpected manifest fields')


def safe_source(path):
    require(isinstance(path, str) and SOURCE.fullmatch(path) is not None
            and all(p and not p.startswith('.') for p in path.split('/')),
            'Unsafe or out-of-scope patch path')
    return path


def validate_pin(pin):
    if pin is not None:
        exact_fields(pin, ('mode', 'blob'))
        require(pin['mode'] == '100644', 'Only regular non-executable source files may be patched')
        sync.oid(pin['blob'])


def load_catalog(raw):
    require(len(raw) <= MAX_BLOB, 'Catalog is too large')
    try:
        value = json.loads(raw, object_pairs_hook=guard.unique_pairs)
    except (ValueError, UnicodeError) as exc:
        raise PatchRefused('Invalid or duplicate catalog data') from exc
    exact_fields(value, ('schema', 'features'))
    require(value['schema'] == 'appmanagerx.patch-catalog.v1' and isinstance(value['features'], list),
            'Unsupported catalog schema')
    seen = set()
    for feature in value['features']:
        exact_fields(feature, ('id', 'default', 'patches'))
        name = feature['id']
        require(isinstance(name, str) and FEATURE.fullmatch(name) and name not in seen,
                'Invalid or duplicate feature identity')
        seen.add(name)
        require(type(feature['default']) is bool and isinstance(feature['patches'], list)
                and feature['patches'], 'Invalid feature selection or empty patch sequence')
        for position, patch in enumerate(feature['patches'], 1):
            exact_fields(patch, ('file', 'sha256', 'changes'))
            path = patch['file']
            prefix = f'patches/{name}/'
            require(isinstance(path, str) and path.startswith(prefix)
                    and PAYLOAD.fullmatch(path[len(prefix):]) and path[len(prefix):].startswith(f'{position:04d}-'),
                    'Invalid or unordered patch payload path')
            require(isinstance(patch['sha256'], str) and SHA256.fullmatch(patch['sha256']), 'Invalid patch digest')
            require(isinstance(patch['changes'], dict) and patch['changes'], 'Empty patch inventory')
            for target, change in patch['changes'].items():
                safe_source(target)
                exact_fields(change, ('before', 'after'))
                validate_pin(change['before'])
                validate_pin(change['after'])
                require(change['before'] != change['after'], 'No-op patch inventory entry')
    return value['features']


def select(features, selection):
    if selection == 'default':
        return [f for f in features if f['default']]
    if selection == 'none':
        return []
    require(isinstance(selection, (list, tuple)) and selection and all(isinstance(x, str) for x in selection),
            'Invalid feature selection')
    require(len(selection) == len(set(selection)) and set(selection) <= {f['id'] for f in features},
            'Unknown or duplicate selected feature')
    return [f for f in features if f['id'] in selection]


def pinned_blob(repo, entries, path):
    entry = entries.get(path)
    require(entry is not None and entry['kind'] == 'blob' and entry['mode'] == '100644',
            f'Missing regular catalog payload: {path}')
    size = int(sync.git(repo, 'cat-file', '-s', entry['blob']).stdout)
    require(0 < size <= MAX_BLOB, 'Catalog payload size out of bounds')
    return sync.git(repo, 'cat-file', 'blob', entry['blob']).stdout


def check_pins(entries, changes, phase):
    for path, change in changes.items():
        actual = guard.path_entry(entries, path)
        require(guard.pin_entry(actual) == change[phase], f'{phase} image drift: {path}')
        require(actual is None or actual['kind'] == 'blob', 'Non-blob patch target')


def index_git(repo, index, *args, data=None):
    env = sync.git_env()
    env['GIT_INDEX_FILE'] = str(index)
    result = subprocess.run(['git', '-C', str(repo), *args], input=data, env=env,
                            capture_output=True, timeout=180, check=False)
    require(result.returncode == 0, f'Git {args[0]} refused optional patch (exit {result.returncode})')
    return result.stdout


def validated_catalog(repo, catalog_commit):
    """Read and verify the complete committed catalog, including disabled payloads."""
    catalog_commit = sync.commit(repo, sync.oid(catalog_commit))
    catalog_entries = guard.entries(repo, catalog_commit, sync.git)
    raw = pinned_blob(repo, catalog_entries, CATALOG)
    features = load_catalog(raw)
    # Validate every declared payload, even when disabled. An untracked or
    # undeclared patch is never executed. Do not accept extra patch files.
    declared = {p['file'] for f in features for p in f['patches']}
    require('patches' not in catalog_entries or catalog_entries['patches']['kind'] == 'tree',
            'Patch payload root is not a directory')
    present = {p for p, e in catalog_entries.items() if p.startswith('patches/') and e['kind'] != 'tree'}
    require(present == declared, 'Unlisted or missing patch payload')
    payloads = {}
    for feature in features:
        for patch in feature['patches']:
            data = pinned_blob(repo, catalog_entries, patch['file'])
            require(hashlib.sha256(data).hexdigest() == patch['sha256'], 'Patch digest mismatch')
            payloads[patch['file']] = data
    return raw, features, payloads


def apply_in_store(repo, base, catalog_commit, selection='default'):
    """Use only a caller-owned isolated bare store; all index writes are temporary.

    The returned tree lives in that store until its owner deletes it. No refs
    are created. Exact pre/post blobs prevent silent fuzzy adaptation; a new
    upstream blob requires explicit review, not automatic repinning.
    """
    require(sync.git(repo, 'rev-parse', '--is-bare-repository').stdout == b'true\n', 'Expected isolated bare store')
    catalog_commit = sync.commit(repo, sync.oid(catalog_commit))
    base = sync.oid(base)
    kind = sync.git(repo, 'cat-file', '-t', base).stdout
    require(kind in (b'commit\n', b'tree\n'), 'Base must be an exact commit or tree')
    base_tree = sync.tree(repo, base) if kind == b'commit\n' else base
    raw, features, payloads = validated_catalog(repo, catalog_commit)
    chosen = select(features, selection)
    current = base_tree
    applied = []
    with tempfile.TemporaryDirectory(prefix='amx-patch-index-') as tmp:
        index = Path(tmp) / 'index'
        index_git(repo, index, 'read-tree', base_tree)
        for feature in chosen:
            for patch in feature['patches']:
                changes = patch['changes']
                check_pins(guard.entries(repo, current, sync.git), changes, 'before')
                data = payloads[patch['file']]
                args = ('apply', '--cached', '--whitespace=error-all')
                index_git(repo, index, *args, '--check', '-', data=data)
                index_git(repo, index, *args, '-', data=data)
                after = sync.oid(index_git(repo, index, 'write-tree').decode('ascii').strip())
                require(set(sync.paths(repo, current, after)) == set(changes), 'Unexpected patch change inventory')
                check_pins(guard.entries(repo, after, sync.git), changes, 'after')
                applied.append({'feature': feature['id'], 'file': patch['file'], 'sha256': patch['sha256'],
                                'before_tree': current, 'after_tree': after})
                current = after
    return {'schema': 'appmanagerx.patch-review.v1', 'status': 'PATCHED' if applied else 'UNPATCHED',
            'base_tree': base_tree, 'catalog_commit': catalog_commit, 'catalog_sha256': hashlib.sha256(raw).hexdigest(),
            'selected_features': [f['id'] for f in chosen], 'patches': applied, 'candidate_tree': current,
            'merge_authorized': False, 'hosted_acceptance': 'NOT_RUN'}


def review(source, base, catalog_commit, selection='default'):
    # A new bare Git store reads the source's immutable objects via an alternate.
    # It owns all new blobs/trees and its own disposable index; no source refs,
    # working files, Git config, hooks or index are modified.
    source = Path(source).resolve(strict=True)
    common = Path(os.fsdecode(sync.git(source, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.rstrip(b'\n')))
    objects = (common / 'objects').resolve(strict=True)
    require(objects.is_dir() and '\n' not in str(objects) and '\r' not in str(objects), 'Invalid object store')
    with tempfile.TemporaryDirectory(prefix='amx-patch-store-') as tmp:
        repo = Path(tmp)
        sync.git(repo, 'init', '--bare', '--template=', '--object-format=sha1')
        (repo / 'objects/info/alternates').write_bytes(os.fsencode(objects) + b'\n')
        return apply_in_store(repo, base, catalog_commit, selection)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True, type=Path)
    parser.add_argument('--base', required=True)
    parser.add_argument('--catalog-commit', required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--none', action='store_true')
    modes.add_argument('--feature', action='append')
    args = parser.parse_args()
    try:
        result = review(args.repo, args.base, args.catalog_commit,
                        'none' if args.none else args.feature or 'default')
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        reason = str(exc) if isinstance(exc, (PatchRefused, sync.Refused, guard.GuardRefused)) else type(exc).__name__
        print(json.dumps({'schema': 'appmanagerx.patch-review.v1', 'status': 'REFUSED', 'reason': reason,
                          'candidate_tree': None, 'merge_authorized': False}, sort_keys=True))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
