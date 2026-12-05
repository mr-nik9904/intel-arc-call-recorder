# Call Recorder uninstaller: stops the process, removes the scheduled task and ~/.call-recorder.
# Your call recordings (Documents\Созвоны / Documents\Calls) and transcripts in Downloads are preserved.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:USERPROFILE '.call-recorder'

Write-Output '== Stopping Call Recorder'
$task = Get-ScheduledTask -TaskName 'Call Recorder' -ErrorAction SilentlyContinue
if ($task) {
    Stop-ScheduledTask -TaskName 'Call Recorder' -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName 'Call Recorder' -Confirm:$false
}
$procs = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*-m call_recorder*' }
foreach ($p in $procs) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
if ($procs) { Start-Sleep -Milliseconds 500 }

if (Test-Path $root) {
    Write-Output "== Removing $root"
    Remove-Item $root -Recurse -Force
}

Write-Output 'Done. Your recordings in Documents and transcripts in Downloads were not touched.'
