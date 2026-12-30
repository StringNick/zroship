"""Exercise the CLI using ephemeral CI keys; do not touch the local signing identity."""
import base64
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


cli = Path(sys.argv[1]).resolve()
if sys.platform != 'darwin' or not shutil.which('minisign'):
    print('skip: signed release CLI requires macOS and minisign')
    raise SystemExit

with tempfile.TemporaryDirectory() as tmp:
    keys = Path(tmp)
    root = keys / 'app'
    root.mkdir()
    config = dict(app='org.example.signcheck', name='Demo', executable='Demo', version='1.0.0',
                  main_binary='/usr/bin/true', updates=dict(url='https://example.org', deltas=1, default_channel='canary'))
    (root/'zroship.json').write_text(json.dumps(config))
    for name in ('ci','wrong'):
        subprocess.run(['minisign','-G','-W','-s', keys/name, '-p',keys/(name+'.pub')],check=True,capture_output=True)
    cmd = [cli,'release','--config','zroship.json','--channel','canary','--ad-hoc','--no-build','--out','dist']
    sign = ['--metadata-key',keys/'ci','--metadata-pub',keys/'ci.pub']
    def run(args, expected=0):
        p=subprocess.run(cmd+args,cwd=root,capture_output=True,timeout=45)
        assert p.returncode == expected,(p.returncode,p.stderr)
        return json.loads(p.stdout) if not expected else p.stderr
    run(sign[:2],2)
    out=run(sign+['--dry-run','--upload'])
    assert out['signed_pointer_path'].endswith('latest.signed.json')
    assert out['uploads'][-2]['local_path']==out['signed_pointer_path']
    run(sign[:-1]+[keys/'wrong.pub'],1)
    assert not list(root.rglob('latest*.json')) and not list(root.rglob('build-1'))
    (root/'private').write_bytes((keys/'ci').read_bytes())
    run(['--metadata-key',root/'private','--metadata-pub',keys/'ci.pub'],1)
    assert not list(root.rglob('latest*.json'))
    out=run(sign)
    signed=root/out['signed_pointer_path']
    envelope=json.loads(signed.read_text())
    channel=signed.with_name('latest.json')
    assert base64.b64decode(envelope['payload'])==channel.read_bytes()
    assert json.loads(channel.read_text())['app']['build']==1
    sig=keys/'sig'
    sig.write_text(envelope['minisig'])
    subprocess.run(['minisign','-V','-H','-m',channel,'-x',sig,'-p',keys/'ci.pub'],check=True,capture_output=True)
    before=signed.read_bytes()
    run([],1)
    run(sign+['--build-num','1'],1)
    assert signed.read_bytes()==before
    print('ok: CLI metadata signing, key isolation, independent minisign verification and no silent downgrade')
