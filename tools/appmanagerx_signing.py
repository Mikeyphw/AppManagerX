# SPDX-License-Identifier: GPL-3.0-or-later
"""Owner-dispatched hosted release signing. No private data in receipts or argv."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

if __package__:
    from . import appmanagerx_ci as ci
    from . import appmanagerx_patches as patches
    from . import appmanagerx_release_identity as identity
else:
    import appmanagerx_ci as ci
    import appmanagerx_patches as patches
    import appmanagerx_release_identity as identity

CERTIFICATE = '974d5841ac52a3a65b0c6ee544c88dd029ecf58a6350765f2afc8284ae2ac33a'
REPOSITORY = 'Mikeyphw/AppManagerX'
REPOSITORY_ID = '1462782533'
ALIAS = 'appmanagerx-release'
SECRET = 'AMX_RELEASE_SIGNING_BUNDLE'
APK = 'AppManagerX-arm64-v8a.apk'


class SigningRefused(ValueError):
    """Controlled, secret-free refusal reason."""


def require(ok, reason):
    if not ok:
        raise SigningRefused(reason)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON key')
        result[key] = value
    return result


def load(raw):
    return json.loads(raw, object_pairs_hook=unique)


def run(args, env=None):
    # Never relay SDK/keystore stderr, subprocess exception text, or raw output.
    try:
        result = subprocess.run([str(a) for a in args], env=env, capture_output=True,
                                timeout=180, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise SigningRefused('Required signing tool unavailable or timed out') from None
    require(result.returncode == 0, 'Required signing tool failed')
    return result.stdout


def version(raw):
    require(isinstance(raw, str) and re.fullmatch(r'[1-9][0-9]{0,9}', raw), 'Invalid version code')
    code = int(raw)
    require(code <= 2100000000, 'Version code out of range')
    return code


def context(root):
    require(os.environ.get('GITHUB_ACTIONS') == 'true' and os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
            and os.environ.get('GITHUB_REF') == 'refs/heads/custom'
            and os.environ.get('GITHUB_REPOSITORY') == REPOSITORY
            and os.environ.get('GITHUB_REPOSITORY_ID') == REPOSITORY_ID, 'Not an authorized hosted release context')
    sha = ci.git(root, 'rev-parse', 'HEAD')
    require(re.fullmatch(r'[0-9a-f]{40}', sha) and sha == os.environ.get('GITHUB_SHA'), 'Wrong checkout identity')
    run_id, attempt = (os.environ.get(k, '') for k in ('GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'))
    require(run_id.isdecimal() and attempt.isdecimal(), 'Missing hosted run identity')
    return {'repository': REPOSITORY, 'source': sha, 'run_id': run_id, 'attempt': attempt}


def sdk():
    root = Path(os.environ['ANDROID_HOME']).resolve(strict=True)
    tools = root / 'build-tools/36.1.0'
    signer, align = tools / 'apksigner', tools / 'zipalign'
    require(all(p.is_file() and os.access(p, os.X_OK) and p.resolve().is_relative_to(root) for p in (signer, align)),
            'Pinned SDK signing tools missing')
    return signer, align, identity.sdk_analyzer()


def inspect(apk, analyzer, code):
    require(apk.is_file() and not apk.is_symlink(), 'Invalid APK input')
    before = identity.hash_file(apk)
    ci.verify_apk(apk)
    raw = run([analyzer, 'manifest', 'print', apk])
    identity.manifest_identity(raw)
    manifest = ET.fromstring(raw)
    require(manifest.get(identity.A + 'versionCode') == str(code), 'Actual version code mismatch')
    require(identity.hash_file(apk) == before, 'APK changed during inspection')
    return {'sha256': before, 'manifest_sha256': hashlib.sha256(raw).hexdigest(), 'version_code': code}


def prepare(root, patched, output, code):
    from tools import appmanagerx_dual_build as dual
    ctx = context(root)
    state = dual.variant_state(root, patched, ctx['source'], 'default')
    apk = identity.discover_release(patched / 'app/build/outputs/apk/release')
    _, _, analyzer = sdk()
    evidence = inspect(apk, analyzer, code)
    output.mkdir(mode=0o700)
    try:
        shutil.copyfile(apk, output / APK)
        require(identity.hash_file(output / APK) == evidence['sha256'], 'Transfer digest mismatch')
        (output / 'unsigned.json').write_text(json.dumps({**ctx, **evidence, 'patched_tree': state['tree']}, sort_keys=True))
    except BaseException:
        shutil.rmtree(output)
        raise


def bundle(raw):
    require(isinstance(raw, str) and 0 < len(raw) <= 48 * 1024, 'Missing or oversized signing secret')
    try:
        data = load(raw)
        require(isinstance(data, dict) and set(data) == {'format', 'alias', 'password', 'keystore_base64'}
                and data['format'] == 'PKCS12' and data['alias'] == ALIAS, 'Invalid signing secret schema')
        password = data['password']
        require(isinstance(password, str) and re.fullmatch(r'[A-Za-z0-9_-]{32,128}', password), 'Invalid signing secret password')
        store = base64.b64decode(data['keystore_base64'], validate=True)
        require(0 < len(store) <= 36 * 1024, 'Invalid keystore size')
    except (ValueError, TypeError, KeyError):
        raise SigningRefused('Invalid signing secret') from None
    return store, password


def verify_signer(raw):
    # apksigner verify must have succeeded; require precisely one actual signer.
    text = raw.decode('utf-8', errors='strict')
    counts = re.findall(r'^Number of signers: ([0-9]+)\s*$', text, re.MULTILINE)
    digests = re.findall(r'^Signer #([0-9]+) certificate SHA-256 digest: ([0-9a-fA-F:]+)\s*$', text, re.MULTILINE)
    require(counts == ['1'] and len(digests) == 1 and digests[0][0] == '1'
            and digests[0][1].replace(':', '').lower() == CERTIFICATE, 'Unexpected APK signing certificate')
    require(re.findall(r'^Verified using v2 scheme \(APK Signature Scheme v2\): (true|false)\s*$', text, re.MULTILINE) == ['true'],
            'Missing or ambiguous APK v2 signature')


def payload_inventory(apk):
    # ZIP alignment and signing may rewrite archive layout, but must not alter
    # any non-signature entry. Stream the member data to bound memory usage.
    with zipfile.ZipFile(apk) as archive:
        result = {}
        for entry in archive.infolist():
            name = entry.filename
            if re.fullmatch(r'META-INF/(?:MANIFEST\.MF|[^/]+\.(?:SF|RSA|DSA|EC))', name, re.IGNORECASE):
                continue
            require(name not in result, 'Duplicate APK payload member')
            with archive.open(entry) as f:
                result[name] = hashlib.file_digest(f, 'sha256').hexdigest()
        return result


def sign(root, input_dir, output, code, raw_secret):
    ctx = context(root)
    require(input_dir.is_dir() and not input_dir.is_symlink() and {p.name for p in input_dir.iterdir()} == {APK, 'unsigned.json'},
            'Unexpected unsigned artifact inventory')
    receipt_path = input_dir / 'unsigned.json'
    require(receipt_path.is_file() and not receipt_path.is_symlink(), 'Invalid unsigned receipt')
    receipt = load(receipt_path.read_bytes())
    apk = input_dir / APK
    signer, align, analyzer = sdk()
    before = inspect(apk, analyzer, code)
    require(set(receipt) == set(ctx) | set(before) | {'patched_tree'} and all(receipt[k] == v for k, v in {**ctx, **before}.items())
            and isinstance(receipt['patched_tree'], str) and re.fullmatch(r'[0-9a-f]{40}', receipt['patched_tree']),
            'Unsigned artifact receipt mismatch')
    candidate = patches.review(root, ctx['source'], ctx['source'], 'default')
    require(bool(candidate['patches']) and candidate['candidate_tree'] == receipt['patched_tree'], 'Default patched tree mismatch')
    inventory = payload_inventory(apk)
    store, password = bundle(raw_secret)
    env = dict(os.environ)
    env.pop(SECRET, None)
    env['AMX_SIGN_PASSWORD'] = password
    # GitHub masks the complete bundle, not its individual fields. No tool output is logged.
    with tempfile.TemporaryDirectory(prefix='amx-sign-', dir=os.environ.get('RUNNER_TEMP')) as td:
        private = Path(td)
        ks = private / 'release.p12'
        with os.fdopen(os.open(ks, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
            f.write(store)
        cert = run(['keytool', '-exportcert', '-alias', ALIAS, '-keystore', ks,
                    '-storetype', 'PKCS12', '-storepass:env', 'AMX_SIGN_PASSWORD'], env)
        require(hashlib.sha256(cert).hexdigest() == CERTIFICATE, 'Registered signing certificate mismatch')
        aligned, signed = private / 'aligned.apk', private / APK
        run([align, '-P', '16', '-f', '4', apk, aligned])
        run([signer, 'sign', '--ks', ks, '--ks-type', 'PKCS12', '--ks-key-alias', ALIAS,
             '--ks-pass', 'env:AMX_SIGN_PASSWORD', '--key-pass', 'env:AMX_SIGN_PASSWORD',
             '--v2-signing-enabled', 'true', '--v4-signing-enabled', 'false', '--out', signed, aligned], env)
        verify_signer(run([signer, 'verify', '--verbose', '--print-certs', signed]))
        run([align, '-c', '-P', '16', '4', signed])
        after = inspect(signed, analyzer, code)
        require(after['manifest_sha256'] == before['manifest_sha256'] and identity.hash_file(apk) == before['sha256']
                and payload_inventory(signed) == inventory, 'Signed APK identity or payload drift')
        output.mkdir(mode=0o700)
        try:
            shutil.copyfile(signed, output / APK)
            require(identity.hash_file(output / APK) == after['sha256'], 'Signed APK transfer drift')
            (output / 'signing.json').write_text(json.dumps({**ctx, **after, 'unsigned_sha256': before['sha256'],
                'patched_tree': receipt['patched_tree'], 'certificate_sha256': CERTIFICATE}, sort_keys=True))
        except BaseException:
            shutil.rmtree(output)
            raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('prepare', 'sign'))
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--version-code', required=True)
    args = parser.parse_args()
    raw = os.environ.pop(SECRET, '')
    try:
        code = version(args.version_code)
        if args.action == 'prepare':
            require(not raw, 'Signing secret must not enter build job')
            prepare(args.source, args.input, args.output, code)
        else:
            sign(args.source, args.input, args.output, code, raw)
    except SigningRefused as exc:
        raise SystemExit(f'AppManagerX signing refused: {exc}') from None
    except Exception:  # noqa: BLE001 - secret-bearing boundary; do not expose arbitrary exception text
        # Never include secret-derived values or tool diagnostics in hosted logs.
        raise SystemExit('AppManagerX release signing/qualification refused; no output authorized') from None


if __name__ == '__main__':
    main()
