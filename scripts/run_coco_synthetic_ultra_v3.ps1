# 기존 hard v2 Train에 초고난도 v8 2,004장을 추가하고 학습·평가한다.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'compare_coco_synthetic_ultra_v3.py'
$out = Join-Path $projectRoot 'data\processed\final_five_coco_synthetic_ultra_v3'
$run = Join-Path $projectRoot 'runs\coco_synthetic_ultra_v3\yolo11s_coco_scene_balanced_hard_ultra_30'
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot 'Ultralytics'
$env:TORCH_HOME = Join-Path $projectRoot '.cache\torch'
$env:MPLCONFIGDIR = Join-Path $projectRoot '.cache\matplotlib'
New-Item -ItemType Directory -Path $env:MPLCONFIGDIR -Force | Out-Null
Set-Location -LiteralPath $projectRoot

if (-not (Test-Path -LiteralPath (Join-Path $out 'summary.json'))) {
    & $python $script prepare
    if ($LASTEXITCODE -ne 0) { throw '초고난도 혼합 데이터 준비 실패' }
} else {
    Write-Output "Reusing prepared dataset: $out"
}

if (Test-Path -LiteralPath $run) {
    throw "기존 학습 run을 덮어쓰지 않습니다: $run"
}
& $python $script train
if ($LASTEXITCODE -ne 0) { throw '초고난도 v3 학습 실패' }

& $python $script evaluate
if ($LASTEXITCODE -ne 0) { throw '초고난도 v3 실사 평가 실패' }
& $python $script report
if ($LASTEXITCODE -ne 0) { throw '초고난도 v3 보고서 생성 실패' }
Write-Output 'Complete: reports\coco_synthetic_ultra_v3.md'
