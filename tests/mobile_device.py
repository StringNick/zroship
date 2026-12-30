"""Fake-tool tests for mobile doctor platforms and zroship run ios|android."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


SECRET_SENTINEL = "SUPER_SECRET_SENTINEL_9f8e7d"


def write_fake(path: Path, body: str, executable: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(0o755 if executable else 0o644)
    return path


def run_cli(cli: Path, args: list[str], cwd: Path, env: dict[str, str], code: int = 0) -> subprocess.CompletedProcess[str]:
    result = subprocess.run([cli, *args], cwd=cwd, env=env, capture_output=True, timeout=15, text=True)
    assert result.returncode == code, (args, result.returncode, result.stdout, result.stderr)
    assert SECRET_SENTINEL not in result.stdout and SECRET_SENTINEL not in result.stderr
    return result


def test_doctor_platforms(cli: Path, root: Path) -> None:
    empty_bin = root / "empty-bin"
    empty_bin.mkdir()
    ios_bin = root / "ios-bin"
    ios_bin.mkdir()
    executed = root / "executed"

    for name in ("xcrun", "codesign", "ditto", "plutil", "security", "xcodebuild"):
        executable = name in ("xcrun", "codesign", "ditto")
        write_fake(ios_bin / name, f"#!/bin/sh\necho {name} >> '{executed}'\nexit 1\n", executable=executable)

    secrets = {
        "API_TOKEN": SECRET_SENTINEL,
        "KEYSTORE_PASSWORD": SECRET_SENTINEL,
        "APPLE_P8": SECRET_SENTINEL,
    }
    ios_report = json.loads(run_cli(cli, ["doctor", "ios", "--json"], root, {"PATH": str(ios_bin), **secrets}).stdout)
    assert ios_report["platform"] == "ios"
    ios_tools = {t["name"]: t for t in ios_report["tools"]}
    for name in ("xcrun", "codesign", "ditto"):
        assert ios_tools[name]["available"] and Path(ios_tools[name]["path"]) == ios_bin / name
    for name in ("plutil", "security", "xcodebuild"):
        assert not ios_tools[name]["available"] and ios_tools[name]["path"] == ""
    assert "xcrun:" in run_cli(cli, ["doctor", "ios"], root, {"PATH": str(ios_bin), **secrets}).stdout
    assert "not found" in run_cli(cli, ["doctor", "ios"], root, {"PATH": str(empty_bin), **secrets}).stdout

    sdk = root / "android-sdk"
    sdk_root = root / "android-sdk-root"
    jdk = root / "jdk"
    path_bin = root / "android-path"
    path_bin.mkdir()

    write_fake(sdk / "platform-tools" / "adb", f"#!/bin/sh\necho adb >> '{executed}'\nexit 1\n")
    write_fake(sdk / "build-tools" / "9.0.0" / "apksigner", f"#!/bin/sh\necho old >> '{executed}'\nexit 1\n")
    write_fake(sdk / "build-tools" / "35.0.0" / "zipalign", f"#!/bin/sh\necho zipalign >> '{executed}'\nexit 1\n")
    write_fake(sdk / "build-tools" / "34.0.1" / "apksigner", f"#!/bin/sh\necho apksigner >> '{executed}'\nexit 1\n")
    write_fake(sdk / "build-tools" / "35.0.0" / "aapt2", f"#!/bin/sh\necho aapt2 >> '{executed}'\nexit 1\n", executable=False)
    write_fake(jdk / "bin" / "java", f"#!/bin/sh\necho java >> '{executed}'\nexit 1\n")
    write_fake(jdk / "bin" / "keytool", f"#!/bin/sh\necho keytool >> '{executed}'\nexit 1\n", executable=False)
    write_fake(path_bin / "bundletool", f"#!/bin/sh\necho bundletool >> '{executed}'\nexit 1\n")

    android_env = {
        "PATH": str(path_bin),
        "ANDROID_HOME": str(sdk),
        "ANDROID_SDK_ROOT": str(sdk_root),
        "JAVA_HOME": str(jdk),
        **secrets,
    }
    android_report = json.loads(run_cli(cli, ["doctor", "android", "--json"], root, android_env).stdout)
    assert android_report["platform"] == "android"
    assert android_report["android_sdk_env"] == "ANDROID_HOME"
    assert Path(android_report["android_sdk"]) == sdk
    assert Path(android_report["build_tools"]) == sdk / "build-tools" / "35.0.0"
    assert Path(android_report["java_home"]) == jdk
    atools = {t["name"]: t for t in android_report["tools"]}
    assert atools["adb"]["available"] and Path(atools["adb"]["path"]) == sdk / "platform-tools" / "adb"
    assert atools["zipalign"]["available"] and Path(atools["zipalign"]["path"]) == sdk / "build-tools" / "35.0.0" / "zipalign"
    assert atools["apksigner"]["available"] and Path(atools["apksigner"]["path"]) == sdk / "build-tools" / "34.0.1" / "apksigner"
    assert not atools["aapt2"]["available"]
    assert atools["bundletool"]["available"] and Path(atools["bundletool"]["path"]) == path_bin / "bundletool"
    assert atools["java"]["available"] and Path(atools["java"]["path"]) == jdk / "bin" / "java"
    assert not atools["keytool"]["available"]
    assert not atools["jarsigner"]["available"]

    # ANDROID_SDK_ROOT fallback, and bogus/secret env values are never echoed.
    write_fake(sdk_root / "platform-tools" / "adb", f"#!/bin/sh\necho root-adb >> '{executed}'\nexit 1\n")
    fallback_env = {
        "PATH": str(empty_bin),
        "ANDROID_HOME": SECRET_SENTINEL,
        "ANDROID_SDK_ROOT": str(sdk_root),
        "JAVA_HOME": SECRET_SENTINEL,
        **secrets,
    }
    fallback = json.loads(run_cli(cli, ["doctor", "android", "--json"], root, fallback_env).stdout)
    assert fallback["android_sdk_env"] == "ANDROID_SDK_ROOT"
    assert Path(fallback["android_sdk"]) == sdk_root
    assert fallback["java_home"] == ""
    fb_tools = {t["name"]: t for t in fallback["tools"]}
    assert fb_tools["adb"]["available"] and Path(fb_tools["adb"]["path"]) == sdk_root / "platform-tools" / "adb"

    # Relative SDK dir must be ignored.
    rel = json.loads(run_cli(cli, ["doctor", "android", "--json"], root, {"PATH": str(empty_bin), "ANDROID_HOME": "android-sdk"}).stdout)
    assert rel["android_sdk"] == "" and rel["android_sdk_env"] == ""

    assert "ios|android" in run_cli(cli, ["doctor", "--help"], root, {"PATH": str(empty_bin)}).stdout
    run_cli(cli, ["doctor", "windows"], root, {"PATH": str(empty_bin)}, code=2)
    run_cli(cli, ["doctor", "ios", "--bogus"], root, {"PATH": str(empty_bin)}, code=2)
    assert not executed.exists()
    print("ok: doctor ios and android platform checks, SDK precedence, permissions, secret redaction, and no execution")


def test_run_commands(cli: Path, root: Path) -> None:
    app = root / "Demo.app"
    app.mkdir()
    apk = root / "Demo.apk"
    apk.write_bytes(b"fake-apk")
    bin_dir = root / "run-bin"
    log = root / "run.log"
    xcrun = write_fake(
        bin_dir / "xcrun",
        f"""#!/bin/sh
printf 'xcrun:%s\\n' "$*" >> '{log}'
case "$1 $2 $3" in
  "simctl install "*) exit 0 ;;
  "simctl launch "*) printf '%s: 5151\\n' "$4" ;;
  "devicectl device install") printf 'App installed:\\n• bundleID: com.example.demo\\n' ;;
  "devicectl device process") printf 'Launched application with %s bundle identifier.\\n' "$7" ;;
  *) exit 9 ;;
esac
""",
    )
    adb = write_fake(
        bin_dir / "adb",
        f"""#!/bin/sh
printf 'adb:%s\\n' "$*" >> '{log}'
case "$*" in
  *"install -r"*) printf 'Performing Streamed Install\\nSuccess\\n' ;;
  *"shell am start -W -n"*) printf 'Starting: Intent {{ cmp=com.example.demo/.MainActivity }}\\nStatus: ok\\nComplete\\n' ;;
  *) exit 9 ;;
esac
""",
    )
    env = {"PATH": str(bin_dir)}
    phone_id = "00008120-001234567890001E"
    run_cli(cli, ["run", "ios", "--file", str(app), "--package", "com.example.demo", "--simulator"], root, env)
    run_cli(cli, ["run", "ios", "--file", str(app), "--package", "com.example.demo", "--simulator", "--device", "SIM-1234"], root, env)
    run_cli(cli, ["run", "ios", "--file", str(app), "--package", "com.example.demo", "--device", phone_id], root, env)
    run_cli(cli, ["run", "android", "--file", str(apk), "--package", "com.example.demo", "--activity", ".MainActivity"], root, env)
    run_cli(cli, ["run", "android", "--file", str(apk), "--package", "com.example.demo", "--activity", ".MainActivity", "--device", "emulator-5554"], root, env)

    lines = log.read_text().splitlines()
    assert lines == [
        f"xcrun:simctl install booted {app}",
        "xcrun:simctl launch booted com.example.demo",
        f"xcrun:simctl install SIM-1234 {app}",
        "xcrun:simctl launch SIM-1234 com.example.demo",
        f"xcrun:devicectl device install app --device {phone_id} {app}",
        f"xcrun:devicectl device process launch --device {phone_id} com.example.demo",
        f"adb:install -r {apk}",
        "adb:shell am start -W -n com.example.demo/.MainActivity",
        f"adb:-s emulator-5554 install -r {apk}",
        "adb:-s emulator-5554 shell am start -W -n com.example.demo/.MainActivity",
    ], lines

    # Exit 0 without confirmation must fail.
    write_fake(xcrun, "#!/bin/sh\nexit 0\n")
    write_fake(adb, "#!/bin/sh\nprintf 'Failure [INSTALL_FAILED_ABORTED]\\n'\nexit 0\n")
    assert run_cli(cli, ["run", "ios", "--file", str(app), "--package", "com.example.demo", "--simulator"], root, env, code=1)
    assert run_cli(cli, ["run", "android", "--file", str(apk), "--package", "com.example.demo", "--activity", ".MainActivity"], root, env, code=1)
    # Invalid IDs and injection attempts must fail before invoking tools.
    run_cli(cli, ["run", "android", "--file", str(apk), "--package", "com.example.demo;id", "--activity", ".MainActivity"], root, env, code=1)
    run_cli(cli, ["run", "android", "--file", str(apk), "--package", "com.example.demo", "--activity", ".Main;id"], root, env, code=1)
    run_cli(cli, ["run", "ios", "--file", str(app), "--package", "com.example.demo", "--device", "-bad"], root, env, code=1)
    print("ok: zroship run ios and android fake-tool flows and failure checks")


def main() -> None:
    args = sys.argv[1:]
    if len(args) != 1:
        sys.exit("usage: mobile_device.py <zroship>")
    cli = Path(args[0]).resolve()
    with tempfile.TemporaryDirectory(prefix="ship-mobile-device-") as tmp:
        root = Path(tmp)
        test_doctor_platforms(cli, root)
        test_run_commands(cli, root)


if __name__ == "__main__":
    main()
