"""Integration tests for mobile store release uploads using fake xcrun and curl."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import zipfile


FAKE_ASC_KEY = "FAKEASCKEY99"
FAKE_ASC_ISSUER = "11111111-2222-3333-4444-555555555555"
FAKE_PLAY_TOKEN = "ya29.FAKE_PLAY_TOKEN_DO_NOT_LEAK_7788"
FAKE_P8_BODY = "-----BEGIN PRIVATE KEY-----\nFAKE_P8_SECRET_MATERIAL\n-----END PRIVATE KEY-----\n"


FAKE_XCRUN = r"""#!/usr/bin/env python3
import json, os, sys

log_path = os.environ["FAKE_LOG"]
scenario = os.environ.get("FAKE_SCENARIO", "ok")
args = sys.argv[1:]
with open(log_path, "a", encoding="utf-8") as f:
    f.write(json.dumps({"tool": "xcrun", "args": args}) + "\n")

if "REPLACE_SOURCE" in os.environ:
    src = os.environ["REPLACE_SOURCE"]
    if "--validate-app" in args:
        with open(src, "wb") as f:
            f.write(b"changed between validation and upload")
    else:
        with open(args[args.index("-f") + 1], "rb") as f:
            assert f.read(4) == b"PK\x03\x04"

if scenario == "validate_fail":
    print("rejected by validation")
    sys.stderr.write(
        f"validation failed key={os.environ.get('ASC_KEY_ID','')} "
        f"issuer={os.environ.get('ASC_ISSUER_ID','')} "
        f"p8={os.environ.get('FAKE_P8_PATH','')}\n"
    )
    sys.exit(1)

if scenario == "upload_fail" and "--upload-app" in args:
    sys.stderr.write(
        f"upload failed key={os.environ.get('ASC_KEY_ID','')} "
        f"issuer={os.environ.get('ASC_ISSUER_ID','')} "
        f"p8={os.environ.get('FAKE_P8_PATH','')}\n"
    )
    sys.exit(1)

sys.stdout.write("No errors.\n")
sys.exit(0)
"""


FAKE_CURL = r"""#!/usr/bin/env python3
import json, os, sys

log_path = os.environ["FAKE_LOG"]
scenario = os.environ.get("FAKE_SCENARIO", "ok")
token = os.environ.get("FAKE_TOKEN_ECHO", "")
args = sys.argv[1:]
stdin_data = sys.stdin.read() if "--config" in args and args[args.index("--config") + 1] == "-" else ""

def parse_cfg_line(line):
    k, v = line.split("=", 1)
    v = v.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        v = v[1:-1].replace('\\"', '"').replace('\\\\', '\\')
    return k.strip(), v

cfg = {"url": "", "headers": []}
for line in stdin_data.splitlines():
    line = line.strip()
    if not line or "=" not in line:
        continue
    k, v = parse_cfg_line(line)
    if k == "url":
        cfg["url"] = v
    elif k == "header":
        cfg["headers"].append(v)

call_num = 1
if os.path.exists(log_path):
    with open(log_path, "r", encoding="utf-8") as f:
        call_num = sum(1 for _ in f) + 1

method = args[args.index("--request") + 1] if "--request" in args else ""
data_arg = args[args.index("--data-binary") + 1] if "--data-binary" in args else ""
data_exists = None
if "--upload-file" in args:
    data_exists = os.path.isfile(args[args.index("--upload-file") + 1])

record = {
    "tool": "curl",
    "call": call_num,
    "args": args,
    "url": cfg["url"],
    "headers": cfg["headers"],
    "method": method,
    "data_arg": data_arg,
    "data_exists": data_exists,
}
with open(log_path, "a", encoding="utf-8") as f:
    f.write(json.dumps(record) + "\n")

def respond(body, status, exit_code=0, stderr=""):
    if stderr:
        sys.stderr.write(stderr)
    sys.stdout.write(f"{body}\n{status:03d}")
    sys.exit(exit_code)

if scenario == "insert_401" and call_num == 1:
    respond(json.dumps({"error": {"message": f"bad token {token}"}}), 401, 0, f"stderr {token}")
if scenario == "insert_bad_edit_id" and call_num == 1:
    respond(json.dumps({"id": "123/../../evil"}), 200)
if scenario == "upload_409" and call_num == 2:
    respond(json.dumps({"error": {"message": f"conflict {token}"}}), 409)
if scenario == "upload_bad_vc_str" and call_num == 2:
    respond(json.dumps({"versionCode": "42"}), 200)
if scenario == "upload_bad_vc_zero" and call_num == 2:
    respond(json.dumps({"versionCode": 0}), 200)
if scenario == "track_400" and call_num == 3:
    respond(json.dumps({"error": {"message": "invalid track"}}), 400)
if scenario == "wrong_release" and call_num == 3:
    respond(json.dumps({"track": "internal", "releases": [{"status": "completed", "versionCodes": ["41"]}]}), 200)

if call_num == 4:
    if scenario == "commit_403":
        respond(json.dumps({"error": {"message": f"forbidden {token}"}}), 403)
    if scenario == "commit_409_fail22":
        respond(json.dumps({"error": {"message": "version conflict"}}), 409, 22)
    if scenario == "commit_503":
        respond(json.dumps({"error": {"message": f"unavailable {token}"}}), 503)
    if scenario == "commit_408":
        respond(json.dumps({"error": {"message": "request timeout"}}), 408)
    if scenario == "commit_302":
        respond("", 302)
    if scenario == "commit_timeout":
        sys.stderr.write(f"Operation timed out Bearer {token}\n")
        sys.exit(28)
    if scenario == "commit_recv_err":
        sys.stderr.write(f"Failure receiving network data {token}\n")
        sys.exit(56)
    if scenario == "commit_truncated_200":
        respond(json.dumps({"id": "987654321"}), 200, 18)
    if scenario == "commit_wrong_id":
        respond(json.dumps({"id": "different-edit"}), 200)
    if scenario == "commit_bad_json":
        respond("not-json", 200)
    if scenario == "commit_dns_fail":
        sys.stderr.write("Could not resolve host\n")
        sys.exit(6)
    if scenario == "commit_connect_fail":
        sys.stderr.write("Failed to connect\n")
        sys.exit(7)

if call_num == 1:
    respond(json.dumps({"id": "987654321", "expiryTimeSeconds": "9999"}), 200)
if call_num == 2:
    respond(json.dumps({"versionCode": 42, "sha256": "deadbeef"}), 200)
if call_num == 3:
    respond(json.dumps({"track": "internal", "releases": [{"status": "completed", "versionCodes": ["42"]}]}), 200)
if call_num == 4:
    respond(json.dumps({"id": "987654321", "expiryTimeSeconds": "9999"}), 200)
sys.exit(99)
"""


def write_zip(path: Path, entry_name: str):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(entry_name, b"fixture")


def make_env(base_path: str, home: Path, log_path: Path, scenario: str = "ok", extra=None):
    env = {
        "PATH": base_path,
        "HOME": str(home),
        "FAKE_LOG": str(log_path),
        "FAKE_SCENARIO": scenario,
        "FAKE_TOKEN_ECHO": FAKE_PLAY_TOKEN,
    }
    if extra:
        env.update(extra)
    return env


def read_log(log_path: Path):
    if not log_path.exists():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def assert_no_secrets(text: str, secrets):
    for s in secrets:
        assert s not in text, f"secret leaked in output: {s!r} inside {text!r}"


def run_case(runner, store: str, artifact: Path, package_id: str, dry_run: bool, env: dict, cwd: Path):
    if store == "ios":
        cmd = [str(runner), "release", "ios", "--channel", "testflight", "--file", str(artifact)]
    else:
        cmd = [
            str(runner), "release", "android", "--channel", "internal",
            "--file", str(artifact), "--package", package_id,
        ]
    cmd.append("--dry-run" if dry_run else "--upload")
    return subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True, timeout=20)


def main():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        runner = Path(sys.argv[1]).resolve()

        fake_bin = tmp / "fake_bin"
        fake_bin.mkdir()
        xcrun_bin = fake_bin / "xcrun"
        xcrun_bin.write_text(FAKE_XCRUN, encoding="utf-8")
        xcrun_bin.chmod(0o755)
        curl_bin = fake_bin / "curl"
        curl_bin.write_text(FAKE_CURL, encoding="utf-8")
        curl_bin.chmod(0o755)
        empty_bin = tmp / "empty_bin"
        empty_bin.mkdir()

        py_dir = str(Path(sys.executable).parent)
        fake_path = f"{fake_bin}:{py_dir}:/usr/bin:/bin"
        home = tmp / "home"
        home.mkdir()
        work = tmp / "work"
        work.mkdir()
        log = tmp / "calls.jsonl"

        ipa = tmp / "Demo.ipa"
        aab = tmp / "Demo.aab"
        spaced_aab = tmp / "My Demo App.aab"
        dash_ipa = work / "-Dash.ipa"
        write_zip(ipa, "Payload/Demo.app/Info.plist")
        write_zip(aab, "BundleConfig.pb")
        write_zip(spaced_aab, "BundleConfig.pb")
        write_zip(dash_ipa, "Payload/Dash.app/Info.plist")

        bad_zip_ipa = tmp / "NotZip.ipa"
        bad_zip_ipa.write_bytes(b"plain text masquerading as an ipa archive")
        bad_zip_aab = tmp / "NotZip.aab"
        bad_zip_aab.write_bytes(b"plain text masquerading as an aab archive")
        empty_ipa = tmp / "Empty.ipa"
        empty_ipa.write_bytes(b"")
        dir_ipa = tmp / "Folder.ipa"
        dir_ipa.mkdir()
        link_ipa = tmp / "Link.ipa"
        link_ipa.symlink_to(ipa)
        link_aab = tmp / "Link.aab"
        link_aab.symlink_to(aab)
        bare_ipa = tmp / ".ipa"
        write_zip(bare_ipa, "Payload/Bare.app/Info.plist")

        def reset_log():
            if log.exists():
                log.unlink()

        def check(name, fn):
            reset_log()
            fn()
            print(f"ok: {name}")

        def test_dry_run_no_creds_no_spawn():
            env = make_env(str(empty_bin), home, log)
            p_ios = run_case(runner, "ios", ipa, "", True, env, work)
            assert p_ios.returncode == 0, p_ios.stderr
            out = p_ios.stdout.strip()
            assert "\n" not in out and "dry-run" in out and "Demo.ipa" in out and "started" not in out
            assert read_log(log) == []

            p_and = run_case(runner, "android", aab, "com.example.demo", True, env, work)
            assert p_and.returncode == 0, p_and.stderr
            out = p_and.stdout.strip()
            assert "\n" not in out and "dry-run" in out and "Demo.aab" in out and "com.example.demo" in out
            assert read_log(log) == []

        def test_dry_run_rejects_bad_inputs():
            env = make_env(str(empty_bin), home, log)
            cases = [
                ("ios", tmp / "Missing.ipa", ""),
                ("ios", dir_ipa, ""),
                ("ios", link_ipa, ""),
                ("ios", empty_ipa, ""),
                ("ios", bad_zip_ipa, ""),
                ("ios", aab, ""),
                ("ios", bare_ipa, ""),
                ("android", link_aab, "com.example.demo"),
                ("android", bad_zip_aab, "com.example.demo"),
                ("android", ipa, "com.example.demo"),
                ("android", aab, ""),
                ("android", aab, "single"),
                ("android", aab, "com.example-app.demo"),
                ("android", aab, "com.example..demo"),
                ("android", aab, "com.1bad.app"),
                ("android", aab, "com.example/evil"),
            ]
            for store, path, pkg in cases:
                p = run_case(runner, store, path, pkg, True, env, work)
                assert p.returncode != 0, f"expected failure for {store} {path} {pkg}"
                assert read_log(log) == []

        def test_apple_credential_and_key_checks():
            env = make_env(fake_path, home, log)
            assert run_case(runner, "ios", ipa, "", False, env, work).returncode != 0
            assert read_log(log) == []

            env = make_env(fake_path, home, log, extra={"ASC_KEY_ID": FAKE_ASC_KEY})
            assert run_case(runner, "ios", ipa, "", False, env, work).returncode != 0
            assert read_log(log) == []

            env = make_env(fake_path, home, log, extra={"ASC_KEY_ID": "../bad", "ASC_ISSUER_ID": FAKE_ASC_ISSUER})
            p = run_case(runner, "ios", ipa, "", False, env, work)
            assert p.returncode != 0 and "../bad" not in p.stderr and FAKE_ASC_ISSUER not in p.stderr
            assert read_log(log) == []

            env = make_env(fake_path, home, log, extra={"ASC_KEY_ID": FAKE_ASC_KEY, "ASC_ISSUER_ID": FAKE_ASC_ISSUER})
            p = run_case(runner, "ios", ipa, "", False, env, work)
            assert p.returncode != 0 and "AuthKey_<ASC_KEY_ID>.p8" in p.stderr
            assert_no_secrets(p.stdout + p.stderr, [FAKE_ASC_KEY, FAKE_ASC_ISSUER])
            assert read_log(log) == []

            # Empty and symlinked .p8 files must be rejected.
            custom_dir = tmp / "bad_keys"
            custom_dir.mkdir()
            real_p8 = tmp / "real.p8"
            real_p8.write_text(FAKE_P8_BODY, encoding="utf-8")
            empty_p8 = custom_dir / f"AuthKey_{FAKE_ASC_KEY}.p8"
            empty_p8.write_text("", encoding="utf-8")
            env_empty = make_env(
                fake_path, home, log,
                extra={"ASC_KEY_ID": FAKE_ASC_KEY, "ASC_ISSUER_ID": FAKE_ASC_ISSUER, "API_PRIVATE_KEYS_DIR": str(custom_dir)},
            )
            assert run_case(runner, "ios", ipa, "", False, env_empty, work).returncode != 0
            assert read_log(log) == []

            empty_p8.unlink()
            empty_p8.symlink_to(real_p8)
            assert run_case(runner, "ios", ipa, "", False, env_empty, work).returncode != 0
            assert read_log(log) == []

        def test_apple_search_paths_and_happy_path():
            key_dirs = [
                (work / "private_keys", {}),
                (home / "private_keys", {}),
                (home / ".private_keys", {}),
                (home / ".appstoreconnect" / "private_keys", {}),
                (tmp / "api_keys", {"API_PRIVATE_KEYS_DIR": str(tmp / "api_keys")}),
            ]
            for d, extra_env in key_dirs:
                reset_log()
                d.mkdir(parents=True, exist_ok=True)
                p8 = d / f"AuthKey_{FAKE_ASC_KEY}.p8"
                p8.write_text(FAKE_P8_BODY, encoding="utf-8")
                env_extra = {"ASC_KEY_ID": FAKE_ASC_KEY, "ASC_ISSUER_ID": FAKE_ASC_ISSUER, "FAKE_P8_PATH": str(p8)}
                env_extra.update(extra_env)
                p = run_case(runner, "ios", ipa, "", False, make_env(fake_path, home, log, extra=env_extra), work)
                p8.unlink()
                assert p.returncode == 0, f"failed for key dir {d}: {p.stderr}"
                out = p.stdout.strip()
                assert "\n" not in out
                assert "pending Apple processing" in out
                assert "has not started" in out
                assert_no_secrets(p.stdout + p.stderr, [FAKE_ASC_KEY, FAKE_ASC_ISSUER, str(p8), FAKE_P8_BODY])
                calls = read_log(log)
                assert len(calls) == 2
                copy = calls[0]["args"][2]
                assert copy != str(ipa) and copy.endswith(".ipa") and not Path(copy).exists()
                assert calls[0]["args"] == [
                    "altool", "--validate-app", copy,
                    "--api-key", FAKE_ASC_KEY, "--api-issuer", FAKE_ASC_ISSUER,
                ]
                assert calls[1]["args"] == [
                    "altool", "--upload-app", "-f", copy,
                    "--api-key", FAKE_ASC_KEY, "--api-issuer", FAKE_ASC_ISSUER,
                ]

        def test_apple_dash_filename_and_failures():
            d = home / ".appstoreconnect" / "private_keys"
            d.mkdir(parents=True, exist_ok=True)
            p8 = d / f"AuthKey_{FAKE_ASC_KEY}.p8"
            p8.write_text(FAKE_P8_BODY, encoding="utf-8")
            base_extra = {"ASC_KEY_ID": FAKE_ASC_KEY, "ASC_ISSUER_ID": FAKE_ASC_ISSUER, "FAKE_P8_PATH": str(p8)}

            # The caller may replace the original after validation. Only the snapshot can be uploaded.
            p_dash = run_case(
                runner, "ios", Path("-Dash.ipa"), "", False,
                make_env(fake_path, home, log, extra={**base_extra, "REPLACE_SOURCE": "-Dash.ipa"}), work,
            )
            assert p_dash.returncode == 0, p_dash.stderr
            calls = read_log(log)
            assert calls[0]["args"][2] == calls[1]["args"][3]
            assert Path(calls[0]["args"][2]).is_absolute()
            assert (work / "-Dash.ipa").read_bytes().startswith(b"changed")

            reset_log()
            p_val = run_case(
                runner, "ios", ipa, "", False,
                make_env(fake_path, home, log, scenario="validate_fail", extra=base_extra), work,
            )
            assert p_val.returncode != 0
            assert "rejected by validation" in p_val.stderr and "validation failed key" in p_val.stderr
            assert len(read_log(log)) == 1
            assert_no_secrets(p_val.stdout + p_val.stderr, [FAKE_ASC_KEY, FAKE_ASC_ISSUER, str(p8), FAKE_P8_BODY])

            reset_log()
            p_up = run_case(
                runner, "ios", ipa, "", False,
                make_env(fake_path, home, log, scenario="upload_fail", extra=base_extra), work,
            )
            assert p_up.returncode != 0
            assert len(read_log(log)) == 2
            assert "after validation passed" in p_up.stderr
            assert "pending Apple processing" not in (p_up.stdout + p_up.stderr)
            assert_no_secrets(p_up.stdout + p_up.stderr, [FAKE_ASC_KEY, FAKE_ASC_ISSUER, str(p8), FAKE_P8_BODY])

            reset_log()
            p_missing = run_case(
                runner, "ios", ipa, "", False,
                make_env(str(empty_bin), home, log, extra=base_extra), work,
            )
            assert p_missing.returncode != 0 and "xcrun not found" in p_missing.stderr
            p8.unlink()

        def test_play_env_only_and_token_validation():
            env_wrong = make_env(
                fake_path, home, log,
                extra={"GOOGLE_APPLICATION_CREDENTIALS": "/tmp/sa.json", "ACCESS_TOKEN": FAKE_PLAY_TOKEN},
            )
            p = run_case(runner, "android", aab, "com.example.demo", False, env_wrong, work)
            assert p.returncode != 0 and "ZROSHIP_PLAY_ACCESS_TOKEN" in p.stderr
            assert read_log(log) == []

            for bad_tok in ["tok with space", 'tok"quote', "tok\nheader = x"]:
                p = run_case(
                    runner, "android", aab, "com.example.demo", False,
                    make_env(fake_path, home, log, extra={"ZROSHIP_PLAY_ACCESS_TOKEN": bad_tok}), work,
                )
                assert p.returncode != 0
                assert_no_secrets(p.stdout + p.stderr, [bad_tok])
                assert read_log(log) == []

        def test_play_happy_path_and_spaced_path():
            env = make_env(fake_path, home, log, extra={"ZROSHIP_PLAY_ACCESS_TOKEN": FAKE_PLAY_TOKEN})
            p = run_case(runner, "android", spaced_aab, "com.example.demo", False, env, work)
            assert p.returncode == 0, p.stderr
            out = p.stdout.strip()
            assert "\n" not in out
            assert "My Demo App.aab" in out and "versionCode 42" in out and "com.example.demo" in out and "edit committed" in out
            assert_no_secrets(p.stdout + p.stderr, [FAKE_PLAY_TOKEN])

            calls = read_log(log)
            assert len(calls) == 4
            for c in calls:
                argv = c["args"]
                assert "-q" in argv and "--silent" in argv and "--show-error" in argv and "--globoff" in argv
                assert argv[argv.index("--proto") + 1] == "=https"
                assert "--tlsv1.2" in argv
                assert argv[argv.index("--retry") + 1] == "0"
                assert argv[argv.index("--config") + 1] == "-"
                assert all(FAKE_PLAY_TOKEN not in a for a in argv), f"token leaked in argv: {argv}"
                assert f"Authorization: Bearer {FAKE_PLAY_TOKEN}" in c["headers"]

            assert calls[0]["method"] == "POST"
            assert calls[0]["url"] == "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/com.example.demo/edits"
            assert calls[0]["data_arg"] == "{}"

            assert calls[1]["method"] == "POST"
            assert calls[1]["url"] == "https://androidpublisher.googleapis.com/upload/androidpublisher/v3/applications/com.example.demo/edits/987654321/bundles?uploadType=media"
            upload_args = calls[1]["args"]
            copy = upload_args[upload_args.index("--upload-file") + 1]
            assert copy != str(spaced_aab) and copy.endswith(".aab") and not Path(copy).exists()
            assert "--data-binary" not in upload_args
            assert calls[1]["data_exists"] is True

            assert calls[2]["method"] == "PUT"
            assert calls[2]["url"] == "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/com.example.demo/edits/987654321/tracks/internal"
            assert json.loads(calls[2]["data_arg"]) == {
                "track": "internal",
                "releases": [{"status": "completed", "versionCodes": ["42"]}],
            }

            assert calls[3]["method"] == "POST"
            assert calls[3]["url"] == "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/com.example.demo/edits/987654321:commit"
            assert calls[3]["data_arg"] == ""
            assert "Content-Length: 0" in calls[3]["args"]

        def test_play_stop_on_failure_and_no_leaks():
            cases = [
                ("insert_401", 1, "HTTP 401", None),
                ("insert_bad_edit_id", 1, "invalid edit id", "123/../../evil"),
                ("upload_409", 2, "HTTP 409", None),
                ("upload_bad_vc_str", 2, "versionCode", None),
                ("upload_bad_vc_zero", 2, "versionCode", None),
                ("track_400", 3, "HTTP 400", None),
                ("wrong_release", 3, "internal release", None),
                ("commit_403", 4, "rejected with HTTP 403", "uncertain"),
                ("commit_409_fail22", 4, "rejected with HTTP 409", "uncertain"),
                ("commit_503", 4, "uncertain", None),
                ("commit_408", 4, "uncertain", None),
                ("commit_302", 4, "uncertain", None),
                ("commit_timeout", 4, "uncertain", None),
                ("commit_recv_err", 4, "uncertain", None),
                ("commit_truncated_200", 4, "uncertain", None),
                ("commit_wrong_id", 4, "uncertain", None),
                ("commit_bad_json", 4, "uncertain", None),
                ("commit_dns_fail", 4, "was not sent", "uncertain"),
                ("commit_connect_fail", 4, "was not sent", "uncertain"),
            ]
            for scenario, expected_calls, expected_text, forbidden_text in cases:
                reset_log()
                env = make_env(
                    fake_path, home, log, scenario=scenario,
                    extra={"ZROSHIP_PLAY_ACCESS_TOKEN": FAKE_PLAY_TOKEN},
                )
                p = run_case(runner, "android", aab, "com.example.demo", False, env, work)
                assert p.returncode != 0, f"{scenario} unexpectedly succeeded"
                calls = read_log(log)
                assert len(calls) == expected_calls, f"{scenario}: expected {expected_calls} calls, got {len(calls)}"
                combined = p.stdout + p.stderr
                assert expected_text in combined, f"{scenario}: expected {expected_text!r} in {combined!r}"
                if forbidden_text:
                    assert forbidden_text not in combined, f"{scenario}: unexpected {forbidden_text!r} in {combined!r}"
                if expected_text == "uncertain":
                    assert "Play Console" in combined, f"{scenario}: missing Play Console hint in {combined!r}"
                assert_no_secrets(combined, [FAKE_PLAY_TOKEN])

        def test_play_missing_curl():
            env = make_env(str(empty_bin), home, log, extra={"ZROSHIP_PLAY_ACCESS_TOKEN": FAKE_PLAY_TOKEN})
            p = run_case(runner, "android", aab, "com.example.demo", False, env, work)
            assert p.returncode != 0 and "could not run curl" in p.stderr
            assert_no_secrets(p.stdout + p.stderr, [FAKE_PLAY_TOKEN])

        check("dry-run validates without credentials or process spawns", test_dry_run_no_creds_no_spawn)
        check("dry-run rejects bad files, symlinks, non-zips, extensions, and package ids", test_dry_run_rejects_bad_inputs)
        check("Apple validates ASC env vars and regular non-empty .p8 key", test_apple_credential_and_key_checks)
        check("Apple searches all five standard .p8 paths and runs validate then upload", test_apple_search_paths_and_happy_path)
        check("Apple handles leading dash path, stops on validate failure, and scrubs secrets", test_apple_dash_filename_and_failures)
        check("Play reads ZROSHIP_PLAY_ACCESS_TOKEN only and validates token chars", test_play_env_only_and_token_validation)
        check("Play runs 4-step Edits flow via stdin curl config with no token in argv", test_play_happy_path_and_spaced_path)
        check("Play stops on failure, avoids retries, distinguishes uncertain commits, and scrubs tokens", test_play_stop_on_failure_and_no_leaks)
        check("Play reports missing curl cleanly without leaking token", test_play_missing_curl)


if __name__ == "__main__":
    main()
