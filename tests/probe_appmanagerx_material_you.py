# SPDX-License-Identifier: GPL-3.0-or-later
"""JDK-only behavior probe for exact selected patch bytes; no Android/Gradle required."""
import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import appmanagerx_patches as patches
from tools import appmanagerx_sync as sync
from tools import appmanagerx_ui_guard as guard

JAVA = 'app/src/main/java/io/github/muntashirakon/AppManager/utils/appearance/'
PROBE = r'''package io.github.muntashirakon.AppManager.utils.appearance;
import java.util.*;
public class Probe {
  static int assertions;
  static void check(boolean b,String msg){assertions++;if(!b) throw new AssertionError(msg);}
  static double l(int c){double x=0;double[] w={.2126,.7152,.0722};for(int i=0;i<3;i++){double v=((c>>(16-i*8))&255)/255.;x+=w[i]*(v<=.04045?v/12.92:Math.pow((v+.055)/1.055,2.4));}return x;}
  static void contrast(int a,int b,String label){double x=l(a),y=l(b);check((Math.max(x,y)+.05)/(Math.min(x,y)+.05)>=4.5,label+" "+Integer.toHexString(a)+" "+Integer.toHexString(b));}
  static int tone(String f,int t){
    int v;switch(t){case 0:v=255;break;case 10:v=251;break;case 50:v=241;break;case 100:v=230;break;case 200:v=205;break;case 400:v=150;break;case 500:v=118;break;case 600:v=94;break;case 700:v=68;break;case 800:v=47;break;case 900:v=25;break;default:throw new AssertionError("Unexpected tone "+t);}
    int r=v,g=v,b=v;if(f.equals("accent1"))g=Math.min(255,v+7);else if(f.equals("accent2"))r=Math.min(255,v+7);else if(f.equals("accent3"))b=Math.min(255,v+7);return (r<<16)|(g<<8)|b;
  }
  public static void main(String[] args){for(String s:new String[]{"green","blue","neutral","dynamic"})for(int mode=0;mode<3;mode++){
      boolean dark=mode!=0,black=mode==2;Map<String,Integer> m=MaterialYouColors.fixed(dark,black,s);MaterialPalette p=new MaterialPalette(dark,black,m,0);
      check(MaterialYouColors.readable(m),s+mode);check(!m.get("colorPrimary").equals(m.get("colorSecondary")),"distinct roles");
      check(!m.get("colorSecondary").equals(m.get("colorTertiary")),"distinct tertiary");
      check(!m.get("colorSurfaceContainerLow").equals(m.get("colorSurfaceContainerHighest")),"distinct levels");
      for(int bg:new int[]{p.surface,p.container,p.selected,p.frozen,p.absent,p.suspended,p.freeze2,p.freeze3,p.freeze4}){contrast(p.text,bg,s+mode+" text");contrast(p.secondary,bg,s+mode+" secondary");}
      for(int fg:new int[]{p.primary,p.error,p.green,p.blue,p.purple,p.rose}){contrast(fg,p.surface,s+mode+" surface");contrast(fg,p.container,s+mode+" container");}
      contrast(p.role("oplog_fail_mark"),p.role("oplog_fail_bg"),"error mark");contrast(p.role("freeze_level_2"),p.role("film_level_2"),"freeze2");contrast(p.role("freeze_level_3"),p.role("film_level_3"),"freeze3");contrast(p.role("freeze_level_4"),p.role("film_level_4"),"freeze4");
      if(black)check(p.surface==0xff000000,"black");
      check(!p.equals(new MaterialPalette(dark,black,m,1)),"border cache identity");
      Map<String,Integer> dyn=MaterialYouColors.dynamic(dark,black,Probe::tone);
      check(MaterialYouColors.readable(dyn),"dynamic tone fixture");
      check(!dyn.get("colorPrimary").equals(dyn.get("colorSecondary")),"dynamic independent tones");
      check(!MaterialYouColors.readable(MaterialYouColors.dynamic(dark,black,(f,t)->0x777777)),"bad dynamic rejected");
      if(black)check(dyn.get("colorSurface")==0xff000000,"dynamic black");
      MaterialPalette dp=new MaterialPalette(dark,black,dyn,0);
      contrast(dp.text,dp.surface,"dynamic surface");contrast(dp.secondary,dp.container,"dynamic container");
      contrast(dp.attribute("colorOnPrimaryContainer"),dp.selected,"dynamic selection");
      contrast(dp.onErrorContainer,dp.errorContainer,"dynamic error");
      check(!dp.equals(new MaterialPalette(dark,black,MaterialYouColors.fixed(dark,black,"green"),0)),"dynamic palette cache identity");
      if(!black){check(!MaterialYouColors.fixed(dark,false,"blue").get("colorSurface").equals(MaterialYouColors.fixed(dark,false,"green").get("colorSurface")),"blue neutral surface");check(!MaterialYouColors.fixed(dark,false,"neutral").get("colorSurface").equals(MaterialYouColors.fixed(dark,false,"blue").get("colorSurface")),"neutral surface");}

  }System.out.println("MATERIAL_YOU_JAVA_PASS assertions="+assertions);}
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--staged', type=Path, help='Compare actual patched build inputs with the reviewed tree')
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    base = sync.commit(root, 'HEAD')
    with tempfile.TemporaryDirectory(prefix='amx-material-probe-') as temp:
        temp = Path(temp)
        store = temp / 'store.git'
        sync.git(store.parent, 'init', '--bare', '--template=', '--object-format=sha1', str(store))
        common = Path(os.fsdecode(sync.git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.rstrip(b'\n')))
        (store / 'objects/info/alternates').write_bytes(os.fsencode(common / 'objects') + b'\n')
        result = patches.apply_in_store(store, base, base, 'default')
        entries = guard.entries(store, result['candidate_tree'], sync.git)
        if args.staged is not None:
            staged = args.staged.resolve(strict=True)
            if sync.commit(staged, 'HEAD') != base:
                raise RuntimeError('Staged base commit differs')
            for path in sync.paths(store, result['base_tree'], result['candidate_tree']):
                expected = entries.get(path)
                if expected is not None:
                    expected = {key: expected[key] for key in ('mode', 'blob')}
                if guard.worktree_entry(staged, path) != expected:
                    raise RuntimeError('Staged postimage differs: ' + path)
        files = []
        for name in ('MaterialPalette', 'MaterialYouColors'):
            p = temp / (name + '.java')
            p.write_bytes(sync.git(store, 'cat-file', 'blob', entries[JAVA + p.name]['blob']).stdout)
            files.append(str(p))
        probe = temp / 'Probe.java'
        probe.write_text(PROBE)
        subprocess.run(['javac', '-d', str(temp), *files, str(probe)], check=True, timeout=60)
        subprocess.run(['java', '-cp', str(temp), 'io.github.muntashirakon.AppManager.utils.appearance.Probe'], check=True, timeout=60)


if __name__ == '__main__':
    main()
