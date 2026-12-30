"""Generate a local ad hoc app and verify its second release points to a delta."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile

if sys.platform == 'darwin':
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        config = root / 'zroship.json'
        config.write_text(json.dumps(dict(app='org.example.demo', name='Demo', executable='Demo',
            version='1.0.0', main_binary='/usr/bin/true', resources=[dict(src='data', name='data', required=True)],
            updates=dict(url='https://example.org', deltas=2, default_channel='canary'))))
        data = bytearray(random.Random(42).randbytes(1024 * 128))
        for build in (1, 2):
            data[100] = build
            (root / 'data').write_bytes(data)
            result = subprocess.run([str(Path(sys.argv[1]).resolve()), 'release', '--config', config,
                '--ad-hoc', '--channel', 'canary', '--no-build', '--build-num', str(build),
                '--out', root / 'dist'], cwd=root, timeout=90, check=True, capture_output=False, stdout=subprocess.PIPE)
            json.loads(result.stdout)
        latest = json.loads(next((root / 'dist').rglob('latest.json')).read_text())
        delta = latest['app']['chain'][0]
        file = next((root / 'dist').rglob('*.delta.zst'))
        assert hashlib.sha256(file.read_bytes()).hexdigest() == delta['sha256']
        print('ok: macOS ad hoc release chain')
