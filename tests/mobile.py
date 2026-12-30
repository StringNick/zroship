"""Exercise public command boundaries without a device, store account or platform SDK."""

from pathlib import Path
import json
import re
import shlex
import subprocess
import sys
import tempfile


cli = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    marker = root / 'called'
    env = dict(HOME=tmp, PATH=tmp, TMPDIR=tmp)
    for name in ('curl', 'adb', 'xcrun', 'bundletool', 'codesign'):
        tool = root / name
        tool.write_text('#!/bin/sh\necho ran >> called\nexit 1\n')
        tool.chmod(0o755)

    def run(*args, code=0):
        p = subprocess.run([cli, *args], env=env, cwd=root, text=True,
                           capture_output=True, timeout=15)
        assert p.returncode == code, (p.args, p.returncode, p.stdout, p.stderr)
        assert not marker.exists(), p.args
        return p.stdout + p.stderr

    for guide in ('testflight', 'android-release'):
        text = (Path(__file__).resolve().parents[1] / 'docs' / f'{guide}.md').read_text()
        for raw in re.findall(r'```json\n([\s\S]*?)```', text):
            json.loads(raw)
        for line in text.splitlines():
            if line.startswith('zroship '):
                args = shlex.split(line.rstrip(' \\'))
                assert args[1] in ('doctor', 'build', 'pack', 'run', 'release')
                assert args[2] in ('ios', 'android')
                usage = run(*args[1:3], '--help')
                for option in args[3:]:
                    if option.startswith('--') and option != '--':
                        assert option in usage, (line, usage)

    for command in ('run', 'build', 'release', 'pack'):
        for platform in ('ios', 'android'):
            assert f'{command} {platform}' in run(command, '--help')
            assert f'{command} {platform}' in run(command, platform, '-h')
            run(command, platform, '--unknown', code=2)
            run(command, platform, code=2)

    for platform, channel, file, extra in [
        ('ios', 'testflight', 'Notes.ipa', []),
        ('android', 'internal', 'Notes.aab', ['--package', 'org.example.notes']),
    ]:
        cmd = ['release', platform, '--file', file, '--channel', channel, *extra]
        run(*cmd, code=2)
        run(*cmd, '--dry-run', '--upload', code=2)
        run(*cmd, '--upload', '--upload', code=2)
        run(*cmd, '--dry-run', '--file', 'other', code=2)
        run(*cmd, '--dry-run', code=1)
        run('release', platform, '--channel', 'production', '--file', file,
            *extra, '--upload', code=2)

    run('run', 'ios', '--file', 'Demo.app', '--package', 'org.example.demo', code=2)
    run('pack', 'ios', '--format', 'ipa', '--out', 'Demo.ipa',
        '--simulator', '--config', 'input.json', code=2)
    run('pack', 'android', '--format', 'aab', '--out', 'Demo.aab',
        '--debug', '--config', 'input.json', code=2)
    run('build', 'android', '--out', 'Demo.apk', '--config', 'input.json', '--', code=2)
    run('build', 'ios', '--out', 'Demo.apk', '--config', 'input.json', code=2)
    run('build', 'ios', '--out', 'dist/.app', '--config', 'input.json', code=2)
    for invalid in ['{"dex":"one","d\\u0065x":"two"}', '{"unknown":"arg"}',
                    '{"dex":"a\\u0000file"}', '{"manifest":null}', '{} {}']:
        (root / 'input.json').write_text(invalid)
        assert 'invalid mobile input' in run('pack', 'android', '--format', 'apk',
                                             '--out', 'Demo.apk', '--config', 'input.json', code=1)

    # Build arguments belong to the producer, not to the packager or a shell.
    producer = root / 'compiler with spaces'
    env.update(ZROSHIP_STORE_PASSWORD='fixture', ZROSHIP_PLAY_ACCESS_TOKEN='fixture',
               ASC_KEY_ID='fixture', BUILD_VARIANT='dev')
    producer.write_text(
        '#!/bin/sh\n'
        'test -z "$ZROSHIP_STORE_PASSWORD$ZROSHIP_PLAY_ACCESS_TOKEN$ASC_KEY_ID" || exit 99\n'
        'test "$BUILD_VARIANT" = dev || exit 98\n'
        'printf "%s\\n" "$@" > received\nexit 42\n'
    )
    producer.chmod(0o755)
    params = ['two words', '--config', '$(touch called)', '--upload']
    result = run('build', 'ios', '--out', 'Demo.app', '--config', 'input.json',
                 '--', producer, *params, code=1)
    assert 'exit 42' in result and 'packaging skipped' in result
    assert (root / 'received').read_text().splitlines() == params
    assert not (root / 'Demo.app').exists()
print('ok: mobile CLI dispatch, input validation, explicit upload and producer isolation')
