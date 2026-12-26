# Run from the repository root, using an existing T4 session created for this run.
param([Parameter(Mandatory)][ValidatePattern('^kana-rd[0-9]+$')][string]$Session)
$ErrorActionPreference = 'Stop'
$cli = '/home/yuuma/.local/bin/colab'
$root = '/mnt/c/workfile/kana-rewriter'
$inputFile = 'build/mailplus-fit.py'
if ((Get-FileHash $inputFile).Hash -ne '54F9916465AF65659EB2AFE096C68DCDC7F804D3E85F0DABAB164A8B784EC1D4') {
    throw 'Training payload differs from the original run.'
}

function Receive-MailplusCheckpoint([string]$Destination) {
    $remote = '/content/mini-mailplus.npz'
    for ($attempt=1; $attempt -le 3; $attempt++) {
        wsl.exe -d Ubuntu -- $cli --auth=adc download -s $Session $remote "$root/build/$Destination.partial"
        if ($LASTEXITCODE -eq 0) {
            & .venv/Scripts/python.exe -c "import numpy as np,sys; f=np.load(sys.argv[1]); assert len(f.files)==252 and all(np.isfinite(f[k]).all() for k in f.files) and any(np.any(f[k]) for k in f.files if k.endswith('lora_b'))" "build/$Destination.partial"
            if ($LASTEXITCODE -eq 0) {
                Move-Item -LiteralPath "build/$Destination.partial" -Destination "build/$Destination.npz" -Force
                return
            }
        }
        Start-Sleep -Seconds 5
    }
    throw "Checkpoint could not be verified: $Destination"
}

try {
    wsl.exe -d Ubuntu -- $cli --auth=adc upload -s $Session "$root/$inputFile" /content/mailplus-fit.py
    if ($LASTEXITCODE -ne 0) { throw 'Upload failed' }
    wsl.exe -d Ubuntu -- $cli --auth=adc exec -s $Session --timeout 600 -f "$root/scripts/mini_load.py"
    if ($LASTEXITCODE -ne 0) { throw 'Model loading failed' }
    $best = [double]::PositiveInfinity
    $last = 0
    $runner = 'exec(open("/content/mailplus-fit.py",encoding="utf8").read()); print("FIT_COMPLETE",flush=True)'
    $log = "build/$Session-train.log"
    $runner | wsl.exe -d Ubuntu -- $cli --auth=adc exec -s $Session --timeout 1800 |
        Tee-Object -FilePath $log | ForEach-Object {
            Write-Output $_
            if ($_ -match '^([0-9]+)\s+([0-9]+\.[0-9]+)\s*$') {
                $last = [int]$Matches[1]
                $score = [double]$Matches[2]
                if ($score -lt $best) {
                    $best = $score
                    if ($last -gt 0) {
                        Start-Sleep -Seconds 2
                        try { Receive-MailplusCheckpoint "$Session-step-$last" }
                        catch { Write-Warning $_ }
                    }
                }
            }
        }
    if ($last -lt 625 -or -not (Select-String -LiteralPath $log -SimpleMatch 'FIT_COMPLETE' -Quiet)) {
        throw 'No completion marker was received.'
    }
    Receive-MailplusCheckpoint "mini-mailplus-final"
} finally {
    wsl.exe -d Ubuntu -- $cli --auth=adc stop -s $Session
}
