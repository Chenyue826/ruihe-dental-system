$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$adcRoot = Split-Path -Parent $PSScriptRoot
$picker = New-Object System.Windows.Forms.OpenFileDialog
$picker.Title = 'Select an ADC database backup'
$picker.Filter = 'ADC SQLite backup (*.sqlite)|*.sqlite'
$picker.InitialDirectory = Join-Path $adcRoot 'data'
if ($picker.ShowDialog() -ne 'OK') { exit }
$answer = [System.Windows.Forms.MessageBox]::Show(
    'Restore this backup into a NEW database and restart ADC? The current database will be retained and backed up. All users must log in again.',
    'ADC restore', 'YesNo', 'Question')
if ($answer -ne 'Yes') { exit }
$source = (& wsl.exe --exec wslpath -u $picker.FileName).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Could not convert the selected backup path.' }
& wsl.exe --cd $adcRoot --exec .venv/bin/python manage_service.py restore --source $source
if ($LASTEXITCODE -ne 0) { throw 'Restore did not complete. See the output above.' }
[System.Windows.Forms.MessageBox]::Show('Restore completed. Open the ADC website and log in again.', 'ADC restore') | Out-Null
