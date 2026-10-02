[CmdletBinding()]
param([string]$GameRoot = 'D:\SteamLibrary\steamapps\common\Operation Lovecraft Fallen Doll Playtest', [switch]$DryRun)
$ErrorActionPreference = 'Stop'
$name = 'fd_firstperson_stabilizer'
$root = [IO.Path]::GetFullPath($GameRoot).TrimEnd('\')
$exe = Join-Path $root 'Paralogue\Binaries\Win64\Paralogue-Win64-Shipping.exe'
$mods = [IO.Path]::GetFullPath((Join-Path $root 'Paralogue\Binaries\Win64\ue4ss\Mods'))
$target = [IO.Path]::GetFullPath((Join-Path $mods $name))
if (!(Test-Path -LiteralPath $target)) { Write-Output 'Independent first-person Mod is absent.'; return }
$state = Get-Content -LiteralPath (Join-Path $target 'install-state.json') -Raw | ConvertFrom-Json
if ($state.schema -ne 1 -or $state.name -ne $name -or $state.game_root -ne $root -or
    [IO.Path]::GetDirectoryName($target) -ne $mods -or (Resolve-Path -LiteralPath $target).ProviderPath -ne $target -or
    ((Get-Item -LiteralPath $target).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    ((Get-Item -LiteralPath $mods).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Mod ownership check failed; nothing changed.' }
$running = @(Get-CimInstance Win32_Process -Filter "Name = 'Paralogue-Win64-Shipping.exe'" | Where-Object { $_.ExecutablePath -eq $exe })
if ($running.Count -gt 0 -and !$DryRun) { throw 'Close Playtest manually before uninstalling.' }
if ($DryRun) { Write-Output 'Verified owned Mod directory. No changes made.'; return }
$backup = Join-Path $root ('FDFirstPerson-backups\uninstall-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'))
New-Item -ItemType Directory -Path $backup -Force | Out-Null
$modsFile = Join-Path $mods 'mods.txt'
$before = if (Test-Path -LiteralPath $modsFile) { [IO.File]::ReadAllText($modsFile) } else { '' }
if (Test-Path -LiteralPath $modsFile) { Copy-Item -LiteralPath $modsFile -Destination (Join-Path $backup 'mods-before.txt') }
$lines = @($before -split '\r?\n' | Where-Object { $_ -notmatch '^\s*fd_firstperson_stabilizer\s*:' })
if (@($state.previous_mod_lines).Count -gt 0) { $lines += @($state.previous_mod_lines) }
else { $lines += 'fd_firstperson_stabilizer : 0' }
Move-Item -LiteralPath $target -Destination (Join-Path $backup $name)
try {
    $temporaryMods = Join-Path $mods ('fd-firstperson-mods-' + [guid]::NewGuid().ToString('N') + '.tmp')
    [IO.File]::WriteAllLines($temporaryMods, $lines, [Text.UTF8Encoding]::new($false))
    if (Test-Path -LiteralPath $modsFile) { [IO.File]::Replace($temporaryMods, $modsFile, (Join-Path $backup 'mods-atomic-before.txt')) }
    else { [IO.File]::Move($temporaryMods, $modsFile) }
}
catch {
    Move-Item -LiteralPath (Join-Path $backup $name) -Destination $target
    throw
}
Write-Output ('Uninstalled; scripts, config and diagnostic files preserved: ' + $backup)
