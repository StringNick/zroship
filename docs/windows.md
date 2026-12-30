# Windows packaging

Choose a **portable folder** for copy-and-run distribution, or an **installer** when the user should run setup or register a package. Start with an executable already built for the target. Zroship does not cross-compile it or discover its dependencies.

## Portable folder

Save [portable.json](../examples/portable.json) beside the `build` directory containing `Demo.exe`. `main_binary` is relative to the config. Choose a fresh staging path: rebuilding replaces the named bundle directory.

```sh
zroship pack --config portable.json --platform windows --arch x64 --out dist
```

Copy the complete `dist/Demo-win-x64/` directory to Windows and run `bin\Demo.exe`. The command reports `bundle_dir` and `executable_name` in JSON. It creates a directory, not a ZIP or an installer. Archive the directory yourself if you want one download. `AppxManifest.xml` is metadata, not an MSIX. No registry entries are applied during packaging.

Use `--arch arm64` with an ARM64 binary. To include an additional file, add `"resources": [{"src": "build/data.bin", "name": "data.bin", "required": true}]` to the config. The file lands in `resources/`; helpers go in `bin/`. Keep both directories together. You do not need MakeAppx, NSIS or wixl for this workflow.

## Installer

These builders package a single executable. They do not bundle runtimes or sign the result. The examples use paths relative to the current working directory. The output must be new.

| Command | Tool | Assets |
| --- | --- | --- |
| `zroship pack windows examples/windows.json -o Setup.exe` | NSIS 3 `makensis` | ICO, 150×57 header BMP and 164×314 welcome BMP (optional) |
| `zroship pack msi examples/msi.json -o Demo.msi` | `wixl` from msitools | ICO for Add/Remove Programs (optional) |
| `zroship pack msix examples/msix.json -o Demo.msix` | Windows SDK `MakeAppx` | 150×150, 44×44 and 50×50 PNGs |

NSIS creates a per-user setup and a Start menu shortcut. MSI installs a per-user x64 payload under LocalAppData. Generate a **new** upgrade GUID per product, keep it constant for future versions, and use a three-part MSI version. The example GUID is not suitable for your own product. The MSIX publisher must exactly match your signing certificate's subject; use a four-part version and sign the resulting package before deployment. The default MSIX manifest targets x64 Windows desktop apps and requests `runFullTrust`.

The 0.3.0 CLI archives are for macOS and Linux build hosts, not native Windows executables. NSIS and MSI can be cross-built. MakeAppx must be on PATH in the packaging environment. Validate install and upgrade in a disposable Windows VM before distributing anything.

## Test on a Windows host

The normal test suite does not install packages. To opt in, use an isolated x64 Windows 11 test desktop with OpenSSH, Windows PowerShell 5.1, the .NET Framework compiler and MakeAppx. Sign in to the desktop with the same administrator account used for SSH. Verify its SSH host key first. From a macOS or Linux checkout with `makensis`, `wixl` and a built CLI:

```sh
python3 tests/windows_host.py target/zroship user@test-host --install-test-packages
```

Use `--formats windows msi` to skip MSIX and its SDK requirement. If MakeAppx is installed under `%LOCALAPPDATA%` instead of on PATH, pass `--makeappx 'Zroship\BuildTools\10.0.26100.9457\bin\10.0.26100.0\x64\makeappx.exe'` or the corresponding relative path.

The test builds two versions of a small application. For MSIX it sends the CLI-generated layout to MakeAppx on Windows, unpacks the result, and checks the payload and logos. The test uses Microsoft's [unsigned package identity](https://learn.microsoft.com/windows/msix/package/unsigned-package) and `-AllowUnsigned`, not a trusted certificate. To run AppX deployment in the desktop session instead of SSH session 0, it registers temporary on-demand tasks for that account and unregisters each one after use. No signing policy changes are required.

For each format the test installs both versions in sequence, compares the installed executable's SHA-256 and checks its console output. It checks the NSIS shortcut and MSI product registration. It uninstalls MSI and MSIX and removes the NSIS test files and shortcut directly. NSIS runs silently; inspect the wizard artwork separately.
