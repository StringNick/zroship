#!/usr/bin/env python3
"""Sign zroship CLI self-update metadata in zrowui-signed/1 envelope format."""

import argparse
import base64
import errno
import hashlib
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
import zlib


ENVELOPE_FORMAT = "zrowui-signed/1"
PAYLOAD_TYPE = "zroship-cli/1"
TRUSTED_COMMENT = "zrowui-manifest-v1"
EXPECTED_TARGETS = {
    "zroship-macos-arm64.tar.gz": "macos-arm64",
    "zroship-linux-x86_64.tar.gz": "linux-x86_64",
    "zroship-linux-arm64.tar.gz": "linux-arm64",
}
EXPECTED_MEMBERS = frozenset({"zroship", "THIRD-PARTY-NOTICES.md", "HDIFF-NOTICES.md"})
BINARY_MEMBER = "zroship"

MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_BINARY_BYTES = 128 * 1024 * 1024
MAX_NOTICE_BYTES = 16 * 1024 * 1024
MAX_TAR_OVERHEAD_BYTES = 4 * 1024 * 1024
MAX_UNCOMPRESSED_STREAM_BYTES = MAX_BINARY_BYTES + 2 * MAX_NOTICE_BYTES + MAX_TAR_OVERHEAD_BYTES
MAX_KEY_FILE_BYTES = 4096
MAX_ENVELOPE_BYTES = 384 * 1024
MAX_MANIFEST_PAYLOAD_BYTES = 256 * 1024
MAX_TRUSTED_COMMENT_BYTES = 256
CHUNK_SIZE = 64 * 1024
MINISIGN_TIMEOUT_SECS = 30

VERSION_RE = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", re.ASCII)
BASE64_RE = re.compile(r"[A-Za-z0-9+/]*={0,2}", re.ASCII)
HEX64_RE = re.compile(r"[0-9a-f]{64}", re.ASCII)

TEST_KEY_ID = b"ZRWTEST1"
TEST_PUBLIC_KEYS = frozenset({
    bytes.fromhex("ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c"),
    bytes.fromhex("1398f62c6d1a457c51ba6a4b5f3dbd2f69fca93216218dc8997e416bd17d93ca"),
    bytes.fromhex("66be7e332c7a453332bd9d0a7f7db055f5c5ef1a06ada66d98b39fb6810c473a"),
    bytes.fromhex("0b513ad9b4924015ca0902ed079044d3ac5dbec2306f06948c10da8eb6e39f2d"),
    bytes.fromhex("91a28a0b74381593a4d9469579208926afc8ad82c8839b7644359b9eba9a4b3a"),
    bytes.fromhex("d04ab232742bb4ab3a1368bd4615e4e6d0224ab71a016baf8520a332c9778737"),
    bytes.fromhex("204040e364c10f2bec9c1fe500a1cd4c247c89d650a01ed7e82caba867877c21"),
})


class SignCliError(Exception):
    pass


def _strict_object_pairs_hook(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise SignCliError(f"Duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


def _strict_base64_decode(text: str, label: str) -> bytes:
    if not text or len(text) % 4 != 0 or BASE64_RE.fullmatch(text) is None:
        raise SignCliError(f"Invalid base64 in {label}")
    try:
        return base64.b64decode(text.encode("ascii"), validate=True)
    except Exception as exc:
        raise SignCliError(f"Invalid base64 in {label}") from exc


def _validate_path_arg(raw_path: str, label: str) -> None:
    if not raw_path or "\x00" in raw_path:
        raise SignCliError(f"Invalid {label} path")
    if raw_path.endswith("/") or (os.altsep and raw_path.endswith(os.altsep)):
        raise SignCliError(f"{label} must be a file path, not a directory")


def _validate_version(version: str) -> str:
    if (len(version) > 32 or VERSION_RE.fullmatch(version) is None
            or any(int(part) >= 2**64 for part in version.split("."))):
        raise SignCliError(
            "Version must be a strict three-part stable version such as 0.2.0"
        )
    return version


def _open_regular_nofollow(path: str, label: str, max_bytes: int):
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise SignCliError(f"{label} must not be a symlink") from exc
        raise SignCliError(f"Cannot open {label}: {exc.strerror}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise SignCliError(f"{label} must be a regular file")
        if st.st_size <= 0:
            raise SignCliError(f"{label} must not be empty")
        if st.st_size > max_bytes:
            raise SignCliError(f"{label} exceeds maximum size of {max_bytes} bytes")
        return fd, st
    except Exception:
        os.close(fd)
        raise


def _read_bounded_fd(fd: int, expected_size: int, max_bytes: int, label: str) -> bytes:
    buf = bytearray()
    while True:
        chunk = os.read(fd, CHUNK_SIZE)
        if not chunk:
            break
        if len(buf) + len(chunk) > max_bytes:
            raise SignCliError(f"{label} exceeds maximum size of {max_bytes} bytes")
        buf.extend(chunk)
    if len(buf) != expected_size:
        raise SignCliError(f"{label} size changed while reading")
    return bytes(buf)


def _is_path_within(candidate: str, root: str) -> bool:
    cand_real = os.path.realpath(candidate)
    root_real = os.path.realpath(root)
    if root_real == os.sep:
        return True
    if cand_real == root_real or cand_real.startswith(root_real + os.sep):
        return True
    # Also detect case-variant aliases on case-insensitive filesystems (e.g. APFS).
    try:
        root_stat = os.stat(root_real)
    except OSError:
        return False
    probe = Path(cand_real)
    for ancestor in (probe, *probe.parents):
        try:
            anc_stat = os.stat(ancestor)
        except OSError:
            continue
        if os.path.samestat(anc_stat, root_stat):
            return True
    return False


def _validate_secret_key(secret_path: str, out_dir: Path) -> str:
    _validate_path_arg(secret_path, "signing key")
    try:
        st = os.lstat(secret_path)
    except OSError as exc:
        raise SignCliError(f"Cannot inspect signing key: {exc.strerror}") from exc
    if not stat.S_ISREG(st.st_mode):
        raise SignCliError("Signing key must be a regular non-symlink file")
    if st.st_nlink != 1:
        raise SignCliError("Signing key must not have hardlink aliases")
    if st.st_size <= 0 or st.st_size > MAX_KEY_FILE_BYTES:
        raise SignCliError("Signing key file size is out of bounds")
    secret_abs = os.path.abspath(secret_path)
    if _is_path_within(secret_abs, str(out_dir)):
        raise SignCliError("Signing key must not be placed inside the output directory")
    return secret_abs


def _load_public_key(pub_path: str):
    _validate_path_arg(pub_path, "public key")
    fd, st = _open_regular_nofollow(pub_path, "public key", MAX_KEY_FILE_BYTES)
    try:
        raw_bytes = _read_bounded_fd(fd, st.st_size, MAX_KEY_FILE_BYTES, "public key")
    finally:
        os.close(fd)
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        raise SignCliError("Public key file must not contain a UTF-8 BOM")
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SignCliError("Public key file must be valid UTF-8") from exc
    if "\r" in text or "\x00" in text:
        raise SignCliError("Public key file contains invalid line endings or control bytes")
    lines = text.split("\n")
    if len(lines) == 3 and lines[2] == "":
        lines = lines[:2]
    if len(lines) != 2 or not lines[0].startswith("untrusted comment: "):
        raise SignCliError("Public key file must be a two-line minisign public key")
    key_raw = _strict_base64_decode(lines[1], "public key")
    if len(key_raw) != 42 or key_raw[:2] != b"Ed":
        raise SignCliError("Public key must be a 42-byte Ed minisign public key")
    key_id = key_raw[2:10]
    public_key = key_raw[10:42]
    if public_key == bytes(32):
        raise SignCliError("Public key must not be all zeros")
    if key_id == TEST_KEY_ID or public_key in TEST_PUBLIC_KEYS:
        raise SignCliError("Refusing to sign release metadata with a test key")
    return raw_bytes, key_id


def _parse_and_validate_minisig(sig_text: str, expected_key_id: bytes) -> None:
    if "\r" in sig_text or "\x00" in sig_text:
        raise SignCliError("Signature contains invalid line endings or control bytes")
    try:
        sig_text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise SignCliError("Signature is not valid UTF-8") from exc
    lines = sig_text.split("\n")
    if len(lines) == 5 and lines[4] == "":
        lines = lines[:4]
    if len(lines) != 4:
        raise SignCliError("Signature must contain exactly 4 lines")
    if not lines[0].startswith("untrusted comment: "):
        raise SignCliError("Signature missing untrusted comment header")
    if not lines[2].startswith("trusted comment: "):
        raise SignCliError("Signature missing trusted comment header")
    comment = lines[2][len("trusted comment: "):]
    if len(comment.encode("utf-8")) > MAX_TRUSTED_COMMENT_BYTES:
        raise SignCliError("Signature trusted comment exceeds limit")
    if comment != TRUSTED_COMMENT:
        raise SignCliError(f"Unexpected signature trusted comment: {comment!r}")
    signed = _strict_base64_decode(lines[1], "signature")
    if len(signed) != 74:
        raise SignCliError("Signature line must decode to 74 bytes")
    if signed[:2] != b"ED":
        raise SignCliError("Signature must use prehashed ED minisign algorithm")
    if signed[2:10] != expected_key_id:
        raise SignCliError("Signature key ID does not match the provided public key")
    global_sig = _strict_base64_decode(lines[3], "global signature")
    if len(global_sig) != 64:
        raise SignCliError("Global signature must decode to 64 bytes")


class BoundedGzipReader:
    """Streaming single-member gzip reader with raw hashing and strict size caps."""

    def __init__(self, fd: int, expected_size: int, max_raw: int, max_uncompressed: int):
        self._fd = fd
        self._expected_size = expected_size
        self._max_raw = max_raw
        self._max_uncompressed = max_uncompressed
        self._decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
        self._hasher = hashlib.sha256()
        self.raw_bytes_read = 0
        self.uncompressed_bytes = 0
        self._pending = bytearray()
        self._raw_eof = False

    def readable(self) -> bool:
        return True

    def _read_raw_chunk(self) -> bytes:
        if self._raw_eof:
            return b""
        chunk = os.read(self._fd, CHUNK_SIZE)
        if not chunk:
            self._raw_eof = True
            return b""
        self.raw_bytes_read += len(chunk)
        if self.raw_bytes_read > self._max_raw:
            raise SignCliError(f"Archive exceeds maximum size of {self._max_raw} bytes")
        self._hasher.update(chunk)
        return chunk

    def _append_uncompressed(self, data: bytes) -> None:
        self.uncompressed_bytes += len(data)
        if self.uncompressed_bytes > self._max_uncompressed:
            raise SignCliError(
                f"Archive exceeds maximum uncompressed size of {self._max_uncompressed} bytes"
            )
        self._pending.extend(data)

    def read(self, size: int = -1) -> bytes:
        if size == 0:
            return b""
        want = CHUNK_SIZE if size is None or size < 0 else size
        while not self._pending:
            if self._decompressor.eof:
                break
            src = self._decompressor.unconsumed_tail
            if not src:
                src = self._read_raw_chunk()
                if not src:
                    tail = self._decompressor.flush()
                    if tail:
                        self._append_uncompressed(tail)
                    break
            remaining = self._max_uncompressed - self.uncompressed_bytes
            max_out = min(CHUNK_SIZE, remaining + 1)
            out = self._decompressor.decompress(src, max_out)
            if out:
                self._append_uncompressed(out)
        if not self._pending:
            return b""
        n = min(want, len(self._pending))
        result = bytes(self._pending[:n])
        del self._pending[:n]
        return result

    def finish_and_digest(self) -> str:
        while self.read(CHUNK_SIZE):
            pass
        if not self._decompressor.eof:
            raise SignCliError("Archive gzip stream is truncated or invalid")
        if self._decompressor.unused_data:
            raise SignCliError("Archive contains trailing data after gzip stream")
        if self._read_raw_chunk():
            raise SignCliError("Archive contains trailing data after gzip stream")
        if self.raw_bytes_read != self._expected_size:
            raise SignCliError("Archive size changed while reading")
        return self._hasher.hexdigest()


def _inspect_archive(archive_path: str):
    fd, st = _open_regular_nofollow(archive_path, "archive", MAX_ARCHIVE_BYTES)
    try:
        reader = BoundedGzipReader(
            fd=fd,
            expected_size=st.st_size,
            max_raw=MAX_ARCHIVE_BYTES,
            max_uncompressed=MAX_UNCOMPRESSED_STREAM_BYTES,
        )
        seen = set()
        binary_size = 0
        binary_sha256 = ""
        try:
            # BSD tar on macOS emits binary bytes in SCHILY.xattr.* PAX headers;
            # surrogateescape keeps those readable while EXPECTED_MEMBERS still
            # enforces exact ASCII member names.
            with tarfile.open(
                fileobj=reader,
                mode="r|",
                encoding="utf-8",
                errors="surrogateescape",
            ) as tf:
                for info in tf:
                    name = info.name
                    if name not in EXPECTED_MEMBERS:
                        raise SignCliError(f"Unexpected archive member: {name!r}")
                    if name in seen:
                        raise SignCliError(f"Duplicate archive member: {name!r}")
                    seen.add(name)
                    if info.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or info.linkname != "":
                        raise SignCliError(f"Archive member must be a regular non-link file: {name}")
                    if info.size < 0:
                        raise SignCliError(f"Archive member has negative size: {name}")
                    if name == BINARY_MEMBER:
                        if info.size == 0 or info.size > MAX_BINARY_BYTES:
                            raise SignCliError(
                                f"Archive member {name} size must be between 1 and {MAX_BINARY_BYTES} bytes"
                            )
                        limit = MAX_BINARY_BYTES
                    else:
                        if info.size > MAX_NOTICE_BYTES:
                            raise SignCliError(
                                f"Archive member {name} exceeds {MAX_NOTICE_BYTES} bytes"
                            )
                        limit = MAX_NOTICE_BYTES
                    member_file = tf.extractfile(info)
                    if member_file is None:
                        raise SignCliError(f"Cannot read archive member: {name}")
                    hasher = hashlib.sha256() if name == BINARY_MEMBER else None
                    read_bytes = 0
                    while True:
                        chunk = member_file.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        read_bytes += len(chunk)
                        if read_bytes > limit:
                            raise SignCliError(f"Archive member {name} exceeds {limit} bytes")
                        if hasher is not None:
                            hasher.update(chunk)
                    if read_bytes != info.size:
                        raise SignCliError(f"Archive member {name} is truncated")
                    if name == BINARY_MEMBER:
                        binary_size = read_bytes
                        binary_sha256 = hasher.hexdigest()
            archive_sha256 = reader.finish_and_digest()
        except SignCliError:
            raise
        except (tarfile.TarError, zlib.error, UnicodeError, OSError) as exc:
            raise SignCliError(f"Invalid tar.gz archive: {exc}") from exc

        missing = sorted(EXPECTED_MEMBERS - seen)
        if missing:
            raise SignCliError(f"Archive is missing expected members: {', '.join(missing)}")
        return st.st_size, archive_sha256, binary_size, binary_sha256
    finally:
        os.close(fd)


def _validate_payload(payload_obj, version: str, target: str, size: int, archive_sha: str, binary_size: int, binary_sha: str) -> None:
    expected_keys = {
        "type",
        "version",
        "target",
        "sha256",
        "binary_sha256",
        "size",
        "binary_size",
    }
    if not isinstance(payload_obj, dict) or set(payload_obj.keys()) != expected_keys:
        raise SignCliError("Payload JSON does not have the exact expected keys")
    if payload_obj["type"] != PAYLOAD_TYPE:
        raise SignCliError("Unexpected payload type")
    if payload_obj["version"] != version:
        raise SignCliError("Payload version mismatch")
    if payload_obj["target"] != target:
        raise SignCliError("Payload target mismatch")
    for field, expected_hex in (("sha256", archive_sha), ("binary_sha256", binary_sha)):
        value = payload_obj[field]
        if not isinstance(value, str) or HEX64_RE.fullmatch(value) is None or value != expected_hex:
            raise SignCliError(f"Payload {field} mismatch")
    for field, expected_int, upper in (
        ("size", size, MAX_ARCHIVE_BYTES),
        ("binary_size", binary_size, MAX_BINARY_BYTES),
    ):
        value = payload_obj[field]
        if type(value) is not int or value <= 0 or value > upper or value != expected_int:
            raise SignCliError(f"Payload {field} mismatch")


def _ensure_not_exists(output_path: Path) -> None:
    try:
        os.lstat(output_path)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise SignCliError(f"Cannot inspect output path: {exc.strerror}") from exc
    raise SignCliError(f"Refusing to overwrite existing output file: {output_path}")


def _write_no_clobber(output_path: Path, data: bytes) -> None:
    out_dir = output_path.parent
    tmp_path = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(out_dir),
            prefix=".zroship-sign-",
            suffix=".tmp",
        )
        tmp_path = Path(tmp_name)
        try:
            os.fchmod(fd, 0o644)
            view = memoryview(data)
            written = 0
            while written < len(data):
                count = os.write(fd, view[written:])
                if count <= 0:
                    raise OSError(errno.EIO, "short write")
                written += count
            os.fsync(fd)
        finally:
            os.close(fd)

        try:
            os.link(tmp_path, output_path)
        except FileExistsError as exc:
            raise SignCliError(
                f"Refusing to overwrite existing output file: {output_path}"
            ) from exc
        except OSError as exc:
            if exc.errno not in (errno.EOPNOTSUPP, errno.ENOTSUP, errno.ENOSYS, errno.EPERM):
                raise
            # Fallback for filesystems without hardlink support; still strictly no-clobber.
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            if hasattr(os, "O_CLOEXEC"):
                flags |= os.O_CLOEXEC
            try:
                out_fd = os.open(str(output_path), flags, 0o644)
            except FileExistsError as exist_exc:
                raise SignCliError(
                    f"Refusing to overwrite existing output file: {output_path}"
                ) from exist_exc
            try:
                view = memoryview(data)
                written = 0
                while written < len(data):
                    count = os.write(out_fd, view[written:])
                    if count <= 0:
                        raise OSError(errno.EIO, "short write")
                    written += count
                os.fsync(out_fd)
            except Exception:
                try:
                    os.unlink(output_path)
                except OSError:
                    pass
                raise
            finally:
                os.close(out_fd)

        # Best-effort directory fsync to persist the new directory entry.
        try:
            dir_fd = os.open(str(out_dir), os.O_RDONLY)
        except OSError:
            dir_fd = -1
        if dir_fd >= 0:
            try:
                os.fsync(dir_fd)
            except OSError:
                pass
            finally:
                os.close(dir_fd)
    except SignCliError:
        raise
    except OSError as exc:
        raise SignCliError(f"Failed to write output file: {exc.strerror}") from exc
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except FileNotFoundError:
                pass
            except OSError:
                pass


def _run_minisign(args) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=MINISIGN_TIMEOUT_SECS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise SignCliError("minisign timed out") from exc
    except OSError as exc:
        raise SignCliError(f"Failed to execute minisign: {exc.strerror}") from exc


def _sign_and_verify(
    minisign_bin: str,
    payload_bytes: bytes,
    secret_abs: str,
    pub_bytes: bytes,
    key_id: bytes,
    version: str,
    target: str,
    archive_size: int,
    archive_sha256: str,
    binary_size: int,
    binary_sha256: str,
) -> bytes:
    if len(payload_bytes) > MAX_MANIFEST_PAYLOAD_BYTES:
        raise SignCliError("Payload exceeds signed envelope limit")

    with tempfile.TemporaryDirectory(prefix="zroship-sign-cli-") as tmp_dir:
        tmp = Path(tmp_dir)
        payload_path = tmp / "manifest"
        sig_path = tmp / "manifest.minisig"
        payload_path.write_bytes(payload_bytes)
        os.chmod(payload_path, 0o600)

        sign_proc = _run_minisign([
            minisign_bin,
            "-S",
            "-W",
            "-s",
            secret_abs,
            "-m",
            str(payload_path),
            "-x",
            str(sig_path),
            "-t",
            TRUSTED_COMMENT,
        ])
        if sign_proc.returncode != 0:
            raise SignCliError(
                "Metadata signing failed; verify minisign and the unencrypted signing key"
            )
        if not sig_path.is_file() or sig_path.is_symlink():
            raise SignCliError("minisign did not produce a regular signature file")
        sig_bytes = sig_path.read_bytes()
        try:
            sig_text = sig_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SignCliError("Generated signature is not valid UTF-8") from exc
        _parse_and_validate_minisig(sig_text, key_id)

        envelope_obj = {
            "format": ENVELOPE_FORMAT,
            "payload": base64.b64encode(payload_bytes).decode("ascii"),
            "minisig": sig_text,
        }
        envelope_bytes = json.dumps(
            envelope_obj,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        if len(envelope_bytes) > MAX_ENVELOPE_BYTES:
            raise SignCliError("Signed envelope exceeds size limit")

        # Self-verify the serialized envelope bytes with the explicitly provided public key.
        parsed_env = json.loads(
            envelope_bytes.decode("utf-8"),
            object_pairs_hook=_strict_object_pairs_hook,
        )
        if not isinstance(parsed_env, dict) or set(parsed_env.keys()) != {"format", "payload", "minisig"}:
            raise SignCliError("Serialized envelope has unexpected fields")
        if parsed_env["format"] != ENVELOPE_FORMAT:
            raise SignCliError("Serialized envelope format mismatch")
        decoded_payload = _strict_base64_decode(parsed_env["payload"], "envelope payload")
        if decoded_payload != payload_bytes:
            raise SignCliError("Serialized envelope payload mismatch")
        if decoded_payload.startswith(b"\xef\xbb\xbf"):
            raise SignCliError("Payload must not contain a UTF-8 BOM")
        parsed_payload = json.loads(
            decoded_payload.decode("utf-8"),
            object_pairs_hook=_strict_object_pairs_hook,
        )
        _validate_payload(
            parsed_payload,
            version=version,
            target=target,
            size=archive_size,
            archive_sha=archive_sha256,
            binary_size=binary_size,
            binary_sha=binary_sha256,
        )
        _parse_and_validate_minisig(parsed_env["minisig"], key_id)

        verify_payload_path = tmp / "verify.manifest"
        verify_sig_path = tmp / "verify.minisig"
        verify_pub_path = tmp / "verify.pub"
        verify_payload_path.write_bytes(decoded_payload)
        verify_sig_path.write_bytes(parsed_env["minisig"].encode("utf-8"))
        verify_pub_path.write_bytes(pub_bytes)
        for p in (verify_payload_path, verify_sig_path, verify_pub_path):
            os.chmod(p, 0o600)

        verify_proc = _run_minisign([
            minisign_bin,
            "-V",
            "-H",
            "-Q",
            "-p",
            str(verify_pub_path),
            "-m",
            str(verify_payload_path),
            "-x",
            str(verify_sig_path),
        ])
        if verify_proc.returncode != 0:
            raise SignCliError(
                "Signature verification failed against the provided public key"
            )
        if verify_proc.stdout != f"{TRUSTED_COMMENT}\n":
            raise SignCliError("Verified signature trusted comment mismatch")

        return envelope_bytes


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Sign zroship CLI self-update archive metadata.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", required=True, help="Strict three-part stable version (e.g. 0.2.0)")
    parser.add_argument("--archive", required=True, help="Path to zroship-<target>.tar.gz")
    parser.add_argument("--key", required=True, help="Path to unencrypted minisign secret key")
    parser.add_argument("--pub", required=True, help="Path to minisign public key")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        version = _validate_version(args.version)
        _validate_path_arg(args.archive, "archive")
        archive_abs = Path(os.path.abspath(args.archive))
        target = EXPECTED_TARGETS.get(archive_abs.name)
        if target is None:
            expected_names = ", ".join(sorted(EXPECTED_TARGETS))
            raise SignCliError(
                f"Unexpected archive filename {archive_abs.name!r}; expected one of: {expected_names}"
            )
        out_dir = archive_abs.parent
        try:
            out_dir_stat = os.stat(out_dir)
        except OSError as exc:
            raise SignCliError(f"Cannot inspect archive directory: {exc.strerror}") from exc
        if not stat.S_ISDIR(out_dir_stat.st_mode):
            raise SignCliError("Archive parent path is not a directory")

        output_path = out_dir / f"{archive_abs.name}.signed.json"
        _ensure_not_exists(output_path)

        secret_abs = _validate_secret_key(args.key, out_dir)
        pub_bytes, key_id = _load_public_key(args.pub)

        minisign_bin = shutil.which("minisign")
        if minisign_bin is None:
            raise SignCliError("minisign is required on PATH")

        archive_size, archive_sha256, binary_size, binary_sha256 = _inspect_archive(str(archive_abs))
        payload_obj = {
            "type": PAYLOAD_TYPE,
            "version": version,
            "target": target,
            "sha256": archive_sha256,
            "binary_sha256": binary_sha256,
            "size": archive_size,
            "binary_size": binary_size,
        }
        payload_bytes = json.dumps(
            payload_obj,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")

        envelope_bytes = _sign_and_verify(
            minisign_bin=minisign_bin,
            payload_bytes=payload_bytes,
            secret_abs=secret_abs,
            pub_bytes=pub_bytes,
            key_id=key_id,
            version=version,
            target=target,
            archive_size=archive_size,
            archive_sha256=archive_sha256,
            binary_size=binary_size,
            binary_sha256=binary_sha256,
        )
        _write_no_clobber(output_path, envelope_bytes)
        print(f"Verified and wrote {output_path}")
        return 0
    except SignCliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
