# 학습이나 배포 교체 없이 PT 두 모델의 사람 성능/속도만 비교한다.
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false) } catch {}
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Set-Location -LiteralPath 'C:\Users\RND-001\prj\amr_detection'
$env:YOLO_AUTOINSTALL = 'false'
$env:YOLO_CONFIG_DIR = 'C:\Users\RND-001\prj\amr_detection\.cache\openvino_yolo'
$env:PYTHONIOENCODING = 'utf-8'
$comparisonExitCode = 1
try {
    & '.\.venv\Scripts\python.exe' -u scripts\compare_person_hybrid.py *> tmp\person_hybrid_v1.log
    $comparisonExitCode = $LASTEXITCODE
}
catch { $_ | Out-String | Add-Content -LiteralPath tmp\person_hybrid_v1.log -Encoding utf8 }
finally {
    @{ exit_code=$comparisonExitCode; finished_utc=(Get-Date).ToUniversalTime().ToString('o') } |
        ConvertTo-Json | Set-Content -LiteralPath reports\person_hybrid_v1\launcher_exit.json -Encoding utf8
}
exit $comparisonExitCode
