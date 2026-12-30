"""Exercise tools/sign-cli.py using only ephemeral minisign keys in temp dirs."""

import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "sign-cli.py"
TARGETS = ("macos-arm64", "linux-x86_64", "linux-arm64")
HEX64_RE = re.compile(r"[0-9a-f]{64}", re.ASCII)
BASE64_RE = re.compile(r"[A-Za-z0-9+/]*={0,2}", re.ASCII)
TEST_KEY_0 = bytes.fromhex("ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c")


def strict_pairs_hook(pairs):
    obj = {}
    for key, value in pairs:
        assert key not in obj, f"duplicate JSON key: {key!r}"
        obj[key] = value
    return obj


def write_tar_gz(path: Path, members, extra_after_tar: bytes = b"", trailing_raw: bytes = b"") -> None:
    """Create a tar.gz from (name, kind, payload_or_link, mode) tuples."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for name, kind, data, mode in members:
            info = tarfile.TarInfo(name=name)
            info.type = kind
            info.mode = mode
            if kind in (tarfile.REGTYPE, tarfile.AREGTYPE):
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
            elif kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                info.linkname = data
                tf.addfile(info)
            else:
                tf.addfile(info)
    tar_bytes = buf.getvalue() + extra_after_tar
    gz_bytes = gzip.compress(tar_bytes, compresslevel=6) + trailing_raw
    path.write_bytes(gz_bytes)


def make_valid_archive(path: Path, binary: bytes = b"#!/bin/sh\necho zroship\n", reverse_order: bool = False,
                       notice1: bytes = b"Third-party notices\n", notice2: bytes = b"HDIFF notices\n") -> None:
    members = [
        ("zroship", tarfile.REGTYPE, binary, 0o755),
        ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, notice1, 0o644),
        ("HDIFF-NOTICES.md", tarfile.REGTYPE, notice2, 0o644),
    ]
    if reverse_order:
        members.reverse()
    write_tar_gz(path, members)


def generate_keypair(directory: Path, name: str):
    sec = directory / name
    pub = directory / f"{name}.pub"
    subprocess.run(
        ["minisign", "-G", "-W", "-s", str(sec), "-p", str(pub)],
        check=True,
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    return sec, pub


def read_pub_key_id(pub_path: Path) -> bytes:
    lines = pub_path.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 2
    raw = base64.b64decode(lines[1].encode("ascii"), validate=True)
    assert len(raw) == 42 and raw[:2] == b"Ed"
    return raw[2:10]


def make_fake_pub(path: Path, key_id: bytes, pk: bytes) -> None:
    assert len(key_id) == 8 and len(pk) == 32
    encoded = base64.b64encode(b"Ed" + key_id + pk).decode("ascii")
    path.write_text(f"untrusted comment: minisign public key test\n{encoded}\n", encoding="utf-8")


def run_tool(version, archive, key, pub, cwd=None, extra_args=None):
    cmd = [
        sys.executable,
        str(TOOL),
        "--version",
        str(version),
        "--archive",
        str(archive),
        "--key",
        str(key),
        "--pub",
        str(pub),
    ]
    if extra_args:
        cmd.extend(extra_args)
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd is not None else None,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )


def verify_envelope_independently(
    signed_path: Path,
    archive_path: Path,
    binary_bytes: bytes,
    expected_version: str,
    expected_target: str,
    pub_path: Path,
    wrong_pub_path: Path,
    scratch: Path,
) -> None:
    env_bytes = signed_path.read_bytes()
    assert 0 < len(env_bytes) <= 384 * 1024
    assert not env_bytes.startswith(b"\xef\xbb\xbf")
    assert stat.S_IMODE(signed_path.stat().st_mode) == 0o644

    env = json.loads(env_bytes.decode("utf-8"), object_pairs_hook=strict_pairs_hook)
    assert set(env.keys()) == {"format", "payload", "minisig"}
    assert env["format"] == "zrowui-signed/1"
    payload_b64 = env["payload"]
    assert isinstance(payload_b64, str) and len(payload_b64) % 4 == 0
    assert BASE64_RE.fullmatch(payload_b64) is not None
    payload_bytes = base64.b64decode(payload_b64.encode("ascii"), validate=True)
    assert 0 < len(payload_bytes) <= 256 * 1024
    assert not payload_bytes.startswith(b"\xef\xbb\xbf")

    payload = json.loads(payload_bytes.decode("utf-8"), object_pairs_hook=strict_pairs_hook)
    assert set(payload.keys()) == {
        "type",
        "version",
        "target",
        "sha256",
        "binary_sha256",
        "size",
        "binary_size",
    }
    assert payload["type"] == "zroship-cli/1"
    assert payload["version"] == expected_version
    assert payload["target"] == expected_target
    expected_archive_sha = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    expected_binary_sha = hashlib.sha256(binary_bytes).hexdigest()
    assert payload["sha256"] == expected_archive_sha and HEX64_RE.fullmatch(payload["sha256"])
    assert payload["binary_sha256"] == expected_binary_sha and HEX64_RE.fullmatch(payload["binary_sha256"])
    assert type(payload["size"]) is int and payload["size"] == archive_path.stat().st_size
    assert type(payload["binary_size"]) is int and payload["binary_size"] == len(binary_bytes)

    minisig = env["minisig"]
    assert isinstance(minisig, str) and "\r" not in minisig
    lines = minisig.split("\n")
    assert len(lines) == 5 and lines[4] == ""
    assert lines[0].startswith("untrusted comment: ")
    assert lines[2] == "trusted comment: zrowui-manifest-v1"
    sig_raw = base64.b64decode(lines[1].encode("ascii"), validate=True)
    global_raw = base64.b64decode(lines[3].encode("ascii"), validate=True)
    assert len(sig_raw) == 74 and sig_raw[:2] == b"ED"
    assert sig_raw[2:10] == read_pub_key_id(pub_path)
    assert len(global_raw) == 64

    msg_file = scratch / "payload.json"
    sig_file = scratch / "payload.minisig"
    msg_file.write_bytes(payload_bytes)
    sig_file.write_text(minisig, encoding="utf-8")

    ok = subprocess.run(
        ["minisign", "-V", "-H", "-Q", "-p", str(pub_path), "-m", str(msg_file), "-x", str(sig_file)],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=True,
    )
    assert ok.stdout == "zrowui-manifest-v1\n"

    bad_key = subprocess.run(
        ["minisign", "-V", "-H", "-p", str(wrong_pub_path), "-m", str(msg_file), "-x", str(sig_file)],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    assert bad_key.returncode != 0

    tampered = scratch / "tampered.json"
    tampered.write_bytes(payload_bytes + b" ")
    bad_msg = subprocess.run(
        ["minisign", "-V", "-H", "-p", str(pub_path), "-m", str(tampered), "-x", str(sig_file)],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    assert bad_msg.returncode != 0


def assert_rejected(proc, signed_path: Path, label: str) -> None:
    assert proc.returncode != 0, f"expected failure for {label}, got stdout={proc.stdout!r} stderr={proc.stderr!r}"
    assert not os.path.lexists(signed_path), f"unexpected output created for {label}: {signed_path}"


def check_signed_rebuild(root: Path) -> None:
    # A new build must not leave a stale signature next to an updated archive.
    for folder in ("tools", "app/ship", "pkg/test"):
        (root / folder).mkdir(parents=True)
    shutil.copyfile(ROOT / "tools/release.sh", root / "tools/release.sh")
    for folder in ("app/ship", "pkg/test"):
        (root / folder / "package.blood").write_text('version: "1.2.3"\n')
    for target in TARGETS:
        out = root / "target/release-v1.2.3" / target
        out.mkdir(parents=True)
        archive = out / f"zroship-{target}.tar.gz"
        archive.write_bytes(b"original")
        Path(f"{archive}.signed.json").write_text("signed")
    proc = subprocess.run(["sh", "tools/release.sh"], cwd=root, capture_output=True,
                          env={"PATH": "/usr/bin:/bin"}, timeout=10)
    assert proc.returncode == 1 and b"Refusing to replace a signed archive" in proc.stderr, proc
    for archive in root.glob("target/release-v1.2.3/*/*.tar.gz"):
        assert archive.read_bytes() == b"original"
        assert Path(f"{archive}.signed.json").read_text() == "signed"


def main() -> None:
    if not shutil.which("minisign"):
        raise SystemExit("minisign is required to run tests/sign_cli.py")

    with tempfile.TemporaryDirectory(prefix="zroship-sign-cli-test-") as tmp_str:
        tmp = Path(tmp_str)
        check_signed_rebuild(tmp / "rebuild")
        keys = tmp / "keys"
        out = tmp / "out"
        scratch = tmp / "scratch"
        for d in (keys, out, scratch):
            d.mkdir()

        sec, pub = generate_keypair(keys, "ci")
        wrong_sec, wrong_pub = generate_keypair(keys, "wrong")

        # 1. Valid archives for all supported targets (including reverse member order & empty notices).
        for idx, target in enumerate(TARGETS):
            sub = out / f"case-{idx}"
            sub.mkdir()
            binary = f"binary-for-{target}-{idx}\n".encode("ascii") * (idx + 1)
            archive = sub / f"zroship-{target}.tar.gz"
            make_valid_archive(
                archive,
                binary=binary,
                reverse_order=(idx == 1),
                notice1=b"" if idx == 2 else b"notice one\n",
                notice2=b"" if idx == 2 else b"notice two\n",
            )
            version = ("0.2.0", "1.10.2", "0.0.0")[idx]
            proc = run_tool(version, archive, sec, pub)
            assert proc.returncode == 0, (target, proc.stdout, proc.stderr)
            signed = sub / f"zroship-{target}.tar.gz.signed.json"
            assert signed.is_file()
            verify_envelope_independently(signed, archive, binary, version, target, pub, wrong_pub, scratch)
            # Confirm no stray temp files left behind.
            assert sorted(p.name for p in sub.iterdir()) == sorted([archive.name, signed.name])

        # 2. Real system tar -czf archive matching tools/release.sh (covers macOS PAX xattr bytes).
        if shutil.which("tar"):
            sys_dir = out / "system-tar"
            sys_stage = scratch / "sys-stage"
            sys_dir.mkdir()
            sys_stage.mkdir()
            sys_binary = b"#!/bin/sh\necho zroship 0.2.0\n"
            (sys_stage / "zroship").write_bytes(sys_binary)
            os.chmod(sys_stage / "zroship", 0o755)
            (sys_stage / "THIRD-PARTY-NOTICES.md").write_bytes((ROOT / "THIRD-PARTY-NOTICES.md").read_bytes())
            (sys_stage / "HDIFF-NOTICES.md").write_bytes((ROOT / "app" / "ship" / "THIRD_PARTY.md").read_bytes())
            sys_archive = sys_dir / "zroship-macos-arm64.tar.gz"
            tar_env = dict(os.environ, COPYFILE_DISABLE="1")
            subprocess.run(
                [
                    "tar",
                    "-czf",
                    str(sys_archive),
                    "-C",
                    str(sys_stage),
                    "zroship",
                    "THIRD-PARTY-NOTICES.md",
                    "HDIFF-NOTICES.md",
                ],
                check=True,
                env=tar_env,
                capture_output=True,
            )
            proc = run_tool("0.2.0", sys_archive, sec, pub)
            assert proc.returncode == 0, (proc.stdout, proc.stderr)
            sys_signed = sys_dir / "zroship-macos-arm64.tar.gz.signed.json"
            verify_envelope_independently(
                sys_signed, sys_archive, sys_binary, "0.2.0", "macos-arm64", pub, wrong_pub, scratch
            )

        # Relative archive path invocation.
        rel_dir = out / "relative"
        rel_dir.mkdir()
        rel_binary = b"relative-binary-payload"
        rel_archive = rel_dir / "zroship-macos-arm64.tar.gz"
        make_valid_archive(rel_archive, binary=rel_binary)
        proc = run_tool("0.2.1", rel_archive.name, sec, pub, cwd=rel_dir)
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        rel_signed = rel_dir / "zroship-macos-arm64.tar.gz.signed.json"
        verify_envelope_independently(rel_signed, rel_archive, rel_binary, "0.2.1", "macos-arm64", pub, wrong_pub, scratch)

        # 3. No clobber on existing regular file and dangling symlink.
        sentinel = b'{"existing":"do-not-clobber"}'
        rel_signed.write_bytes(sentinel)
        proc = run_tool("0.2.2", rel_archive, sec, pub)
        assert proc.returncode != 0
        assert rel_signed.read_bytes() == sentinel

        dangling_dir = out / "dangling"
        dangling_dir.mkdir()
        dangling_archive = dangling_dir / "zroship-macos-arm64.tar.gz"
        make_valid_archive(dangling_archive)
        dangling_target = dangling_dir / "nonexistent-target"
        dangling_signed = dangling_dir / "zroship-macos-arm64.tar.gz.signed.json"
        os.symlink(dangling_target, dangling_signed)
        proc = run_tool("0.2.0", dangling_archive, sec, pub)
        assert proc.returncode != 0
        assert dangling_signed.is_symlink() and not dangling_target.exists()

        # 4. Mismatched key / pub and missing required CLI arguments / strict arg parsing.
        neg = out / "neg"
        neg.mkdir()
        good_archive = neg / "zroship-macos-arm64.tar.gz"
        good_signed = neg / "zroship-macos-arm64.tar.gz.signed.json"
        make_valid_archive(good_archive)

        assert_rejected(run_tool("0.2.0", good_archive, sec, wrong_pub), good_signed, "mismatched pub")
        assert_rejected(run_tool("0.2.0", good_archive, wrong_sec, pub), good_signed, "mismatched sec")

        bad_key = keys / "corrupt.key"
        bad_key.write_text("not a minisign key\n", encoding="utf-8")
        assert_rejected(run_tool("0.2.0", good_archive, bad_key, pub), good_signed, "corrupt key")

        for missing_cmd, label in (
            ([sys.executable, str(TOOL), "--version", "0.2.0", "--archive", str(good_archive), "--key", str(sec)], "missing --pub"),
            ([sys.executable, str(TOOL), "--version", "0.2.0", "--archive", str(good_archive), "--pub", str(pub)], "missing --key"),
            ([sys.executable, str(TOOL), "--ver", "0.2.0", "--archive", str(good_archive), "--key", str(sec), "--pub", str(pub)], "abbreviated flag"),
            ([sys.executable, str(TOOL), "--version", "0.2.0", "--archive", str(good_archive), "--key", str(sec), "--pub", str(pub), "extra"], "extra positional"),
        ):
            p = subprocess.run(missing_cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
            assert_rejected(p, good_signed, label)

        # 5. Strict version validation.
        for bad_ver in (
            "",
            "v0.2.0",
            "0.2",
            "0.2.0.1",
            "01.2.0",
            "0.02.0",
            "0.2.00",
            "0.2.0-rc1",
            "0.2.0+meta",
            "0.2.0\n",
            "18446744073709551616.2.3",
            "1234567890.1234567890.12345678901",
            "\u0660.\u0662.\u0660",
            "1." + "2" * 64 + ".3",
        ):
            assert_rejected(run_tool(bad_ver, good_archive, sec, pub), good_signed, f"bad version {bad_ver!r}")

        # 6. Archive filename validation.
        for bad_name in ("zroship-windows-x86_64.tar.gz", "other-macos-arm64.tar.gz", "zroship-macos-arm64.tgz"):
            p = neg / bad_name
            make_valid_archive(p)
            assert_rejected(run_tool("0.2.0", p, sec, pub), neg / f"{bad_name}.signed.json", bad_name)
        assert_rejected(run_tool("0.2.0", f"{good_archive}/", sec, pub), good_signed, "trailing slash archive")

        # 7. Credential isolation & symlink/hardlink checks.
        in_out_key = neg / "secret"
        in_out_key.write_bytes(sec.read_bytes())
        assert_rejected(run_tool("0.2.0", good_archive, in_out_key, pub), good_signed, "key in out dir")

        nested_dir = neg / "nested"
        nested_dir.mkdir()
        nested_key = nested_dir / "secret"
        nested_key.write_bytes(sec.read_bytes())
        assert_rejected(run_tool("0.2.0", good_archive, nested_key, pub), good_signed, "key in nested out dir")

        link_to_out = tmp / "out-alias"
        os.symlink(neg, link_to_out)
        assert_rejected(run_tool("0.2.0", good_archive, link_to_out / "secret", pub), good_signed, "key via symlinked dir into out")

        # Case-variant check on case-insensitive filesystems (e.g. macOS APFS).
        case_variant_key = neg.with_name(neg.name.upper()) / "secret"
        if case_variant_key.exists():
            assert_rejected(run_tool("0.2.0", good_archive, case_variant_key, pub), good_signed, "case-variant key in out")

        sym_key = keys / "sym.key"
        os.symlink(sec, sym_key)
        assert_rejected(run_tool("0.2.0", good_archive, sym_key, pub), good_signed, "symlink key")

        hl_target = keys / "hl_src.key"
        hl_target.write_bytes(sec.read_bytes())
        hl_alias = keys / "hl_alias.key"
        os.link(hl_target, hl_alias)
        assert_rejected(run_tool("0.2.0", good_archive, hl_target, pub), good_signed, "hardlinked key")

        sym_pub = keys / "sym.pub"
        os.symlink(pub, sym_pub)
        assert_rejected(run_tool("0.2.0", good_archive, sec, sym_pub), good_signed, "symlink pub")

        sym_arch_dir = out / "sym-arch"
        sym_arch_dir.mkdir()
        sym_arch = sym_arch_dir / "zroship-macos-arm64.tar.gz"
        os.symlink(good_archive, sym_arch)
        assert_rejected(
            run_tool("0.2.0", sym_arch, sec, pub),
            sym_arch_dir / "zroship-macos-arm64.tar.gz.signed.json",
            "symlink archive",
        )

        # 8. Public key validation (malformed, all-zero, test keys).
        zero_pub = keys / "zero.pub"
        make_fake_pub(zero_pub, b"12345678", bytes(32))
        assert_rejected(run_tool("0.2.0", good_archive, sec, zero_pub), good_signed, "all-zero pub")

        test_id_pub = keys / "testid.pub"
        make_fake_pub(test_id_pub, b"ZRWTEST1", bytes([1]) * 32)
        assert_rejected(run_tool("0.2.0", good_archive, sec, test_id_pub), good_signed, "ZRWTEST1 pub")

        test_pk_pub = keys / "testpk.pub"
        make_fake_pub(test_pk_pub, b"ABCDEFGH", TEST_KEY_0)
        assert_rejected(run_tool("0.2.0", good_archive, sec, test_pk_pub), good_signed, "TEST_PUBLIC_KEYS entry")

        bad_pub = keys / "bad.pub"
        bad_pub.write_text("not a pub\nline2\nline3\n", encoding="utf-8")
        assert_rejected(run_tool("0.2.0", good_archive, sec, bad_pub), good_signed, "malformed 3-line pub")

        # 9. Archive member & format validation.
        bad_cases = [
            ("extra-member", [
                ("zroship", tarfile.REGTYPE, b"bin", 0o755),
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
                ("._zroship", tarfile.REGTYPE, b"x", 0o644),
            ]),
            ("missing-notice", [
                ("zroship", tarfile.REGTYPE, b"bin", 0o755),
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
            ]),
            ("missing-binary", [
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
            ]),
            ("duplicate-binary", [
                ("zroship", tarfile.REGTYPE, b"bin1", 0o755),
                ("zroship", tarfile.REGTYPE, b"bin2", 0o755),
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
            ]),
            ("dotslash-prefix", [
                ("./zroship", tarfile.REGTYPE, b"bin", 0o755),
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
            ]),
            ("symlink-binary", [
                ("zroship", tarfile.SYMTYPE, "/bin/sh", 0o777),
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
            ]),
            ("hardlink-binary", [
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
                ("zroship", tarfile.LNKTYPE, "THIRD-PARTY-NOTICES.md", 0o755),
            ]),
            ("dir-binary", [
                ("zroship", tarfile.DIRTYPE, "", 0o755),
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
            ]),
            ("symlink-notice", [
                ("zroship", tarfile.REGTYPE, b"bin", 0o755),
                ("THIRD-PARTY-NOTICES.md", tarfile.SYMTYPE, "HDIFF-NOTICES.md", 0o777),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
            ]),
            ("empty-binary", [
                ("zroship", tarfile.REGTYPE, b"", 0o755),
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
            ]),
        ]
        for label, members in bad_cases:
            case_dir = out / label
            case_dir.mkdir()
            arch = case_dir / "zroship-linux-arm64.tar.gz"
            write_tar_gz(arch, members)
            assert_rejected(
                run_tool("0.2.0", arch, sec, pub),
                case_dir / "zroship-linux-arm64.tar.gz.signed.json",
                label,
            )

        # Plain tar (not gzip), truncated gzip, trailing garbage after gzip.
        plain_dir = out / "plain-tar"
        plain_dir.mkdir()
        plain_arch = plain_dir / "zroship-macos-arm64.tar.gz"
        with tarfile.open(plain_arch, "w") as tf:
            for name, data in (("zroship", b"bin"), ("THIRD-PARTY-NOTICES.md", b"a"), ("HDIFF-NOTICES.md", b"b")):
                info = tarfile.TarInfo(name=name)
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
        assert_rejected(run_tool("0.2.0", plain_arch, sec, pub), plain_dir / "zroship-macos-arm64.tar.gz.signed.json", "plain tar")

        trunc_dir = out / "trunc-gz"
        trunc_dir.mkdir()
        trunc_arch = trunc_dir / "zroship-macos-arm64.tar.gz"
        make_valid_archive(trunc_arch)
        raw_gz = trunc_arch.read_bytes()
        trunc_arch.write_bytes(raw_gz[:-5])
        assert_rejected(run_tool("0.2.0", trunc_arch, sec, pub), trunc_dir / "zroship-macos-arm64.tar.gz.signed.json", "truncated gzip")

        trail_dir = out / "trail-gz"
        trail_dir.mkdir()
        trail_arch = trail_dir / "zroship-macos-arm64.tar.gz"
        trail_arch.write_bytes(raw_gz + b"garbage")
        assert_rejected(run_tool("0.2.0", trail_arch, sec, pub), trail_dir / "zroship-macos-arm64.tar.gz.signed.json", "trailing garbage")

        concat_dir = out / "concat-gz"
        concat_dir.mkdir()
        concat_arch = concat_dir / "zroship-macos-arm64.tar.gz"
        concat_arch.write_bytes(raw_gz + gzip.compress(b"extra"))
        assert_rejected(run_tool("0.2.0", concat_arch, sec, pub), concat_dir / "zroship-macos-arm64.tar.gz.signed.json", "concatenated gzip")

        # 10. Size limits (archive > 64 MiB, binary > 128 MiB, notice > 16 MiB, gzip bomb after EOF).
        big_arch_dir = out / "big-arch"
        big_arch_dir.mkdir()
        big_arch = big_arch_dir / "zroship-linux-x86_64.tar.gz"
        with open(big_arch, "wb") as f:
            f.truncate(64 * 1024 * 1024 + 1)
        assert_rejected(
            run_tool("0.2.0", big_arch, sec, pub),
            big_arch_dir / "zroship-linux-x86_64.tar.gz.signed.json",
            "archive > 64MiB",
        )
        big_arch.unlink()

        big_bin_dir = out / "big-bin"
        big_bin_dir.mkdir()
        big_bin_arch = big_bin_dir / "zroship-linux-x86_64.tar.gz"
        with gzip.open(big_bin_arch, "wb", compresslevel=1) as gz:
            with tarfile.open(fileobj=gz, mode="w|") as tf:
                info = tarfile.TarInfo(name="zroship")
                info.size = 128 * 1024 * 1024 + 1
                info.type = tarfile.REGTYPE
                tf.addfile(info, io.BytesIO(b"\x00" * (128 * 1024 * 1024 + 1)))
                for n in ("THIRD-PARTY-NOTICES.md", "HDIFF-NOTICES.md"):
                    ni = tarfile.TarInfo(name=n)
                    ni.size = 1
                    tf.addfile(ni, io.BytesIO(b"x"))
        assert_rejected(
            run_tool("0.2.0", big_bin_arch, sec, pub),
            big_bin_dir / "zroship-linux-x86_64.tar.gz.signed.json",
            "binary > 128MiB",
        )
        big_bin_arch.unlink()

        big_notice_dir = out / "big-notice"
        big_notice_dir.mkdir()
        big_notice_arch = big_notice_dir / "zroship-linux-x86_64.tar.gz"
        make_valid_archive(big_notice_arch, notice1=b"\x00" * (16 * 1024 * 1024 + 1))
        assert_rejected(
            run_tool("0.2.0", big_notice_arch, sec, pub),
            big_notice_dir / "zroship-linux-x86_64.tar.gz.signed.json",
            "notice > 16MiB",
        )
        big_notice_arch.unlink()

        bomb_dir = out / "bomb"
        bomb_dir.mkdir()
        bomb_arch = bomb_dir / "zroship-linux-x86_64.tar.gz"
        write_tar_gz(
            bomb_arch,
            [
                ("zroship", tarfile.REGTYPE, b"bin", 0o755),
                ("THIRD-PARTY-NOTICES.md", tarfile.REGTYPE, b"n1", 0o644),
                ("HDIFF-NOTICES.md", tarfile.REGTYPE, b"n2", 0o644),
            ],
            extra_after_tar=b"\x00" * (170 * 1024 * 1024),
        )
        assert_rejected(
            run_tool("0.2.0", bomb_arch, sec, pub),
            bomb_dir / "zroship-linux-x86_64.tar.gz.signed.json",
            "gzip bomb after tar EOF",
        )
        bomb_arch.unlink()

    print("ok: CLI self-update metadata signing, strict validation, isolation, no-clobber, and independent minisign verification")


if __name__ == "__main__":
    main()
