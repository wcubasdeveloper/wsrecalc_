# Reproceso de un dia en PROD: 1) borrado por lotes (python)  2) recalc --force --force-lock.
# Uso (cmd):  powershell -NoProfile -ExecutionPolicy Bypass -File "D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\respaldo_reproceso\reproceso_dia.ps1" -Fecha 2026-10-21
param([Parameter(Mandatory)][string]$Fecha)
$ErrorActionPreference = 'Continue'
$dir = 'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc'
$log = Join-Path $dir "run_PROD_${Fecha}_r3.log"
$env:RECALC_CS_PROD = [Environment]::GetEnvironmentVariable('RECALC_CS_PROD','User')
if (-not $env:RECALC_CS_PROD) { $env:RECALC_CS_PROD = [Environment]::GetEnvironmentVariable('RECALC_CS_PROD','Machine') }
$env:ORA_PWD = ([regex]::Match($env:RECALC_CS_PROD,'(?i)password=([^;]+)')).Groups[1].Value
$env:PYTHONIOENCODING = 'utf-8'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Set-Location $dir
function W($m) { $m | Out-File -FilePath $log -Append -Encoding utf8; $m | Out-Host }   # Tee-Object de PS 5.1 no admite -Encoding
"== INICIO $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') PID=$PID ==" | Out-File $log -Encoding utf8
W "-- paso 1: borrado por lotes"
& python "$dir\respaldo_reproceso\borrar_dia_bloques.py" $Fecha 2>&1 | ForEach-Object { W "$_" }
$rc = $LASTEXITCODE
if ($rc -ne 0) { W "== EXIT borrado rc=$rc (no se lanza recalc) $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') =="; exit $rc }
W "-- paso 2: recalc --force --force-lock"
& dotnet "$dir\bin\Release\net8.0\recalc.dll" --env prod --fecha $Fecha --force --force-lock 2>&1 | ForEach-Object { W "$_" }
W "== EXIT recalc rc=$LASTEXITCODE $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') =="
