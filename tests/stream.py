"""Run the ship stream CLI round-trip, rejection, and resume checks."""

import json
import hashlib
import struct
from pathlib import Path
import subprocess
import sys
import tempfile

BLOCK = 256 * 1024


def make_bytes(size: int, seed: int = 0) -> bytes:
    return bytes(((i * 37) ^ (i >> 8) ^ (i >> 16) ^ seed ^ 0xA5) & 0xFF for i in range(size))


def flip_byte(data: bytes, index: int) -> bytes:
    buf = bytearray(data)
    buf[index] ^= 0xFF
    return bytes(buf)


def make_sparse(base: bytes) -> bytes:
    buf = bytearray(base)
    edit = b"\x00\xffSHIP-STREAM-EDIT\x01\xfe"
    for offset in (100, 2 * BLOCK + 4096, 4 * BLOCK + 100):
        buf[offset : offset + len(edit)] = edit
    result = bytes(buf)
    assert result != base and len(result) == len(base)
    return result


def check(exe: Path, root: Path) -> None:
    def run(*args, reject: bool = False) -> str:
        result = subprocess.run(
            [exe, "stream", *args],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        expected = 1 if reject else 0
        assert result.returncode == expected, (args, result.returncode, result.stderr)
        return result.stdout

    before = make_bytes(4 * BLOCK + 1234)
    sparse = make_sparse(before)
    longer = before[: BLOCK + 333] + make_bytes(BLOCK + 777, seed=1) + before[BLOCK + 333 :]
    shorter = before[:200] + before[2 * BLOCK + 500 : 3 * BLOCK + 1277]
    cases = [
        ("sparse", before, sparse),
        ("longer", before, longer),
        ("shorter", before, shorter),
        ("empty", b"", b""),
        ("from_empty", b"", before[: BLOCK + 17]),
        ("to_empty", before[: BLOCK + 17], b""),
    ]

    old, new, out = [root / name for name in ("old", "new", "out")]
    for name, src, dst in cases:
        old.write_bytes(src)
        new.write_bytes(dst)
        patch_path = root / f"{name}.stream"
        out_path = root / f"{name}.out"
        run("create", old, new, "-o", patch_path)
        info = json.loads(run("inspect", patch_path))
        assert info["size"] == len(dst), (name, info)
        run("apply", old, patch_path, "-o", out_path)
        assert out_path.read_bytes() == dst, name

    old.write_bytes(before)
    new.write_bytes(sparse)
    patch = root / "sparse.stream"
    raw = patch.read_bytes()

    unused_stage = root / "unused.stage"
    for args in [
        ("create", old, new, "-o", old),
        ("apply", old, patch, "-o", old),
        ("apply", old, patch, "-o", old, "--resume", unused_stage),
    ]:
        run(*args, reject=True)
        assert old.read_bytes() == before

    empty, bad, missing = [root / name for name in ("empty", "bad", "missing")]
    empty.write_bytes(b"")
    run("inspect", empty, reject=True)
    for data in [
        b"",
        raw[:-1],
        raw[: len(raw) // 2],
        raw + b"!",
        flip_byte(raw, 0),
        flip_byte(raw, len(raw) // 2),
        flip_byte(raw, -1),
    ]:
        bad.write_bytes(data)
        run("apply", old, bad, "-o", missing, reject=True)
        assert not missing.exists()

    for offset, value in [(96, 99), (100, 0xffffffff), (104, 0x12345678)]:
        body = bytearray(raw[:-32])
        struct.pack_into("<I", body, offset, value)
        bad.write_bytes(body + hashlib.sha256(body).digest())
        run("apply", old, bad, "-o", missing, reject=True)
        assert not missing.exists()
    run("apply", old, patch, "-o", missing, "--resume", f"{root}/./missing", reject=True)
    assert not missing.exists()
    run("apply", old, patch, "-o", missing, "--resume", old, reject=True)
    assert old.read_bytes() == before

    for data in [
        b"",
        flip_byte(before, 3),
        flip_byte(before, BLOCK + 17),
        before[:-1],
        before + b"!",
    ]:
        bad.write_bytes(data)
        run("apply", bad, patch, "-o", missing, reject=True)
        assert not missing.exists()

    stage = root / "resume.stage"
    prefix_len = BLOCK + 12345
    assert prefix_len % BLOCK != 0 and prefix_len < len(sparse)
    stage.write_bytes(sparse[:prefix_len])
    events = run("apply", old, patch, "-o", out, "--resume", stage, "--events")
    phases = [json.loads(row)["phase"] for row in events.splitlines()]
    assert "resume" in phases and "verify" in phases and phases[-1] == "publish"
    assert out.read_bytes() == sparse

    # Simulate a stop just after link() but before unlink(). A retry must
    # recover only the expected verified pair, never a symlink or third link.
    stage.hardlink_to(out)
    third = root / "third"
    third.hardlink_to(out)
    run("apply", old, patch, "-o", out, "--resume", stage, reject=True)
    assert out.stat().st_nlink == 3
    third.unlink()
    alias = root / "alias"
    alias.symlink_to(stage)
    run("apply", old, patch, "-o", out, "--resume", alias, reject=True)
    assert alias.is_symlink() and out.stat().st_nlink == 2
    stage.write_bytes(flip_byte(sparse, 3))
    run("apply", old, patch, "-o", out, "--resume", stage, reject=True)
    assert out.stat().st_nlink == 2
    stage.write_bytes(sparse)
    run("apply", old, patch, "-o", out, "--resume", stage)
    assert not stage.exists() and out.stat().st_nlink == 1
    assert out.read_bytes() == sparse
    run("apply", old, patch, "-o", out, "--resume", stage, reject=True)
    assert not stage.exists()

    bad_stage = root / "bad.stage"
    corrupt_prefix = flip_byte(sparse[:prefix_len], 100)
    bad_stage.write_bytes(corrupt_prefix)
    run("apply", old, patch, "-o", missing, "--resume", bad_stage, reject=True)
    assert not missing.exists()
    assert bad_stage.read_bytes() == corrupt_prefix
    assert old.read_bytes() == before


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ship-stream-test-") as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp))
    print("ok: ship stream")
