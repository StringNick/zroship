"""Build a drag-to-install DMG, verify it and inspect the mounted image without Finder."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import struct
import subprocess
import sys
import tempfile


def run(*args):
    return subprocess.run(args, check=True, timeout=90, stdout=subprocess.PIPE).stdout


if sys.platform == 'darwin':
    cli = Path(sys.argv[1]).resolve()
    example = Path(__file__).resolve().parents[1] / 'examples/dmg.json'
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        spec = root / 'zroship.json'
        shutil.copyfile(example, spec)
        app = root / 'Demo.app'
        binary = Path('Contents/MacOS/Demo')
        (app / binary).parent.mkdir(parents=True)
        shutil.copyfile('/usr/bin/true', app / binary)
        (app / binary).chmod(0o755)
        (app / 'Contents/Info.plist').write_bytes(plistlib.dumps(dict(
            CFBundleIdentifier='org.example.demo', CFBundleName='Demo', CFBundleVersion='1',
            CFBundleExecutable='Demo', CFBundlePackageType='APPL')))
        run('codesign', '--force', '--sign', '-', app)
        image = root / 'Demo.dmg'
        cmd = [cli, 'dmg', '--config', spec, '--app', app, '--out', image, '--ad-hoc']
        dry = json.loads(run(*cmd, '--dry-run'))
        assert dry['dry_run'] and dry['volume_name'] == 'Demo' and not image.exists()
        result = json.loads(run(*cmd))
        assert result['ok'] and result['size'] == image.stat().st_size
        assert result['sha256'] == hashlib.sha256(image.read_bytes()).hexdigest()
        run('hdiutil', 'verify', image)
        run('codesign', '--verify', image)
        mount = root / 'mount'
        mount.mkdir()
        run('hdiutil', 'attach', '-readonly', '-nobrowse', '-mountpoint', mount, image)
        try:
            assert os.readlink(mount / 'Applications') == '/Applications'
            assert (mount / '.DS_Store').stat().st_size > 0
            png = (mount / '.background/background.png').read_bytes()
            assert png.startswith(b'\x89PNG') and struct.unpack('>II', png[16:24]) == (1200, 760)
            installed = mount / app.name
            assert (installed / binary).read_bytes() == (app / binary).read_bytes()
            assert os.access(installed / binary, os.X_OK)
            run('codesign', '--verify', '--strict', installed)
        finally:
            run('hdiutil', 'detach', mount)
        print('ok: DMG checksum, app signature, Applications link, Finder layout and Retina background')
