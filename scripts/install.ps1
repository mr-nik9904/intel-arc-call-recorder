# Call Recorder installer: environment, verified models, config, autostart at Windows logon.
# Safe to re-run: stops any running instance, updates the package, verifies/downloads models. No admin rights needed.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\install.ps1
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$repo = Resolve-Path (Join-Path $PSScriptRoot '..')
$root = Join-Path $env:USERPROFILE '.call-recorder'
$venv = Join-Path $root '.venv'
$models = Join-Path $root 'models'
$python = Join-Path $venv 'Scripts\python.exe'

$VAD_URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx'
$VAD_SHA256 = '9E2449E1087496D8D4CABA907F23E0BD3F78D91FA552479BB9C23AC09CBB1FD6'
$VOICE_URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34.onnx'
$VOICE_SHA256 = 'E9848563DA86F263117134DFD7AD63C92355B37DE492B55E325400C9D9C39012'

function Step([string]$Text) { Write-Output "== $Text" }
function Fail([string]$Text) { Write-Output "ERROR: $Text"; exit 1 }

function Test-GuiPythonw([string]$Path) {
    if (-not (Test-Path $Path)) { return $false }
    $bytes = [IO.File]::ReadAllBytes($Path)
    $pe = [BitConverter]::ToInt32($bytes, 0x3C)
    $subsystem = [BitConverter]::ToUInt16($bytes, $pe + 0x18 + 0x44)
    return $subsystem -eq 2
}

function Stop-RunningRecorder {
    $task = Get-ScheduledTask -TaskName 'Call Recorder' -ErrorAction SilentlyContinue
    if ($task) { Stop-ScheduledTask -TaskName 'Call Recorder' -ErrorAction SilentlyContinue }
    $procs = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like '*-m call_recorder*' }
    foreach ($p in $procs) {
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    }
    if ($procs) { Start-Sleep -Milliseconds 500 }
}

function Download-Verified([string]$Url, [string]$Target, [string]$ExpectedSha256) {
    if (Test-Path $Target) {
        $hash = (Get-FileHash -Path $Target -Algorithm SHA256).Hash
        if ($hash -eq $ExpectedSha256) { return }
        Write-Output "Checksum mismatch for $Target — re-downloading"
    }
    $tmp = "$Target.tmp"
    Invoke-WebRequest $Url -OutFile $tmp -UseBasicParsing
    $hash = (Get-FileHash -Path $tmp -Algorithm SHA256).Hash
    if ($hash -ne $ExpectedSha256) {
        Remove-Item $tmp -Force -ErrorAction SilentlyContinue
        Fail "SHA256 mismatch for $Target (expected $ExpectedSha256, got $hash)"
    }
    Move-Item -Path $tmp -Destination $Target -Force
}

Step 'Stopping existing Call Recorder instance (if running)'
Stop-RunningRecorder

Step 'Python environment'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { Fail 'uv not found (https://docs.astral.sh/uv/)' }
New-Item -ItemType Directory -Force $models | Out-Null
if ((Test-Path $venv) -and -not (Test-GuiPythonw (Join-Path $venv 'Scripts\pythonw.exe'))) {
    Write-Output 'Recreating the environment: its pythonw.exe opens a console window'
    Remove-Item $venv -Recurse -Force
}
if (-not (Test-Path $python)) {
    $base = (uv python find 3.12).Trim()
    if ($LASTEXITCODE -or -not $base) { Fail 'Python 3.12 not found (uv python find)' }
    & $base -m venv $venv
    if ($LASTEXITCODE) { Fail 'venv creation' }
}
$env:VIRTUAL_ENV = $venv
uv pip install -e $repo --quiet; if ($LASTEXITCODE) { Fail 'package installation' }

Step 'Speech recognition model (Whisper large-v3-turbo int8, ~1 GB)'
$asr = Join-Path $models 'whisper-large-v3-turbo-int8-ov'
if (-not (Test-Path (Join-Path $asr 'openvino_encoder_model.xml'))) {
    & $python -c "from huggingface_hub import snapshot_download; snapshot_download('OpenVINO/whisper-large-v3-turbo-int8-ov', local_dir=r'$asr')"
    if ($LASTEXITCODE) { Fail 'speech recognition model download' }
}

Step 'Voice activity detector and speaker model (with SHA256 verification)'
Download-Verified $VAD_URL (Join-Path $models 'silero_vad.onnx') $VAD_SHA256
Download-Verified $VOICE_URL (Join-Path $models 'wespeaker_resnet34.onnx') $VOICE_SHA256

Step 'Settings'
$config = Join-Path $root 'config.toml'
if (-not (Test-Path $config)) { Copy-Item (Join-Path $repo 'config.example.toml') $config }

Step 'Diagnostics (--doctor)'
& $python -m call_recorder --doctor
if ($LASTEXITCODE) { Write-Output 'WARNING: --doctor reported issues (see above); check drivers or config.toml' }

Step 'Autostart at Windows logon'
$pythonw = Join-Path $venv 'Scripts\pythonw.exe'
$action = New-ScheduledTaskAction -Execute $pythonw -Argument '-m call_recorder' -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -Priority 4
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Call Recorder' -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Force | Out-Null

Step 'Starting'
Start-ScheduledTask -TaskName 'Call Recorder'
Write-Output "Done. Look for the tray icon; settings: $config, logs: $root\logs\app.log"
