# run_all_cma_dashboard.ps1
# Full LUTO CMA workshop pipeline.
# Order: feasibility pack -> reports build -> dashboard build -> open final HTML
# All outputs remain inside C:\LUTO_CMA. Never writes to C:\luto_analysis_package.

$ErrorActionPreference = "Stop"

$PythonExe = "c:\Users\hosse\anaconda3\envs\ShoreTrans\python.exe"
if (-not (Test-Path $PythonExe)) { $PythonExe = "python" }

$BaseDir          = "C:\LUTO_CMA"
$Outputs          = Join-Path $BaseDir "outputs"
$Reports          = Join-Path $BaseDir "cma_workshop_reports_v3"
$Interactive      = Join-Path $BaseDir "cma_workshop_interactive"
$Feasibility      = Join-Path $BaseDir "Gorubi\NECMA_GBCMA_feasibility_pack"
$FeasibilityScript = Join-Path $BaseDir "prepare_luto_feasibility_pack.py"
$ConverterScript   = Join-Path $BaseDir "build_cma_workshop_reports_from_Run_G_folders.py"
$DashboardScript   = Join-Path $BaseDir "make_cma_dashboard_final.py"
$HtmlOut           = Join-Path $Interactive "cma_dashboard_final_with_log_analytics.html"

Set-Location $BaseDir

Write-Host "==== LUTO CMA workshop pipeline ====" -ForegroundColor Green
Write-Host "Base:         $BaseDir"
Write-Host "Reports:      $Reports"
Write-Host "Dashboard:    $Interactive"
Write-Host "Feasibility:  $Feasibility"
Write-Host ""

Write-Host "STEP 1/3: Build feasibility pack from Run_G logs" -ForegroundColor Cyan
& $PythonExe $FeasibilityScript --input $BaseDir --output $Feasibility
if ($LASTEXITCODE -ne 0) { throw "Feasibility-pack generation failed (exit $LASTEXITCODE)." }
Write-Host ""

Write-Host "STEP 2/3: Convert Run_G folders to dashboard-ready summary CSVs" -ForegroundColor Cyan
& $PythonExe $ConverterScript --outputs $Outputs --report-dir $Reports
if ($LASTEXITCODE -ne 0) { throw "Run_G conversion failed (exit $LASTEXITCODE)." }
Write-Host ""

Write-Host "STEP 3/3: Regenerate the interactive offline dashboard" -ForegroundColor Cyan
& $PythonExe $DashboardScript --root $BaseDir
if ($LASTEXITCODE -ne 0) { throw "Dashboard generation failed (exit $LASTEXITCODE)." }
Write-Host ""

if (Test-Path $HtmlOut) {
    Write-Host "Opening dashboard: $HtmlOut" -ForegroundColor Green
    Start-Process $HtmlOut
} else {
    Write-Warning "Dashboard not found at $HtmlOut"
}

Write-Host "Done." -ForegroundColor Green
