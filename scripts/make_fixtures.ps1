# Генерация тестовых WAV голосами Windows (16 кГц, моно, 16 бит) в tests/fixtures.
# Запуск: powershell -File scripts/make_fixtures.ps1
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$out = Join-Path $PSScriptRoot '..\tests\fixtures'
New-Item -ItemType Directory -Force $out | Out-Null
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)

function Save-Speech([string]$Voice, [string]$Text, [string]$Name) {
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        $synth.SelectVoice($Voice)
        $path = Join-Path $out $Name
        $synth.SetOutputToWaveFile($path, $format)
        $synth.Speak($Text)
        Write-Output "создан $Name"
    } finally {
        $synth.Dispose()
    }
}

Save-Speech 'Microsoft Irina Desktop' 'Добрый день, давайте обсудим план работ на следующую неделю.' 'ru_irina_a.wav'
Save-Speech 'Microsoft Irina Desktop' 'Хорошо, я подготовлю смету и отправлю её завтра утром.' 'ru_irina_b.wav'
Save-Speech 'Microsoft Zira Desktop' 'Sounds good to me, let us also check the budget and the deadline for the second stage.' 'zira_c.wav'
