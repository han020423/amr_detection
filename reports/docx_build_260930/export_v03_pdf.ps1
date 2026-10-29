$ErrorActionPreference = 'Stop'
$sourcePath = 'C:\Users\RND-001\prj\amr_detection\reports\[260930]AMR_객체탐지_AI_모델_개발_보고서_v0.3.docx'
$outputDir = 'C:\Users\RND-001\prj\amr_detection\reports\docx_build_260930\qa_v03'
$outputPath = Join-Path $outputDir 'report.pdf'
New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
$wordApp = $null
$wordDoc = $null
try {
    $wordApp = New-Object -ComObject Word.Application
    $wordApp.Visible = $false
    $wordApp.DisplayAlerts = 0
    $wordDoc = $wordApp.Documents.Open($sourcePath, $false, $true)
    $wordDoc.ExportAsFixedFormat($outputPath, 17)
    Write-Output $outputPath
}
finally {
    if ($null -ne $wordDoc) { $wordDoc.Close($false) }
    if ($null -ne $wordApp) { $wordApp.Quit() }
}
