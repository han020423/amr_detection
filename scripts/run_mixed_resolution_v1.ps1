# Run high-resolution training, real-only validation selection, fixed test, and report.
# This helper is ASCII for compatibility with Windows PowerShell 5.1.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$experiment = Join-Path $PSScriptRoot 'compare_mixed_resolution_v1.py'
$runRoot = Join-Path $projectRoot 'runs\coco_synthetic_mixed_resolution_v1'
$trainRoot = Join-Path $runRoot 'yolo11s_coco_mixed960_30'
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot 'Ultralytics'
$env:TORCH_HOME = Join-Path $projectRoot '.cache\torch'
$env:MPLCONFIGDIR = Join-Path $projectRoot '.cache\matplotlib'
New-Item -ItemType Directory -Path $runRoot -Force | Out-Null
New-Item -ItemType Directory -Path $env:MPLCONFIGDIR -Force | Out-Null
Set-Location -LiteralPath $projectRoot

Write-Output 'Starting 960px training.'
& $python $experiment train *> (Join-Path $runRoot 'training.log')
if ($LASTEXITCODE -ne 0) {
    throw '960px training failed. See training.log.'
}
$resultCsv = Join-Path $trainRoot 'results.csv'
if (-not (Test-Path -LiteralPath $resultCsv)) {
    throw 'Training did not produce results.csv.'
}
$epochCount = @(Import-Csv -LiteralPath $resultCsv).Count
if ($epochCount -ne 30) {
    throw "Training stopped before 30 epochs: $epochCount"
}
Write-Output 'Training complete. Starting validation selection and fixed tests.'
& $python $experiment evaluate *> (Join-Path $runRoot 'evaluation.log')
if ($LASTEXITCODE -ne 0) {
    throw '960px evaluation failed. See evaluation.log.'
}
& $python $experiment report *> (Join-Path $runRoot 'report.log')
if ($LASTEXITCODE -ne 0) {
    throw '960px report failed. See report.log.'
}
Write-Output 'Complete: reports\coco_synthetic_mixed_resolution_v1.md'
