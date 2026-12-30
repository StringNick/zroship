"""Smoke test for `zroship pack ios --config ios.json --format app|ipa --out PATH [--simulator]`."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile


def run(*args, check=True, cwd=None):
    proc = subprocess.run(args, timeout=90, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and proc.returncode:
        raise AssertionError((args, proc.stdout, proc.stderr))
    return proc


if sys.platform == 'darwin':
    cli = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'main.c'
        src.write_text('int main(void) { return 0; }\n')
        clang = run('/usr/bin/xcrun', '--find', 'clang').stdout.decode().strip()
        sim_sdk = run('/usr/bin/xcrun', '--sdk', 'iphonesimulator', '--show-sdk-path').stdout.decode().strip()
        sim_bin = root / 'Demo'
        run(clang, '-arch', 'arm64', '-isysroot', sim_sdk, '-mios-simulator-version-min=17.0', src, '-o', sim_bin)

        plist = root / 'Info.plist'
        plist.write_bytes(plistlib.dumps(dict(
            CFBundleIdentifier='com.example.demo',
            CFBundleName='Demo',
            CFBundleExecutable='Demo',
            CFBundlePackageType='APPL',
            CFBundleShortVersionString='1.0.0',
            CFBundleVersion='1',
            CFBundleSupportedPlatforms=['iPhoneSimulator'],
            DTPlatformName='iphonesimulator',
        )))

        res = root / 'res'
        (res / 'nested').mkdir(parents=True)
        (res / 'nested' / 'data.txt').write_text('ok\n')
        os.symlink('data.txt', res / 'nested' / 'data_link.txt')

        cfg = root / 'ios.json'
        cfg.write_text(json.dumps(dict(
            app='',
            binary='Demo',
            plist='Info.plist',
            resources='res',
            identity='',
            profile='',
            entitlements='',
        )))

        out_app = root / 'Demo.app'
        run(cli, 'pack', 'ios', '--config', cfg, '--format', 'app', '--out', out_app, '--simulator', cwd=root)
        run('/usr/bin/codesign', '--verify', '--deep', '--strict', out_app)
        disp = run('/usr/bin/codesign', '--display', '--verbose=4', out_app)
        meta = (disp.stderr + disp.stdout).decode()
        assert 'Identifier=com.example.demo' in meta and 'adhoc' in meta
        vtool = run('/usr/bin/vtool', '-show-build', out_app / 'Demo').stdout.decode()
        assert 'IOSSIMULATOR' in vtool
        assert (out_app / 'nested' / 'data.txt').read_text() == 'ok\n'
        assert os.readlink(out_app / 'nested' / 'data_link.txt') == 'data.txt'

        # Existing output must not be clobbered.
        bad_clobber = run(cli, 'pack', 'ios', '--config', cfg, '--format', 'app', '--out', out_app, '--simulator', cwd=root, check=False)
        assert bad_clobber.returncode != 0

        # Simulator flag must be rejected for IPA output.
        out_ipa = root / 'Demo.ipa'
        bad_ipa = run(cli, 'pack', 'ios', '--config', cfg, '--format', 'ipa', '--out', out_ipa, '--simulator', cwd=root, check=False)
        assert bad_ipa.returncode != 0 and not out_ipa.exists()

        print('ok: iOS simulator .app assembly, ad hoc signature, resources, no-clobber, and IPA simulator rejection')
