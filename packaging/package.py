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
    # Use Installer's built-in localized introduction and completion pages.
    dist = ET.parse(orig / 'Distribution.xml')
    dist.find('title').text = f'Ciallo {version} · {label}版'
    dist.find('options').set('hostArchitectures', 'arm64,x86_64' if arch=='universal' else arch)
    dist.find('pkg-ref').set('version', version)
    dist.write(out / 'Distribution.xml', encoding='utf-8', xml_declaration=True)
    print('Packaging',name,flush=True)
    run('pkgbuild','--root',out/'root','--component-plist',orig/'components.plist','--identifier','org.ccnn.meeting.assistant.pkg','--version',version,'--ownership','recommended','--compression','latest','--min-os-version','14.0','--install-location','/Applications',out/'packages/Ciallo-core.pkg')
    release=D/'release'
    release.mkdir(exist_ok=True)
    product=release/f'Ciallo-Mac-{version}-{name}.pkg'
    assert not product.exists(),product
    run('productbuild','--distribution',out/'Distribution.xml','--package-path',out/'packages',product)
    print(product.name,product.stat().st_size,flush=True)
    run('pkgutil','--expand-full',product,out/'inspect')
    if arch == 'arm64':
        # Use the already signed native app. No scripts or separate runtime.
        image_root = out / 'image-root'
        image_root.mkdir()
        run('/usr/bin/ditto', dest, image_root / 'Ciallo.app')
        (image_root / 'Applications').symlink_to('/Applications', target_is_directory=True)
        image = product.with_suffix('.dmg')
        run('hdiutil', 'create', '-fs', 'HFS+', '-format', 'UDZO', '-volname', 'Ciallo',
            '-srcfolder', image_root, image)
        print(image.name, image.stat().st_size, flush=True)
    print('Ready for inspection',arch,flush=True)
if __name__=='__main__':
    for arch in (sys.argv[2:] or ['universal','arm64','x86_64']):
        build(arch)
