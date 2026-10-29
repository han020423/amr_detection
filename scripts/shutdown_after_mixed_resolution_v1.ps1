param(
    [Parameter(Mandatory = $true)][int]$EvaluationWatcherId
)

# Request a non-forced Windows shutdown only after the full experiment succeeds.
# /t 0 is important: any positive timeout implies /f and can discard unsaved work.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runRoot = Join-Path $projectRoot 'runs\coco_synthetic_mixed_resolution_v1'
$summary = Join-Path $runRoot 'yolo11s_coco_mixed960_30\fair_summary.json'
$report = Join-Path $projectRoot 'reports\coco_synthetic_mixed_resolution_v1.md'
$finishLog = Join-Path $runRoot 'finish_stdout.log'

Write-Output "Waiting for evaluation watcher PID $EvaluationWatcherId"
while (Get-Process -Id $EvaluationWatcherId -ErrorAction SilentlyContinue) {
    Start-Sleep -Seconds 20
}
if (-not (Test-Path -LiteralPath $summary) -or -not (Test-Path -LiteralPath $report)) {
    throw 'Experiment did not complete successfully; shutdown cancelled.'
}
if (-not (Test-Path -LiteralPath $finishLog) -or
    -not ((Get-Content -LiteralPath $finishLog -Raw) -match 'Complete: reports')) {
    throw 'Evaluation completion marker missing; shutdown cancelled.'
}

Write-Output 'Training, evaluation, and report completed. Requesting non-forced shutdown.'
$shutdown = Join-Path $env:SystemRoot 'System32\shutdown.exe'
& $shutdown /s /t 0 /c 'AMR 960 experiment completed'
if ($LASTEXITCODE -ne 0) {
    throw "Windows rejected shutdown request: exit $LASTEXITCODE"
}
