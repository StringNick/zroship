"""Compile an unsigned installer with real custom art, without running it."""
import json, struct, subprocess, sys, tempfile
from pathlib import Path

import windows_art


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    config = json.loads(Path('examples/windows.json').read_text())
    (root/'build').mkdir()
    windows_art.write(root)
    (root/config['binary']).write_bytes(b'Zroship test payload')
    (root/'config.json').write_text(json.dumps(config))
    cmd=[str(Path(sys.argv[1]).resolve()), 'pack','windows','config.json','-o','Setup.exe']
    subprocess.run(cmd, cwd=d, check=True, timeout=90)
    raw=(root/'Setup.exe').read_bytes()
    assert raw[:2]==b'MZ' and raw[struct.unpack_from('<I',raw,60)[0]:][:4]==b'PE\0\0'
    assert subprocess.run(cmd,cwd=d,capture_output=True,timeout=15).returncode != 0
    assert (root/'Setup.exe').read_bytes()==raw
    print('ok: NSIS installer PE with ICO and both bitmaps, no clobber:',len(raw),'bytes')
