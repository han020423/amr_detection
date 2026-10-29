# 장면 균형 실험의 학습 완료를 기다린 뒤 평가와 보고서를 자동 실행한다.
# 원본 데이터/기존 모델은 읽기만 하며, 신규 run 폴더에만 결과를 쓴다.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$comparisonScript = Join-Path $PSScriptRoot 'compare_scene_balanced_mixed_v1.py'
$runRoot = Join-Path $projectRoot 'runs\coco_synthetic_scene_balanced_v1'
$runDir = Join-Path $runRoot 'yolo11s_coco_scene_balanced30'
$resultsPath = Join-Path $runDir 'results.csv'
$checkpointPath = Join-Path $runDir 'weights\epoch29.pt'
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot 'Ultralytics'
$env:TORCH_HOME = Join-Path $projectRoot '.cache\torch'
$env:MPLCONFIGDIR = Join-Path $projectRoot '.cache\matplotlib'
Set-Location -LiteralPath $projectRoot

# 프로세스 ID가 아닌 산출물로 완료를 확인한다. 시작한 터미널이 바뀌어도
# 같은 실험을 이어서 감시할 수 있다. 무한 대기를 막기 위해 4시간 제한.
$deadline = (Get-Date).AddHours(4)
while ((Get-Date) -lt $deadline) {
    $count = 0
    if (Test-Path -LiteralPath $resultsPath) {
        try { $count = @(Import-Csv -LiteralPath $resultsPath).Count } catch { $count = 0 }
    }
    if ($count -eq 30 -and (Test-Path -LiteralPath $checkpointPath)) {
        Start-Sleep -Seconds 20
        $checkpoints = @(Get-ChildItem -LiteralPath (Join-Path $runDir 'weights') -Filter 'epoch*.pt' -File).Count
        if ($checkpoints -eq 30 -and @(Import-Csv -LiteralPath $resultsPath).Count -eq 30) {
            break
        }
    }
    Start-Sleep -Seconds 20
}
if ((Get-Date) -ge $deadline) {
    throw "4시간 내 30 epoch 학습 완료를 확인하지 못했습니다: $resultsPath"
}

Write-Output 'Training complete. Evaluating all epochs on three real validation sets.'
$evaluationLog = Join-Path $runRoot 'evaluation.log'
& $python $comparisonScript evaluate *> $evaluationLog
if ($LASTEXITCODE -ne 0) { throw "Evaluation failed: $evaluationLog" }
& $python $comparisonScript report
if ($LASTEXITCODE -ne 0) { throw "Report failed: exit $LASTEXITCODE" }
Write-Output 'Complete: reports\coco_synthetic_scene_balanced_v1.md'
