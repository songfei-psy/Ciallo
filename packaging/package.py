"""Package a macOS build as universal, Apple Silicon and Intel installers."""
from pathlib import Path
import os, sys, subprocess as sp, plistlib, shutil, hashlib, stat, xml.etree.ElementTree as ET
orig=Path(__file__).resolve().parent
D=Path(sys.argv[1]).resolve()
app=D/'stage/Ciallo.app'
version=plistlib.loads((app/'Contents/Info.plist').read_bytes())['CFBundleShortVersionString']
lipo=sp.check_output(['xcrun','--find','lipo'],text=True).strip()
def run(*args):
    return sp.check_output([str(x) for x in args],text=True).strip()
def archs(path):return set(run(lipo,'-archs',path).split())
def native(path, arch):
    assert archs(path)=={'arm64','x86_64'},path
    mode=stat.S_IMODE(path.stat().st_mode)
    single=path.with_name(path.name+'.thin')
    run(lipo,path,'-thin',arch,'-output',single)
    if path.name=='node':
        run('xcrun','strip','-x','-o',path,single)
        single.unlink()
        run('/usr/bin/codesign','-fs','-',path)
        run('/usr/bin/codesign','--verify','--strict',path)
    else:
        single.replace(path)
    path.chmod(mode)
    assert archs(path)=={arch},path
def build(arch):
    archdir,label,name={'universal':('both','通用','Universal'),'arm64':('arm64','Apple 芯片','AppleSilicon'),'x86_64':('x64','Intel 处理器','Intel')}[arch]
    out=D/arch
    dest=out/'root'/'Ciallo.app'
    assert not dest.exists() and not (out/'inspect').exists() and not list(out.rglob('*.pkg'))
    out.mkdir(exist_ok=True)
    (out/'packages').mkdir(exist_ok=True)
    shutil.copytree(orig/'resources',out/'resources',dirs_exist_ok=True)
    # Use the public, unpacked product, never the installed app or a user's profile.
    browsers=app/'Contents/Resources/browsers'
    def ignore(d,entries):
        if arch!="universal" and Path(d)==browsers:return set(entries)-{archdir}
        if Path(d)==app/'Contents':return {'_CodeSignature'}
        return set()
    shutil.copytree(app,dest,symlinks=True,ignore=ignore,copy_function=shutil.copy)
    r=dest/'Contents/Resources'
    if arch!='universal':
        metadata=r/'Notices/Components.txt'
        metadata.write_text(metadata.read_text().replace('arm64 and x86_64',arch)
            .replace('with the two platform-specific Node.js executables combined\ninto a universal binary','with the native Node.js executable (local symbols stripped)'))
        rt=r/'runtime'
        binaries=[dest/'Contents/MacOS/CCNN',rt/'Python',rt/'bin/python3',rt/'lib/python3.13/site-packages/playwright/driver/node',*rt.rglob('*.dylib'),*rt.rglob('*.so')]
        for f in binaries:native(f,arch)
        print('Native files',arch,len(binaries),flush=True)
    run('codesign','-fs','-',dest)
    run('codesign','--verify','--deep','--strict',dest)
    welcome=out/'resources/welcome.html'
    text=welcome.read_text().replace("1.0",version)
    host='arm64,x86_64' if arch=='universal' else arch
    if arch!='universal':
        text=text.replace('通用安装包',label+'版').replace('适用于使用 Apple 芯片或 Intel 处理器、运行 macOS 14 及以上版本的 Mac。',f'适用于配备 {label}、运行 macOS 14 及以上版本的 Mac。请在苹果菜单的「关于本机」中核对芯片或处理器。')
    welcome.write_text(text)
    distribution=(orig/'Distribution.xml').read_text().replace('arm64,x86_64',host).replace('<title>Ciallo 1.0</title>',f'<title>Ciallo {version} · {label}版</title>').replace('version="1.0" onConclusion', f'version="{version}" onConclusion')
    (out/'Distribution.xml').write_text(distribution)
    assert ET.fromstring(distribution).find('options').get('hostArchitectures')==host
    print('Packaging',name,flush=True)
    run('pkgbuild','--root',out/'root','--component-plist',orig/'components.plist','--identifier','org.ccnn.meeting.assistant.pkg','--version',version,'--ownership','recommended','--compression','latest','--min-os-version','14.0','--install-location','/Applications',out/'packages/Ciallo-core.pkg')
    release=D/'release'
    release.mkdir(exist_ok=True)
    product=release/f'Ciallo-Mac-{version}-{name}.pkg'
    assert not product.exists(),product
    run('productbuild','--distribution',out/'Distribution.xml','--resources',out/'resources','--package-path',out/'packages',product)
    print(product.name,product.stat().st_size,flush=True)
    run('pkgutil','--expand-full',product,out/'inspect')
    print('Ready for inspection',arch,flush=True)
if __name__=='__main__':
    for arch in (sys.argv[2:] or ['universal','arm64','x86_64']):
        build(arch)
