from pathlib import Path
import shutil,subprocess,sys,re,os,zipfile,hashlib,json,stat
ROOT=Path(__file__).resolve().parent
D=Path(sys.argv[1]).resolve()
downloads=D/'downloads'
tmp=D/'tmp'
psf=tmp/'psf/Python_Framework.pkg/Payload/Versions/3.13'
dest=D/'payload'
rt=dest/'runtime'
v='3.13'
def run(*args):return subprocess.check_output(list(map(str,args)),text=True)
def sign(f):run('codesign','--force','--sign','-',f)
def copy(f,g):
 g.parent.mkdir(exist_ok=True,parents=True)
 shutil.copyfile(f,g)
 g.chmod(0o755 if os.access(f,os.X_OK) else 0o644)
def archive(src,name):
 z=zipfile.ZipFile(src)
 for entry in z.infolist():
  if entry.is_dir() or 'greenlet/tests/' in entry.filename or entry.filename.endswith(('.cpp','.c','.hpp','.h','.asm','.pyc')):continue
  f=name/entry.filename
  assert f.resolve().is_relative_to(name.resolve())
  f.parent.mkdir(parents=True,exist_ok=True)
  with z.open(entry) as a, f.open('wb') as b:shutil.copyfileobj(a,b)
  f.chmod(0o755 if entry.filename.endswith('/node') else 0o644)
def relocate(f):
 a=[]
 # install_name_tool applies changes to both slices. Xcode may list each dependency twice.
 seen=set()
 for line in run("otool","-arch","all","-L",f).splitlines()[1:]:
  dep=line.strip().split(' (compatibility')[0]
  fw='/Library/Frameworks/Python.framework/Versions/3.13/'
  if not dep.startswith(fw) or dep in seen:continue
  seen.add(dep)
  target=rt/dep[len(fw):]
  assert target.is_file(),dep
  ref='@loader_path/'+os.path.relpath(target,f.parent)
  if target==f:a+=['-id','@rpath/'+f.name]
  else:a+=['-change',dep,ref]
 if a:
  run('install_name_tool',*a,f)
  sign(f)
def python():
 assert not rt.exists()
 copy(psf/'Python',rt/'Python')
 copy(psf/'Resources/Python.app/Contents/MacOS/Python',rt/'bin/python3')
 for name in ['libcrypto.3.dylib','libssl.3.dylib']:
  copy(psf/'lib'/name,rt/'lib'/name)
 std=Path('lib/python3.13')
 ignore={'idlelib','ensurepip','turtledemo','tkinter','turtle.py','test','tests','unittest/test','__pycache__','site-packages','venv','config-3.13-darwin'}
 for f in (psf/std).rglob('*'):
  rel=f.relative_to(psf)
  if set(rel.parts)&ignore or not f.is_file() or f.suffix not in {'.py','.so','.txt','pem','.pem'}:continue
  if f.name.startswith(('_test','_tkinter','_ctypes_test','_curses','readline.','xxlimited','xxsubtype','_xxtest')):continue
  copy(f,rt/rel)
 for f in [rt/'Python',rt/'bin/python3',*(rt/'lib').glob('*.dylib'),*(rt/std/'lib-dynload').glob('*.so')]:
  relocate(f)
 libs=rt/std/'site-packages'
 for key in ['playwright-1.66.1*macosx*universal2','greenlet-3.5.6*universal2','certifi-2026.11.20*']:
  p,=list(downloads.glob(key+'.whl'))
  archive(p,libs)
 node=libs/'playwright/driver/node'
 arm=next(downloads.glob('playwright-1.66.1*macosx*arm64.whl'))
 (tmp/'armnode').write_bytes(zipfile.ZipFile(arm).read('playwright/driver/node'))
 run('xcrun','lipo','-create',node,tmp/'armnode','-output',tmp/'unode')
 copy(tmp/'unode',node)
 node.chmod(0o755)
 sign(node)
 for f in (libs/'greenlet').glob('*.so'):sign(f)
 copy(psf/std/'LICENSE.txt',rt/'LICENSE-PSF.txt')
 copy(tmp/'psf/Resources/License.rtf',rt/'PSF-Installer-License.rtf')
 print('Python local runtime created',flush=True)
def browsers():
 for arch in ('arm64','x64'):
  parent=dest/'browsers'/arch
  for src,revision in [('ff1589','firefox-1589'),('ch1260','chromium_headless_shell-1260')]:
   start=tmp/(src+'-'+arch)
   end=parent/revision
   shutil.copytree(start,end,symlinks=True,copy_function=lambda f,g: shutil.copy(f,g))
   for link in end.rglob('*'):
    if link.is_symlink():assert link.resolve().is_relative_to(end.resolve()) and link.exists()
   print('Added',arch,revision,flush=True)

def fetch():
    downloads.mkdir(parents=True,exist_ok=True)
    tmp.mkdir(parents=True,exist_ok=True)
    locks=json.loads((ROOT/'dependencies.json').read_text())
    for name,item in locks.items():
        f=downloads/name
        if not f.is_file():
            part=downloads/(name+'.part')
            subprocess.run(['curl','--fail','--location','--retry','3','--proto','=https','--output',str(part),item['url']],check=True)
            if hashlib.sha256(part.read_bytes()).hexdigest()!=item['sha256']:
                raise RuntimeError('Integrity mismatch: '+name)
            part.replace(f)
        if hashlib.sha256(f.read_bytes()).hexdigest()!=item['sha256']:
            raise RuntimeError('Integrity mismatch: '+name)
    for name in locks:
        f=downloads/name
        if f.suffix=='.zip':
            run('ditto','-x','-k',f,tmp/f.stem)
    run('pkgutil','--expand-full',downloads/'psf.pkg',tmp/'psf')

if __name__=='__main__':
    if dest.exists() or tmp.exists():
        raise SystemExit('Use a new build directory')
    fetch()
    python()
    browsers()
    shutil.copytree(ROOT/'Notices',dest/'Notices')
