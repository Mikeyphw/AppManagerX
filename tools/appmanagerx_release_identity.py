# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect the actual packaged release manifest using the provisioned Android SDK.

Unsigned release APKs are valid identity evidence, not distribution artifacts.
No signing, Gradle execution or deployment is performed here.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__:
    from . import appmanagerx_ci as ci
else:
    import appmanagerx_ci as ci

APP_ID = 'io.github.muntashirakon.AppManager'
OLD_ID = 'shiroikuma.oyokanri'
A = '{http://schemas.android.com/apk/res/android}'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def hash_file(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def sdk_analyzer():
    """Use the same SDK command-line-tools installation as sdkmanager."""
    root = Path(os.environ['ANDROID_HOME']).resolve(strict=True)
    manager = shutil.which('sdkmanager')
    require(manager is not None, 'Missing sdkmanager')
    manager = Path(manager).resolve(strict=True)
    require(manager.is_relative_to(root / 'cmdline-tools'), 'Wrong SDK manager')
    analyzer = manager.with_name('apkanalyzer')
    require(analyzer.is_file() and os.access(analyzer, os.X_OK)
            and analyzer.resolve().is_relative_to(root / 'cmdline-tools'), 'Missing provisioned apkanalyzer')
    return analyzer


def discover_release(directory):
    require(directory.is_dir() and not directory.is_symlink(), 'Missing release APK directory')
    metadata = directory / 'output-metadata.json'
    require(metadata.is_file() and not metadata.is_symlink(), 'Missing release metadata')
    data = json.loads(metadata.read_bytes())
    require(isinstance(data, dict) and data.get('version') == 3
            and data.get('artifactType') == {'type': 'APK', 'kind': 'Directory'}
            and data.get('variantName') == 'release' and data.get('applicationId') == APP_ID,
            'Unexpected release metadata identity')
    elements = data.get('elements')
    require(isinstance(elements, list) and len(elements) == 1 and isinstance(elements[0], dict),
            'Expected exactly one release APK')
    item = elements[0]
    require((item.get('type') == 'SINGLE' and item.get('filters') == []) or
            (item.get('type') == 'ONE_OF_MANY' and item.get('filters') == [{'filterType': 'ABI', 'value': 'arm64-v8a'}]),
            'Unexpected release APK ABI')
    name = item.get('outputFile')
    require(isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]*\.apk', name), 'Unsafe release APK filename')
    apk = directory / name
    require(apk.is_file() and not apk.is_symlink() and apk.stat().st_size > 0
            and {p.name for p in directory.glob('*.apk')} == {name}, 'Missing or ambiguous release APK')
    return apk


def manifest_identity(raw):
    require(len(raw) <= 8 * 1024 * 1024 and b'\0' not in raw
            and b'<!DOCTYPE' not in raw.upper() and b'<!ENTITY' not in raw.upper(), 'Unsafe decoded manifest')
    manifest = ET.fromstring(raw)
    require(manifest.tag == 'manifest' and manifest.get('package') == APP_ID, 'Wrong actual release package')
    apps = manifest.findall('application')
    require(len(apps) == 1, 'Ambiguous application manifest')
    app = apps[0]
    require(app.get(A + 'debuggable', 'false') == 'false' and app.get(A + 'testOnly', 'false') == 'false',
            'Release is debuggable or test-only')

    def name(value):
        if value.startswith('.'):
            return APP_ID + value
        return value if '.' in value else APP_ID + '.' + value

    def components(tag):
        entries = {}
        for el in app.findall(tag):
            value = el.get(A + 'name', '')
            require(value and name(value) not in entries, f'Missing or duplicate {tag} name')
            entries[name(value)] = el
        return entries

    providers = components('provider')
    authorities = set()
    for el in providers.values():
        for authority in el.get(A + 'authorities', '').split(';'):
            require(authority and authority not in authorities and not authority.startswith(OLD_ID + '.')
                    and '${' not in authority, 'Invalid, duplicate or legacy provider authority')
            authorities.add(authority)
    for cls, suffix, attrs in (
            (APP_ID + '.fm.FmProvider', 'file', {'exported': 'false', 'grantUriPermissions': 'true', 'permission': None}),
            ('rikka.shizuku.ShizukuProvider', 'shizuku', {'exported': 'true', 'enabled': 'true', 'multiprocess': 'false',
                                                      'permission': 'android.permission.INTERACT_ACROSS_USERS_FULL'}),
            (APP_ID + '.appdata.self.OwnDataProvider', 'automation', {'enabled': 'true', 'exported': 'true', 'permission': None})):
        el = providers.get(cls)
        require(el is not None and el.get(A + 'authorities') == APP_ID + '.' + suffix, f'Wrong provider identity: {cls}')
        for key, value in attrs.items():
            require(el.get(A + key) == value, f'Provider policy changed: {cls} {key}')
    receivers = components('receiver')
    activities = components('activity')
    for cls, suffixes in ((APP_ID + '.logcat.RecordingWidgetProvider', ('RECORD_OR_STOP',)),
                          (APP_ID + '.settings.StateExportReceiver', ('EXPORT_STATE', 'LIST_CATEGORIES', 'CANCEL_EXPORT'))):
        el = receivers.get(cls)
        require(el is not None and el.get(A + 'exported') == 'true', f'Missing receiver: {cls}')
        actual = {a.get(A + 'name') for a in el.iter('action')}
        require({APP_ID + '.action.' + s for s in suffixes} <= actual, f'Wrong receiver actions: {cls}')
    vt = activities.get(APP_ID + '.scanner.vt.VtReportActivity')
    require(vt is not None and vt.get(A + 'exported') == 'true'
            and OLD_ID + '.action.VT_SCAN' in {a.get(A + 'name') for a in vt.iter('action')}, 'Missing VT protocol')
    aliases = components('activity-alias')
    for alias, target in (('.editor.EditorActivity', '.editor.CodeEditorActivity'),
                          ('.apk.installer.AppInfoActivity', '.details.AppDetailsActivity'),
                          ('.details.AppInfoActivity', '.details.AppDetailsActivity'),
                          ('.intercept.BrowserInterceptor', '.intercept.ActivityInterceptor'),
                          ('.fm.FilesActivity', '.fm.FmActivity')):
        el = aliases.get(APP_ID + alias)
        require(el is not None and name(el.get(A + 'targetActivity', '')) == APP_ID + target
                and APP_ID + target in activities and el.get(A + 'exported') == 'true', f'Wrong alias: {alias}')
    for el in manifest.iter():
        for attr, value in el.attrib.items():
            require('${' not in value, 'Unresolved manifest placeholder')
            if attr in (A + 'permission', A + 'readPermission', A + 'writePermission') or (
                    attr == A + 'name' and el.tag in ('permission', 'permission-group', 'permission-tree', 'uses-permission', 'uses-permission-sdk-23')):
                require(not value.startswith(OLD_ID + '.'), 'Legacy package-bound permission')
            if attr == A + 'name' and el.tag == 'action':
                require(not value.startswith(OLD_ID + '.action.') or value == OLD_ID + '.action.VT_SCAN', 'Legacy package-bound action')
    return {'application_id': APP_ID, 'debuggable': False, 'test_only': False,
            'provider_authorities': sorted(authorities), 'reviewed_aliases': 5,
            'reviewed_receiver_actions': 4, 'legacy_vt_protocol': True}


def evidence(root, analyzer):
    apk = discover_release(root / 'app/build/outputs/apk/release')
    ci.verify_apk(apk)
    require(analyzer.is_file() and os.access(analyzer, os.X_OK), 'Missing apkanalyzer')
    before = hash_file(apk)
    raw = subprocess.run([str(analyzer), 'manifest', 'print', str(apk)], check=True,
                         stdout=subprocess.PIPE, timeout=120).stdout
    identity = manifest_identity(raw)
    require(hash_file(apk) == before, 'APK changed during manifest inspection')
    return {'path': apk.relative_to(root).as_posix(), 'sha256': before, 'size': apk.stat().st_size,
            'decoded_manifest_sha256': hashlib.sha256(raw).hexdigest(), **identity,
            'scope': 'packaged release manifest and archive only; signing and device acceptance not established'}
