"""Inspect a real unsigned macOS product archive without installing it."""
import json
from pathlib import Path
import plistlib
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib


def png(rgb):
    def chunk(tag, data):
        return (struct.pack('>I', len(data)) + tag + data +
                struct.pack('>I', zlib.crc32(tag + data)))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', 64, 64, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress((b'\0' + rgb * 64) * 64)) + chunk(b'IEND', b''))


if sys.platform == 'darwin':
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        app = root / 'Sample.app'
        contents = app / 'Contents'
        (contents / 'MacOS').mkdir(parents=True)
        exe = contents / 'MacOS/sample'
        exe.write_bytes(b'#!/bin/sh\nexit 0\n')
        exe.chmod(0o755)
        (contents / 'Info.plist').write_bytes(plistlib.dumps(dict(
            CFBundleIdentifier='org.example.sample', CFBundleName='Sample',
            CFBundleVersion='1.0', CFBundleExecutable='sample', CFBundlePackageType='APPL')))
        cfg = root / 'ship.json'
        light, dark = root / 'day.png', root / 'night.png'
        light.write_bytes(png(b'\xef\xdd\x99'))
        dark.write_bytes(png(b'\x33\x22\x66'))
        cfg.write_text(json.dumps(dict(app=str(app), identifier='org.example.sample',
                                       version='1.0', title='Art', dark_background=str(dark))))
        invalid = root / 'dark-only.pkg'
        rejected = subprocess.run([sys.argv[1], 'pack', 'macos', '-o', invalid, cfg],
                                  timeout=30, capture_output=True)
        assert rejected.returncode == 1 and b'dark_background requires background' in rejected.stderr
        assert not invalid.exists()
        cfg.write_text(json.dumps(dict(app=str(app), identifier='org.example.sample',
                                       version='1.0', title='Art & Sound', background=str(light),
                                       dark_background=str(dark))))
        cmd = [sys.argv[1], 'pack', 'macos', cfg, '-o']
        assert subprocess.run(cmd + [contents / 'bad.pkg'], timeout=30, capture_output=True).returncode == 1
        assert not (contents / 'bad.pkg').exists()
        pkg = root / 'Sample.pkg'
        subprocess.run(cmd + [pkg], check=True, timeout=60)
        dst = root / 'expanded'
        subprocess.run(['pkgutil', '--expand-full', pkg, dst], check=True, timeout=60)
        xml = ET.parse(dst / 'Distribution')
        assert xml.findtext('title') == 'Art & Sound'
        for tag, path in [('background', light), ('background-darkAqua', dark)]:
            assert (dst / 'Resources' / xml.find(tag).attrib['file']).read_bytes() == path.read_bytes()
        component = dst / 'component.pkg'
        assert ET.parse(component / 'PackageInfo').getroot().attrib['install-location'] == '/Applications'
        assert (component / 'Payload/Sample.app/Contents/MacOS/sample').read_bytes() == exe.read_bytes()
        print('ok: macOS package, app and both backgrounds')
