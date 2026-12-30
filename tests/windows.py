"""Smoke-test wixl with a real archive and MakeAppx layout, without running an installer."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as xml

import windows_art


cli = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    (root/'build').mkdir()
    windows_art.write(root)
    payload=root/'build/Demo.exe'
    if os.name=='nt':
        shutil.copy(Path(os.environ['SystemRoot'])/'System32/whoami.exe',payload)
    else:
        payload.write_bytes(b'archive test payload')
    portable = root / 'portable.json'
    shutil.copy('examples/portable.json', portable)
    for arch in ('x64', 'arm64'):
        cmd = [cli, 'pack', '--config', 'portable.json', '--platform', 'windows',
               '--arch', arch, '--out', 'dist']
        bundle = root / 'dist' / f'Demo-win-{arch}'
        plan = json.loads(subprocess.check_output(cmd + ['--dry-run'], cwd=root, timeout=20))
        assert plan['dry_run'] and not bundle.exists()
        result = json.loads(subprocess.check_output(cmd, cwd=root, timeout=20))
        assert result['arch'] == arch and root / result['bundle_dir'] == bundle
        assert (bundle / 'bin' / 'Demo.exe').read_bytes() == payload.read_bytes()
        assert (bundle / 'resources').is_dir() and (bundle / 'AppxManifest.xml').is_file()
    print('ok: Windows portable x64 and arm64 layouts')
    for fmt,tool in [('msi','wixl'),('msix','makeappx')]:
        cfg=json.loads(Path(f'examples/{fmt}.json').read_text())
        file=root/f'{fmt}.json'
        output=root/f'Setup.{fmt}'
        cmd=[cli,'pack',fmt,file,'-o',output]
        for bad in [dict(title='$(var.Inject)'),dict(identifier='../bad')]:
            file.write_text(json.dumps(dict(cfg,**bad)))
            p=subprocess.run(cmd,cwd=root,timeout=20,capture_output=True)
            assert p.returncode and b'invalid' in p.stderr and not output.exists(),p
        file.write_text(json.dumps(cfg))
        if shutil.which(tool):
            subprocess.run(cmd,cwd=root,timeout=45,check=True)
            if fmt=='msi':
                assert output.read_bytes()[:8]==bytes.fromhex('d0cf11e0a1b11ae1')
            else:
                import zipfile
                with zipfile.ZipFile(output) as z:
                    assert z.read('app.exe')==payload.read_bytes()
                    xml.fromstring(z.read('AppxBlockMap.xml'))
            print('ok: built',fmt)
        elif fmt=='msix' and os.name=='posix':
            # Capture the layout passed to the SDK. A substitute must never pass for a real package.
            probe=root/'makeappx'
            probe.write_text('#!/bin/sh\nset -eu\ntest "$1 $2 $3 $4 $5 $6" = "pack /d layout /p out.msix /no"\ncp -R layout "$CHECK_DIR"\nexit 1\n')
            probe.chmod(0o755)
            env=dict(os.environ,PATH=str(root)+':'+os.environ['PATH'],CHECK_DIR=str(root/'captured'))
            p=subprocess.run(cmd,cwd=root,timeout=20,capture_output=True,env=env)
            assert p.returncode and not output.exists()
            captured=root/'captured'
            assert sorted(f.name for f in captured.iterdir())==['AppxManifest.xml','Logo.png','Small.png','Store.png','app.exe']
            manifest=xml.parse(captured/'AppxManifest.xml')
            assert manifest.find('{*}Identity').get('Publisher')==cfg['publisher']
            assert manifest.find('.//{*}Application').get('Executable')=='app.exe'
            print('ok: MSIX layout, XML and failure isolation; skip: Windows SDK unavailable')
        else:
            print('skip: missing',tool)
