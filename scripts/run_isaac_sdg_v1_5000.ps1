param(
    [string]$IsaacPython = 'C:\Users\RND-001\i61\Scripts\python.exe',
    [string]$RunName = 'v1_5000'
)

$ErrorActionPreference = 'Stop'
$env:OMNI_KIT_ACCEPT_EULA = 'YES'

$projectRoot = Split-Path -Parent $PSScriptRoot
$generator = Join-Path $projectRoot 'scripts\generate_isaac_sdg.py'
$config = Join-Path $projectRoot 'configs\isaac_sdg_v1.yaml'

if (-not (Test-Path -LiteralPath $IsaacPython)) {
    throw "Isaac Sim Python이 없습니다: $IsaacPython"
}

# 총 5,000장: baseline 15%, mixed 25%, complex 50%, extreme 10%.
# 네 asset shard가 승인 자산 변형을 고르게 포함하며, 나머지 장수는 앞 shard부터
# 한 장씩 배분한다.
$assetShards = 4
$maxFramesPerRun = 250
$jobs = @(
    @{ Scenario = 'baseline'; TotalFrames = 750; Seed = 20000 },
    @{ Scenario = 'mixed'; TotalFrames = 1250; Seed = 21000 },
    @{ Scenario = 'complex'; TotalFrames = 2500; Seed = 22000 },
    @{ Scenario = 'extreme'; TotalFrames = 500; Seed = 23000 }
)

foreach ($job in $jobs) {
    $baseFrames = [math]::Floor($job.TotalFrames / $assetShards)
    $remainder = $job.TotalFrames % $assetShards
    foreach ($shard in 0..($assetShards - 1)) {
        $shardFrames = $baseFrames + [int]($shard -lt $remainder)
        # Replicator 6.1은 한 orchestrator run에서 250 frame까지만 안정적으로
        # 기록하므로 큰 shard는 독립 seed/run-name의 여러 chunk로 나눈다.
        $chunkCount = [math]::Ceiling($shardFrames / $maxFramesPerRun)
        $baseChunkFrames = [math]::Floor($shardFrames / $chunkCount)
        $chunkRemainder = $shardFrames % $chunkCount
        foreach ($chunk in 0..($chunkCount - 1)) {
            $frames = $baseChunkFrames + [int]($chunk -lt $chunkRemainder)
            $seed = $job.Seed + $shard * 100 + $chunk
            $chunkRunName = "{0}_c{1:D2}" -f $RunName, $chunk
            Write-Host ("Generating {0}: shard {1}/{2}, chunk {3}/{4}, frames={5}, seed={6}" -f $job.Scenario, $shard, ($assetShards - 1), $chunk, ($chunkCount - 1), $frames, $seed)
            & $IsaacPython $generator `
                --config $config `
                --profile v1 `
                --scenario $job.Scenario `
                --camera-profile robot_front `
                --frames $frames `
                --run-name $chunkRunName `
                --asset-shards $assetShards `
                --asset-shard-index $shard `
                --seed $seed `
                --headless
            if ($LASTEXITCODE -ne 0) {
                throw "Isaac 생성 실패: $($job.Scenario), shard $shard, chunk $chunk"
            }
        }
    }
}

Write-Host "v1 raw generation complete: $RunName (5,000 frames)"
