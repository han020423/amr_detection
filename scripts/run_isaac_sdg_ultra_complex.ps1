param(
    [string]$IsaacPython = 'C:\Users\RND-001\i61\Scripts\python.exe',
    [string]$RunName = 'ultra200_v2'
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

$profile = 'pilot_ultra_complex'
$assetShards = 2
$jobs = @(
    @{ Scenario = 'ultra_cross_traffic'; TotalFrames = 70; Seed = 73000 },
    @{ Scenario = 'ultra_loading_bay'; TotalFrames = 50; Seed = 73100 },
    @{ Scenario = 'ultra_bottleneck'; TotalFrames = 50; Seed = 73200 },
    @{ Scenario = 'ultra_lowlight_crowd'; TotalFrames = 30; Seed = 73300 }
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
        $frames = $baseFrames + [int]($shard -lt $remainder)
        $seed = $job.Seed + $shard
        $leaf = Join-Path $rawRoot ("{0}\{1}\robot_front\{2}\shard_{3:D2}_of_{4:D2}" -f $profile, $job.Scenario, $RunName, $shard, $assetShards)
        $existingFrames = 0
        if (Test-Path -LiteralPath $leaf) {
            $existingFrames = @(Get-ChildItem -LiteralPath $leaf -File -Filter 'rgb_*.png').Count
        }
        if ($existingFrames -eq $frames) {
            Write-Host "Reusing completed raw render: $leaf ($existingFrames frames)"
        } elseif ($existingFrames -gt 0) {
            throw "부분 생성된 raw 출력은 자동 덮어쓰지 않습니다: $leaf ($existingFrames/$frames)"
        } else {
            & $IsaacPython $generator --config $config --profile $profile --scenario $job.Scenario --camera-profile robot_front --frames $frames --run-name $RunName --asset-shards $assetShards --asset-shard-index $shard --seed $seed --headless
            if ($LASTEXITCODE -ne 0) { throw "Isaac 생성 실패: $($job.Scenario), shard $shard" }
        }

        $partName = "{0}_{1}_s{2:D2}" -f $profile, $job.Scenario, $shard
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

& $venvPython $merger --inputs $partDatasets.ToArray() --output $dataset
if ($LASTEXITCODE -ne 0) { throw 'ultra-complex shard 병합 실패' }
& $venvPython $auditor --dataset $dataset --report $report --figures $figures --sample-count 48
if ($LASTEXITCODE -ne 0) { throw 'ultra-complex 감사 실패' }

$summary = Get-Content -LiteralPath (Join-Path $dataset 'summary.json') -Raw | ConvertFrom-Json
$accepted = [int]$summary.images.train + [int]$summary.images.audit
Write-Host "ultra-complex pilot complete: accepted=$accepted, dataset=$dataset, report=$report"
