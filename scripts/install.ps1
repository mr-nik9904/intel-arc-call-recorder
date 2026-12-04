# Call Recorder installer: environment, models, config, autostart at Windows logon.
# Safe to re-run: updates the package and downloads whatever is missing. No admin rights needed.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\install.ps1
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$repo = Resolve-Path (Join-Path $PSScriptRoot '..')
$root = Join-Path $env:USERPROFILE '.call-recorder'
$venv = Join-Path $root '.venv'
$models = Join-Path $root 'models'
$python = Join-Path $venv 'Scripts\python.exe'

function Step([string]$Text) { Write-Output "== $Text" }
function Fail([string]$Text) { Write-Output "ERROR: $Text"; exit 1 }

Step 'Python environment'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { Fail 'uv not found (https://docs.astral.sh/uv/)' }
New-Item -ItemType Directory -Force $models | Out-Null
if (-not (Test-Path $python)) { uv venv $venv --python 3.12; if ($LASTEXITCODE) { Fail 'uv venv' } }
$env:VIRTUAL_ENV = $venv
uv pip install -e $repo --quiet; if ($LASTEXITCODE) { Fail 'package installation' }

Step 'Speech recognition model (Whisper large-v3-turbo int8, ~1 GB)'
$asr = Join-Path $models 'whisper-large-v3-turbo-int8-ov'
if (-not (Test-Path (Join-Path $asr 'openvino_encoder_model.xml'))) {
    & $python -c "from huggingface_hub import snapshot_download; snapshot_download('OpenVINO/whisper-large-v3-turbo-int8-ov', local_dir=r'$asr')"
    if ($LASTEXITCODE) { Fail 'speech recognition model download' }
}

Step 'Voice activity detector and speaker model'
$vad = Join-Path $models 'silero_vad.onnx'
if (-not (Test-Path $vad)) {
    Invoke-WebRequest 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx' -OutFile $vad -UseBasicParsing
}
$voice = Join-Path $models 'wespeaker_resnet34.onnx'
if (-not (Test-Path $voice)) {
    $old = Join-Path $env:LOCALAPPDATA 'lbs-transcribe\models\wespeaker_resnet34.onnx'
    if (Test-Path $old) { Copy-Item $old $voice }
    else { Invoke-WebRequest 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34.onnx' -OutFile $voice -UseBasicParsing }
}

Step 'Settings'
$config = Join-Path $root 'config.toml'
if (-not (Test-Path $config)) { Copy-Item (Join-Path $repo 'config.example.toml') $config }

Step 'Autostart at Windows logon'
$pythonw = Join-Path $venv 'Scripts\pythonw.exe'
$action = New-ScheduledTaskAction -Execute $pythonw -Argument '-m call_recorder' -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Call Recorder' -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Force | Out-Null

Step 'Starting'
Start-ScheduledTask -TaskName 'Call Recorder'
Write-Output "Done. Look for the tray icon; the hotkey and log path are in $config and $root\logs\app.log"
