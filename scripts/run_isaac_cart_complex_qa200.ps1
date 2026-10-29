param(
    [string]$IsaacPython = 'C:\Users\RND-001\i61\Scripts\python.exe',
    [string]$RunName = 'cart_complex_qa200_v1'
)

$ErrorActionPreference = 'Stop'
$env:OMNI_KIT_ACCEPT_EULA = 'YES'

$projectRoot = Split-Path -Parent $PSScriptRoot
$generator = Join-Path $projectRoot 'scripts\generate_isaac_sdg.py'
$config = Join-Path $projectRoot 'configs\isaac_sdg_v1.yaml'

if (-not (Test-Path -LiteralPath $IsaacPython)) {
    throw "Isaac Sim Python이 없습니다: $IsaacPython"
}

# 총 200장: 기본 15%, 중간 25%, 복잡 50%, 극한 10%.
# 각 scenario 안에서 약 5%를 hard-negative로 만든다.
$jobs = @(
    @{ Scenario = 'baseline'; FramesPerShard = 15; Seed = 14200 },
    @{ Scenario = 'mixed'; FramesPerShard = 25; Seed = 14300 },
    @{ Scenario = 'complex'; FramesPerShard = 50; Seed = 14400 },
    @{ Scenario = 'extreme'; FramesPerShard = 10; Seed = 14500 }
)

foreach ($job in $jobs) {
    foreach ($shard in 0..1) {
        $seed = $job.Seed + $shard
        Write-Host "Generating $($job.Scenario), shard $shard/1, seed $seed"
        & $IsaacPython $generator `
            --config $config `
            --profile qa_cart_complex_200 `
            --scenario $job.Scenario `
            --camera-profile robot_front `
            --frames $job.FramesPerShard `
            --run-name $RunName `
            --asset-shards 2 `
            --asset-shard-index $shard `
            --seed $seed `
            --headless
        if ($LASTEXITCODE -ne 0) {
            throw "Isaac 생성 실패: $($job.Scenario), shard $shard"
        }
    }
}

Write-Host "QA 200 raw generation complete: $RunName"
