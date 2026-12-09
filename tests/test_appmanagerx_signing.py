# SPDX-License-Identifier: GPL-3.0-or-later
"""SDK-free signing boundary tests. Keytool is real; Android tools are fixtures."""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from tests import test_appmanagerx_release_identity as fixtures
from tools import appmanagerx_release_identity as identity
from tools import appmanagerx_signing as signing

ROOT = Path(__file__).resolve().parents[1]


class SigningTests(unittest.TestCase):
    def test_version_bounds(self):
        self.assertEqual(signing.version('2100000000'), 2100000000)
        for raw in ('0', '-1', '01', '1.1', '2100000001', '1;echo', '', None):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                signing.version(raw)

    def test_secret_schema(self):
        data = {'format': 'PKCS12', 'alias': signing.ALIAS, 'password': 'a'*48,
                'keystore_base64': base64.b64encode(b'fixture').decode()}
        self.assertEqual(signing.bundle(json.dumps(data)), (b'fixture', 'a'*48))
        for raw in ('', '{', '{"format": 1, "format": 2}', json.dumps({**data, 'alias': 'wrong'}),
                    json.dumps({**data, 'password': 'bad\n'}), json.dumps({**data, 'keystore_base64': '!'}),
                    json.dumps({**data, 'other': 'x'})):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, 'signing secret'):
                signing.bundle(raw)

    def test_signer_count_certificate_scheme(self):
        good = ('Number of signers: 1\nSigner #1 certificate SHA-256 digest: '+signing.CERTIFICATE+
                '\nVerified using v2 scheme (APK Signature Scheme v2): true\n').encode()
        signing.verify_signer(good)
        for raw in (good.replace(b'signers: 1', b'signers: 2'), good.replace(signing.CERTIFICATE.encode(), b'0'*64),
                    good.replace(b': true', b': false'), good+good, b''):
            with self.assertRaises(ValueError):
                signing.verify_signer(raw)

    def test_host_context_refusals(self):
        env = {'GITHUB_ACTIONS':'true', 'GITHUB_EVENT_NAME':'workflow_dispatch', 'GITHUB_REF':'refs/heads/custom',
               'GITHUB_REPOSITORY':signing.REPOSITORY, 'GITHUB_REPOSITORY_ID':signing.REPOSITORY_ID,
               'GITHUB_SHA':'a'*40, 'GITHUB_RUN_ID':'1', 'GITHUB_RUN_ATTEMPT':'2'}
        with patch.object(signing.ci, 'git', return_value='a'*40):
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(signing.context(ROOT)['source'], 'a'*40)
            for k in env:
                with patch.dict(os.environ, {**env, k:'wrong'}, clear=True), self.assertRaises(ValueError):
                    signing.context(ROOT)

    def test_workflow_is_manual_and_secret_separated(self):
        body = (ROOT/'.github/workflows/appmanagerx-signing.yml').read_text()
        build, signer = body.split('  sign:\n', 1)
        self.assertIn('workflow_dispatch:', build)
        self.assertNotIn('pull_request:', body)
        self.assertNotIn('  push:', body)
        self.assertNotIn('secrets.', build)
        self.assertNotIn('environment:', build)
        self.assertIn('environment: appmanagerx-release', signer)
        self.assertIn('needs: build', signer)
        self.assertEqual(body.count('secrets.AMX_RELEASE_SIGNING_BUNDLE'), 1)
        self.assertNotIn('gradlew', signer)
        self.assertNotIn('contents: write', body)
        self.assertNotIn('continue-on-error:', body)
        self.assertIn('head_sha=', build)
        self.assertIn('422592734, 422592735', build)
        self.assertIn('github.run_attempt', build)
        self.assertIn('github.run_attempt', signer)

    def test_real_stage_prepare_and_no_receipt_on_refusal(self):
        fixture = fixtures.dual_fixtures.StageTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.stage()
        root = fixture.dest.parent
        apk = fixtures.write_apk(fixture.dest, b'patched')
        manifest = fixtures.merged_fixture()
        manifest.set(identity.A+'versionCode','123')
        (root/'manifest.xml').write_bytes(ET.tostring(manifest))
        analyzer = root/'analyzer'
        analyzer.write_text(f'#!{sys.executable}\nfrom pathlib import Path\nimport sys\nsys.stdout.buffer.write(Path(__file__).with_name("manifest.xml").read_bytes())\n')
        analyzer.chmod(0o700)
        ctx = {'repository':signing.REPOSITORY,'source':fixture.base,'run_id':'1','attempt':'2'}
        with patch.object(signing,'context',return_value=ctx), patch.object(signing,'sdk',return_value=(None,None,analyzer)):
            output = root/'unsigned'
            signing.prepare(fixture.source,fixture.dest,output,123)
            receipt = json.loads((output/'unsigned.json').read_text())
            self.assertEqual(receipt['sha256'],identity.hash_file(apk))
            self.assertEqual(receipt['sha256'],identity.hash_file(output/signing.APK))
            self.assertEqual(receipt['source'],fixture.base)
            with self.assertRaises(ValueError):
                signing.prepare(fixture.source,fixture.dest,root/'invalid',124)
            self.assertFalse((root/'invalid').exists())
            with self.assertRaises(FileExistsError):
                signing.prepare(fixture.source,fixture.dest,output,123)
            self.assertEqual(json.loads((output/'unsigned.json').read_text()),receipt)

    def test_real_keytool_and_controlled_signing_tools(self):
        # Actual PKCS12 parsing/export and independent certificate hash; APK
        # signing/alignment and binary manifest decoding require hosted SDK.
        self.assertIsNotNone(shutil.which('keytool'), 'JDK keytool required')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            password = 'a'*48
            env = dict(os.environ, TEST_SIGN_PASSWORD=password)
            ks = root/'fixture.p12'
            subprocess.run(['keytool','-genkeypair','-alias',signing.ALIAS,'-keyalg','RSA','-keysize','2048',
                            '-validity','2','-dname','CN=fixture','-storetype','PKCS12','-keystore',str(ks),
                            '-storepass:env','TEST_SIGN_PASSWORD','-keypass:env','TEST_SIGN_PASSWORD','-noprompt'],
                           check=True, env=env, capture_output=True)
            der = subprocess.check_output(['keytool','-exportcert','-alias',signing.ALIAS,'-keystore',str(ks),
                                           '-storetype','PKCS12','-storepass:env','TEST_SIGN_PASSWORD'],env=env)
            cert = hashlib.sha256(der).hexdigest()
            secret = json.dumps({'format':'PKCS12','alias':signing.ALIAS,'password':password,
                                 'keystore_base64':base64.b64encode(ks.read_bytes()).decode()})
            # Source-derived APK-shaped zip and actual manifest verifier.
            input_dir = root/'input'
            input_dir.mkdir()
            apk = input_dir/signing.APK
            shutil.copyfile(fixtures.write_apk(root/'fixture', b'payload'), apk)
            manifest = fixtures.merged_fixture()
            manifest.set(identity.A+'versionCode','123')
            xml = root/'manifest.xml'
            xml.write_bytes(ET.tostring(manifest))
            analyzer = root/'analyzer'
            analyzer.write_text(f'#!{sys.executable}\nfrom pathlib import Path\nimport sys\nsys.stdout.buffer.write(Path(__file__).with_name("manifest.xml").read_bytes())\n')
            analyzer.chmod(0o700)
            align = root/'zipalign'
            align.write_text(f'#!{sys.executable}\n'+'import sys,shutil\nif sys.argv[1]=="-P": shutil.copyfile(*sys.argv[-2:])\nelif sys.argv[1]!="-c": sys.exit(1)\n')
            align.chmod(0o700)
            signer = root/'apksigner'
            signer.write_text(f'#!{sys.executable}\n'+'import os,sys,shutil,zipfile\nif sys.argv[1]=="sign":\n assert os.environ["AMX_SIGN_PASSWORD"] and os.environ.get("AMX_RELEASE_SIGNING_BUNDLE") is None\n assert os.environ["AMX_SIGN_PASSWORD"] not in sys.argv\n shutil.copyfile(sys.argv[-1],sys.argv[sys.argv.index("--out")+1])\n with zipfile.ZipFile(sys.argv[sys.argv.index("--out")+1],"a") as z: z.writestr("META-INF/FIXTURE.SF",b"fixture-signature")\nelse:\n print("Number of signers: 1\\nSigner #1 certificate SHA-256 digest: '+cert+'\\nVerified using v2 scheme (APK Signature Scheme v2): true")\n')
            signer.chmod(0o700)
            context = {'repository': signing.REPOSITORY,'source':'a'*40,'run_id':'1','attempt':'2'}
            receipt = {**context, **signing.inspect(apk,analyzer,123),'patched_tree':'b'*40}
            receipt_path = input_dir/'unsigned.json'
            receipt_path.write_text(json.dumps(receipt))
            with patch.object(signing,'context',return_value=context), patch.object(signing,'sdk',return_value=(signer,align,analyzer)), patch.object(signing.patches,'review',return_value={'patches':[1],'candidate_tree':'b'*40}):
                out = root/'out'
                with self.assertRaisesRegex(ValueError,'certificate mismatch'):
                    signing.sign(ROOT,input_dir,out,123,secret)
                self.assertFalse(out.exists())
                with patch.object(signing,'CERTIFICATE',cert):
                    signing.sign(ROOT,input_dir,out,123,secret)
                    result = json.loads((out/'signing.json').read_text())
                    self.assertEqual(result['certificate_sha256'], cert)
                    self.assertEqual(result['unsigned_sha256'], receipt['sha256'])
                    self.assertNotEqual(result['sha256'], receipt['sha256'])
                    self.assertNotIn(password,(out/'signing.json').read_text())
                    for key,value in [('attempt','3'),('sha256','0'*64),('patched_tree','c'*40)]:
                        receipt_path.write_text(json.dumps({**receipt,key:value}))
                        with self.assertRaises(ValueError):
                            signing.sign(ROOT,input_dir,root/'bad',123,secret)
                        self.assertFalse((root/'bad').exists())
                    receipt_path.write_text(json.dumps(receipt))
                    script = signer.read_text()
                    signer.write_text(script.replace('z.writestr("META-INF/FIXTURE.SF",b"fixture-signature")', 'z.writestr("unreviewed.txt",b"drift")'))
                    with self.assertRaisesRegex(ValueError,'payload drift'):
                        signing.sign(ROOT,input_dir,root/'bad',123,secret)
                    self.assertFalse((root/'bad').exists())
                    signer.write_text(f'#!{sys.executable}\nraise SystemExit(17)\n')
                    with self.assertRaises(ValueError):
                        signing.sign(ROOT,input_dir,root/'bad',123,secret)
                    self.assertFalse((root/'bad').exists())


if __name__ == '__main__':
    unittest.main()
