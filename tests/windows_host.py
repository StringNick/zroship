"""Opt-in end-to-end installer checks on an x64 Windows 11 SSH test host.

Run from a POSIX build host with makensis and wixl. The target account needs
OpenSSH with its default shell, .NET Framework, MakeAppx and administrator
access for the unsigned test MSIX. No certificates or policy changes.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import uuid
import zipfile

import windows_art


HERE = Path(__file__).resolve().parent
SSH = ['-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10']


def run(*args, **kwargs):
    subprocess.run(args, check=True, timeout=180, **kwargs)


def powershell(host, code):
    script = ("try {\n$ErrorActionPreference = 'Stop'\n" + '\n'.join(line for line in code.splitlines() if line.strip()) +
              "\n} catch { Write-Output $_.Exception.Message; Write-Output $_.InvocationInfo.PositionMessage; exit 1 }\n\n")
    run('ssh', *SSH, host, 'powershell -NoProfile -NonInteractive -Command -',
        input=script.encode('ascii'))


@contextmanager
def remote_dir(host):
    name = 'Zroship-' + uuid.uuid4().hex
    powershell(host, f"New-Item -Type Directory -Path (Join-Path $HOME '{name}') | Out-Null")
    try:
        yield name
    finally:
        powershell(host, f"Remove-Item -LiteralPath (Join-Path $HOME '{name}') -Recurse -Force")


def transfer(host, name, files):
    run('scp', '-q', *SSH, *files, f'{host}:{name}/')


def makeappx():
    # Forward the exact layout and arguments emitted by the CLI, not a template.
    if sys.argv[2:] != ['pack', '/d', 'layout', '/p', 'out.msix', '/no']:
        raise ValueError('unexpected MakeAppx command')
    host = os.environ['TEST_WINDOWS_HOST']
    with remote_dir(host) as name:
        run('scp', '-qr', *SSH, 'layout', f'{host}:{name}/')
        powershell(host, f"Set-Location (Join-Path $HOME '{name}')\n" + os.environ['TEST_SDK'] + """
& $tool pack /d layout /p out.msix /no
if ($LASTEXITCODE) { throw "MakeAppx pack failed: $LASTEXITCODE" }
& $tool unpack /p out.msix /d verify /no
if ($LASTEXITCODE) { throw "MakeAppx unpack failed: $LASTEXITCODE" }
foreach ($asset in 'app.exe','Logo.png','Small.png','Store.png') {
    if ((Get-FileHash "layout/$asset").Hash -ne (Get-FileHash "verify/$asset").Hash) {
        throw "MSIX round trip mismatch: $asset"
    }
}
""")
        run('scp', '-q', *SSH, f'{host}:{name}/out.msix', 'out.msix')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cli', type=Path)
    parser.add_argument('host', help='Windows SSH destination with a pinned host key')
    parser.add_argument('--makeappx', help='path relative to LOCALAPPDATA, or use PATH by default')
    parser.add_argument('--install-test-packages', required=True, action='store_true')
    parser.add_argument('--formats', choices=['windows', 'msi', 'msix'], nargs='+',
                        default=['windows', 'msi', 'msix'])
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.@-]*', args.host):
        parser.error('expected a simple SSH destination')
    sdk = '$tool = (Get-Command MakeAppx.exe).Source'
    if args.makeappx:
        if not re.fullmatch(r'[a-zA-Z0-9_. /\\-]+', args.makeappx):
            parser.error('invalid SDK path')
        sdk = f"$tool = Join-Path $env:LOCALAPPDATA '{args.makeappx}'"
    cli = args.cli.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp, remote_dir(args.host) as name:
        root = Path(tmp)
        cd = f"Set-Location (Join-Path $HOME '{name}')\n"
        if 'msix' in args.formats:
            powershell(args.host, sdk + r"""
$sig = Get-AuthenticodeSignature $tool
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'CN=Microsoft Corporation,') { throw 'Invalid SDK signature' }
Write-Output "MakeAppx $((Get-Item $tool).VersionInfo.FileVersion)"
""")
        powershell(args.host, cd + r"""
foreach ($v in 1,2) {
    $src = '[assembly:System.Reflection.AssemblyFileVersion("' + $v + '.0.0.0")] class Demo { static void Main() { System.Console.WriteLine("Zroship test ' + $v + '"); } }'
    Set-Content -Encoding ASCII -Path demo.cs -Value $src
    & "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 "/out:demo$v.exe" demo.cs
    if ($LASTEXITCODE) { throw "csc failed: $LASTEXITCODE" }
}
""")
        for v in (1, 2):
            run('scp', '-q', *SSH, f'{args.host}:{name}/demo{v}.exe', root)
        proxy = root / 'makeappx'
        proxy.write_text('#!/bin/sh\nexec ' + shlex.join(
            [sys.executable, str(Path(__file__).resolve()), 'forward']) + ' "$@"\n')
        proxy.chmod(0o700)
        env = dict(os.environ, PATH=str(root) + ':' + os.environ['PATH'],
                   TEST_WINDOWS_HOST=args.host, TEST_SDK=sdk)
        # Reuse the same custom artwork as the local format tests.
        windows_art.write(root)
        token = uuid.uuid4().hex[:16]
        upgrade = str(uuid.uuid4()).upper()
        for fmt in args.formats:
            cfg = json.loads((HERE.parent/'examples'/f'{fmt}.json').read_text())
            ident = f'Zroship.Smoke.{fmt}.{token}'
            cfg.update(identifier=ident, title=ident)
            if fmt == 'msi':
                cfg.update(upgrade_code=upgrade)
            if fmt == 'msix':
                cfg.update(publisher='CN=Zroship Test, OID.2.25.311729368913984317654407730594956997722=1')
            ext = 'exe' if fmt == 'windows' else fmt
            files = []
            for v in (1, 2):
                cfg['binary'] = f'demo{v}.exe'
                if fmt != 'windows':
                    cfg['version'] = f'{v}.0.0' if fmt == 'msi' else f'{v}.0.0.0'
                (root/'spec.json').write_text(json.dumps(cfg))
                output = root/f'setup{v}.{ext}'
                run(cli, 'pack', fmt, 'spec.json', '-o', output.name, env=env, cwd=root)
                if fmt == 'msix':
                    with zipfile.ZipFile(output) as z:
                        assert z.read('app.exe') == (root/cfg['binary']).read_bytes()
                        assert 'AppxBlockMap.xml' in z.namelist()
                    print(f'ok: MakeAppx packed and unpacked v{v}', flush=True)
                files.append(output)
            transfer(args.host, name, files)
            hashes = ','.join("'" + hashlib.sha256(p.read_bytes()).hexdigest() + "'" for p in files)
            code = f"$id='{ident}'; $format='{ext}'; $hashes=@({hashes})\n"
            if fmt == 'msi':
                code += f"$upgrade='{{{upgrade}}}'\n"
            powershell(args.host, cd + code + (HERE/'windows_host.ps1').read_text())


if __name__ == '__main__':
    if sys.argv[1:2] == ['forward']:
        makeappx()
    else:
        main()
