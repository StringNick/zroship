"""Smoke-test standalone Android APK and AAB packaging through the zroship CLI."""
from pathlib import Path
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile


STORE_PASS_ENV = "ZROSHIP_STORE_PASSWORD"
KEY_PASS_ENV = "ZROSHIP_KEY_PASSWORD"
KEYSTORE_ENV = "ZROSHIP_KEYSTORE"
KEY_ALIAS_ENV = "ZROSHIP_KEY_ALIAS"
PAGE_16K = 16384


def parse_version_parts(name: str):
    rest = name.removeprefix("android-")
    if not rest:
        return None
    parts = []
    for seg in rest.split("."):
        if not seg.isdigit():
            return None
        parts.append(int(seg))
    return tuple(parts)


def newest_version(directory: Path) -> Path:
    best = None
    best_parts = ()
    for entry in directory.iterdir():
        parts = parse_version_parts(entry.name)
        if parts is None:
            continue
        padded_len = max(len(parts), len(best_parts))
        p_cmp = parts + (0,) * (padded_len - len(parts))
        b_cmp = best_parts + (0,) * (padded_len - len(best_parts))
        if best is None or p_cmp > b_cmp:
            best = entry
            best_parts = parts
    if best is None:
        raise RuntimeError(f"no stable version directory found under {directory}")
    return best


def find_tools():
    sdk_raw = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
    if not sdk_raw:
        return None
    sdk = Path(sdk_raw)
    if not (sdk / "build-tools").is_dir() or not (sdk / "platforms").is_dir():
        return None
    tools_dir = newest_version(sdk / "build-tools")
    platform_dir = newest_version(sdk / "platforms")
    java_home = os.environ.get("JAVA_HOME", "")
    java = str(Path(java_home) / "bin" / "java") if java_home else (shutil.which("java") or "")
    javac = str(Path(java_home) / "bin" / "javac") if java_home else (shutil.which("javac") or "")
    jarsigner = str(Path(java_home) / "bin" / "jarsigner") if java_home else (shutil.which("jarsigner") or "")
    keytool = str(Path(java_home) / "bin" / "keytool") if java_home else (shutil.which("keytool") or "")
    aapt2 = tools_dir / "aapt2"
    zipalign = tools_dir / "zipalign"
    apksigner_jar = tools_dir / "lib" / "apksigner.jar"
    d8_jar = tools_dir / "lib" / "d8.jar"
    android_jar = platform_dir / "android.jar"
    if not all(p.is_file() for p in (aapt2, zipalign, apksigner_jar, d8_jar, android_jar)):
        return None
    if not all(java and Path(java).exists() for java in (java, javac, jarsigner, keytool)):
        return None
    return {
        "aapt2": str(aapt2),
        "zipalign": str(zipalign),
        "apksigner_jar": str(apksigner_jar),
        "d8_jar": str(d8_jar),
        "android_jar": str(android_jar),
        "java": java,
        "javac": javac,
        "jarsigner": jarsigner,
        "keytool": keytool,
    }


def zip_entry_data_offset(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> int:
    with open(zf.filename, "rb") as fh:
        fh.seek(info.header_offset)
        header = fh.read(30)
        sig, _, _, _, _, _, _, _, _, fname_len, extra_len = struct.unpack("<IHHHHHIIIHH", header)
        assert sig == 0x04034B50, f"bad local zip header signature for {info.filename}"
        return info.header_offset + 30 + fname_len + extra_len


def assert_lib_16k_aligned(apk_path: Path, zipalign: str, lib_entry: str):
    proc = subprocess.run(
        [zipalign, "-c", "-P", "16", "-v", "4", str(apk_path)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert re.search(rf"{re.escape(lib_entry)}\s+\(OK\)", proc.stdout), proc.stdout
    with zipfile.ZipFile(apk_path) as zf:
        info = zf.getinfo(lib_entry)
        assert info.compress_type == zipfile.ZIP_STORED, f"{lib_entry} must be stored uncompressed"
        offset = zip_entry_data_offset(zf, info)
        assert offset % PAGE_16K == 0, f"{lib_entry} offset {offset} is not 16K aligned"


def write_manifest(path: Path, debuggable: str = "", test_only: str = "", use_res: bool = True):
    label = "@string/app_name" if use_res else "Demo"
    dbg = f' android:debuggable="{debuggable}"' if debuggable else ""
    tst = f' android:testOnly="{test_only}"' if test_only else ""
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
        'package="com.example.demo" android:versionCode="1" android:versionName="1.0.0">\n'
        '  <uses-sdk android:minSdkVersion="24" android:targetSdkVersion="36" />\n'
        f'  <application android:label="{label}"{dbg}{tst} />\n'
        '</manifest>\n'
    )


def main() -> int:
    cli = Path(sys.argv[1]).resolve()
    tools = find_tools()
    if tools is None:
        print("skip: ANDROID_HOME/ANDROID_SDK_ROOT or JDK tools unavailable")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "java").mkdir()
        (root / "classes").mkdir()
        (root / "dex").mkdir()
        (root / "res" / "values").mkdir(parents=True)
        (root / "res" / "raw").mkdir(parents=True)
        (root / "libs" / "arm64-v8a").mkdir(parents=True)
        (root / "assets").mkdir()
        (root / "dist").mkdir()

        java_src = root / "java" / "Hello.java"
        java_src.write_text(
            "package com.example.demo;\n"
            "public final class Hello { public static int value() { return 42; } }\n"
        )
        subprocess.run(
            [tools["javac"], "--release", "11", "-d", str(root / "classes"), str(java_src)],
            check=True,
            timeout=30,
        )
        subprocess.run(
            [
                tools["java"], "-cp", tools["d8_jar"], "com.android.tools.r8.D8",
                "--release", "--min-api", "24",
                "--lib", tools["android_jar"],
                "--output", str(root / "dex"),
                str(root / "classes" / "com" / "example" / "demo" / "Hello.class"),
            ],
            check=True,
            timeout=30,
        )

        (root / "res" / "values" / "strings.xml").write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<resources><string name="app_name">Demo</string></resources>\n'
        )
        (root / "res" / "raw" / "note.txt").write_bytes(b"resource-note")
        (root / "libs" / "arm64-v8a" / "libapp.so").write_bytes(b"native-lib-payload")
        (root / "assets" / "hello.txt").write_bytes(b"asset-payload")

        write_manifest(root / "AndroidManifest.xml", debuggable="false", test_only="false", use_res=True)
        write_manifest(root / "AndroidManifest-dbg.xml", debuggable="true", use_res=True)
        write_manifest(root / "AndroidManifest-test.xml", test_only="true", use_res=True)
        write_manifest(root / "AndroidManifest-min.xml", use_res=False)

        cfg = {
            "manifest": "AndroidManifest.xml",
            "dex": "dex/classes.dex",
            "resources": "res",
            "libraries": "libs",
            "assets": "assets",
        }
        (root / "android.json").write_text(json.dumps(cfg))
        (root / "android-min.json").write_text(json.dumps({
            "manifest": "AndroidManifest-min.xml",
            "dex": "dex/classes.dex",
        }))

        store_pass = "ephem-store-pass-42"
        key_pass = "ephem-key-pass-84"
        keystore = root / "release.jks"
        key_env = dict(os.environ, **{STORE_PASS_ENV: store_pass, KEY_PASS_ENV: key_pass})
        subprocess.run(
            [
                tools["keytool"], "-genkeypair",
                "-keystore", str(keystore),
                "-storetype", "JKS",
                "-storepass:env", STORE_PASS_ENV,
                "-keypass:env", KEY_PASS_ENV,
                "-alias", "ephemkey",
                "-dname", "CN=Ephemeral Test,O=Zroship,C=US",
                "-keyalg", "RSA",
                "-keysize", "2048",
                "-validity", "1",
            ],
            check=True,
            env=key_env,
            capture_output=True,
            timeout=30,
        )
        rel_env = dict(
            os.environ,
            **{
                KEYSTORE_ENV: keystore.name,
                KEY_ALIAS_ENV: "ephemkey",
                STORE_PASS_ENV: store_pass,
                KEY_PASS_ENV: key_pass,
            },
        )
        clean_env = {
            k: v for k, v in os.environ.items()
            if k not in (KEYSTORE_ENV, KEY_ALIAS_ENV, STORE_PASS_ENV, KEY_PASS_ENV)
        }

        probe = subprocess.run(
            [str(cli), "pack", "android", "--config", "android.json", "--format", "apk", "--out", "dist/release.apk"],
            cwd=root,
            env=rel_env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert probe.returncode == 0, probe

        rel_apk = root / "dist" / "release.apk"
        assert_lib_16k_aligned(rel_apk, tools["zipalign"], "lib/arm64-v8a/libapp.so")
        subprocess.run(
            [tools["java"], "-jar", tools["apksigner_jar"], "verify", str(rel_apk)],
            check=True,
            env=clean_env,
            timeout=30,
        )
        with zipfile.ZipFile(rel_apk) as zf:
            assert zf.getinfo("assets/hello.txt").compress_type == zipfile.ZIP_STORED
            assert zf.read("assets/hello.txt") == b"asset-payload"
            assert zf.read("lib/arm64-v8a/libapp.so") == b"native-lib-payload"
            assert "classes.dex" in zf.namelist()
            assert "res/raw/note.txt" in zf.namelist()

        # No-clobber check.
        orig_apk = rel_apk.read_bytes()
        clobber = subprocess.run(
            [str(cli), "pack", "android", "--config", "android.json", "--format", "apk", "--out", "dist/release.apk"],
            cwd=root,
            env=rel_env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert clobber.returncode != 0 and rel_apk.read_bytes() == orig_apk

        # Minimal config with optional fields omitted.
        subprocess.run(
            [str(cli), "pack", "android", "--config", "android-min.json", "--format", "apk", "--out", "dist/min.apk"],
            cwd=root,
            env=rel_env,
            check=True,
            timeout=60,
        )
        subprocess.run(
            [tools["java"], "-jar", tools["apksigner_jar"], "verify", str(root / "dist" / "min.apk")],
            check=True,
            env=clean_env,
            timeout=30,
        )

        # Reject missing signing env.
        missing = subprocess.run(
            [str(cli), "pack", "android", "--config", "android.json", "--format", "apk", "--out", "dist/missing.apk"],
            cwd=root,
            env=clean_env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert missing.returncode != 0 and not (root / "dist" / "missing.apk").exists()

        # Reject invalid DEX payload without creating output.
        (root / "fake.dex").write_bytes(b"not-a-dex-file")
        (root / "bad-dex.json").write_text(json.dumps(dict(cfg, dex="fake.dex")))
        bad_dex = subprocess.run(
            [str(cli), "pack", "android", "--config", "bad-dex.json", "--format", "apk", "--out", "dist/bad-dex.apk"],
            cwd=root,
            env=rel_env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert bad_dex.returncode != 0 and not (root / "dist" / "bad-dex.apk").exists(), bad_dex

        # Reject debuggable and testOnly release manifests without leaking secrets.
        for name, manifest_file in (("dbg", "AndroidManifest-dbg.xml"), ("test", "AndroidManifest-test.xml")):
            (root / f"bad-{name}.json").write_text(json.dumps(dict(cfg, manifest=manifest_file)))
            bad = subprocess.run(
                [str(cli), "pack", "android", "--config", f"bad-{name}.json", "--format", "apk", "--out", f"dist/bad-{name}.apk"],
                cwd=root,
                env=rel_env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert bad.returncode != 0 and not (root / "dist" / f"bad-{name}.apk").exists(), bad
            assert store_pass not in bad.stdout + bad.stderr
            assert key_pass not in bad.stdout + bad.stderr

        # Never touch a developer's debug key, including on a build host.
        debug_ks = root / '.android' / 'debug.keystore'
        debug_ks.parent.mkdir()
        subprocess.run([tools['keytool'], '-genkeypair', '-keystore', str(debug_ks),
                        '-storepass', 'android', '-keypass', 'android', '-alias', 'androiddebugkey',
                        '-keyalg', 'RSA', '-dname', 'CN=Debug Fixture', '-validity', '1'],
                       env=clean_env, timeout=30, capture_output=True, check=True)
        (root / "dbg.json").write_text(json.dumps(dict(cfg, manifest="AndroidManifest-dbg.xml")))
        subprocess.run(
            [str(cli), "pack", "android", "--config", "dbg.json", "--format", "apk", "--out", "dist/debug.apk", "--debug"],
            cwd=root,
            env=dict(clean_env, HOME=str(root)),
            check=True,
            timeout=60,
        )
        assert_lib_16k_aligned(root / "dist" / "debug.apk", tools["zipalign"], "lib/arm64-v8a/libapp.so")
        with zipfile.ZipFile(root / "dist" / "debug.apk") as zf:
            assert zf.getinfo("assets/hello.txt").compress_type == zipfile.ZIP_STORED
        subprocess.run(
            [tools["java"], "-jar", tools["apksigner_jar"], "verify", str(root / "dist" / "debug.apk")],
            check=True,
            env=clean_env,
            timeout=30,
        )
        print("ok: debug and release APK packaging verified with 16K alignment")

        # A file directly under lib/ has no ABI. Reject it before publishing.
        bad_libs = root / 'flat_libs'
        bad_libs.mkdir()
        (bad_libs / 'libapp.so').write_bytes(b'no ABI directory')
        (root / 'flat.json').write_text(json.dumps(dict(cfg, libraries='flat_libs')))
        bad = subprocess.run([str(cli), 'pack', 'android', '--config', 'flat.json', '--format', 'apk',
                              '--out', 'dist/flat.apk'], cwd=root, env=rel_env, capture_output=True, timeout=60)
        assert bad.returncode == 1 and not (root / 'dist/flat.apk').exists(), bad

        # Reject debug AAB.
        dbg_aab = subprocess.run(
            [str(cli), "pack", "android", "--config", "android.json", "--format", "aab", "--out", "dist/debug.aab", "--debug"],
            cwd=root,
            env=clean_env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert dbg_aab.returncode != 0 and not (root / "dist" / "debug.aab").exists()

        if not shutil.which("bundletool"):
            print("skip: bundletool unavailable on PATH")
            return 0

        rel_aab = root / "dist" / "release.aab"
        subprocess.run(
            [str(cli), "pack", "android", "--config", "android.json", "--format", "aab", "--out", "dist/release.aab"],
            cwd=root,
            env=rel_env,
            check=True,
            timeout=90,
        )
        verify = subprocess.run(
            [tools["jarsigner"], "-J-Duser.language=en", "-verify", str(rel_aab)],
            check=True,
            env=clean_env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        verify_lower = verify.stdout.lower()
        assert "jar verified." in verify_lower and "jar is unsigned" not in verify_lower, verify.stdout
        subprocess.run(["bundletool", "validate", f"--bundle={rel_aab}"], check=True, env=clean_env, capture_output=True, timeout=60)
        dump = subprocess.run(
            ["bundletool", "dump", "config", f"--bundle={rel_aab}"],
            check=True,
            env=clean_env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        bundle_cfg = json.loads(dump.stdout)
        uncompress = bundle_cfg["optimizations"]["uncompressNativeLibraries"]
        assert uncompress["enabled"] is True, dump.stdout
        assert uncompress["alignment"] == "PAGE_ALIGNMENT_16K", dump.stdout
        assert "assets/**" in bundle_cfg["compression"]["uncompressedGlob"], dump.stdout
        with zipfile.ZipFile(rel_aab) as zf:
            assert zf.read("base/lib/arm64-v8a/libapp.so") == b"native-lib-payload"
            assert zf.read("base/assets/hello.txt") == b"asset-payload"
            assert "base/dex/classes.dex" in zf.namelist()
            assert "base/manifest/AndroidManifest.xml" in zf.namelist()
            assert "base/resources.pb" in zf.namelist()
            assert "base/res/raw/note.txt" in zf.namelist()

        store_pw_file = root / "store.pw"
        key_pw_file = root / "key.pw"
        store_pw_file.write_text(store_pass)
        key_pw_file.write_text(key_pass)
        os.chmod(store_pw_file, 0o600)
        os.chmod(key_pw_file, 0o600)
        apks_out = root / "dist" / "universal.apks"
        subprocess.run(
            [
                "bundletool", "build-apks",
                f"--bundle={rel_aab}",
                f"--output={apks_out}",
                "--mode=universal",
                f"--aapt2={tools['aapt2']}",
                f"--ks={keystore}",
                f"--ks-pass=file:{store_pw_file}",
                "--ks-key-alias=ephemkey",
                f"--key-pass=file:{key_pw_file}",
            ],
            check=True,
            env=clean_env,
            timeout=90,
        )
        universal_apk = root / "dist" / "universal.apk"
        with zipfile.ZipFile(apks_out) as zf:
            universal_apk.write_bytes(zf.read("universal.apk"))
        assert_lib_16k_aligned(universal_apk, tools["zipalign"], "lib/arm64-v8a/libapp.so")
        with zipfile.ZipFile(universal_apk) as zf:
            assert zf.getinfo("assets/hello.txt").compress_type == zipfile.ZIP_STORED

        bad_aab = subprocess.run(
            [str(cli), "pack", "android", "--config", "bad-dbg.json", "--format", "aab", "--out", "dist/bad.aab"],
            cwd=root,
            env=rel_env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert bad_aab.returncode != 0 and not (root / "dist" / "bad.aab").exists()
        assert store_pass not in bad_aab.stdout + bad_aab.stderr
        assert key_pass not in bad_aab.stdout + bad_aab.stderr

        orig_aab = rel_aab.read_bytes()
        aab_clobber = subprocess.run(
            [str(cli), "pack", "android", "--config", "android.json", "--format", "aab", "--out", "dist/release.aab"],
            cwd=root,
            env=rel_env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert aab_clobber.returncode != 0 and rel_aab.read_bytes() == orig_aab
        # The base module must also work without optional resource, asset or library directories.
        subprocess.run(
            [str(cli), "pack", "android", "--config", "android-min.json", "--format", "aab", "--out", "dist/min.aab"],
            cwd=root, env=rel_env, check=True, timeout=90,
        )
        with zipfile.ZipFile(root / "dist/min.aab") as zf:
            assert zf.read("base/dex/classes.dex") == (root / cfg["dex"]).read_bytes()
        print("ok: release AAB built, signed, validated, and universal APK 16K alignment verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
