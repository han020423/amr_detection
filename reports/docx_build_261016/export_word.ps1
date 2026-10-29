param([Parameter(Mandatory=$true)][string]$SourcePath, [Parameter(Mandatory=$true)][string]$OutputDir)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
$wordApp = $null
$wordDoc = $null
try {
    $wordApp = New-Object -ComObject Word.Application
    $wordApp.Visible = $false
    $wordApp.DisplayAlerts = 0
    $wordDoc = $wordApp.Documents.Open($SourcePath, $false, $true)
    $wordDoc.Fields.Update() | Out-Null
    foreach ($section in $wordDoc.Sections) {
        foreach ($footer in $section.Footers) { $footer.Range.Fields.Update() | Out-Null }
    }
    $wordDoc.Repaginate()
    Write-Output ('Opened: ' + $wordDoc.FullName)
    $wordDoc.ExportAsFixedFormat((Join-Path $OutputDir 'report.pdf'), 17)
    Write-Output ('Pages: ' + $wordDoc.ComputeStatistics(2))
    Write-Output ('PDF exists: ' + (Test-Path -LiteralPath (Join-Path $OutputDir 'report.pdf')))
}
finally {
    if ($null -ne $wordDoc) { $wordDoc.Close($false) }
    if ($null -ne $wordApp) { $wordApp.Quit() }
}
