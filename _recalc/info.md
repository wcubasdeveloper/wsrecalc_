 Pasos para correr el 08-jun en DESARROLLO

  1. (Opcional) Verificar que haya data del 08 en dev

  Abre PowerShell y corre:
  $env:DBTOOL_CS = "User Id=SISSUBSIDIO;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST__)(PORT=1521))(CONNECT_DATA=(SID=ORCLATU)));Pooling=false;Connection Timeout=30"
  cd D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_dbtool
  @"
  SELECT COUNT(*) POSTEOS_08 FROM SICM_VEHICULO_TRANSMISIONES
  WHERE FECHORA_INI_VIAJE >= TO_DATE('2026-06-08','YYYY-MM-DD')
    AND FECHORA_INI_VIAJE <  TO_DATE('2026-06-08','YYYY-MM-DD') + 1
  "@ | Out-File -Encoding utf8 q08.sql
  dotnet run -c Release -- q08.sql
  Si el conteo es > 0, hay data para procesar.

  2. Correr el cálculo del 08 en dev

  cd D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc
  dotnet run -c Release -- --env dev --fecha 2026-06-08
  - --env dev → apunta a 10.100.104.87/ORCLATU (NO toca prod).
  - --fecha 2026-06-08 → procesa ese día.
  - No uses --create-tables (las tablas ya existen en dev).
  - Al inicio imprime env=DEV (10.100.104.87/ORCLATU) — confirma que diga DEV antes de dejarlo correr.
  - Es idempotente: si lo corres dos veces, borra y reinserta ese día (no duplica).

  3. Verificar que cargó bien

  $env:DBTOOL_CS = "User Id=SISSUBSIDIO;Password=__PASSWORD__;Data Source=(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=__HOST__)(PORT=1521))(CONNECT_DATA=(SID=ORCLATU)));Pooling=false;Connection Timeout=30"
  cd D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_dbtool
  @"
  SELECT * FROM SICM_KM_CARGA WHERE DIA = DATE '2026-06-08'
  ;;
  SELECT COUNT(*) DUPLICADOS FROM (
    SELECT PLACA, TSINITIALTRIP FROM SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO = DATE '2026-06-08' GROUP BY PLACA, TSINITIALTRIP HAVING COUNT(*) > 1);;
    
  WITH d AS (SELECT ID_SERVICIO, COUNT(*) CNT, SUM(CASE WHEN CONTABILIZADO=1 THEN KM_TRAMO ELSE 0 END) KMSUM
             FROM SICM_KM_TRAZA_RECALC GROUP BY ID_SERVICIO)
  SELECT SUM(CASE WHEN s.TRAMAS_TOTAL<>d.CNT THEN 1 ELSE 0 END) TRAMAS_MISMATCH,
         SUM(CASE WHEN ABS(NVL(s.KM_COMERCIALES,0)-NVL(d.KMSUM,0))>=0.01 THEN 1 ELSE 0 END) KM_MISMATCH
  FROM SICM_KM_SERVICIO_RECALC s JOIN d ON d.ID_SERVICIO=s.ID_SERVICIO
  WHERE s.FECHA_SERVICIO = DATE '2026-06-08'
  "@ | Out-File -Encoding utf8 verif_dev_08.sql
  dotnet run -c Release -- verif_dev_08.sql

  Debe dar: ESTADO=OK, CUADRA=S, DUPLICADOS=0, TRAMAS_MISMATCH=0, KM_MISMATCH=0.

  ---
  Resumen

  ┌───────────────────┬─────────────────────────────────────────────────────────────────────┐
  │       Paso        │                               Comando                               │
  ├───────────────────┼─────────────────────────────────────────────────────────────────────┤
  │ Cambios de código │ Ninguno                                                             │
  ├───────────────────┼─────────────────────────────────────────────────────────────────────┤
  │ Correr 08 en dev  │ dotnet run -c Release -- --env dev --fecha 2026-06-08 (en _recalc/) │
  ├───────────────────┼─────────────────────────────────────────────────────────────────────┤
  │ Verificar         │ correr verif_dev_08.sql con DBTOOL_CS apuntando a dev               │
  └───────────────────┴─────────────────────────────────────────────────────────────────────┘

  Lo único que debes vigilar: que el log inicial diga DEV (no PROD). ¿Quieres que deje estos dos .sql de verificación ya guardados en la carpeta _dbtool para que no tengas que pegarlos a mano?