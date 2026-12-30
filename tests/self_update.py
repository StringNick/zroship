"""Run the native updater on disposable copies, with signed fixtures and no network."""
import base64
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


SIGN = Path(__file__).resolve().parents[1] / 'tools/sign-cli.py'
ORIGIN = 'https://github.com/StringNick/zroship/releases'
VERSION = '1.10.0'
OLDER = '0.0.1'


def fixtures(root, host):
    for key in ('test', 'other'):
        subprocess.run(['minisign', '-G', '-W', '-s', root / key, '-p', root / f'{key}.pub'],
                       check=True, capture_output=True)
    for case in ('good', 'rollback', 'wrong-version', 'older', 'damaged', 'uncertain',
                 'linked', 'linked-fail', 'changed-before-swap'):
        directory = root / case
        directory.mkdir()
        version = OLDER if case == 'older' else VERSION
        candidate = '#!/bin/sh\n[ "$1" = --version ] || exit 1\n'
        if case == 'rollback':
            candidate += 'case "$0" in *.update/zroship) ;; *) exit 1 ;; esac\n'
        if case == 'damaged':
            candidate += 'case "$0" in *.update/zroship) ;; *) echo damaged >> "$0" ;; esac\n'
        if case in ('linked', 'linked-fail'):
            # An extra link makes the active digest unavailable, even as root.
            status = 'exit 1' if case == 'linked-fail' else ':'
            candidate += f'case "$0" in *.update/zroship) ;; *) ln "$0" "$0.update/link" && {status} ;; esac\n'
        if case == 'changed-before-swap':
            candidate += 'case "$0" in *.update/zroship) echo "# changed" >> "$0" ;; esac\n'
        if case == 'uncertain':
            candidate += 'case "$0" in *.update/zroship) ;; *) mv "$0.update/zroship" "$0.update/backup"; exit 1 ;; esac\n'
        ver = '1.0.0' if case == 'wrong-version' else version
        candidate += f'echo "zroship {ver}"\n'
        archive = directory / f'zroship-{host}.tar.gz'
        with tarfile.open(archive, 'w:gz') as tar:
            for filename in ('zroship', 'HDIFF-NOTICES.md', 'THIRD-PARTY-NOTICES.md'):
                data = candidate.encode() if filename == 'zroship' else b'notice'
                entry = tarfile.TarInfo(filename)
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
        subprocess.run([sys.executable, SIGN, '--version', version, '--archive', archive,
                        '--key', root / 'test', '--pub', root / 'test.pub'],
                       check=True, stdout=subprocess.DEVNULL)
    for case, change in [('wrong-host', {'target': 'other'}), ('wrong-tag', {'version': OLDER}),
                         ('wrong-binary', {'binary_sha256': '0' * 64})]:
        directory = root / case
        shutil.copytree(root / 'good', directory)
        manifest = directory / f'zroship-{host}.tar.gz.signed.json'
        envelope = json.loads(manifest.read_bytes())
        data = json.loads(base64.b64decode(envelope['payload']))
        data.update(change)
        payload = directory / 'payload'
        payload.write_text(json.dumps(data))
        subprocess.run(['minisign', '-S', '-W', '-s', root / 'test', '-m', payload,
                        '-t', 'zrowui-manifest-v1'], check=True, capture_output=True)
        envelope.update(payload=base64.b64encode(payload.read_bytes()).decode(),
                        minisig=(directory / 'payload.minisig').read_text())
        manifest.write_text(json.dumps(envelope))


def test(exe, root, source):
    host = json.loads(subprocess.check_output([exe, 'doctor', '--json']))['target']
    if source is None:
        source = root / 'releases'
        source.mkdir()
        fixtures(source, host)
    tools = root / 'tools'
    tools.mkdir()
    curl = tools / 'curl'
    curl.write_text('''#!/bin/sh
set -eu
test "$1" = -q
while [ "$#" -gt 0 ]; do
    case "$1" in
        --url) url=$2; shift ;;
        --output) dest=$2; shift ;;
    esac
    shift
done
echo "$url" >>"$HOME/requests"
case "$url" in
    "$ORIGIN/latest") printf %s "$LATEST" ;;
    "$ORIGIN/download/v$VERSION/"*) cp "$SOURCE/$CASE/${url##*/}" "$dest" ;;
    *) exit 1 ;;
esac
''')
    curl.chmod(0o755)
    active = root / 'bin with spaces/zroship'
    active.parent.mkdir(mode=0o700)
    shutil.copy2(exe, active)
    old = active.read_bytes()
    stage = active.with_name('zroship.update')
    key = root / '.config/zroship/cli.pub'
    key.parent.mkdir(parents=True)
    log = root / 'requests'
    env = dict(PATH=f'{tools}:/usr/bin:/bin', HOME=str(root), SOURCE=str(source),
               ORIGIN=ORIGIN, VERSION=VERSION, LATEST=f'{ORIGIN}/tag/v{VERSION}', CASE='good')

    def run(*args, code=0, unchanged=True):
        log.write_text('')
        p = subprocess.run([active, *args], cwd=root, env=env, timeout=25, capture_output=True, text=True)
        assert p.returncode == code, (args, p.returncode, p.stdout, p.stderr)
        if code and unchanged:
            assert active.read_bytes() == old
        return p.stdout + p.stderr

    assert VERSION in run('--check-update')
    assert log.read_text().splitlines() == [ORIGIN + '/latest']
    assert not stage.exists()
    assert 'up to date' in run('--update', run('--version').strip().split()[1])
    assert not log.read_text()
    run('--update', '1.0.0-rc1', code=2)
    run('--check-update', '1.2.3', code=2)
    assert not log.read_text()
    latest = env['LATEST']
    env['LATEST'] = f'{ORIGIN}/tag/v{OLDER}'
    assert 'up to date' in run('--update')
    assert log.read_text().splitlines() == [ORIGIN + '/latest']
    env['LATEST'] = 'https://example.org/tag/v1.10.0'
    run('--update', code=1)
    env['LATEST'] = latest
    assert 'pin' in run('--update', VERSION, code=1) and not log.read_text()
    shutil.copyfile(source / 'other.pub', key)
    assert 'signature' in run('--update', VERSION, code=1)
    assert len(log.read_text().splitlines()) == 1
    shutil.copyfile(source / 'test.pub', key)
    stage.mkdir()
    (stage / 'keep').write_text('reserved')
    run('--update', VERSION, code=1)
    assert (stage / 'keep').read_text() == 'reserved'
    stage.rename(root / 'reserved')
    bad = root / 'bad'
    shutil.copytree(source / 'good', bad)
    archive = bad / f'zroship-{host}.tar.gz'
    payload = bytearray(archive.read_bytes())
    payload[-1] ^= 1
    archive.write_bytes(payload)
    env.update(SOURCE=str(root), CASE='bad')
    assert 'SHA-256' in run('--update', VERSION, code=1)
    for case in ('wrong-host', 'wrong-tag'):
        env.update(SOURCE=str(source), CASE=case)
        assert 'invalid signed CLI manifest' in run('--update', VERSION, code=1)
        assert len(log.read_text().splitlines()) == 1
    env.update(CASE='wrong-binary')
    assert 'binary SHA-256' in run('--update', VERSION, code=1)
    env.update(SOURCE=str(source), CASE='wrong-version')
    assert 'version check' in run('--update', VERSION, code=1)
    for case in ('rollback', 'damaged', 'linked', 'linked-fail'):
        env['CASE'] = case
        result = run('--update', 'v' + VERSION, code=1)
        assert 'restored' in result, (case, result)
        assert not stage.exists()
    env['CASE'] = 'changed-before-swap'
    result = run('--update', VERSION, code=1)
    assert 'unchanged' in result and not stage.exists(), result
    env['CASE'] = 'uncertain'
    assert 'inspect' in run('--update', VERSION, code=1, unchanged=False)
    assert (stage / 'backup').read_bytes() == old
    (stage / 'backup').replace(active)
    stage.rename(root / 'recovered')
    env.update(CASE='older', VERSION=OLDER)
    assert 'Updated' in run('--update', 'v' + OLDER)
    assert run('--version').strip() == 'zroship ' + OLDER
    assert not stage.exists()
    shutil.copy2(exe, active)
    env.update(CASE='good', VERSION=VERSION)
    assert 'Updated' in run('--update')
    assert not stage.exists()
    assert run('--version').strip() == 'zroship ' + VERSION
    print('ok:', host, 'signed CLI install, numeric versions, failed probe rollback and failure isolation')


if __name__ == '__main__':
    if sys.argv[1] == '--prepare':
        fixtures(Path(sys.argv[2]), sys.argv[3])
    else:
        with tempfile.TemporaryDirectory() as tmp:
            test(Path(sys.argv[1]).resolve(), Path(tmp), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
