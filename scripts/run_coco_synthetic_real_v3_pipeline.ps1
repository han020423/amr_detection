param(
    [Parameter(Mandatory = $true)][int]$DirectProcessId
)

# 첫 번째 GPU 학습이 끝난 뒤 두 번째 경로와 평가를 순서대로 실행한다.
# 각 단계가 실패하면 다음 단계로 넘어가지 않아 미완료 결과를 성공으로 보고하지 않는다.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$comparisonScript = Join-Path $PSScriptRoot 'compare_coco_synthetic_real_v3.py'
$runRoot = Join-Path $projectRoot 'runs\coco_synthetic_real_v3'
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot 'Ultralytics'
$env:TORCH_HOME = Join-Path $projectRoot '.cache\torch'
$env:MPLCONFIGDIR = Join-Path $projectRoot '.cache\matplotlib'

Set-Location -LiteralPath $projectRoot
Write-Output "대기 시작: 직접 학습 PID $DirectProcessId"
while (Get-Process -Id $DirectProcessId -ErrorAction SilentlyContinue) {
    Start-Sleep -Seconds 20
}

$directCsv = Join-Path $runRoot 'direct_real30\results.csv'
if (-not (Test-Path -LiteralPath $directCsv)) {
    throw '직접 학습 results.csv가 없습니다.'
}
$directEpochs = @(Import-Csv -LiteralPath $directCsv).Count
if ($directEpochs -ne 30) {
    throw "직접 학습이 30 epoch 전에 종료됐습니다: $directEpochs"
}
Write-Output '직접 학습 30 epoch 완료. 합성 사전학습 경로의 실사 학습 시작.'

$syntheticLog = Join-Path $runRoot 'synthetic_train.log'
& $python $comparisonScript train --arm synthetic *> $syntheticLog
if ($LASTEXITCODE -ne 0) { throw "합성 경로 학습 실패: $syntheticLog" }

$directEvalLog = Join-Path $runRoot 'direct_evaluation.log'
& $python $comparisonScript evaluate --arm direct *> $directEvalLog
if ($LASTEXITCODE -ne 0) { throw "직접 경로 평가 실패: $directEvalLog" }

$syntheticEvalLog = Join-Path $runRoot 'synthetic_evaluation.log'
& $python $comparisonScript evaluate --arm synthetic *> $syntheticEvalLog
if ($LASTEXITCODE -ne 0) { throw "합성 경로 평가 실패: $syntheticEvalLog" }

& $python $comparisonScript report
if ($LASTEXITCODE -ne 0) { throw '비교 보고서 생성 실패' }
Write-Output '전체 비교 완료: reports\coco_synthetic_real_v3_comparison.md'
