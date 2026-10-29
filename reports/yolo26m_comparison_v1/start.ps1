# WMI로 분리 실행되는 이 파일이 학습/평가 종료코드와 로그를 보존한다.
# 대화 도구의 수명과 분리하되 서비스/예약 작업/자동 재시작은 만들지 않는다.
param([switch]$Resume)

$ErrorActionPreference = 'Stop'
$experimentRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location -LiteralPath $experimentRoot
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONUTF8 = '1'
$experimentLog = Join-Path $experimentRoot 'tmp\yolo26m_comparison_v1.log'
$experimentExit = 0
try {
    if (-not (Test-Path -LiteralPath (Join-Path $experimentRoot 'runs\yolo26m_comparison_v1\preflight.json'))) {
        throw 'Run prepare before starting training.'
    }
    # Windows PowerShell5는 Python의 정상 stderr 진행 표시도 오류 객체로
    # 바꿀 수 있다. cmd의 표준 스트림 리다이렉션으로 로그를 그대로 보존한다.
    $experimentPython = Join-Path $experimentRoot '.venv\Scripts\python.exe'
    # 사전 검사를 이미 완료했다. train이 보호 해시/계획을 다시 확인한 뒤 실행,
    # 성공한 경우에만 Validation 선택→고정 Test→PT CPU 비교 순서로 진행한다.
    # 재개는 all --resume으로 목록/라벨/환경을 다시 검사한 뒤 optimizer/EMA/AMP와
    # 원래30epoch 스케줄을 복원한다. 기존 학습 로그는 덮어쓰지 않고 이어 쓴다.
    $experimentStages = if ($Resume) { @('all') } else { @('train','pt') }
    foreach ($experimentStage in $experimentStages) {
        $experimentRedirect = if (-not $Resume -and $experimentStage -eq 'train') { '>' } else { '>>' }
        $experimentResumeArg = if ($Resume) { '--resume' } else { '' }
        $experimentCommand = '"{0}" -u scripts\compare_yolo11m_v1.py {1} --config configs\yolo26m_comparison_v1.yaml {2} {3} "{4}" 2>&1' -f $experimentPython, $experimentStage, $experimentResumeArg, $experimentRedirect, $experimentLog
        & $env:ComSpec /d /s /c $experimentCommand
        $experimentExit = $LASTEXITCODE
        if ($experimentExit -ne 0) { break }
    }
} catch {
    $_ | Out-String | Add-Content -LiteralPath $experimentLog -Encoding utf8
    $experimentExit = 1
}
@{ exit_code=$experimentExit; finished_utc=[DateTime]::UtcNow.ToString('o') } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $PSScriptRoot 'launcher_exit.json') -Encoding utf8
exit $experimentExit
