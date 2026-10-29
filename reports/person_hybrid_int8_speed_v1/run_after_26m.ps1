# YOLO26m 비교 pipeline(학습 → Validation 선택 → Test → PT CPU 속도)이 끝난 뒤에만
# 하이브리드 INT8 CPU 속도를 측정한다. 다른 학습/추론과 CPU를 나눠 쓰면 숫자가
# 왜곡되기 때문이다. 26m이 실패로 끝나면 측정하지 않고 기록만 남긴다.
# 서비스/예약 작업/자동 재시작은 만들지 않으며, 최대 48시간 뒤 스스로 종료한다.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location -LiteralPath $root
$log = Join-Path $root 'tmp\person_hybrid_int8_speed_v1.log'
$exitFile = Join-Path $root 'reports\yolo26m_comparison_v1\launcher_exit.json'
$output = Join-Path $PSScriptRoot 'speed.json'
$started = Get-Date
function Note($text) { "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $text" | Add-Content -LiteralPath $log -Encoding utf8 }
Note "대기 시작: 26m pipeline 종료 확인 후 측정"
while ($true) {
    if (((Get-Date) - $started).TotalHours -gt 48) { Note '48시간 초과, 측정하지 않고 종료'; exit 2 }
    if ((Test-Path -LiteralPath $exitFile) -and (Get-Item -LiteralPath $exitFile).LastWriteTime -gt $started) { break }
    Start-Sleep -Seconds 300
}
$exit = Get-Content -LiteralPath $exitFile -Raw | ConvertFrom-Json
if ($exit.exit_code -ne 0) { Note "26m pipeline 실패(exit $($exit.exit_code)). 측정하지 않음"; exit 3 }
Note '26m pipeline 정상 종료 확인. 10분 대기 후 측정'
Start-Sleep -Seconds 600
$env:PYTHONUTF8 = '1'
for ($attempt = 1; $attempt -le 36; $attempt++) {
    # 다른 python 실행 중이면 스크립트가 측정을 거부한다. 10분 간격으로 최대 6시간 재시도.
    & $env:ComSpec /d /s /c ('"{0}" -u scripts\benchmark_person_hybrid_int8.py --wbf 2,1,0.55,0.25 --output "{1}" >> "{2}" 2>&1' -f (Join-Path $root '.venv\Scripts\python.exe'), $output, $log)
    if ($LASTEXITCODE -eq 0) { Note '측정 완료'; exit 0 }
    Note "측정 시도 $attempt 실패(exit $LASTEXITCODE). 10분 뒤 재시도"
    Start-Sleep -Seconds 600
}
Note '재시도 한도 초과, 측정 실패'
exit 1
