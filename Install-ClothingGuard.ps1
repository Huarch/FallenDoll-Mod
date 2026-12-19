[CmdletBinding()]
param(
    [string]$GameRoot = 'D:\SteamLibrary\steamapps\common\Operation Lovecraft Fallen Doll Playtest',
    [switch]$StageForNextLaunch,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($GameRoot).TrimEnd('\')
$exe = Join-Path $root 'Paralogue\Binaries\Win64\Paralogue-Win64-Shipping.exe'
$mods = Join-Path $root 'Paralogue\Binaries\Win64\ue4ss\Mods'
$target = [IO.Path]::GetFullPath((Join-Path $mods 'fd_clothing_guard'))
$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'package-manifest.json') -Raw | ConvertFrom-Json
$bundledUE4SS = Test-Path -LiteralPath (Join-Path $PSScriptRoot 'ue4ss-runtime-manifest.json')
if ($root -notmatch 'Playtest' -or !(Test-Path -LiteralPath $exe) -or (!(Test-Path -LiteralPath $mods) -and !$bundledUE4SS)) {
    throw 'Select the exact supported Playtest installation; use the complete package if UE4SS is not installed.'
}
if ([IO.Path]::GetDirectoryName($target) -ne [IO.Path]::GetFullPath($mods)) { throw 'Invalid owned Mod directory.' }
if ($manifest.exe_sha256 -and (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.exe_sha256) {
    throw 'Unsupported executable; nothing installed.'
}
$pak02 = Join-Path $root 'Paralogue\Content\Paks\Pak02.pak'
if ($manifest.pak02_sha256 -and (!(Test-Path -LiteralPath $pak02) -or (Get-FileHash -LiteralPath $pak02 -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.pak02_sha256)) {
    throw 'Unsupported script package; nothing installed.'
}
if (Test-Path -LiteralPath (Join-Path $root 'Paralogue\Content\Paks\zzzzFDLocalWardrobe_100_P.pak')) {
    throw 'Remove the withdrawn signature-invalid wardrobe PAK first; nothing installed.'
}
$payload = @('Scripts\main.lua','Scripts\compatibility.lua','Scripts\catalogue.lua','Scripts\component_presets.lua','Scripts\lobby_materials.lua','Scripts\local_experiments.lua','Scripts\fd_local_experiments_v01.dll','Scripts\notifications.lua','Scripts\json.lua','Scripts\wardrobe.lua','Scripts\suit_state.lua','Scripts\outfit_state.lua','Scripts\room_sync.lua','Scripts\dance.lua','Scripts\events.lua','Scripts\owned.lua','Scripts\controller.lua','Scripts\storage.lua','Scripts\overlay.lua','Scripts\arrays.lua','Scripts\object_cache.lua','Scripts\presets.lua','Scripts\fd_clothing_guard_v05.dll','Scripts\poses.lua','Scripts\fd_pose_unlock_v04.dll','Scripts\appearance.lua','Scripts\customization.lua','Scripts\tattoos.lua','Scripts\auto_mode.lua','Scripts\fd_appearance_local_v02.dll','LICENSE-MinHook.txt','LICENSE-json.txt')
if (@($manifest.payload.PSObject.Properties).Count -ne $payload.Count) { throw 'Unexpected package payload.' }
foreach ($relative in $payload) {
    $property = $manifest.payload.PSObject.Properties[$relative]
    if (!$property -or (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot ('fd_clothing_guard\' + $relative)) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $property.Value) {
        throw ('Payload integrity check failed: ' + $relative)
    }
}
$running = @(Get-CimInstance Win32_Process -Filter "Name = 'Paralogue-Win64-Shipping.exe'" | Where-Object { $_.ExecutablePath -eq $exe })
if ($running.Count -gt 0 -and !$DryRun) {
    if (!$StageForNextLaunch) { throw 'Close the game manually, or stage the new Mod with -StageForNextLaunch.' }
    if (Test-Path -LiteralPath $target) {
        $localExpHelper = Join-Path $target 'Scripts\fd_local_experiments_v01.dll'
        if ((Test-Path -LiteralPath $localExpHelper) -and
            (Get-FileHash -LiteralPath $localExpHelper).Hash.ToLowerInvariant() -ne $manifest.payload.'Scripts\fd_local_experiments_v01.dll') {
            throw 'Local experiments native DLL differs; close the game manually before updating.'
        }
        $appearanceHelper = Join-Path $target 'Scripts\fd_appearance_local_v02.dll'
        if ((Test-Path -LiteralPath $appearanceHelper) -and
            (Get-FileHash -LiteralPath $appearanceHelper).Hash.ToLowerInvariant() -ne $manifest.payload.'Scripts\fd_appearance_local_v02.dll') {
            throw 'Appearance native DLL differs; close the game manually before updating.'
        }
        $newHelper = Join-Path $target 'Scripts\fd_pose_unlock_v04.dll'
        if ((Test-Path -LiteralPath $newHelper) -and
            (Get-FileHash -LiteralPath $newHelper).Hash.ToLowerInvariant() -ne $manifest.payload.'Scripts\fd_pose_unlock_v04.dll') {
            throw 'Pose/role native DLL differs; close the game manually before updating.'
        }
        $installedDll = Join-Path $target 'Scripts\fd_clothing_guard_v05.dll'
        if (Test-Path -LiteralPath $installedDll) {
            if ((Get-FileHash -LiteralPath $installedDll).Hash.ToLowerInvariant() -ne $manifest.payload.'Scripts\fd_clothing_guard_v05.dll') {
                throw 'Native DLL differs; close the game manually before updating.'
            }
        } else {
            # A versioned NEW filename does not replace the pinned v0.3 DLL.
            # Only this recognized previous installation can use the transition.
            $previous = Join-Path $target 'Scripts\fd_clothing_guard_v04.dll'
            $record = Get-Content -LiteralPath (Join-Path $target 'install-state.json') -Raw | ConvertFrom-Json
            if ($record.version -notlike '0.8.*' -or !(Test-Path -LiteralPath $previous) -or
                $record.payload.'Scripts\fd_clothing_guard_v04.dll' -ne 'a5acd4906fcd52717b72e8d202231eaffc3c550dd82a31b61ad895288011f775' -or
                (Get-FileHash -LiteralPath $previous).Hash.ToLowerInvariant() -ne 'a5acd4906fcd52717b72e8d202231eaffc3c550dd82a31b61ad895288011f775') {
                throw 'Unrecognized previous native DLL; close the game manually before updating.'
            }
        }
    }
}
if ((Test-Path -LiteralPath $target) -and !(Test-Path -LiteralPath (Join-Path $target 'install-state.json'))) {
    throw 'An unrecognized Mod directory already exists; refusing to overwrite it.'
}
if (Test-Path -LiteralPath $target) {
    $existing = Get-Content -LiteralPath (Join-Path $target 'install-state.json') -Raw | ConvertFrom-Json
    if ($existing.game_root -ne $root -or (Resolve-Path -LiteralPath $target).ProviderPath -ne $target -or
        ((Get-Item -LiteralPath $target).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Existing Mod ownership or resolved target does not match; refusing overwrite.'
    }
}
if ($bundledUE4SS) { & (Join-Path $PSScriptRoot 'Install-UE4SS.ps1') -GameRoot $root -DryRun }
if ($DryRun) { Write-Output 'Exact Playtest and payload verified. No installation or game action performed.'; return }
if ($bundledUE4SS) { & (Join-Path $PSScriptRoot 'Install-UE4SS.ps1') -GameRoot $root }
$backup = Join-Path $root ('FDClothingGuard-backups\install-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'))
New-Item -ItemType Directory -Path $backup -Force | Out-Null
$modsFile = Join-Path $mods 'mods.txt'
$lines = if (Test-Path -LiteralPath $modsFile) { @(Get-Content -LiteralPath $modsFile) } else { @() }
if (Test-Path -LiteralPath $modsFile) { Copy-Item -LiteralPath $modsFile -Destination (Join-Path $backup 'mods-before.txt') }
if (Test-Path -LiteralPath $target) { Copy-Item -LiteralPath $target -Destination (Join-Path $backup 'fd_clothing_guard') -Recurse }
foreach ($relative in $payload) {
    $destination = Join-Path $target $relative
    # A pinned, byte-identical native DLL stays untouched during Lua-only staging.
    if ($relative.EndsWith('.dll') -and (Test-Path -LiteralPath $destination) -and
        (Get-FileHash -LiteralPath $destination).Hash.ToLowerInvariant() -eq $manifest.payload.$relative) { continue }
    New-Item -ItemType Directory -Path ([IO.Path]::GetDirectoryName($destination)) -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot ('fd_clothing_guard\' + $relative)) -Destination $destination -Force
}
foreach ($conflict in @('fd_unowned_outfit','fd_local_wardrobe')) {
    $enabled = Join-Path $mods ($conflict + '\enabled.txt')
    if (Test-Path -LiteralPath $enabled) { Move-Item -LiteralPath $enabled -Destination (Join-Path $backup ($conflict + '-enabled.txt')) }
}
$state = [ordered]@{ game_root=$root; version=$manifest.version; payload=$manifest.payload; install_backup=$backup; runtime_verified=$false }
[IO.File]::WriteAllText((Join-Path $target 'install-state.json'), ($state | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
# Enable only after every payload file and state are ready.
[IO.File]::WriteAllText((Join-Path $target 'enabled.txt'), '', [Text.UTF8Encoding]::new($false))
$filtered = @($lines | Where-Object { $_ -notmatch '^\s*(fd_clothing_guard|fd_unowned_outfit|fd_local_wardrobe)\s*:' })
$rewritten = [Collections.Generic.List[string]]::new()
$inserted = $false
foreach ($line in $filtered) {
    if (!$inserted -and $line -match '^\s*; Built-in keybinds') {
        $rewritten.Add('fd_unowned_outfit : 0'); $rewritten.Add('fd_local_wardrobe : 0'); $rewritten.Add('fd_clothing_guard : 1'); $inserted=$true
    }
    $rewritten.Add([string]$line)
}
if (!$inserted) { $rewritten.Add('fd_unowned_outfit : 0'); $rewritten.Add('fd_local_wardrobe : 0'); $rewritten.Add('fd_clothing_guard : 1') }
[IO.File]::WriteAllLines($modsFile, $rewritten, [Text.UTF8Encoding]::new($false))
if ($running.Count -gt 0 -and $StageForNextLaunch) {
    $reloadToken = $manifest.version + ':' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff')
    [IO.File]::WriteAllText((Join-Path $target 'Scripts\reload-trigger.txt'), $reloadToken, [Text.UTF8Encoding]::new($false))
    Write-Output ('Staged local wardrobe, pose and role candidate. Backup: ' + $backup)
    Write-Output ('Hot-reload trigger written (' + $reloadToken + '). If v0.8.91+ host is already running, Lua updates apply automatically within ~2 seconds; otherwise restart the game once.')
} else {
    Write-Output ('Staged local wardrobe, pose and role candidate. Backup: ' + $backup)
    Write-Output 'Manual next launch required. No game process or UI was controlled. The Mod is active by default after a manual restart; no Mod shortcuts.'
}
