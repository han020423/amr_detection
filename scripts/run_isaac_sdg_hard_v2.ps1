param(
    [ValidateSet('Pilot', 'Production')]
    [string]$Stage = 'Pilot',
    [string]$IsaacPython = 'C:\Users\RND-001\i61\Scripts\python.exe',
    [string]$RunName
)

$ErrorActionPreference = 'Stop'
$env:OMNI_KIT_ACCEPT_EULA = 'YES'

$projectRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$generator = Join-Path $projectRoot 'scripts\generate_isaac_sdg.py'
$degrader = Join-Path $projectRoot 'scripts\apply_isaac_camera_degradation.py'
$converter = Join-Path $projectRoot 'scripts\convert_isaac_replicator_to_yolo.py'
$merger = Join-Path $projectRoot 'scripts\merge_isaac_yolo_shards.py'
$auditor = Join-Path $projectRoot 'scripts\audit_isaac_sdg.py'
$config = Join-Path $projectRoot 'configs\isaac_sdg_hard_v2.yaml'

if (-not (Test-Path -LiteralPath $IsaacPython)) { throw "Isaac Sim Python이 없습니다: $IsaacPython" }
if (-not (Test-Path -LiteralPath $venvPython)) { throw "프로젝트 Python이 없습니다: $venvPython" }

if ($Stage -eq 'Pilot') {
    $profile = 'pilot_hard_v2'
    $assetShards = 2
    $defaultRunName = 'pilot200_v1'
    $jobs = @(
        @{ Scenario = 'hard_occlusion'; TotalFrames = 60; Seed = 52000 },
        @{ Scenario = 'hard_small'; TotalFrames = 40; Seed = 52100 },
        @{ Scenario = 'hard_lowlight'; TotalFrames = 30; Seed = 52200; Degrade = 'lowlight' },
        @{ Scenario = 'hard_edge'; TotalFrames = 30; Seed = 52300 },
        @{ Scenario = 'hard_sensor'; TotalFrames = 20; Seed = 52400; Degrade = 'sensor' },
        @{ Scenario = 'hard_negative'; TotalFrames = 20; Seed = 52500 }
    )
    $datasetName = 'isaac_sdg_hard_v2_pilot200'
    $reportName = 'isaac_sdg_hard_v2_pilot200_audit.md'
} else {
    $profile = 'production_hard_v2'
    $assetShards = 4
    $defaultRunName = 'hard3300_v1'
    $jobs = @(
        @{ Scenario = 'hard_occlusion'; TotalFrames = 990; Seed = 62000 },
        @{ Scenario = 'hard_small'; TotalFrames = 660; Seed = 62100 },
        @{ Scenario = 'hard_lowlight'; TotalFrames = 495; Seed = 62200; Degrade = 'lowlight' },
        @{ Scenario = 'hard_edge'; TotalFrames = 495; Seed = 62300 },
        @{ Scenario = 'hard_sensor'; TotalFrames = 330; Seed = 62400; Degrade = 'sensor' },
        @{ Scenario = 'hard_negative'; TotalFrames = 330; Seed = 62500 }
    )
    $datasetName = 'isaac_sdg_hard_v2_3300'
    $reportName = 'isaac_sdg_hard_v2_3300_audit.md'
}
if (-not $RunName) { $RunName = $defaultRunName }

$rawRoot = Join-Path $projectRoot 'data\raw\isaac_sdg_hard_v2'
$partsRoot = Join-Path $projectRoot ("data\processed\{0}_parts" -f $datasetName)
$dataset = Join-Path $projectRoot ("data\processed\{0}" -f $datasetName)
$report = Join-Path $projectRoot ("reports\{0}" -f $reportName)
$figures = Join-Path $projectRoot ("reports\figures\{0}" -f $datasetName)
$maxFramesPerRun = 250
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

            if ($job.ContainsKey('Degrade')) {
                $degradationManifest = Join-Path $leaf 'camera_degradation_manifest.json'
                if (Test-Path -LiteralPath $degradationManifest) {
                    Write-Host "Reusing camera degradation: $degradationManifest"
                } else {
                    & $venvPython $degrader --input $leaf --mode $job.Degrade --seed $seed
                    if ($LASTEXITCODE -ne 0) { throw "카메라 열화 실패: $leaf" }
                }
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

& $venvPython $merger --inputs $partDatasets.ToArray() --output $dataset
if ($LASTEXITCODE -ne 0) { throw 'hard-v2 shard 병합 실패' }
& $venvPython $auditor --dataset $dataset --report $report --figures $figures --sample-count 48
if ($LASTEXITCODE -ne 0) { throw 'hard-v2 감사 실패' }

$summary = Get-Content -LiteralPath (Join-Path $dataset 'summary.json') -Raw | ConvertFrom-Json
$accepted = [int]$summary.images.train + [int]$summary.images.audit
Write-Host "hard-v2 $Stage complete: accepted=$accepted, dataset=$dataset, report=$report"
if ($Stage -eq 'Production' -and $accepted -lt 3000) {
    throw "유효 이미지가 3,000장 미만입니다($accepted). 기존 결과는 보존하고 부족분만 추가 생성해야 합니다."
}
