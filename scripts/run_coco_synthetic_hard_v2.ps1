param(
    [int]$BaselineWaitHours = 6
)

# 장면 균형 기준 실험의 평가가 끝난 뒤, 같은 GPU에서 고난도 v2 실험을
# 준비·학습·평가한다. 원본 데이터와 기존 run은 덮어쓰지 않는다.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'compare_coco_synthetic_hard_v2.py'
$baselineSummary = Join-Path $projectRoot 'runs\coco_synthetic_scene_balanced_v1\yolo11s_coco_scene_balanced30\fair_summary.json'
$out = Join-Path $projectRoot 'data\processed\final_five_coco_synthetic_hard_v2'
$run = Join-Path $projectRoot 'runs\coco_synthetic_hard_v2\yolo11s_coco_scene_balanced_hard_v2_30'
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot 'Ultralytics'
$env:TORCH_HOME = Join-Path $projectRoot '.cache\torch'
$env:MPLCONFIGDIR = Join-Path $projectRoot '.cache\matplotlib'
Set-Location -LiteralPath $projectRoot

$deadline = (Get-Date).AddHours($BaselineWaitHours)
while (-not (Test-Path -LiteralPath $baselineSummary)) {
    if ((Get-Date) -ge $deadline) {
        throw "기준 실험 평가가 제한 시간 안에 끝나지 않았습니다: $baselineSummary"
    }
    Write-Output 'Waiting for scene-balanced baseline evaluation...'
    Start-Sleep -Seconds 30
}

if (-not (Test-Path -LiteralPath (Join-Path $out 'summary.json'))) {
    & $python $script prepare
    if ($LASTEXITCODE -ne 0) { throw '고난도 혼합 데이터 준비 실패' }
} else {
    Write-Output "Reusing prepared dataset: $out"
}

if (Test-Path -LiteralPath $run) {
    throw "기존 학습 run을 덮어쓰지 않습니다: $run"
}
& $python $script train
if ($LASTEXITCODE -ne 0) { throw '고난도 v2 학습 실패' }

& $python $script evaluate
if ($LASTEXITCODE -ne 0) { throw '고난도 v2 실사 평가 실패' }
& $python $script report
if ($LASTEXITCODE -ne 0) { throw '고난도 v2 보고서 생성 실패' }
Write-Output 'Complete: reports\coco_synthetic_hard_v2.md'
