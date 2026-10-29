param(
    [Parameter(Mandatory = $true)][int]$TrainingProcessId
)

# Watch the interactive training process and evaluate only after all epochs exist.
# Keep this file ASCII for Windows PowerShell 5.1 compatibility.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$experiment = Join-Path $PSScriptRoot 'compare_mixed_resolution_v1.py'
$runRoot = Join-Path $projectRoot 'runs\coco_synthetic_mixed_resolution_v1'
$trainRoot = Join-Path $runRoot 'yolo11s_coco_mixed960_30'
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot 'Ultralytics'
$env:TORCH_HOME = Join-Path $projectRoot '.cache\torch'
$env:MPLCONFIGDIR = Join-Path $projectRoot '.cache\matplotlib'
Set-Location -LiteralPath $projectRoot

Write-Output "Waiting for training PID $TrainingProcessId"
while (Get-Process -Id $TrainingProcessId -ErrorAction SilentlyContinue) {
    Start-Sleep -Seconds 20
}
Start-Sleep -Seconds 5
$resultCsv = Join-Path $trainRoot 'results.csv'
if (-not (Test-Path -LiteralPath $resultCsv)) {
    throw 'Training did not produce results.csv.'
}
$epochCount = @(Import-Csv -LiteralPath $resultCsv).Count
if ($epochCount -ne 30) {
    throw "Training stopped before 30 epochs: $epochCount"
}
$checkpointCount = @(Get-ChildItem -LiteralPath (Join-Path $trainRoot 'weights') -Filter 'epoch*.pt' -File).Count
if ($checkpointCount -ne 30) {
    throw "Expected 30 checkpoints, found $checkpointCount"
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
