"""Check Debian payload permissions and NSIS invocation, without installing anything."""
from pathlib import Path
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

cli = Path(sys.argv[1]).resolve()


def pack(platform, config, out, ok=True):
    (root / 'config.json').write_text(json.dumps(config))
    p = subprocess.run([cli, 'pack', platform, 'config.json', '-o', out], cwd=root,
                       umask=0o077, capture_output=True, text=True)
    assert p.returncode == (0 if ok else 1), p
    return p


def members(raw):
    assert raw[:8] == b'!<arch>\n'
    pos = 8
    for name in ('debian-binary', 'control.tar.gz', 'data.tar.gz'):
        h = raw[pos:pos + 60]
        assert h[:16].strip().rstrip(b'/') == name.encode() and h[-2:] == b'`\n'
        size = int(h[48:58])
        pos += 60
        yield raw[pos:pos + size]
        pos += size + size % 2
    assert pos == len(raw)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / 'build').mkdir()
    (root / 'art').mkdir()
    (root / 'build/demo').write_bytes(b'app contents')
    (root / 'art/icon.png').write_bytes(b'icon contents')
    cfg = json.loads(Path('examples/linux.json').read_text())
    pack('linux', cfg, 'app.deb')
    raw = (root / 'app.deb').read_bytes()
    version, control, payload = members(raw)
    assert version == b'2.0\n'
    with tarfile.open(fileobj=io.BytesIO(control)) as tf:
        assert b'Package: demo\n' in tf.extractfile('control').read()
    with tarfile.open(fileobj=io.BytesIO(payload)) as tf:
        assert tf.extractfile('usr/bin/demo').read() == b'app contents'
        assert tf.extractfile('usr/share/pixmaps/demo.png').read() == b'icon contents'
        assert b'Icon=demo\n' in tf.extractfile('usr/share/applications/demo.desktop').read()
        for f in tf.getmembers():
            assert f.uid == f.gid == 0 and not f.pax_headers
            assert f.mode == (0o755 if f.isdir() or f.name == 'usr/bin/demo' else 0o644), f
    if shutil.which('dpkg-deb'):
        subprocess.run(['dpkg-deb', '--info', 'app.deb'], check=True, cwd=root)
    pack('linux', cfg, 'app.deb', False)
    assert raw == (root / 'app.deb').read_bytes()
    for bad in ({'title': 'Demo\nExec=bad'}, {'package': '../x'}, {'package': 'a'*93}):
        pack('linux', dict(cfg, **bad), 'bad.deb', False)
        assert not (root / 'bad.deb').exists()
    print('ok: deb ar members, metadata, permissions, launcher, icon and no-clobber')
    cfg = dict(binary='build/demo', identifier='org.example.demo', title='Demo')
    pack('windows', dict(cfg, title='Demo\n!include'), 'bad.exe', False)
    if shutil.which('makensis'):
        pack('windows', cfg, 'setup.exe')
        assert (root / 'setup.exe').read_bytes().startswith(b'MZ')
        print('ok: makensis generated a PE installer')
    else:
        assert 'makensis' in pack('windows', cfg, 'setup.exe', False).stderr
        assert not (root / 'setup.exe').exists()
        print('skip: NSIS unavailable; validated failure without publishing')
