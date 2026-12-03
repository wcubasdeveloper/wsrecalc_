# Lanza _recalc para un dia en PROD con --force, desacoplado de cualquier consola.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File lanzar_dia.ps1 -Fecha 2026-10-21
param([Parameter(Mandatory)][string]$Fecha)
$ErrorActionPreference = 'Continue'
$dir = 'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc'
$log = Join-Path $dir "run_PROD_${Fecha}_r2.log"
# La cadena de conexion se toma de la variable de usuario (no se escribe en ningun archivo).
$env:RECALC_CS_PROD = [Environment]::GetEnvironmentVariable('RECALC_CS_PROD','User')
if (-not $env:RECALC_CS_PROD) { $env:RECALC_CS_PROD = [Environment]::GetEnvironmentVariable('RECALC_CS_PROD','Machine') }
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Set-Location $dir
"== INICIO $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') PID=$PID ==" | Out-File $log -Encoding utf8
& dotnet "$dir\bin\Release\net8.0\recalc.dll" --env prod --fecha $Fecha --force 2>&1 | ForEach-Object { "$_" } | Out-File $log -Append -Encoding utf8
"== EXIT $LASTEXITCODE $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ==" | Out-File $log -Append -Encoding utf8
