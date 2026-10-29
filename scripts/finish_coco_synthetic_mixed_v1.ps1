param(
    [Parameter(Mandatory = $true)][int]$TrainingProcessId
)

# Wait for training, then select by real validation and evaluate fixed real tests.
# Stop if training ended before 30 epochs. Source data is read-only.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$comparisonScript = Join-Path $PSScriptRoot 'compare_coco_synthetic_mixed_v1.py'
$runRoot = Join-Path $projectRoot 'runs\coco_synthetic_mixed_v1'
$runDir = Join-Path $runRoot 'yolo11s_coco_real_synthetic30'
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot 'Ultralytics'
$env:TORCH_HOME = Join-Path $projectRoot '.cache\torch'
$env:MPLCONFIGDIR = Join-Path $projectRoot '.cache\matplotlib'
Set-Location -LiteralPath $projectRoot

Write-Output "Waiting for training PID $TrainingProcessId"
while (Get-Process -Id $TrainingProcessId -ErrorAction SilentlyContinue) {
    Start-Sleep -Seconds 20
}

$resultsPath = Join-Path $runDir 'results.csv'
if (-not (Test-Path -LiteralPath $resultsPath)) {
    throw "Missing training results: $resultsPath"
}
$epochCount = @(Import-Csv -LiteralPath $resultsPath).Count
if ($epochCount -ne 30) {
    throw "Training ended before 30 epochs: $epochCount"
}
$checkpointCount = @(Get-ChildItem -LiteralPath (Join-Path $runDir 'weights') -Filter 'epoch*.pt' -File).Count
if ($checkpointCount -ne 30) {
    throw "Expected 30 checkpoints, found $checkpointCount"
}

Write-Output 'Training complete. Starting validation and fixed test evaluation.'
$evaluationLog = Join-Path $runRoot 'evaluation.log'
& $python $comparisonScript evaluate *> $evaluationLog
if ($LASTEXITCODE -ne 0) {
    throw "Evaluation failed: $evaluationLog"
}
& $python $comparisonScript report
if ($LASTEXITCODE -ne 0) {
    throw "Report failed: exit $LASTEXITCODE"
}
Write-Output 'Complete: reports\coco_synthetic_mixed_v1.md'
