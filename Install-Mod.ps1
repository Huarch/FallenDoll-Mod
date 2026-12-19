[CmdletBinding()]
param(
    [string]$GameRoot = 'D:\SteamLibrary\steamapps\common\Operation Lovecraft Fallen Doll Playtest',
    [switch]$EnableTouchGesture,
    [switch]$EnablePositionFollow,
    [ValidateSet('Right','Left')][string]$PrimaryHand = 'Right',
    [switch]$StageForNextLaunch,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$name = 'fd_firstperson_stabilizer'
$root = [IO.Path]::GetFullPath($GameRoot).TrimEnd('\')
$exe = Join-Path $root 'Paralogue\Binaries\Win64\Paralogue-Win64-Shipping.exe'
$mods = Join-Path $root 'Paralogue\Binaries\Win64\ue4ss\Mods'
$target = [IO.Path]::GetFullPath((Join-Path $mods $name))
$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'package-manifest.json') -Raw | ConvertFrom-Json
if (!(Test-Path -LiteralPath $exe) -or !(Test-Path -LiteralPath $mods)) { throw 'Exact Playtest installation with working UE4SS is required.' }
if ([IO.Path]::GetDirectoryName($target) -ne [IO.Path]::GetFullPath($mods)) { throw 'Invalid Mod target.' }
if ((Get-Item -LiteralPath $mods).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Redirected Mods directory is unsupported.' }
$payload = @('Scripts\main.lua','Scripts\launch_mode.lua','Scripts\adapter.lua','Scripts\native_vr.lua','Scripts\controller.lua','Scripts\math3d.lua','Scripts\config.lua','Scripts\input.lua','Scripts\tracking.lua','Scripts\pov_controls.lua','Scripts\dance_menu.lua','Scripts\grip_controls.lua','Scripts\singlehand.lua','Scripts\touch_feedback.lua','Scripts\touch_adapter.lua','Scripts\view_rotation.lua','Scripts\pose_controls.lua','Scripts\pose_adapter.lua','Scripts\pov_visibility.lua','Scripts\pov_visibility_adapter.lua')
if (@($manifest.payload.PSObject.Properties).Count -ne $payload.Count) { throw 'Invalid package payload count.' }
function Get-Sha256Hex([string]$Path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($Path))).Replace('-', '').ToLowerInvariant())
    } finally { $sha.Dispose() }
}
foreach ($relative in $payload) {
    $entry = $manifest.payload.PSObject.Properties[$relative]
    $source = Join-Path $PSScriptRoot ($name + '\' + $relative)
    if (!$entry -or !(Test-Path -LiteralPath $source -PathType Leaf)) { throw ('Payload integrity failure: ' + $relative) }
    $expected = [string]$entry.Value
    $matched = if ($expected -match '^[0-9a-fA-F]{64}$') { (Get-Sha256Hex $source) -ceq $expected.ToLowerInvariant() }
               else { (Get-Item -LiteralPath $source).Length -eq [long]$expected }
    if (!$matched) { throw ('Payload integrity failure: ' + $relative) }
}
if ((Test-Path -LiteralPath $target) -and !$StageForNextLaunch) { throw 'This Mod is already present. Uninstall its previous version before installing this package.' }
$running = @(Get-CimInstance Win32_Process -Filter "Name = 'Paralogue-Win64-Shipping.exe'" | Where-Object { $_.ExecutablePath -eq $exe })
Write-Verbose 'Playtest path, payload and running-process checks completed.'
if ($running.Count -gt 0 -and !$DryRun -and !$StageForNextLaunch) { throw 'Close Playtest manually before installing. This installer never stops the game.' }
if ($DryRun) { Write-Output ('Verified Playtest location and ' + $payload.Count + ' payload files. No changes made.'); return }
$backup = Join-Path $root ('FDFirstPerson-backups\install-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'))
New-Item -ItemType Directory -Path $backup -Force | Out-Null
Write-Verbose 'Created installation backup directory.'
$modsFile = Join-Path $mods 'mods.txt'
$before = if (Test-Path -LiteralPath $modsFile) { [IO.File]::ReadAllText($modsFile) } else { '' }
if (Test-Path -LiteralPath $modsFile) { Copy-Item -LiteralPath $modsFile -Destination (Join-Path $backup 'mods-before.txt') }
$previousLines = @($before -split '\r?\n' | Where-Object { $_ -match '^\s*fd_firstperson_stabilizer\s*:' })
# Build and verify the owned directory before enabling the Mod.
if (!(Test-Path -LiteralPath $target)) {
    New-Item -ItemType Directory -Path $target | Out-Null
    Write-Verbose 'Created owned Mod directory.'
} else {
    Copy-Item -LiteralPath $target -Destination (Join-Path $backup $name) -Recurse
}
try {
    foreach ($relative in $payload) {
        $dest = Join-Path $target $relative
        New-Item -ItemType Directory -Path ([IO.Path]::GetDirectoryName($dest)) -Force | Out-Null
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot ($name + '\' + $relative)) -Destination $dest -Force
        $expected = [string]$manifest.payload.$relative
        $matched = if ($expected -match '^[0-9a-fA-F]{64}$') { (Get-Sha256Hex $dest) -ceq $expected.ToLowerInvariant() }
                   else { (Get-Item -LiteralPath $dest).Length -eq [long]$expected }
        if (!$matched) { throw 'Installed payload verification failed.' }
    }
    $configPath = Join-Path $target 'Scripts\config.lua'
    $configText = [IO.File]::ReadAllText($configPath)
    if ($PrimaryHand -eq 'Left') {
        $configText = [regex]::Replace($configText, '(singlehand\s*=\s*\{[^}]*hand\s*=\s*)''Right''', '${1}''Left''')
    }
    if ($EnableTouchGesture) {
        # Legacy chord experiment consumes the same Grip keys. Never stack it
        # with the new translation consumer; this preset retains legacy drag.
        $configText = [regex]::Replace($configText, '(gesture\s*=\s*\{\s*enabled\s*=\s*)false', '${1}true')
        $configText = [regex]::Replace($configText, '(grip_controls\s*=\s*\{\s*enabled\s*=\s*)true', '${1}false')
        $configText = [regex]::Replace($configText, '(singlehand\s*=\s*\{\s*enabled\s*=\s*)true', '${1}false')
        Write-Output 'Legacy gesture experiment selected: new Grip translation consumer is disabled.'
    }
    if ($EnablePositionFollow) { $configText = $configText.Replace('follow_target_position=false', 'follow_target_position=true') }
    [IO.File]::WriteAllText($configPath, $configText, [Text.UTF8Encoding]::new($false))
    $installedFiles = [ordered]@{}
    foreach ($relative in $payload) { $installedFiles[$relative] = Get-Sha256Hex (Join-Path $target $relative) }
    $state = [ordered]@{ schema=1; name=$name; version=$manifest.version; game_root=$root; install_backup=$backup; previous_mod_lines=$previousLines; payload=$installedFiles; primary_hand=$PrimaryHand; touch_gesture_experiment=[bool]$EnableTouchGesture; position_follow_experiment=[bool]$EnablePositionFollow; runtime_verified=$false }
    [IO.File]::WriteAllText((Join-Path $target 'install-state.json'), ($state | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
    $lines = @($before -split '\r?\n' | Where-Object { $_ -notmatch '^\s*fd_firstperson_stabilizer\s*:' })
    $lines += 'fd_firstperson_stabilizer : 1'
    [IO.File]::WriteAllText((Join-Path $target 'enabled.txt'), '', [Text.UTF8Encoding]::new($false))
    $temporaryMods = Join-Path $mods ('fd-firstperson-mods-' + [guid]::NewGuid().ToString('N') + '.tmp')
    [IO.File]::WriteAllLines($temporaryMods, $lines, [Text.UTF8Encoding]::new($false))
    if (Test-Path -LiteralPath $modsFile) { [IO.File]::Replace($temporaryMods, $modsFile, (Join-Path $backup 'mods-atomic-before.txt')) }
    else { [IO.File]::Move($temporaryMods, $modsFile) }
} catch {
    if (Test-Path -LiteralPath (Join-Path $backup 'mods-before.txt')) { Copy-Item -LiteralPath (Join-Path $backup 'mods-before.txt') -Destination $modsFile -Force }
    else { [IO.File]::WriteAllText($modsFile, $before, [Text.UTF8Encoding]::new($false)) }
    # Move only the exact directory created above; do not delete user data.
    if ([IO.Path]::GetDirectoryName($target) -eq [IO.Path]::GetFullPath($mods) -and (Test-Path -LiteralPath $target)) {
        Move-Item -LiteralPath $target -Destination (Join-Path $backup 'failed-install')
    }
    throw
}
if ($running.Count -gt 0 -and $StageForNextLaunch) {
    $reloadToken = $manifest.version + ':' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff')
    [IO.File]::WriteAllText((Join-Path $target 'Scripts\reload-trigger.txt'), $reloadToken, [Text.UTF8Encoding]::new($false))
    Write-Output ('Staged BetterVR with hot-reload trigger (' + $reloadToken + '). Backup: ' + $backup)
} else {
    Write-Output ('Installed BetterVR for next launch. Backup: ' + $backup)
}
