"""Doctor must report optional tools, not run them or require a network."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


cli = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name in ('curl', 'makensis'):
        tool = root / name
        tool.write_text('#!/bin/sh\necho ran > executed\nexit 1\n')
        tool.chmod(0o755 if name == 'curl' else 0o644)

    def doctor(*args, code=0):
        result = subprocess.run([cli, 'doctor', *args], cwd=root, env={'PATH': tmp},
                                capture_output=True, timeout=10, text=True)
        assert result.returncode == code, result
        return result.stdout

    report = json.loads(doctor('--json'))
    tools = {t['name']: t for t in report['tools']}
    assert tools['curl']['available'] and tools['curl']['path'] == str(root / 'curl')
    assert not tools['makensis']['available'] and not tools['wixl']['available']
    assert report['target'] in ('macos-arm64', 'linux-arm64', 'linux-x86_64')
    assert 'not found' in doctor() and '--json' in doctor('--help')
    doctor('--unknown', code=2)
    doctor('--json', '--json', code=2)
    assert not (root / 'executed').exists()
print('ok: doctor PATH, permissions, JSON, help and no process execution')
