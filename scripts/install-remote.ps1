# Bootstrap installer: clone or update Call Recorder, then run scripts\install.ps1.
# Safe to re-run. No admin rights needed.
# Usage:
#   irm https://raw.githubusercontent.com/mr-nik9904/intel-arc-call-recorder/main/scripts/install-remote.ps1 -OutFile "$env:TEMP\install-call-recorder.ps1"
#   powershell -ExecutionPolicy Bypass -File "$env:TEMP\install-call-recorder.ps1"
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$repoUrl = 'https://github.com/mr-nik9904/intel-arc-call-recorder.git'
$root = Join-Path $env:USERPROFILE '.call-recorder'
$app = Join-Path $root 'app'

function Step([string]$Text) { Write-Output "== $Text" }
function Fail([string]$Text) { Write-Output "ERROR: $Text"; exit 1 }

Step 'Checking git'
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Fail 'git not found (https://git-scm.com/download/win)' }

Step 'Checking uv'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Invoke-RestMethod 'https://astral.sh/uv/install.ps1' | Invoke-Expression
    $env:Path = (Join-Path $env:USERPROFILE '.local\bin') + ';' + (Join-Path $env:USERPROFILE '.cargo\bin') + ';' + $env:Path
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { Fail 'uv was installed but is not available; open a new terminal and run the script again' }
}

if (Test-Path (Join-Path $app '.git')) {
    Step 'Updating the existing checkout'
    git -C $app pull --ff-only
    if ($LASTEXITCODE) { Fail 'git pull failed (local changes in the checkout?)' }
} elseif (Test-Path $app) {
    Fail "$app already exists and is not a git checkout; remove it and run the script again"
} else {
    Step 'Cloning the repository'
    New-Item -ItemType Directory -Force $root | Out-Null
    git clone $repoUrl $app
    if ($LASTEXITCODE) { Fail 'git clone failed' }
}

Step 'Running the installer'
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $app 'scripts\install.ps1')
exit $LASTEXITCODE
