param(
    [int]$Frames = 20,
    [string]$Scenario = 'mixed',
    [string]$RunName = "gui_preview_$(Get-Date -Format 'yyyyMMdd_HHmmss')",
    [switch]$ValidateOnly
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot

# The i61 launcher can retain a stale base-Python path. Find the actual uv-managed
# Python 3.12 at runtime instead of pinning a patch-version directory.
$uvPythonRoot = Join-Path $env:APPDATA 'uv\python'
$pythonCandidates = @(
    (Join-Path $projectRoot '.cache\python-3.12.14\python.exe')
)

if (Test-Path -LiteralPath $uvPythonRoot) {
    $pythonCandidates += Get-ChildItem -LiteralPath $uvPythonRoot -Directory -ErrorAction SilentlyContinue |
        Where-Object {
            $_.Name -like 'cpython-3.12.*-windows-x86_64-none' -and
            -not $_.LinkType
        } |
        Sort-Object LastWriteTime -Descending |
        ForEach-Object { Join-Path $_.FullName 'python.exe' }
}

$pythonCandidates += Join-Path $uvPythonRoot 'cpython-3.12-windows-x86_64-none\python.exe'

# A broken junction can still make Test-Path return true. Actually execute every
# candidate and accept only a working CPython 3.12 interpreter.
$python = $null
foreach ($candidate in ($pythonCandidates | Select-Object -Unique)) {
    if (-not (Test-Path -LiteralPath $candidate)) {
        continue
    }
    try {
        $detectedVersion = & $candidate -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $detectedVersion -eq '3.12') {
            $python = $candidate
            break
        }
    }
    catch {
        # Try the next installed patch version.
    }
}

$isaacSitePackages = Join-Path $env:USERPROFILE 'i61\Lib\site-packages'
$generator = Join-Path $projectRoot 'scripts\generate_isaac_sdg.py'
$config = Join-Path $projectRoot 'configs\isaac_sdg_v1.yaml'

if (-not $python) {
    throw "A working Python 3.12 runtime was not found."
}

foreach ($requiredPath in @($isaacSitePackages, $generator, $config)) {
    if (-not (Test-Path -LiteralPath $requiredPath)) {
        throw "Required file or directory was not found: $requiredPath"
    }
}

$env:OMNI_KIT_ACCEPT_EULA = 'YES'
$env:PYTHONPATH = $isaacSitePackages
$env:WARP_CACHE_PATH = Join-Path $projectRoot '.cache\warp'

$arguments = @(
    $generator,
    '--config', $config,
    '--profile', 'preview',
    '--scenario', $Scenario,
    '--camera-profile', 'robot_front',
    '--frames', $Frames,
    '--run-name', $RunName
)

if ($ValidateOnly) {
    $arguments += '--validate-config'
}

Write-Host "Isaac Sim GUI preview: python=$python"
Write-Host "scenario=$Scenario, frames=$Frames, run=$RunName"
& $python @arguments
exit $LASTEXITCODE
