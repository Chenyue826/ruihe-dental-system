param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$adcRoot = Split-Path -Parent $PSScriptRoot
$adcStartup = [Environment]::GetFolderPath('Startup')
$adcLink = Join-Path $adcStartup 'ADC-Clinic.lnk'
$adcShell = New-Object -ComObject WScript.Shell
if (Test-Path $adcLink) {
    $existing = $adcShell.CreateShortcut($adcLink)
    if (-not $existing.Arguments.Contains($adcRoot)) { throw 'An ADC startup entry for a different folder already exists; it was not changed.' }
}
if ($Remove) {
    if (Test-Path $adcLink) { Remove-Item -LiteralPath $adcLink }
    Write-Host 'ADC sign-in startup removed. Current server was not stopped.'
    exit
}
# User-level Windows sign-in startup; no administrator or firewall changes.
$adcShell = New-Object -ComObject WScript.Shell
$adcShortcut = $adcShell.CreateShortcut($adcLink)
$adcShortcut.TargetPath = Join-Path $env:WINDIR 'System32\wsl.exe'
$adcShortcut.Arguments = '--cd "' + $adcRoot + '" --exec bash ./start.sh background'
$adcShortcut.WorkingDirectory = $adcRoot
$adcShortcut.WindowStyle = 7
$adcShortcut.Description = 'ADC clinic background service at Windows sign-in'
$adcShortcut.Save()
Write-Host ('Installed: ' + $adcLink)
Write-Host 'Starts after Windows sign-in. Does not keep the computer awake.'
