"""Optional cross-project smoke. Supply an executable and a ZrowUI checkout with a built CLI."""

import json
import os
from pathlib import Path
import plistlib
import secrets
import subprocess
import sys
import tempfile
import zipfile


def main(cli, checkout, producer):
    def run(*args, env=None):
        return subprocess.run(args, check=True, cwd=checkout, timeout=1200, env=env,
                              text=True, stdout=subprocess.PIPE).stdout

    with tempfile.TemporaryDirectory(prefix="mobile demo ") as work:
        dest = Path(work)
        demo = 'app/bench_demo_mobile'
        sim = dest / 'sim inputs'
        app = dest / 'Bench.app'
        run(cli, 'build', 'ios', '--simulator', '--config', sim / 'ios.json', '--out', app,
            '--', producer, 'export', 'ios', demo, '--simulator', '--out', sim, '--build-num', '42')
        run('codesign', '--verify', '--strict', '--deep', app)
        plist = plistlib.loads((app / 'Info.plist').read_bytes())
        assert plist['CFBundleVersion'] == '42'
        assert 'IOSSIMULATOR' in run('xcrun', 'vtool', '-show-build', app / plist['CFBundleExecutable'])
        print('ok: producer -> signed simulator app')

        android = dest / 'android inputs'
        run(producer, 'export', 'android', demo, '--out', android, '--build-num', '42')
        config = android / 'android.json'
        inputs = json.loads(config.read_bytes())
        assert not list(android.rglob('*.apk'))
        signing = dict(os.environ, ZROSHIP_KEYSTORE=str(dest / 'ephemeral.p12'),
                       ZROSHIP_KEY_ALIAS='demo', ZROSHIP_STORE_PASSWORD=secrets.token_hex(16))
        signing['ZROSHIP_KEY_PASSWORD'] = signing['ZROSHIP_STORE_PASSWORD']
        run('keytool', '-genkeypair', '-keystore', signing['ZROSHIP_KEYSTORE'],
            '-storepass:env', 'ZROSHIP_STORE_PASSWORD', '-keypass:env', 'ZROSHIP_KEY_PASSWORD',
            '-alias', 'demo', '-keyalg', 'RSA', '-keysize', '2048',
            '-dname', 'CN=Local Test', '-validity', '2', env=signing)
        tools = Path(json.loads(run(cli, 'doctor', 'android', '--json'))['build_tools'])
        apk, aab = dest / 'Bench.apk', dest / 'Bench.aab'
        run(cli, 'build', 'android', '--config', config, '--out', apk, env=signing)
        run(tools / 'apksigner', 'verify', '--verbose', apk)
        run(tools / 'zipalign', '-c', '-P', '16', '4', apk)
        run(cli, 'pack', 'android', '--config', config, '--format', 'aab', '--out', aab, env=signing)
        run('bundletool', 'validate', f'--bundle={aab}')
        assert 'jar verified.' in run('jarsigner', '-J-Duser.language=en', '-verify', aab)
        with zipfile.ZipFile(apk) as direct, zipfile.ZipFile(aab) as bundle:
            lib = 'lib/arm64-v8a/libapp.so'
            assert direct.read(lib) == bundle.read('base/' + lib) == (Path(inputs['libraries']) / 'arm64-v8a/libapp.so').read_bytes()
            assert direct.read('classes.dex') == bundle.read('base/dex/classes.dex') == Path(inputs['dex']).read_bytes()
        report = run(cli, 'release', 'android', '--channel', 'internal', '--package',
                     'dev.zrowui.benchdemo', '--file', aab, '--dry-run')
        assert 'no upload' in report
        print('ok: producer -> signed APK and AAB, identical DEX and native code, offline release plan')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit('usage: mobile_export.py ZROSHIP ZROWUI_CHECKOUT ZROWUI_CLI')
    main(*(Path(arg).resolve(strict=True) for arg in sys.argv[1:]))
