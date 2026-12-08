# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the actual AutomationCallers Java policy against controlled platform responses.

A JDK-only probe, not Android signature/UID or cross-profile device acceptance.
Used on both exact staged build selections, after the hosted JDK setup.
"""
import argparse
import subprocess
import tempfile
from pathlib import Path

JAVA = 'app/src/main/java/io/github/muntashirakon/AppManager/'
PACKAGE = 'io.github.muntashirakon.AppManager'
SISTER = 'shiroikuma.jiyusagyoban'
PIN = 'efd0d352192651593a92288ecdc64fc87262ec8648c24ed8f51a5587d46ac602'
STUBS = {
    'androidx/annotation/NonNull.java': 'package androidx.annotation; public @interface NonNull {}',
    'androidx/annotation/Nullable.java': 'package androidx.annotation; public @interface Nullable {}',
    'android/os/Process.java': 'package android.os; public class Process { public static int myUid(){return 10001;} }',
    'android/os/Build.java': '''package android.os;
public class Build { public static class VERSION {public static int SDK_INT=36;}
 public static class VERSION_CODES {public static final int P=28;} }''',
    'android/content/pm/PackageInfo.java': 'package android.content.pm; public class PackageInfo {public Signature[] signatures;}',
    'android/content/pm/Signature.java': 'package android.content.pm; public class Signature {public byte[] toByteArray(){return new byte[]{1,2,3};}}',
    'android/content/Context.java': '''package android.content;
import android.content.pm.PackageManager;
public class Context {public final PackageManager pm=new PackageManager(); public PackageManager getPackageManager(){return pm;} }''',
    'android/content/pm/PackageManager.java': '''package android.content.pm;
import java.util.Arrays;
public class PackageManager {
 public static final int SIGNATURE_MATCH=0, SIGNATURE_NO_MATCH=-3, CERT_INPUT_SHA256=1, GET_SIGNATURES=64;
 public String[] owned; public boolean ownershipThrows, selfThrows, pinThrows, selfMatch, sisterMatch;
 public int signatureChecks, pinChecks; public byte[] pin; public String pinPackage;
 public String[] getPackagesForUid(int uid){if(ownershipThrows)throw new SecurityException();return owned;}
 public int checkSignatures(int uid, int own){signatureChecks++;if(selfThrows)throw new SecurityException();
  if(uid!=1010001 || own!=10001)throw new AssertionError("wrong UID check");return selfMatch?SIGNATURE_MATCH:SIGNATURE_NO_MATCH;}
 public boolean hasSigningCertificate(String name,byte[] expected,int type){pinChecks++;
  if(type!=CERT_INPUT_SHA256)throw new AssertionError("wrong pin type"); pinPackage=name;pin=Arrays.copyOf(expected,expected.length);
  if(pinThrows)throw new SecurityException();return sisterMatch;}
 public PackageInfo getPackageInfo(String name,int flags){if(flags!=GET_SIGNATURES)throw new AssertionError("wrong flags");
  PackageInfo info=new PackageInfo();info.signatures=new Signature[]{new Signature()};return info;}
}''',
    'Probe.java': '''import android.content.Context;
import android.os.Build;
import io.github.muntashirakon.AppManager.BuildConfig;
import io.github.muntashirakon.AppManager.appdata.self.AutomationCallers;
import java.util.HexFormat;
public class Probe {
 static int checks=0;
 static final String SELF=BuildConfig.APPLICATION_ID, SISTER="shiroikuma.jiyusagyoban";
 static Context fixture(String... packages){Context c=new Context();c.pm.owned=packages;return c;}
 static void expect(Context c,int uid,String pkg,boolean accepted){
  String result=AutomationCallers.refuse(c,uid,pkg);
  if((result==null)!=accepted)throw new AssertionError("policy mismatch: "+pkg+" / "+result);
  checks++;
 }
 static void need(boolean ok){if(!ok)throw new AssertionError("wrong trust route");checks++;}
 public static void main(String[] args){
  Context c=fixture();c.pm.ownershipThrows=true;expect(c,10001,SELF,true);need(c.pm.signatureChecks==0&&c.pm.pinChecks==0);
  c=fixture(SELF);c.pm.selfMatch=true;expect(c,1010001,SELF,true);expect(c,1010001,null,true);need(c.pm.signatureChecks==2&&c.pm.pinChecks==0);
  c=fixture(SELF);expect(c,1010001,SELF,false);c.pm.selfThrows=true;expect(c,1010001,SELF,false);
  c=fixture("com.unrelated");c.pm.selfMatch=true;c.pm.sisterMatch=true;expect(c,1010001,SELF,false);expect(c,1010001,null,false);
  expect(c,1010001,"com.unrelated",false);need(c.pm.signatureChecks==0&&c.pm.pinChecks==0);
  c=fixture("shiroikuma.oyokanri");c.pm.selfMatch=true;expect(c,1010001,"shiroikuma.oyokanri",false);need(c.pm.signatureChecks==0);
  c=fixture();c.pm.owned=null;expect(c,1010001,SELF,false);c.pm.ownershipThrows=true;expect(c,1010001,SELF,false);
  c=fixture(SISTER);c.pm.sisterMatch=true;expect(c,10002,SISTER,true);expect(c,10002,null,true);
  need(c.pm.signatureChecks==0&&c.pm.pinChecks==2&&SISTER.equals(c.pm.pinPackage)&&args[0].equals(HexFormat.of().formatHex(c.pm.pin)));
  c.pm.sisterMatch=false;expect(c,10002,SISTER,false);c.pm.pinThrows=true;expect(c,10002,SISTER,false);
  expect(c,10002,SELF,false);need(c.pm.signatureChecks==0);
  Build.VERSION.SDK_INT=27;c=fixture(SISTER);c.pm.sisterMatch=true;expect(c,10002,SISTER,false);need(c.pm.pinChecks==0);
  c=fixture(SELF);c.pm.selfMatch=true;expect(c,1010001,SELF,true);
  System.out.println("PASS AutomationCallers actual Java policy: "+SELF+"; "+checks+" assertions");
 }
}''',
}


def run(root):
    source = root / JAVA / 'appdata/self/AutomationCallers.java'
    for appid in (PACKAGE, PACKAGE + '.appmanagerx.debug'):
        with tempfile.TemporaryDirectory(prefix='amx-automation-probe-') as directory:
            fixture = Path(directory)
            stubs = {**STUBS, PACKAGE.replace('.', '/') + '/BuildConfig.java':
                     f'package {PACKAGE}; public final class BuildConfig {{public static final String APPLICATION_ID="{appid}";}}'}
            for name, data in stubs.items():
                path = fixture / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data, encoding='utf-8')
            classes = fixture / 'classes'
            subprocess.run(['javac', '-d', str(classes), str(source),
                            *map(str, sorted(fixture.rglob('*.java')))], check=True)
            subprocess.run(['java', '-cp', str(classes), 'Probe', PIN], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    run(parser.parse_args().root.resolve(strict=True))
