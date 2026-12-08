"""Inspect the pinned Oyokanri upstream without changing a checkout or publishing.

The merge-tree calculation is a preview, never a native merge authorization.
A successful scan is not hosted Android qualification.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

if __package__:
    from . import appmanagerx_ui_guard as ui_guard
else:
    import appmanagerx_ui_guard as ui_guard

ORIGIN = 'https://github.com/Mikeyphw/AppManagerX.git'
UPSTREAM = 'https://github.com/ShiroiKuma0/shiroikuma-oyokanri.git'
POLICY = Path(__file__).with_name('appmanagerx_upstream.json')
OID = re.compile(r'[0-9a-f]{40}\Z')
REFS = {
    'custom': 'refs/appmanagerx/origin/custom',
    'master': 'refs/appmanagerx/origin/master',
    'upstream_custom': 'refs/appmanagerx/upstream/custom',
    'upstream_master': 'refs/appmanagerx/upstream/master',
}


class Refused(ValueError):
    """An unsafe or ambiguous review input."""


def oid(value: str) -> str:
    if not isinstance(value, str) or not OID.fullmatch(value) or value == '0' * 40:
        raise Refused('Expected a nonzero full SHA-1 commit or tree identity')
    return value


def git_env() -> dict[str, str]:
    # The temporary object store must not inherit caller Git path/config overrides.
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT='0', GIT_NO_REPLACE_OBJECTS='1', LC_ALL='C')
    return env


def git(repo: Path, *args: str, allowed: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(['git', '-C', str(repo), *args], env=git_env(),
                            capture_output=True, check=False, timeout=180)
    if result.returncode not in allowed:
        # Do not echo network/credential diagnostics into a public artifact.
        raise Refused(f'Git {args[0]} failed (exit {result.returncode})')
    return result


def commit(repo: Path, ref: str) -> str:
    value = oid(git(repo, 'rev-parse', '--verify', ref).stdout.decode('ascii').strip())
    if git(repo, 'cat-file', '-t', value).stdout != b'commit\n':
        raise Refused('Ref does not directly identify a commit')
    return value


def tree(repo: Path, sha: str) -> str:
    return oid(git(repo, 'rev-parse', '--verify', oid(sha) + '^{tree}').stdout.decode('ascii').strip())


def ancestor(repo: Path, base: str, head: str) -> bool:
    return git(repo, 'merge-base', '--is-ancestor', oid(base), oid(head), allowed=(0, 1)).returncode == 0


def paths(repo: Path, base: str, head: str) -> list[str]:
    raw = git(repo, 'diff', '--name-only', '--no-renames', '-z', oid(base), oid(head), '--').stdout
    return sorted(os.fsdecode(p) for p in raw.split(b'\0') if p)


def policy(path: Path = POLICY) -> dict[str, str]:
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict) or set(value) != {'schema', 'upstream', 'reviewed_custom', 'reviewed_master'}:
        raise Refused('Unexpected upstream policy fields')
    if value['schema'] != 'appmanagerx.upstream-policy.v1' or value['upstream'] != UPSTREAM:
        raise Refused('Unrecognized upstream policy')
    for key in ('reviewed_custom', 'reviewed_master'):
        oid(value[key])
    return value


def inspect(repo: Path, expected_custom: str, pins: dict[str, str]) -> dict:
    """Review actual Git objects, using no worktree/index or branch mutations."""
    tips = {name: commit(repo, ref) for name, ref in REFS.items()}
    current, mirror = tips['custom'], tips['master']
    incoming, upstream_master = tips['upstream_custom'], tips['upstream_master']
    if current != oid(expected_custom):
        raise Refused('Origin custom changed since requested review; rescan exact new HEAD')
    for key in ('reviewed_custom', 'reviewed_master'):
        if commit(repo, oid(pins[key])) != pins[key]:
            raise Refused('Reviewed pin is not a commit')
    if not ancestor(repo, pins['reviewed_custom'], current):
        raise Refused('Origin custom lost reviewed Oyokanri ancestry')
    if not ancestor(repo, pins['reviewed_custom'], incoming):
        raise Refused('Oyokanri custom rewound or replaced reviewed history')
    if not ancestor(repo, pins['reviewed_master'], mirror) or not ancestor(repo, pins['reviewed_master'], upstream_master):
        raise Refused('Original master history was replaced')
    if not ancestor(repo, upstream_master, incoming):
        raise Refused('Upstream custom does not contain current upstream master; manual review required')
    if mirror == upstream_master:
        mirror_state = 'CURRENT'
    elif ancestor(repo, mirror, upstream_master):
        mirror_state = 'FAST_FORWARD_REVIEW_REQUIRED'
    else:
        raise Refused('Origin master contains non-upstream history; never overwrite it')
    bases = git(repo, 'merge-base', '--all', current, incoming).stdout.decode('ascii').splitlines()
    if len(bases) != 1:
        raise Refused('Expected one unique merge base')
    base = oid(bases[0])
    ours, theirs = paths(repo, base, current), paths(repo, base, incoming)
    result = {
        'schema': 'appmanagerx.upstream-review.v1',
        'upstream': UPSTREAM,
        'origin': ORIGIN,
        'tips': {k: {'commit': v, 'tree': tree(repo, v)} for k, v in tips.items()},
        'reviewed_pins': {k: pins[k] for k in ('reviewed_custom', 'reviewed_master')},
        'merge_base': base,
        'mirror': mirror_state,
        'local_changed_paths': ours,
        'upstream_changed_paths': theirs,
        'overlapping_paths': sorted(set(ours) & set(theirs)),
        'upstream_commits': int(git(repo, 'rev-list', '--count', f'{current}..{incoming}').stdout),
        'merge_authorized': False,
        'hosted_acceptance': 'NOT_RUN',
        'candidate_tree': None,
    }
    if ancestor(repo, incoming, current):
        result.update(status='ALREADY_INTEGRATED', candidate_tree=tree(repo, current))
        return result
    preview = git(repo, 'merge-tree', '--write-tree', '--name-only', '-z', current, incoming, allowed=(0, 1))
    prospective = oid(preview.stdout.split(b'\0', 1)[0].decode('ascii').strip())
    if git(repo, 'cat-file', '-t', prospective).stdout != b'tree\n':
        raise Refused('Merge preview did not produce a tree')
    if preview.returncode == 1:
        result['status'] = 'CONFLICT_REVIEW_REQUIRED'
        # No usable candidate tree is advertised on conflict, even if Git wrote one.
        return result
    result.update(status='MERGE_REVIEW_REQUIRED', candidate_tree=prospective)
    return result


def scan(expected_custom: str) -> dict:
    # Fixed public HTTPS remotes; neither fork metadata nor user remote names are authority.
    pins = policy()
    oid(expected_custom)
    with tempfile.TemporaryDirectory(prefix='appmanagerx-sync-') as tmp:
        repo = Path(tmp)
        git(repo, 'init', '--bare', '--template=', '--object-format=sha1')
        for remote, custom, master in ((ORIGIN, 'custom', 'master'), (UPSTREAM, 'upstream_custom', 'upstream_master')):
            git(repo, '-c', 'http.followRedirects=false', '-c', 'protocol.allow=never',
                '-c', 'protocol.https.allow=always', 'fetch', '--no-tags', '--no-recurse-submodules',
                '--no-write-fetch-head', remote, f'refs/heads/custom:{REFS[custom]}',
                f'refs/heads/master:{REFS[master]}')
        # Ensure tips did not change while fetching/previewing; the report is not a future lease.
        result = ui_guard.protect_review(repo, inspect(repo, expected_custom, pins), git)
        # Import lazily: the patch engine shares the exact Git helpers above.
        if __package__:
            from . import appmanagerx_patch_compat as compat
        else:
            import appmanagerx_patch_compat as compat
        result = compat.protect_review(repo, result)
        for remote, custom, master in ((ORIGIN, 'custom', 'master'), (UPSTREAM, 'upstream_custom', 'upstream_master')):
            raw = git(repo, '-c', 'http.followRedirects=false', '-c', 'protocol.allow=never',
                      '-c', 'protocol.https.allow=always', 'ls-remote', '--exit-code', '--refs', remote,
                      'refs/heads/custom', 'refs/heads/master').stdout.decode('ascii')
            expected = {f"{result['tips'][custom]['commit']}\trefs/heads/custom",
                        f"{result['tips'][master]['commit']}\trefs/heads/master"}
            rows = raw.splitlines()
            if len(rows) != 2 or set(rows) != expected:
                raise Refused('Remote branch changed during review; rescan')
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-custom', required=True, help='Exact reviewed origin/custom SHA')
    args = parser.parse_args()
    try:
        result = scan(args.expected_custom)
    except (Refused, OSError, subprocess.TimeoutExpired, ValueError) as exc:
        # Refusal reports are distinguishable from successful exact-source reports.
        reason = str(exc) if isinstance(exc, (Refused, ui_guard.GuardRefused)) else type(exc).__name__
        print(json.dumps({'schema': 'appmanagerx.upstream-review.v1', 'status': 'REFUSED', 'reason': reason,
                          'merge_authorized': False}, sort_keys=True))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result['status'] in ('CONFLICT_REVIEW_REQUIRED', 'UI_REVIEW_REQUIRED', 'PATCH_REVIEW_REQUIRED') else 0


if __name__ == '__main__':
    raise SystemExit(main())
