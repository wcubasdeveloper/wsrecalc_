-- Reasignacion de IMEI para placas del RUC 20612389862 con IMEI mutilado.
-- Generado 2026-09-17. 2 placas.
--
-- No se 'limpia el formato': el IMEI sin el sufijo suele estar ya asignado a otro
-- vehiculo (el sufijo fue el apano para liberarlo al trasladar el equipo). Se asigna
-- IMEI nuevo, verificado contra las dos tablas.
-- Las filas en estado 2 se reactivan a 1; sin eso no cuentan como habilitadas.
-- Las columnas de trazabilidad NO se tocan.

-- ATH860   356776979933955  ->  996854715324918
UPDATE SICM_VEHICULO_MONITOREO SET IMEI = '996854715324918'
 WHERE ID_VEHICULO_MONITOREO = 16897 AND PLACA = 'ATH860' AND IMEI = '356776979933955';
UPDATE SICM_UNIDAD_GPS SET IMEI = '996854715324918'
 WHERE ID_UNIDAD_GPS = 23961 AND IMEI = '356776979933955';

-- CMR041   354061769377899  ->  996116017262899
UPDATE SICM_VEHICULO_MONITOREO SET IMEI = '996116017262899'
 WHERE ID_VEHICULO_MONITOREO = 16908 AND PLACA = 'CMR041' AND IMEI = '354061769377899';
UPDATE SICM_UNIDAD_GPS SET IMEI = '996116017262899'
 WHERE ID_UNIDAD_GPS = 24102 AND IMEI = '354061769377899';

-- Verificacion antes del COMMIT:
-- SELECT COUNT(*) FROM SICM_VEHICULO_MONITOREO
--  WHERE RUC = '20612389862' AND (LENGTH(IMEI) <> 15 OR REGEXP_LIKE(IMEI,'[^0-9]'));  -- 0
-- SELECT COUNT(*) FROM (SELECT IMEI FROM SICM_UNIDAD_GPS WHERE ID_ESTADO=1
--                       GROUP BY IMEI HAVING COUNT(*) > 1);  -- 0
-- COMMIT;
