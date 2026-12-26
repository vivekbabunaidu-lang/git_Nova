$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
$app = Join-Path $root "app.py"
if (!(Test-Path $pythonw)) {
    throw "Python environment not found. Complete INSTALLATION.txt first."
}
$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$app`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Days 0)
Register-ScheduledTask -TaskName "NOVA Assistant" -Action $action -Trigger $trigger -Settings $settings -Description "Starts the local NOVA assistant after Windows sign-in." -Force | Out-Null
Write-Host "NOVA startup task installed. It will start at your next Windows sign-in."
