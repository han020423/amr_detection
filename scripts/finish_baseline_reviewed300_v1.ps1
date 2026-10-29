param(
    [Parameter(Mandatory = $true)][int]$TrainingProcessId
)

# Wait for the exact training process. Never evaluate an incomplete 30-epoch run.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$comparison = Join-Path $PSScriptRoot 'compare_baseline_reviewed300_v1.py'
$runRoot = Join-Path $projectRoot 'runs\coco_synthetic_mixed_reviewed300_v1'
$runDir = Join-Path $runRoot 'yolo11s_coco_real_synthetic_reviewed300_30'
$statusPath = Join-Path $runRoot 'completion_status.txt'
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot 'Ultralytics'
$env:TORCH_HOME = Join-Path $projectRoot '.cache\torch'
$env:MPLCONFIGDIR = Join-Path $projectRoot '.cache\matplotlib'
Set-Location -LiteralPath $projectRoot

try {
    Set-Content -LiteralPath $statusPath -Value "training pid=$TrainingProcessId" -Encoding UTF8
    while (Get-Process -Id $TrainingProcessId -ErrorAction SilentlyContinue) {
        Start-Sleep -Seconds 20
    }
    $results = Join-Path $runDir 'results.csv'
    if (-not (Test-Path -LiteralPath $results)) {
        throw "Training results missing: $results"
    }
    $rows = @(Import-Csv -LiteralPath $results).Count
    $weights = @(Get-ChildItem -LiteralPath (Join-Path $runDir 'weights') -Filter 'epoch*.pt' -File).Count
    if ($rows -ne 30 -or $weights -ne 30) {
        throw "Training incomplete: result rows=$rows, checkpoints=$weights"
    }
    Set-Content -LiteralPath $statusPath -Value 'evaluating' -Encoding UTF8
    & $python $comparison evaluate *> (Join-Path $runRoot 'evaluation.log')
    if ($LASTEXITCODE -ne 0) {
        throw "Evaluation failed: see $runRoot\evaluation.log"
    }
    & $python $comparison report *> (Join-Path $runRoot 'report.log')
    if ($LASTEXITCODE -ne 0) {
        throw "Report failed: see $runRoot\report.log"
    }
    Set-Content -LiteralPath $statusPath -Value 'complete' -Encoding UTF8
} catch {
    Set-Content -LiteralPath $statusPath -Value "failed: $_" -Encoding UTF8
    throw
}
