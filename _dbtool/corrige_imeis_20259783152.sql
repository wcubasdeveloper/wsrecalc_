-- Reasignacion de IMEI para placas del RUC 20259783152 con IMEI mutilado.
-- Generado 2026-09-16. 1 placas.
--
-- No se 'limpia el formato': el IMEI sin el sufijo suele estar ya asignado a otro
-- vehiculo (el sufijo fue el apano para liberarlo al trasladar el equipo). Se asigna
-- IMEI nuevo, verificado contra las dos tablas.
-- Las filas en estado 2 se reactivan a 1; sin eso no cuentan como habilitadas.
-- Las columnas de trazabilidad NO se tocan.

-- F2K904   359706688149144_20260820_081816  ->  996742671022410
UPDATE SICM_VEHICULO_MONITOREO SET IMEI = '996742671022410', ID_ESTADO = 1
 WHERE ID_VEHICULO_MONITOREO = 12663 AND PLACA = 'F2K904' AND IMEI = '359706688149144_20260820_081816';
UPDATE SICM_UNIDAD_GPS SET IMEI = '996742671022410', ID_ESTADO = 1
 WHERE ID_UNIDAD_GPS = 13643 AND IMEI = '359706688149144_20260820_081816';

-- Verificacion antes del COMMIT:
-- SELECT COUNT(*) FROM SICM_VEHICULO_MONITOREO
--  WHERE RUC = '20259783152' AND (LENGTH(IMEI) <> 15 OR REGEXP_LIKE(IMEI,'[^0-9]'));  -- 0
-- SELECT COUNT(*) FROM (SELECT IMEI FROM SICM_UNIDAD_GPS WHERE ID_ESTADO=1
--                       GROUP BY IMEI HAVING COUNT(*) > 1);  -- 0
-- COMMIT;
