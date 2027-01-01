"""Check the actual expanded installers without reading user data or school accounts."""
from pathlib import Path
from disk_image import check_inventory, verify_disk_image
import subprocess as sp, sys, os, platform, plistlib, json, hashlib, tempfile, xml.etree.ElementTree as ET

D=Path(sys.argv[1]).resolve()
root=Path(__file__).resolve().parents[1]
out=D/'release'
release=plistlib.loads((root/'mac/Info.plist').read_bytes())
version=release['CFBundleShortVersionString']
checks=[]
def run(*args):
    return sp.check_output([str(x) for x in args],text=True).strip()
def check(cpu,label,architectures):
    product=out/f'Ciallo-Mac-{version}-{label}.pkg'
    assert product.stat().st_size>1_000_000
    folder=D/cpu/'inspect'
    meta=ET.parse(folder/'Distribution').getroot()
    assert meta.find('options').get('hostArchitectures')==architectures
    assert meta.find('.//os-version').get('min') == release['LSMinimumSystemVersion']
    assert meta.find('welcome') is None and meta.find('conclusion') is None
    assert meta.find('pkg-ref').get('version') == version
    assert meta.find('title').text.startswith(f'Ciallo {version} · ')
    assert not list(folder.rglob('Scripts'))
    payload=folder/'Ciallo-core.pkg/Payload'
    assert [f.name for f in payload.iterdir()]==['Ciallo.app']
    pkginfo=ET.parse(payload.parent/'PackageInfo').getroot()
    assert pkginfo.get('install-location')=='/Applications' and pkginfo.get('relocatable')=='false'
    app=payload/'Ciallo.app'
    assert plistlib.loads((app/'Contents/Info.plist').read_bytes())==release
    assert release['CFBundleIdentifier']=='org.ccnn.meeting.assistant'
    assert release['CFBundleDisplayName']=='Ciallo ～(∠・ω< )⌒★!'
    assert release['CFBundleName']==release['CFBundleDisplayName']
    run('codesign','--verify','--strict','--deep',app)
    run('diff','-qr',app,D/cpu/'root/Ciallo.app')
    r=app/'Contents/Resources'
    rt=r/'runtime'
    for path in [r/'worker.py',*list((r/'ccnn').glob('*')),r/'templates/ccnn-schedule.xlsx',r/'examples/2026-12-23.json']:
        assert path.read_bytes()==(root/path.relative_to(r)).read_bytes(),path
    assert 'SHEET = ""' in (r/'ccnn/notice.py').read_text()
    assert json.loads((r/'examples/2026-12-23.json').read_bytes())['example_meeting_id']=='000000000'
    for f in r.rglob('*'):
        if f.is_symlink():assert f.resolve().is_relative_to(app) and f.exists()
        assert f.name not in {'Login Data','Cookies','plan.json','sheet.json','session.json','logins.json','.DS_Store'} and f.suffix not in {'.sqlite','.sqlite3','.pyc','.log'},f
    expected=set(architectures.split(','))
    assert not (r/'browsers').exists()
    assert not any(p.name.lower() in {'node','playwright','firefox','chrome-headless-shell','greenlet'} for p in r.rglob('*'))
    for js in ('Controls.js','Sheet.js'):
        assert (r/js).read_bytes()==(root/'mac'/js).read_bytes()
    assert 'WebKit.framework' in run('otool','-L',app/'Contents/MacOS/CCNN')
    for binary in [app/'Contents/MacOS/CCNN',rt/'bin/python3',rt/'Python',*rt.rglob('*.so'),*rt.rglob('*.dylib')]:
        assert set(run('lipo','-archs',binary).split())==expected,binary
    if platform.machine() in expected:
        with tempfile.TemporaryDirectory() as home:
            env=dict(HOME=home,TMPDIR=home+'/',PATH='/usr/bin:/bin',CIALLO_EMBEDDED='1',CIALLO_WEBKIT='1')
            req=dict(operation='auto_dashboard')
            def call(op):
                raw=sp.check_output([rt/'bin/python3','-I','-B','-X','utf8',r/'worker.py'],env=env,input=json.dumps(op).encode(),timeout=90)
                return json.loads(raw)
            assert call(dict(operation='auto_selftest'))['code']==0
            assert call(dict(operation='example',day='2026-12-23',time='19:00-22:00',room='1701',sample=True))['number']=='000000000'
            assert call(req)['sheetURL']==''
            for account in ('sjtu','pku'):
                assert '请先确认' in call(dict(operation='video_book',videoProvider=account))['error']
            assert '验证并保存' in call(dict(operation='read',day='2026-12-23'))['error']
    checksum(product)
    print(label,product.stat().st_size,'OK',flush=True)
    image = product.with_suffix('.dmg')
    with tempfile.TemporaryDirectory() as work:
        verify_disk_image(image, app, label, Path(work) / 'Ciallo.app')
    checksum(image)


def checksum(product):
    with product.open('rb') as f:
        sha=hashlib.sha256()
        for block in iter(lambda:f.read(2**20),b''):sha.update(block)
    checks.append(f'{sha.hexdigest()}  {product.name}')


if __name__=='__main__':
    if not __debug__:raise RuntimeError('Verification needs assertions')
    for args in [('arm64','AppleSilicon','arm64'),('universal','Universal','arm64,x86_64'),('x86_64','Intel','x86_64')]:
        check(*args)
    check_inventory(out, version)
    (out/'SHA256SUMS.txt').write_text('\n'.join(checks)+'\n')
    (out/'SHA256SUMS-DMG.txt').write_text(''.join(line + '\n' for line in checks if line.endswith('.dmg')))
