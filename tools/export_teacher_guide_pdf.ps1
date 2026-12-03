$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$folder=Join-Path $root 'docs\teacher-guide'
$app=New-Object -ComObject kwps.Application
$document=$null
$visible=$app.Visible
$alerts=$app.DisplayAlerts
if($app.Documents.Count -ne 0){[void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app);throw 'Existing WPS documents are open; export stopped to protect them.'}
try {
  $app.Visible=$false
  $app.DisplayAlerts=0
  $document=$app.Documents.Open((Join-Path $folder 'teacher-guide.docx'),$false,$true,$false)
  $pages=$document.ComputeStatistics(2)
  $document.ExportAsFixedFormat((Join-Path $folder 'teacher-guide.pdf'),17)
  Write-Output "Teacher guide opened in WPS; pages=$pages; PDF exported."
} finally {
  if($document){$document.Close(0)}
  $app.DisplayAlerts=$alerts
  $app.Visible=$visible
  if($app.Documents.Count -eq 0){$app.Quit()}
  [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
