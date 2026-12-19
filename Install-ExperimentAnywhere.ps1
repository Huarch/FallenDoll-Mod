[CmdletBinding()]
param(
    [string]$GameRoot = 'D:\SteamLibrary\steamapps\common\Operation Lovecraft Fallen Doll Playtest',
    [switch]$StageForNextLaunch,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$modName = 'fd_experiment_anywhere'
$root = [IO.Path]::GetFullPath($GameRoot).TrimEnd('\')
$exe = Join-Path $root 'Paralogue\Binaries\Win64\Paralogue-Win64-Shipping.exe'
$runtime = Join-Path $root 'Paralogue\Binaries\Win64\ue4ss\UE4SS.dll'
$pak02 = Join-Path $root 'Paralogue\Content\Paks\Pak02.pak'
$mods = [IO.Path]::GetFullPath((Join-Path $root 'Paralogue\Binaries\Win64\ue4ss\Mods'))
$target = [IO.Path]::GetFullPath((Join-Path $mods $modName))
function Assert-PlainPath([string]$Path) {
    $walk = [IO.Path]::GetFullPath($Path)
    while ($walk) {
        if ((Test-Path -LiteralPath $walk) -and ((Get-Item -LiteralPath $walk -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw ('Refusing a redirected installation path: ' + $walk)
        }
        $walk = [IO.Path]::GetDirectoryName($walk)
    }
}
Assert-PlainPath $target
if ([IO.Path]::GetDirectoryName($target) -ne $mods -or !(Test-Path -LiteralPath $exe -PathType Leaf) -or !(Test-Path -LiteralPath $runtime -PathType Leaf) -or !(Test-Path -LiteralPath $pak02 -PathType Leaf) -or !(Test-Path -LiteralPath $mods -PathType Container)) {
    throw 'Select the supported Playtest installation with compatible UE4SS already installed.'
}
$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'package-manifest.json') -Raw | ConvertFrom-Json
if ($manifest.mod_name -ne $modName -or $manifest.version -ne '1.0.6' -or
    $manifest.exe_sha256 -ne '290760a7b8c57d4a841fb3484f3159aec8f3164cb9a797e185c60f851b51f57d' -or
    $manifest.pak02_sha256 -ne '1bd834d1bd5992e8c65436b21687527a53c3ad2e58aa7651e877a876738978ea' -or
    $manifest.ue4ss_sha256 -ne 'fe439e413adeb048b38243a0e3ea878459b7f879237e20b56845ea121f5316e5') {
    throw 'Unrecognized package identity.'
}
if ((Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.exe_sha256 -or
    (Get-FileHash -LiteralPath $pak02 -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.pak02_sha256 -or
    (Get-FileHash -LiteralPath $runtime -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.ue4ss_sha256) {
    throw 'Unsupported Playtest executable, signed script package or UE4SS version; nothing installed.'
}
$payload = @('Scripts\main.lua', 'Scripts\fd_experiment_anywhere_v04.dll', 'LICENSE-UE4SS.txt', 'LICENSE-MINHOOK.txt')
if (@($manifest.payload.PSObject.Properties).Count -ne $payload.Count) { throw 'Unexpected package payload.' }
foreach ($relative in $payload) {
    $source = Join-Path $PSScriptRoot ($modName + '\' + $relative)
    Assert-PlainPath $source
    $property = $manifest.payload.PSObject.Properties[$relative]
    if (!$property -or !(Test-Path -LiteralPath $source -PathType Leaf) -or
        (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant() -ne $property.Value) {
        throw ('Payload integrity check failed: ' + $relative)
    }
}
$modsFile = Join-Path $mods 'mods.txt'
if ((Test-Path -LiteralPath $modsFile) -and @(Get-Content -LiteralPath $modsFile | Where-Object { $_ -match '^\s*fd_experiment_anywhere\s*:\s*0(?:\s|;|$)' }).Count -gt 0) {
    throw 'mods.txt explicitly disables this Mod. Remove that override manually before installation.'
}
$stateFile = Join-Path $target 'install-state.json'
if (Test-Path -LiteralPath $target) {
    if (!(Test-Path -LiteralPath $stateFile -PathType Leaf)) { throw 'An unrecognized Mod directory already exists; refusing overwrite.' }
    $existing = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
    if ($existing.mod_name -ne $modName -or $existing.game_root -ne $root -or
        (Resolve-Path -LiteralPath $target).ProviderPath -ne $target) { throw 'Existing Mod ownership does not match.' }
    # Refuse links inside the owned tree before recursive backup or writes.
    foreach ($entry in Get-ChildItem -LiteralPath $target -Force -Recurse) {
        if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Owned Mod contains a redirected path.' }
    }
}
$running = @(Get-CimInstance Win32_Process -Filter "Name = 'Paralogue-Win64-Shipping.exe'" | Where-Object { $_.ExecutablePath -eq $exe })
if ($running.Count -gt 0 -and !$DryRun) {
    if (!$StageForNextLaunch) { throw 'Close the game manually, or use -StageForNextLaunch for the next manual launch.' }
    # The new filename permits staging without replacing loaded v01/v02/v03 helpers.
    $nativeDestination = Join-Path $target 'Scripts\fd_experiment_anywhere_v04.dll'
    if ((Test-Path -LiteralPath $nativeDestination) -and
        (Get-FileHash -LiteralPath $nativeDestination -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.payload.'Scripts\fd_experiment_anywhere_v04.dll') {
        throw 'Installed native DLL differs; close the game manually before updating it.'
    }
}
if ($DryRun) { Write-Output 'Exact Playtest, signed script package, UE4SS, payload and owned destination verified. No changes made.'; return }
$backupRoot = [IO.Path]::GetFullPath((Join-Path $root 'FDExperimentAnywhere-backups'))
Assert-PlainPath $backupRoot
$backup = Join-Path $backupRoot ('install-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'))
New-Item -ItemType Directory -Path $backup -Force | Out-Null
if (Test-Path -LiteralPath $target) { Copy-Item -LiteralPath $target -Destination (Join-Path $backup $modName) -Recurse }
foreach ($relative in $payload) {
    $destination = Join-Path $target $relative
    if ($relative.EndsWith('.dll') -and (Test-Path -LiteralPath $destination) -and
        (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant() -eq $manifest.payload.$relative) { continue }
    New-Item -ItemType Directory -Path ([IO.Path]::GetDirectoryName($destination)) -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot ($modName + '\' + $relative)) -Destination $destination -Force
}
$state = [ordered]@{ mod_name=$modName; version=$manifest.version; game_root=$root; payload=$manifest.payload; install_backup=$backup; runtime_verified=$false }
[IO.File]::WriteAllText($stateFile, ($state | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
# UE4SS discovers independent Mods with enabled.txt; shared mods.txt stays untouched.
[IO.File]::WriteAllText((Join-Path $target 'enabled.txt'), '', [Text.UTF8Encoding]::new($false))
if ($StageForNextLaunch) {
    $trigger = Join-Path $target 'Scripts\reload-trigger.txt'
    [IO.File]::WriteAllText($trigger, ([DateTimeOffset]::UtcNow.ToString('o') + '-' + [Guid]::NewGuid().ToString('N').Substring(0, 8) + "`n"), [Text.UTF8Encoding]::new($false))
    Write-Output ('Staged experiment placement update and wrote hot-reload trigger. Backup: ' + $backup)
} else {
    Write-Output ('Installed experiment placement candidate for the next manual launch. Backup: ' + $backup)
}
Write-Output 'No game process, UI, shared UE4SS settings or other Mod was changed.'
