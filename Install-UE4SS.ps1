[CmdletBinding()]
param(
    [string]$GameRoot = 'D:\SteamLibrary\steamapps\common\Operation Lovecraft Fallen Doll Playtest',
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($GameRoot).TrimEnd('\')
$bin = Join-Path $root 'Paralogue\Binaries\Win64'
$exe = Join-Path $bin 'Paralogue-Win64-Shipping.exe'
$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'ue4ss-runtime-manifest.json') -Raw | ConvertFrom-Json
if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Select the Playtest game folder.' }
$payload = @('dwmapi.dll','ue4ss\LICENSE','ue4ss\UE4SS-settings.ini','ue4ss\UE4SS.dll',
    'ue4ss\UE4SS_Signatures\FName_Constructor.lua','ue4ss\Mods\shared\Types.lua','ue4ss\Mods\shared\UEHelpers\UEHelpers.lua')
if ($manifest.edition -ne 'Playtest' -or $manifest.engine -ne '5.7' -or @($manifest.payload.PSObject.Properties).Count -ne $payload.Count) { throw 'Invalid bundled UE4SS file list.' }
function Test-SameFile([string]$First, [string]$Second) {
    if ((Get-Item -LiteralPath $First).Length -ne (Get-Item -LiteralPath $Second).Length) { return $false }
    return [Convert]::ToBase64String([IO.File]::ReadAllBytes($First)) -ceq [Convert]::ToBase64String([IO.File]::ReadAllBytes($Second))
}
$preserve = @('ue4ss\UE4SS-settings.ini','ue4ss\Mods\shared\Types.lua','ue4ss\Mods\shared\UEHelpers\UEHelpers.lua')
$changes = [Collections.Generic.List[string]]::new()
foreach ($relative in $payload) {
    $source = Join-Path $PSScriptRoot ('ue4ss-runtime\' + $relative)
    $property = $manifest.payload.PSObject.Properties[$relative]
    if (!$property -or !(Test-Path -LiteralPath $source -PathType Leaf) -or
        (Get-Item -LiteralPath $source).Length -ne [long]$property.Value) {
        throw ('Bundled UE4SS integrity check failed: ' + $relative)
    }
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
        if (Test-SameFile $source $destination) { continue }
        # Retain an existing loader when this game already has UE4SS installed.
        if ($relative -eq 'dwmapi.dll' -and (Test-Path -LiteralPath (Join-Path $bin 'ue4ss\UE4SS.dll') -PathType Leaf)) { continue }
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
$backup = Join-Path $root ('FDFirstPerson-backups\ue4ss-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'))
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
