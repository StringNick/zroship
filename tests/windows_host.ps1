# Run only through windows_host.py in a fresh, generated directory.
if ($id -notmatch '^Zroship\.Smoke\.(windows|msi|msix)\.[a-f0-9]{16}$') { throw 'Invalid test ID' }
$folder = Join-Path $env:LOCALAPPDATA "Programs\ship-$id"
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) "ship-$id.lnk"
if ((Test-Path $folder) -or (Test-Path $shortcut)) { throw 'Test path occupied' }
if ($format -eq 'msix' -and (Get-AppxPackage -AllUsers -Name $id)) { throw 'Package already installed' }
foreach ($v in 1,2) {
    if ((Get-FileHash "setup$v.$format").Hash -ne $hashes[$v-1]) { throw 'Setup hash mismatch' }
}
function Run-Msi($action, $version) {
    $file = (Resolve-Path "setup$version.msi").Path
    $log = "$action-$version.log"
    $process = Start-Process msiexec.exe -ArgumentList "/$action `"$file`" /qn /norestart /l*v $log" -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        Select-String -Path $log -Pattern 'Return value 3' -Context 4,0 | Select-Object -First 3
        throw "msiexec /$action exited $($process.ExitCode)"
    }
}
function Deploy-TestMsix($version) {
    # AppX's Process Lifetime Manager is unavailable to OpenSSH in session 0.
    # Ask the same logged-in Windows account to perform only the package operation.
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    if ((Get-CimInstance Win32_ComputerSystem).UserName -ne $user) {
        throw 'Sign in to the test desktop with the SSH account first'
    }
    $name = "$id-Deploy-$version"
    $operation = "Get-AppxPackage -Name '$id' | Remove-AppxPackage"
    if ($version) {
        $hash = $hashes[$version-1]
        $operation = "if ((Get-FileHash 'setup$version.msix').Hash -ne '$hash') { throw 'Hash mismatch' }; Add-AppxPackage -Path (Resolve-Path 'setup$version.msix').Path -AllowUnsigned"
    }
    $command = "`$ErrorActionPreference = 'Stop'; try { $operation } catch { `$_.Exception.Message | Set-Content 'error-$version.txt'; exit 1 }"
    $action = New-ScheduledTaskAction -Execute "$PSHOME\powershell.exe" -WorkingDirectory $PWD.Path -Argument "-NoProfile -NonInteractive -Command `"$command`""
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries
    Register-ScheduledTask -TaskName $name -Action $action -Principal $principal -Settings $settings | Out-Null
    try {
        Start-ScheduledTask -TaskName $name
        $limit = (Get-Date).AddSeconds(70)
        do {
            Start-Sleep -Milliseconds 400
            $state = (Get-ScheduledTask -TaskName $name).State
            $result = (Get-ScheduledTaskInfo -TaskName $name).LastTaskResult
            if ((Get-Date) -gt $limit) { throw 'MSIX operation timed out' }
        } while ($state -ne 'Ready' -or $result -eq 267011)
        if (Test-Path "error-$version.txt") { throw (Get-Content "error-$version.txt" -Raw) }
        if ($result) { throw "MSIX operation failed: $result" }
    } finally {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false
    }
}
$installed = 0
try {
    foreach ($v in 1,2) {
        $app = Join-Path $folder 'app.exe'
        $file = (Resolve-Path "setup$v.$format").Path
        if ($format -eq 'exe') {
            $process = Start-Process $file -ArgumentList '/S' -Wait -PassThru
            if ($process.ExitCode -ne 0) { throw "NSIS exited $($process.ExitCode)" }
            if (!(Test-Path $shortcut)) { throw 'Missing NSIS shortcut' }
            $target = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut).TargetPath
            if ($target -ne $app) { throw "Wrong NSIS shortcut: $target" }
        } elseif ($format -eq 'msi') {
            Run-Msi 'i' $v
            $installed = $v
            $msi = New-Object -ComObject WindowsInstaller.Installer
            $products = @($msi.RelatedProducts($upgrade))
            if ($products.Count -ne 1) { throw "Found $($products.Count) MSI products for version $v" }
            $version = $msi.ProductInfo($products[0], 'VersionString')
            $scope = $msi.ProductInfo($products[0], 'AssignmentType')
            if ($version -ne "$v.0.0" -or $scope -ne '0') { throw "MSI version $version, scope $scope" }
            if (!(Test-Path $app) -or (Get-FileHash $app).Hash -ne (Get-FileHash "demo$v.exe").Hash) {
                Select-String -Path "i-$v.log" -Pattern 'Component: Payload|app\.exe;|FileCopy\(|RemoveFiles:|FileRemove\(' | ForEach-Object { $_.Line }
                throw 'MSI payload missing or unchanged'
            }
        } elseif ($format -eq 'msix') {
            Deploy-TestMsix $v
            $pkg = Get-AppxPackage -Name $id
            if ($pkg.Version -ne "$v.0.0.0" -or $pkg.Status -ne 'Ok') { throw 'MSIX registration failed' }
            $app = Join-Path $pkg.InstallLocation 'app.exe'
        } else { throw 'Unknown format' }
        if ((Get-FileHash $app).Hash -ne (Get-FileHash "demo$v.exe").Hash) { throw 'Installed bytes differ' }
        $output = & $app
        if ($LASTEXITCODE -or $output -ne "Zroship test $v") { throw "Wrong launch result: $output" }
        Write-Output "ok: $format v$v installed, SHA-256 matched and launched"
    }
} finally {
    if ($format -eq 'exe') {
        if (Test-Path $shortcut) { Remove-Item -LiteralPath $shortcut }
        if (Test-Path "$folder\app.exe") { Remove-Item -LiteralPath "$folder\app.exe" }
        if ((Test-Path $folder) -and !(Get-ChildItem $folder -Force)) { [IO.Directory]::Delete($folder) }
    } elseif ($format -eq 'msi' -and $installed) {
        Run-Msi 'x' $installed
        if (@($msi.RelatedProducts($upgrade)).Count) {
            throw 'MSI registration remains'
        }
    } elseif ($format -eq 'msix') {
        if (Get-AppxPackage -Name $id) { Deploy-TestMsix 0 }
        if (Get-AppxPackage -AllUsers -Name $id) { throw 'MSIX registration remains' }
    }
}
if ((Test-Path $shortcut) -or (Test-Path "$folder\app.exe")) { throw 'Installed files remain' }
Write-Output "ok: $format test cleanup"
