# SPDX-License-Identifier: GPL-3.0-or-later
"""Exact-byte guard for reviewed AppManagerX UI and package identity changes.

A protected-file change is a review requirement, not proof of a regression.
The original inventory is derived from M00–M05 history, never from an incoming
upstream tree. Explicitly reviewed pin updates may change bytes, not omit paths.
M07 adds identity-bearing build inputs, manifests and integration routes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath

BASE = 'ab3dc8f01bede9a0e9ef0da33ce4ec59ac6b0278'
M05 = '322782f7c3e39526db779186c41e3205078690d2'
MANIFEST = 'tools/appmanagerx_ui_pins.json'
PREFIXES = ('app/', 'libcore/ui/')
APP_ID = 'io.github.muntashirakon.AppManager'
DEBUG_SUFFIX = '.appmanagerx.debug'
JAVA = 'app/src/main/java/io/github/muntashirakon/AppManager/'
# M07 runtime routes explicitly reviewed in P01–P03. The installer patch
# pre/postimage guard is separate: these pins describe the unpatched tree.
IDENTITY_PATHS = tuple(JAVA + path for path in (
    'apk/installer/PackageInstallerActivity.java', 'apk/installer/PackageInstallerCompat.java',
    'appdata/AppDataClient.java', 'appdata/AppDataContract.java',
    'appdata/self/AutomationCallers.java', 'appdata/self/MigrationKit.java',
    'appdata/self/OwnDataProvider.java', 'appstartup/AppLaunchContract.java',
    'appstartup/AppLaunchDelegate.java', 'details/AppDetailsActivity.java',
    'devicepolicy/PolicyApiClient.java', 'editor/CodeEditorActivity.java',
    'fm/FmActivity.java', 'fm/FmProvider.java', 'intercept/ActivityInterceptor.java',
    'logcat/RecordingWidgetProvider.java', 'main/ShareBackupHandler.java',
    'processreaper/ForkFix.java', 'processreaper/ProcessClassifier.java',
    'profiles/ProtectedAppsProfile.java', 'scanner/vt/VtContract.java',
    'scanner/vt/VtReportActivity.java', 'settings/AutomationAuth.java',
    'settings/FeatureController.java', 'settings/ShizukuOps.java',
    'settings/StateExportReceiver.java', 'utils/HuaweiUtils.java',
)) + (
    'app/src/main/java/io/github/muntashirakon/io/LocalFileOverlay.java',
    'app/src/test/java/io/github/muntashirakon/io/LocalFileOverlayIdentityTest.java',
    'app/src/test/java/io/github/muntashirakon/io/ShadowLocalFileOverlay.java',
    'app/src/test/java/io/github/muntashirakon/AppManager/fm/FmProviderTest.java',
    'app/src/main/res/values/strings.xml',
    'libserver/src/main/java/io/github/muntashirakon/AppManager/server/common/ServerActions.java',
    'server/src/main/java/io/github/muntashirakon/AppManager/server/LifecycleAgent.java',
)


# Reviewed runtime correction and robot branding resources, independent of M05 history.
BRANDING_PATHS = (
    'app/branding/app-icon.svg',
    'app/branding/generate.py',
    'app/branding/source-sha256.json',
    'app/branding/splash.svg',
    'app/branding/status-bar-icon.svg',
    'app/src/main/ic_launcher-playstore.png',
    'app/src/main/res/drawable-anydpi-v24/ic_amx_splash_artwork.xml',
    'app/src/main/res/drawable-anydpi-v24/ic_default_notification.xml',
    'app/src/main/res/drawable-hdpi/ic_default_notification.png',
    'app/src/main/res/drawable-mdpi/ic_default_notification.png',
    'app/src/main/res/drawable-nodpi/ic_amx_splash_artwork.png',
    'app/src/main/res/drawable-xhdpi/ic_default_notification.png',
    'app/src/main/res/drawable-xxhdpi/ic_default_notification.png',
    'app/src/main/res/drawable/ic_amx_launcher_background.xml',
    'app/src/main/res/drawable/ic_amx_launcher_monochrome.xml',
    'app/src/main/res/drawable/ic_launcher_foreground.xml',
    'app/src/main/res/drawable/ic_splash_logo.xml',
    'app/src/main/res/layout/activity_authentication.xml',
    'app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml',
    'app/src/main/res/mipmap-anydpi-v26/ic_launcher_round.xml',
    'app/src/main/res/mipmap-hdpi/ic_launcher.png',
    'app/src/main/res/mipmap-hdpi/ic_launcher_round.png',
    'app/src/main/res/mipmap-mdpi/ic_launcher.png',
    'app/src/main/res/mipmap-mdpi/ic_launcher_round.png',
    'app/src/main/res/mipmap-xhdpi/ic_launcher.png',
    'app/src/main/res/mipmap-xhdpi/ic_launcher_round.png',
    'app/src/main/res/mipmap-xxhdpi/ic_launcher.png',
    'app/src/main/res/mipmap-xxhdpi/ic_launcher_round.png',
    'app/src/main/res/mipmap-xxxhdpi/ic_launcher.png',
    'app/src/main/res/mipmap-xxxhdpi/ic_launcher_round.png',
    'app/src/main/res/values-ar/strings.xml',
    'app/src/main/res/values-cs-rCZ/strings.xml',
    'app/src/main/res/values-cs/disclaimer.xml',
    'app/src/main/res/values-da/strings.xml',
    'app/src/main/res/values-de/disclaimer.xml',
    'app/src/main/res/values-de/strings.xml',
    'app/src/main/res/values-el/disclaimer.xml',
    'app/src/main/res/values-eo/disclaimer.xml',
    'app/src/main/res/values-es-rES/strings.xml',
    'app/src/main/res/values-es/disclaimer.xml',
    'app/src/main/res/values-fa/disclaimer.xml',
    'app/src/main/res/values-fa/strings.xml',
    'app/src/main/res/values-fr/disclaimer.xml',
    'app/src/main/res/values-fr/strings.xml',
    'app/src/main/res/values-hi/strings.xml',
    'app/src/main/res/values-hu/disclaimer.xml',
    'app/src/main/res/values-hu/strings.xml',
    'app/src/main/res/values-in-rID/disclaimer.xml',
    'app/src/main/res/values-in-rID/strings.xml',
    'app/src/main/res/values-it-rIT/disclaimer.xml',
    'app/src/main/res/values-it-rIT/strings.xml',
    'app/src/main/res/values-iw/disclaimer.xml',
    'app/src/main/res/values-ja/disclaimer.xml',
    'app/src/main/res/values-ja/strings.xml',
    'app/src/main/res/values-ja/strings_fork.xml',
    'app/src/main/res/values-ko/strings.xml',
    'app/src/main/res/values-lv/disclaimer.xml',
    'app/src/main/res/values-lv/strings.xml',
    'app/src/main/res/values-nb-rNO/disclaimer.xml',
    'app/src/main/res/values-nb-rNO/strings.xml',
    'app/src/main/res/values-nl/disclaimer.xml',
    'app/src/main/res/values-nl/strings.xml',
    'app/src/main/res/values-pl/strings.xml',
    'app/src/main/res/values-pt-rBR/disclaimer.xml',
    'app/src/main/res/values-pt-rBR/strings.xml',
    'app/src/main/res/values-pt/disclaimer.xml',
    'app/src/main/res/values-pt/strings.xml',
    'app/src/main/res/values-ro/disclaimer.xml',
    'app/src/main/res/values-ro/strings.xml',
    'app/src/main/res/values-ru-rRU/disclaimer.xml',
    'app/src/main/res/values-ru-rRU/strings.xml',
    'app/src/main/res/values-sq/disclaimer.xml',
    'app/src/main/res/values-sv/strings.xml',
    'app/src/main/res/values-tr-rTR/disclaimer.xml',
    'app/src/main/res/values-tr-rTR/strings.xml',
    'app/src/main/res/values-uk-rUA/strings.xml',
    'app/src/main/res/values-uk/disclaimer.xml',
    'app/src/main/res/values-vi/strings.xml',
    'app/src/main/res/values-zh-rCN/disclaimer.xml',
    'app/src/main/res/values-zh-rCN/strings.xml',
    'app/src/main/res/values-zh-rTW/disclaimer.xml',
    'app/src/main/res/values-zh-rTW/strings.xml',
    'app/src/main/res/values/ic_launcher_background.xml',
    'app/src/test/java/io/github/muntashirakon/AppManager/utils/appearance/MultiSelectionInflationTest.java',
    'libcore/ui/src/main/java/io/github/muntashirakon/multiselection/MultiSelectionActionsView.java',
)


def identity_input(path):
    """Recognize additional build inputs/manifest overlays introduced upstream."""
    name = path.rsplit('/', 1)[-1]
    return (name == 'AndroidManifest.xml' or name.endswith(('.gradle', '.gradle.kts'))
            or name in ('gradle.properties', 'libs.versions.toml', 'local.properties', 'gradlew', 'gradlew.bat')
            or path in ('gradle', 'buildSrc', 'build-logic')
            or path.startswith(('gradle/', 'buildSrc/', 'build-logic/')))


def identity_inventory(tree_entries):
    return {path for path, entry in tree_entries.items()
            if entry['kind'] != 'tree' and identity_input(path)}


def valid_build_identity(raw):
    """Literal declaration check, not Groovy execution or built APK proof."""
    source = raw.decode('utf-8')
    for key, value in (('namespace', APP_ID), ('applicationId', APP_ID),
                       ('applicationIdSuffix', DEBUG_SUFFIX)):
        lines = re.findall(r'^\s*' + key + r'\b[^\r\n]*', source, re.MULTILINE)
        if len(lines) != 1 or not re.fullmatch(
                r"\s*" + key + r"\s+(['\"])" + re.escape(value) + r"\1\s*", lines[0]):
            return False
    return True
CONTROLS = (MANIFEST, 'tools/appmanagerx_ui_guard.py', 'tools/appmanagerx_sync.py',
            'tools/appmanagerx_upstream.json', 'tools/appmanagerx_ci.py',
            'tests/test_appmanagerx_bootstrap.py', 'tests/test_appmanagerx_sync.py',
            'tests/test_appmanagerx_ui_guard.py', 'config/delivery-required-ci.json',
            '.devtool.toml', '.github/workflows/tests.yml', '.github/workflows/lint.yml',
            '.github/workflows/codeql.yml', '.github/workflows/appmanagerx-ci24.yml',
            '.github/workflows/appmanagerx-upstream-review.yml',
            'tools/appmanagerx_patches.py', 'tools/appmanagerx_patches.json',
            'tests/test_appmanagerx_patches.py', 'tests/test_appmanagerx_installer_patch.py',
            'patches/optional-apk-cleanup/0001-installer-cleanup.patch',
            'tools/appmanagerx_patch_compat.py', 'tests/test_appmanagerx_patch_compat.py',
            'tools/appmanagerx_dual_build.py', 'tests/test_appmanagerx_dual_build.py',
            'tools/appmanagerx_reconcile.py', 'tests/test_appmanagerx_reconcile.py',
            'tests/test_appmanagerx_identity.py', 'tests/probe_appmanagerx_automation.py',
            'tools/appmanagerx_release_identity.py', 'tests/test_appmanagerx_release_identity.py',
            'tests/test_appmanagerx_branding.py')
OID = re.compile(r'[0-9a-f]{40}\Z')


class GuardRefused(ValueError):
    """Invalid, missing or ambiguous protection evidence."""


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise GuardRefused('Duplicate manifest key')
        result[key] = value
    return result


def safe_path(path):
    if (not isinstance(path, str) or not (path.startswith(PREFIXES) or path in IDENTITY_PATHS or path in BRANDING_PATHS or identity_input(path))
            or any(c in path for c in ('\\', '\x00', '\n', '\r'))
            or any(x in ('', '.', '..') for x in path.split('/'))
            or str(PurePosixPath(path)) != path):
        raise GuardRefused('Unsafe protected path')
    return path


def load_manifest(raw):
    try:
        value = json.loads(raw, object_pairs_hook=unique_pairs)
    except (ValueError, UnicodeError) as exc:
        raise GuardRefused('Malformed UI protection manifest') from exc
    if (not isinstance(value, dict) or set(value) != {'schema', 'upstream_base', 'inventory_commit', 'paths'}
            or value['schema'] != 'appmanagerx.ui-pins.v1'
            or value['upstream_base'] != BASE or value['inventory_commit'] != M05
            or not isinstance(value['paths'], dict) or not value['paths']):
        raise GuardRefused('Invalid UI protection manifest identity')
    for path, pin in value['paths'].items():
        safe_path(path)
        if pin is not None and (not isinstance(pin, dict) or set(pin) != {'mode', 'blob'}
                or pin['mode'] not in ('100644', '100755') or not isinstance(pin['blob'], str)
                or not OID.fullmatch(pin['blob']) or pin['blob'] == '0' * 40):
            raise GuardRefused('Invalid UI file pin')
    return value['paths']


def blob_id(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode('ascii') + b'\0' + data, usedforsecurity=False).hexdigest()


def worktree_entry(root, path):
    safe_path(path)
    target = root
    for part in path.split('/'):
        target = target / part
        if target.is_symlink():
            raise GuardRefused('Symlink in protected worktree path')
    try:
        info = target.stat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise GuardRefused('Protected worktree path is not a regular file')
    return {'mode': '100755' if info.st_mode & stat.S_IXUSR else '100644',
            'blob': blob_id(target.read_bytes())}


def check_worktree(root):
    root = Path(root)
    manifest = root / MANIFEST
    if manifest.is_symlink() or manifest.parent.is_symlink():
        raise GuardRefused('Symlink in UI manifest path')
    pins = load_manifest(manifest.read_bytes())
    return [path for path, pin in sorted(pins.items()) if worktree_entry(root, path) != pin]


def entries(repo, tree, git):
    """Read Git modes/blobs directly, without checkout or filter execution."""
    raw = git(repo, 'ls-tree', '-r', '-t', '-z', tree).stdout
    result = {}
    for line in raw.split(b'\0'):
        if not line:
            continue
        meta, path = line.split(b'\t', 1)
        mode, kind, sha = meta.decode('ascii').split()
        result[os.fsdecode(path)] = {'mode': mode, 'blob': sha, 'kind': kind}
    return result


def pin_entry(entry):
    if entry is None:
        return None
    return {'mode': entry['mode'], 'blob': entry['blob']}


def historical_inventory(repo, git):
    raw = git(repo, 'diff', '--name-only', '--no-renames', '-z', BASE, M05, '--', *PREFIXES).stdout
    return {safe_path(os.fsdecode(p)) for p in raw.split(b'\0') if p}


def required_inventory(repo, git, current=None):
    # Derive the immutable historical set independently. Baseline build inputs
    # cannot be dropped merely by deleting them from the current checkout.
    return (historical_inventory(repo, git) | set(IDENTITY_PATHS) | set(BRANDING_PATHS)
            | identity_inventory(entries(repo, M05, git))
            | identity_inventory(current or {}))


def path_entry(entries, path):
    # A symlink or regular file replacing a parent of an intentionally absent
    # path is not equivalent to a safe absence.
    parts = path.split('/')
    for i in range(1, len(parts)):
        parent = entries.get('/'.join(parts[:i]))
        if parent is not None and parent['kind'] != 'tree':
            return parent
    return entries.get(path)


def evaluate(pins, current, candidate, required, identity_valid=True):
    if set(pins) != set(required):
        raise GuardRefused('Protected inventory differs from original M00–M05 and M07 identity path set')
    if any(path not in current or current[path]['kind'] != 'blob' or current[path]['mode'] != '100644'
           for path in CONTROLS):
        raise GuardRefused('Missing or invalid review control file')
    drift = [path for path, pin in sorted(pins.items()) if pin_entry(path_entry(current, path)) != pin]
    # Do not let a new manifest or Gradle script bypass a fixed historical pin
    # inventory. Explicitly reviewed current additions must be pinned too.
    protected = set(pins) | set(CONTROLS)
    if candidate is not None:
        protected |= identity_inventory(candidate)
    changes = [] if candidate is None else [path for path in sorted(protected)
                                            if path_entry(current, path) != path_entry(candidate, path)]
    if not identity_valid:
        drift = sorted(set(drift) | {'app/build.gradle'})
    status = ('CURRENT_PIN_DRIFT' if drift else 'PROTECTED_CHANGE_REVIEW_REQUIRED' if changes
              else 'NO_CANDIDATE' if candidate is None else 'UNCHANGED')
    return {'status': status, 'protected_paths': len(pins), 'control_paths': len(CONTROLS),
            'current_drift': drift, 'candidate_changes': changes,
            'package_declarations': 'MATCH' if identity_valid else 'MISMATCH',
            'behavioral_acceptance': 'NOT_RUN'}


def protect_review(repo, result, git):
    current = result['tips']['custom']['commit']
    if git(repo, 'merge-base', '--is-ancestor', M05, current, allowed=(0, 1)).returncode != 0:
        raise GuardRefused('Origin custom lost reviewed M05 ancestry')
    current_entries = entries(repo, current, git)
    manifest = current_entries.get(MANIFEST)
    if not manifest or manifest['kind'] != 'blob' or manifest['mode'] != '100644':
        raise GuardRefused('Missing regular UI protection manifest in origin custom')
    pins = load_manifest(git(repo, 'cat-file', 'blob', manifest['blob']).stdout)
    required = required_inventory(repo, git, current_entries)
    # An ancestor path may become a symlink/tree or disappear. ls-tree leaf
    # inventory detects that as missing or different, including deleted pins.
    candidate_tree = result['candidate_tree']
    prospective = entries(repo, candidate_tree, git) if candidate_tree is not None else None
    # Check the invariant independently of a possibly repinned current file.
    # Fixtures with no Android project have no app/build.gradle declaration.
    build = path_entry(current_entries, 'app/build.gradle')
    identity_valid = True
    if 'app/build.gradle' in required:
        identity_valid = (build is not None and build['kind'] == 'blob'
                          and build['mode'] == '100644'
                          and valid_build_identity(git(repo, 'cat-file', 'blob', build['blob']).stdout))
    report = evaluate(pins, current_entries, prospective, required, identity_valid)
    result['ui_protection'] = report
    if report['status'] in ('CURRENT_PIN_DRIFT', 'PROTECTED_CHANGE_REVIEW_REQUIRED'):
        result['candidate_tree'] = None
        if result['status'] != 'CONFLICT_REVIEW_REQUIRED':
            result['status'] = 'UI_REVIEW_REQUIRED'
    return result
