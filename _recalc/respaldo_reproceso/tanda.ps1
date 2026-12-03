# Tanda de reproceso PROD, un dia tras otro (serie):
#   por dia: respaldo CSV -> borrado por lotes -> recalc --force-lock (watchdog 5 h) -> verificacion.
#   Si un dia falla o se cuelga se reintenta 1 vez; si vuelve a fallar la tanda se DETIENE.
# Uso (cmd): powershell -NoProfile -ExecutionPolicy Bypass -File "D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\respaldo_reproceso\tanda.ps1" -Desde 2026-10-22 -Hasta 2026-11-13
param([Parameter(Mandatory)][string]$Desde, [Parameter(Mandatory)][string]$Hasta, [int]$HorasMax = 5)
$ErrorActionPreference = 'Continue'
$dir  = 'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc'
$rp   = Join-Path $dir 'respaldo_reproceso'
$mlog = Join-Path $dir "tanda_PROD_${Desde}_${Hasta}.log"
$env:RECALC_CS_PROD = [Environment]::GetEnvironmentVariable('RECALC_CS_PROD','User')
if (-not $env:RECALC_CS_PROD) { $env:RECALC_CS_PROD = [Environment]::GetEnvironmentVariable('RECALC_CS_PROD','Machine') }
$env:ORA_PWD = ([regex]::Match($env:RECALC_CS_PROD,'(?i)password=([^;]+)')).Groups[1].Value
$env:PYTHONIOENCODING = 'utf-8'
Set-Location $dir
function M($m) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m" | Out-File -FilePath $mlog -Append -Encoding utf8 }
function Py($script, [string[]]$a, [int]$tries = 1) {
    for ($t = 1; $t -le $tries; $t++) {
        $o = & python (Join-Path $rp $script) @a 2>&1; $rc = $LASTEXITCODE; foreach ($l in $o) { M "   $l" }
        if ($rc -eq 0 -or $t -eq $tries) { return $rc }
        M "   ($script rc=$rc, reintento en 2 min)"; Start-Sleep 120
    }
}

M "== TANDA INICIO $Desde -> $Hasta  PID=$PID =="
$d = [datetime]::ParseExact($Desde,'yyyy-MM-dd',$null); $fin = [datetime]::ParseExact($Hasta,'yyyy-MM-dd',$null)
while ($d -le $fin) {
    $f = $d.ToString('yyyy-MM-dd'); $bien = $false
    M "== DIA $f =="
    $rc = Py 'respaldo_dia.py' @($f, $rp) 3
    if ($rc -ne 0) { M "respaldo fallo rc=$rc -> TANDA DETENIDA"; break }
    for ($intento = 1; $intento -le 2 -and -not $bien; $intento++) {
        M "-- $f intento $intento : borrado por lotes"
        $ba = @($f); if ($intento -gt 1) { $ba += '--reintento' }
        $rc = Py 'borrar_dia_bloques.py' $ba
        if ($rc -ne 0) { M "borrado rc=$rc"; if ($rc -eq 2) { break }; continue }
        M "-- $f intento $intento : recalc --force-lock"
        $out = Join-Path $dir "run_PROD_${f}_r3_i$intento.log"
        $p = Start-Process -FilePath dotnet -ArgumentList @("`"$dir\bin\Release\net8.0\recalc.dll`"","--env","prod","--fecha",$f,"--force","--force-lock") `
             -WorkingDirectory $dir -NoNewWindow -PassThru -RedirectStandardOutput $out -RedirectStandardError "$out.err"
        if (-not $p.WaitForExit($HorasMax * 3600 * 1000)) {
            M "recalc pasa de $HorasMax h -> se considera colgado, se mata PID=$($p.Id)"
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue; Start-Sleep 30; continue
        }
        M "recalc termino exit=$($p.ExitCode)"
        $bien = ((Py 'verificar_dia.py' @($f) 3) -eq 0)
    }
    if (-not $bien) { M "== DIA $f FALLO tras reintentos -> TANDA DETENIDA =="; break }
    M "== DIA $f BIEN =="
    $d = $d.AddDays(1)
}
M "== TANDA FIN =="
