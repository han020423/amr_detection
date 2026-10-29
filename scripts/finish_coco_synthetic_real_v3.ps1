# 백그라운드 리다이렉션 없이 일반 실행 세션에서 합성 경로를 재시작한다.
# 직접 경로와 실사 학습 조건은 같고, 이어서 두 경로를 같은 규칙으로 평가한다.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$comparisonScript = Join-Path $PSScriptRoot 'compare_coco_synthetic_real_v3.py'
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot 'Ultralytics'
$env:TORCH_HOME = Join-Path $projectRoot '.cache\torch'
$env:MPLCONFIGDIR = Join-Path $projectRoot '.cache\matplotlib'
New-Item -ItemType Directory -Path $env:MPLCONFIGDIR -Force | Out-Null
Set-Location -LiteralPath $projectRoot

& $python $comparisonScript train --arm synthetic
if ($LASTEXITCODE -ne 0) { throw "합성 경로 학습 실패: exit $LASTEXITCODE" }

& $python $comparisonScript evaluate --arm direct
if ($LASTEXITCODE -ne 0) { throw "직접 경로 평가 실패: exit $LASTEXITCODE" }

& $python $comparisonScript evaluate --arm synthetic
if ($LASTEXITCODE -ne 0) { throw "합성 경로 평가 실패: exit $LASTEXITCODE" }

& $python $comparisonScript report
if ($LASTEXITCODE -ne 0) { throw "비교 보고서 생성 실패: exit $LASTEXITCODE" }
Write-Output '비교 완료: reports\coco_synthetic_real_v3_comparison.md'
