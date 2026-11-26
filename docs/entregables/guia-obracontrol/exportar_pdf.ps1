$ErrorActionPreference = 'Stop'
$documentPath = Join-Path $PSScriptRoot 'ObraControl_Guia_visual_del_proyecto.docx'
$pdfPath = Join-Path $PSScriptRoot 'ObraControl_Guia_visual_del_proyecto.pdf'
$wordApp = $null
$openedDocument = $null
try {
    $wordApp = New-Object -ComObject Word.Application
    $wordApp.Visible = $false
    $wordApp.DisplayAlerts = 0
    $openedDocument = $wordApp.Documents.Open($documentPath, $false, $true, $false)
    $openedDocument.Repaginate()
    $pageCount = $openedDocument.ComputeStatistics(2)
    $openedDocument.ExportAsFixedFormat($pdfPath, 17, $false, 0)
    [PSCustomObject]@{ Pages = $pageCount; PDF = $pdfPath } | ConvertTo-Json -Compress
} finally {
    if ($openedDocument) {
        $openedDocument.Close(0)
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($openedDocument)
    }
    if ($wordApp) {
        $wordApp.Quit()
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($wordApp)
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
