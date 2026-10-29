param(
    [string]$IsaacPython = 'C:\Users\RND-001\i61\Scripts\python.exe',
    [string]$RunName = 'clutter4200_v8'
)

$ErrorActionPreference = 'Stop'
$env:OMNI_KIT_ACCEPT_EULA = 'YES'

$projectRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$generator = Join-Path $projectRoot 'scripts\generate_isaac_sdg.py'
$converter = Join-Path $projectRoot 'scripts\convert_isaac_replicator_to_yolo.py'
$merger = Join-Path $projectRoot 'scripts\merge_isaac_yolo_shards.py'
$auditor = Join-Path $projectRoot 'scripts\audit_isaac_sdg.py'
$config = Join-Path $projectRoot 'configs\isaac_sdg_ultra_complex.yaml'

if (-not (Test-Path -LiteralPath $IsaacPython)) { throw "Isaac Sim Python이 없습니다: $IsaacPython" }
if (-not (Test-Path -LiteralPath $venvPython)) { throw "프로젝트 Python이 없습니다: $venvPython" }

# 200장 파일럿의 장면별 통과율을 반영했다. 총 4,200장을 렌더링하면
# 엄격한 가림/최소 객체 필터 후 약 2,000~2,100장이 남을 것으로 예상한다.
$profile = 'production_ultra_complex'
$assetShards = 4
$maxFramesPerRun = 250
$jobs = @(
    @{ Scenario = 'ultra_cross_traffic'; TotalFrames = 1200; Seed = 81000 },
    @{ Scenario = 'ultra_loading_bay'; TotalFrames = 1100; Seed = 82000 },
    @{ Scenario = 'ultra_bottleneck'; TotalFrames = 950; Seed = 83000 },
    @{ Scenario = 'ultra_lowlight_crowd'; TotalFrames = 950; Seed = 84000 }
)

$rawRoot = Join-Path $projectRoot 'data\raw\isaac_sdg_ultra_complex'
$datasetName = "isaac_sdg_ultra_complex_$RunName"
$partsRoot = Join-Path $projectRoot ("data\processed\{0}_parts" -f $datasetName)
$dataset = Join-Path $projectRoot ("data\processed\{0}" -f $datasetName)
$report = Join-Path $projectRoot ("reports\{0}_audit.md" -f $datasetName)
$figures = Join-Path $projectRoot ("reports\figures\{0}" -f $datasetName)
$partDatasets = [System.Collections.Generic.List[string]]::new()

foreach ($job in $jobs) {
    $baseFrames = [math]::Floor($job.TotalFrames / $assetShards)
    $remainder = $job.TotalFrames % $assetShards
    foreach ($shard in 0..($assetShards - 1)) {
        $shardFrames = $baseFrames + [int]($shard -lt $remainder)
        $chunkCount = [math]::Ceiling($shardFrames / $maxFramesPerRun)
        $baseChunkFrames = [math]::Floor($shardFrames / $chunkCount)
        $chunkRemainder = $shardFrames % $chunkCount
        foreach ($chunk in 0..($chunkCount - 1)) {
            $frames = $baseChunkFrames + [int]($chunk -lt $chunkRemainder)
            $seed = $job.Seed + $shard * 100 + $chunk
            $chunkRunName = "{0}_c{1:D2}" -f $RunName, $chunk
            $leaf = Join-Path $rawRoot ("{0}\{1}\robot_front\{2}\shard_{3:D2}_of_{4:D2}" -f $profile, $job.Scenario, $chunkRunName, $shard, $assetShards)
            $existingFrames = 0
            if (Test-Path -LiteralPath $leaf) {
                $existingFrames = @(Get-ChildItem -LiteralPath $leaf -File -Filter 'rgb_*.png').Count
            }
            if ($existingFrames -eq $frames) {
                Write-Host "Reusing completed raw render: $leaf ($existingFrames frames)"
            } elseif ($existingFrames -gt 0) {
                throw "부분 생성된 raw 출력은 자동 덮어쓰지 않습니다: $leaf ($existingFrames/$frames)"
            } else {
                Write-Host ("Generating {0}: shard {1}/{2}, chunk {3}/{4}, frames={5}, seed={6}" -f $job.Scenario, $shard, ($assetShards - 1), $chunk, ($chunkCount - 1), $frames, $seed)
                & $IsaacPython $generator --config $config --profile $profile --scenario $job.Scenario --camera-profile robot_front --frames $frames --run-name $chunkRunName --asset-shards $assetShards --asset-shard-index $shard --seed $seed --headless
                if ($LASTEXITCODE -ne 0) { throw "Isaac 생성 실패: $($job.Scenario), shard $shard, chunk $chunk" }
            }

            $partName = "{0}_{1}_c{2:D2}_s{3:D2}" -f $profile, $job.Scenario, $chunk, $shard
            $part = Join-Path $partsRoot $partName
            if (Test-Path -LiteralPath (Join-Path $part 'summary.json')) {
                Write-Host "Reusing converted part: $part"
            } elseif (Test-Path -LiteralPath $part) {
                throw "불완전한 변환 출력이 있습니다: $part"
            } else {
                & $venvPython $converter --input $leaf --output $part --config $config --seed $seed
                if ($LASTEXITCODE -ne 0) { throw "YOLO 변환 실패: $leaf" }
            }
            $partDatasets.Add($part)
        }
    }
}

if (Test-Path -LiteralPath (Join-Path $dataset 'summary.json')) {
    Write-Host "Reusing merged dataset: $dataset"
} elseif (Test-Path -LiteralPath $dataset) {
    throw "불완전한 병합 출력이 있습니다: $dataset"
} else {
    & $venvPython $merger --inputs $partDatasets.ToArray() --output $dataset
    if ($LASTEXITCODE -ne 0) { throw 'ultra-complex production shard 병합 실패' }
}

& $venvPython $auditor --dataset $dataset --report $report --figures $figures --sample-count 48
if ($LASTEXITCODE -ne 0) { throw 'ultra-complex production 감사 실패' }

$summary = Get-Content -LiteralPath (Join-Path $dataset 'summary.json') -Raw | ConvertFrom-Json
$accepted = [int]$summary.images.train + [int]$summary.images.audit
Write-Host "ultra-complex production complete: rendered=4200, accepted=$accepted, dataset=$dataset, report=$report"
if ($accepted -lt 1800) {
    Write-Warning "유효 이미지가 예상 범위보다 적습니다($accepted). 기존 결과를 보존한 채 부족분만 추가 생성해야 합니다."
}
