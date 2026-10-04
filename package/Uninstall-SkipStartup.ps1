[CmdletBinding()]
param([string]$GameRoot='D:\SteamLibrary\steamapps\common\Operation Lovecraft Fallen Doll Playtest')
$ErrorActionPreference='Stop'
$root=[IO.Path]::GetFullPath($GameRoot).TrimEnd('\')
$mods=[IO.Path]::GetFullPath((Join-Path $root 'Paralogue\Binaries\Win64\ue4ss\Mods'))
$target=[IO.Path]::GetFullPath((Join-Path $mods 'fd_skip_startup'))
function Assert-PlainPath([string]$Path) {
    $walk=[IO.Path]::GetFullPath($Path)
    while ($walk) {
        if ((Test-Path -LiteralPath $walk) -and ((Get-Item -LiteralPath $walk -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw ('Redirected path: '+$walk) }
        $walk=[IO.Path]::GetDirectoryName($walk)
    }
}
Assert-PlainPath $target
if (!(Test-Path -LiteralPath (Join-Path $target 'install-state.json')) -or [IO.Path]::GetDirectoryName($target) -ne $mods -or (Resolve-Path -LiteralPath $target).ProviderPath -ne $target) { throw 'Owned Mod folder not found.' }
$state=Get-Content -LiteralPath (Join-Path $target 'install-state.json') -Raw | ConvertFrom-Json
if ($state.mod_name -ne 'fd_skip_startup' -or $state.game_root -ne $root) { throw 'Installation owner differs.' }
foreach ($entry in Get-ChildItem -LiteralPath $target -Force -Recurse) {
    if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Owned tree contains a redirected path.' }
}
$exe=Join-Path $root 'Paralogue\Binaries\Win64\Paralogue-Win64-Shipping.exe'
if (@(Get-CimInstance Win32_Process -Filter "Name='Paralogue-Win64-Shipping.exe'" | Where-Object { $_.ExecutablePath -eq $exe }).Count -gt 0) { throw 'Close Playtest manually before uninstalling.' }
$backup=Join-Path $root ('FDSkipStartup-backups\uninstall-'+(Get-Date -Format 'yyyyMMdd-HHmmss-fffffff'))
Assert-PlainPath $backup
New-Item -ItemType Directory -Path $backup -Force | Out-Null
Copy-Item -LiteralPath $target -Destination (Join-Path $backup 'fd_skip_startup') -Recurse
# The absolute resolved target was checked above as this exact owned directory.
Remove-Item -LiteralPath $target -Recurse -Force
Write-Output ('Removed startup Mod; recoverable backup: '+$backup)
