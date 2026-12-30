"""Run the real CLI and optionally replay its output in a C consumer."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


def make_test_data() -> tuple[bytes, bytes]:
    old_data = bytes(((i * 37) ^ (i >> 3) ^ 0xA5) & 0xFF for i in range(16384))
    new_data = old_data[:4096] + b"\x00\xffSHIP-DELTA-EDIT\x01\xfe" + old_data[4110:]
    assert new_data != old_data
    return old_data, new_data


def flip_byte(data: bytes, index: int) -> bytes:
    buf = bytearray(data)
    buf[index] ^= 0xFF
    return bytes(buf)


def check(exe, root, consumer):
    for cmd in ('delta', 'stream', 'pack', 'release', 'assets', 'dmg', 'install-local'):
        for flag in ('--help', '-h'):
            info = subprocess.run([exe, cmd, flag], check=True, capture_output=True, text=True)
            assert f'zroship {cmd} ' in info.stdout and not info.stderr
    duplicate = subprocess.run([exe, 'release', '--out', 'first', '--out', 'second'], capture_output=True)
    assert duplicate.returncode == 2 and b'duplicate flag: --out' in duplicate.stderr
    (root / 'base').write_bytes(b'base')
    (root / 'target').write_bytes(b'fresh')
    subprocess.run([exe, 'stream', 'create', 'base', 'target', '--block', '65536', '-o', 'stream'],
                   check=True, cwd=root)
    events = subprocess.run([exe, 'stream', 'apply', 'base', 'stream', '--events', '--resume',
                             'partial', '-o', 'restored'], check=True, cwd=root, capture_output=True)
    assert json.loads(events.stdout.splitlines()[-1])['phase'] == 'publish'
    assert (root / 'restored').read_bytes() == b'fresh'

    def run(*args, reject=False):
        result = subprocess.run([exe, "delta", *args], cwd=root, capture_output=True,
                                text=True, timeout=30)
        expected = 1 if reject else 0
        assert result.returncode == expected, (args, result.returncode, result.stderr)
        return result.stdout

    old, new, patch, out, empty = [root / name for name in ("old", "new", "delta", "out", "empty")]
    before, after = make_test_data()
    old.write_bytes(before)
    new.write_bytes(after)
    empty.write_bytes(b"")
    run("create", old, new, "-o", patch)
    raw = patch.read_bytes()
    info = json.loads(run("inspect", patch))
    assert info["size"] == len(after) and info["op"] in ("patch", "full"), info
    run("apply", old, patch, "-o", out)
    assert out.read_bytes() == after
    for cmd, second in [("create", new), ("apply", patch)]:
        run(cmd, old, second, "-o", old, reject=True)
        assert old.read_bytes() == before
    assert not list(root.glob(".*blood-tmp-*"))

    bad, missing = root / "bad", root / "missing"
    for data in [b"", raw[:-1], raw[:len(raw)//2], flip_byte(raw, 0),
                 flip_byte(raw, len(raw)//2), flip_byte(raw, -1)]:
        bad.write_bytes(data)
        run("apply", old, bad, "-o", missing, reject=True)
        assert not missing.exists()
    for data in [b"", flip_byte(before, 3), before + b"!"]:
        bad.write_bytes(data)
        run("apply", bad, patch, "-o", missing, reject=True)
        assert not missing.exists()
    run("inspect", empty, reject=True)
    blank = root / "empty.delta"
    run("create", empty, empty, "-o", blank)
    assert json.loads(run("inspect", blank)) == {"size": 0, "op": "keep"}
    if consumer:
        subprocess.run([consumer, old, new, patch, blank], check=True, timeout=30)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ship-cli-test-") as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp), sys.argv[2] if len(sys.argv) > 2 else None)
    print("ok: ship CLI")
