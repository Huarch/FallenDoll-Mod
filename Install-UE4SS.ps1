[CmdletBinding()]
param(
    [string]$GameRoot = 'D:\SteamLibrary\steamapps\common\Operation Lovecraft Fallen Doll Playtest',
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($GameRoot).TrimEnd('\')
$bin = Join-Path $root 'Paralogue\Binaries\Win64'
$exe = Join-Path $bin 'Paralogue-Win64-Shipping.exe'
$gameManifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'package-manifest.json') -Raw | ConvertFrom-Json
$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'ue4ss-runtime-manifest.json') -Raw | ConvertFrom-Json
if ($root -notmatch 'Playtest' -or !(Test-Path -LiteralPath $exe)) { throw 'Select the exact supported Playtest installation.' }
if (($gameManifest.exe_sha256 -and (Get-FileHash -LiteralPath $exe).Hash.ToLowerInvariant() -ne $gameManifest.exe_sha256) -or
    ($gameManifest.pak02_sha256 -and (!(Test-Path -LiteralPath (Join-Path $root 'Paralogue\Content\Paks\Pak02.pak')) -or (Get-FileHash -LiteralPath (Join-Path $root 'Paralogue\Content\Paks\Pak02.pak')).Hash.ToLowerInvariant() -ne $gameManifest.pak02_sha256))) {
    throw 'Unsupported Playtest build; UE4SS was not installed.'
}
$payload = @('dwmapi.dll','ue4ss\LICENSE','ue4ss\UE4SS-settings.ini','ue4ss\UE4SS.dll',
    'ue4ss\UE4SS_Signatures\FName_Constructor.lua','ue4ss\Mods\shared\Types.lua','ue4ss\Mods\shared\UEHelpers\UEHelpers.lua')
if ($manifest.edition -ne 'Playtest' -or $manifest.engine -ne '5.7' -or
    @($manifest.payload.PSObject.Properties).Count -ne $payload.Count -or
    $manifest.patched_dll_sha256 -ne 'fe439e413adeb048b38243a0e3ea878459b7f879237e20b56845ea121f5316e5') {
    throw 'Unsupported bundled UE4SS manifest.'
}
$preserve = @('ue4ss\UE4SS-settings.ini','ue4ss\Mods\shared\Types.lua','ue4ss\Mods\shared\UEHelpers\UEHelpers.lua')
$changes = [Collections.Generic.List[string]]::new()
foreach ($relative in $payload) {
    $source = Join-Path $PSScriptRoot ('ue4ss-runtime\' + $relative)
    $property = $manifest.payload.PSObject.Properties[$relative]
    if (!$property -or !(Test-Path -LiteralPath $source -PathType Leaf) -or
        (Get-FileHash -LiteralPath $source).Hash.ToLowerInvariant() -ne $property.Value) {
        throw ('Bundled UE4SS integrity check failed: ' + $relative)
    }
    if ($relative -eq 'ue4ss\UE4SS.dll' -and $property.Value -ne $manifest.patched_dll_sha256) { throw 'UE4SS DLL identity mismatch.' }
    $destination = [IO.Path]::GetFullPath((Join-Path $bin $relative))
    if (!$destination.StartsWith($bin + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'UE4SS destination escaped the game binary directory.' }
    $ancestor = $destination
    while ($ancestor -and $ancestor.StartsWith($bin, [StringComparison]::OrdinalIgnoreCase)) {
        if ((Test-Path -LiteralPath $ancestor) -and ((Get-Item -LiteralPath $ancestor).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'UE4SS destination contains a reparse point; refusing overwrite.'
        }
        $ancestor = [IO.Path]::GetDirectoryName($ancestor)
    }
    if (Test-Path -LiteralPath $destination) {
        if (!(Test-Path -LiteralPath $destination -PathType Leaf)) { throw ('Expected a file: ' + $destination) }
        if ($relative -in $preserve) { continue }
        $currentHash = (Get-FileHash -LiteralPath $destination).Hash.ToLowerInvariant()
        if ($currentHash -eq $property.Value) { continue }
        # Preserve the known loader used by the verified local Playtest setup.
        if ($relative -eq 'dwmapi.dll' -and $currentHash -eq '7189af471cf97ffcaa6498aa87fb517b94dd2938f90b86aaa9e67acfbdc5f76e') { continue }
        if ($relative -eq 'dwmapi.dll') { throw 'An unrelated dwmapi.dll loader exists. Resolve the loader conflict before installing.' }
    }
    $changes.Add($relative)
}
$running = @(Get-CimInstance Win32_Process -Filter "Name = 'Paralogue-Win64-Shipping.exe'" | Where-Object { $_.ExecutablePath -eq $exe })
if ($running.Count -gt 0 -and $changes.Count -gt 0) {
    throw 'Bundled UE4SS needs updating. Close the game manually first; runtime files cannot be staged while this game is running.'
}
if ($DryRun) { Write-Output ('Bundled UE4SS verified. Runtime changes needed: ' + $changes.Count + '. No files written.'); return }
if ($changes.Count -eq 0) { Write-Output 'Compatible UE4SS is already present; runtime and configuration kept.'; return }
$backup = Join-Path $root ('FDClothingGuard-backups\ue4ss-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'))
New-Item -ItemType Directory -Path $backup -Force | Out-Null
$record = [Collections.Generic.List[object]]::new()
foreach ($relative in $changes) {
    $destination = Join-Path $bin $relative
    $existed = Test-Path -LiteralPath $destination
    if ($existed) {
        $archived = Join-Path $backup $relative
        New-Item -ItemType Directory -Path ([IO.Path]::GetDirectoryName($archived)) -Force | Out-Null
        Copy-Item -LiteralPath $destination -Destination $archived
    }
    $record.Add([ordered]@{ file=$relative; existed=$existed })
}
[IO.File]::WriteAllText((Join-Path $backup 'ue4ss-before.json'), ($record | ConvertTo-Json -Depth 4), [Text.UTF8Encoding]::new($false))
# Install supporting files before the loader so a fresh installation is enabled last.
foreach ($relative in @($changes | Where-Object { $_ -ne 'dwmapi.dll' }) + @($changes | Where-Object { $_ -eq 'dwmapi.dll' })) {
    $destination = Join-Path $bin $relative
    New-Item -ItemType Directory -Path ([IO.Path]::GetDirectoryName($destination)) -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot ('ue4ss-runtime\' + $relative)) -Destination $destination
}
Write-Output ('Installed Playtest UE4SS. Backup: ' + $backup)
Write-Output 'Existing UE4SS settings, shared Lua files and other Mods were preserved. Launch the game manually.'
