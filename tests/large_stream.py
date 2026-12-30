"""Optional large-file and process-interruption check. Requires 2+ GiB free."""
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.digest()


with TemporaryDirectory(prefix='ship-restart-') as directory:
    root = Path(directory)
    old, new, patch, stage, out = [root / p for p in ('old', 'new', 'patch', 'stage', 'out')]
    for path in (old, new):
        with path.open('wb') as f:
            f.seek((2 << 30) + 127)
            f.write(b'common')
    with new.open('r+b') as f:
        f.seek((2 << 30) + 1)
        f.write(b'different')
    cmd = [sys.argv[1], 'stream']
    subprocess.run([*cmd, 'create', old, new, '-o', patch], check=True, timeout=300)
    assert patch.stat().st_size < (1 << 20)
    apply = [*cmd, 'apply', old, patch, '-o', out, '--resume', stage]
    with subprocess.Popen(apply) as child:
        deadline = time.monotonic() + 180
        try:
            while not stage.exists() or stage.stat().st_size < (4 << 20):
                assert child.poll() is None and time.monotonic() < deadline
                time.sleep(0.01)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait()
    assert not out.exists() and 0 < stage.stat().st_size < new.stat().st_size
    print('interrupted, resuming', flush=True)
    subprocess.run(apply, check=True, timeout=300)
    assert digest(out) == digest(new) and not stage.exists()
    print('ok: resumed beyond 2 GiB')
