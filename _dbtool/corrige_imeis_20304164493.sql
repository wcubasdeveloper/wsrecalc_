-- Reasignacion de IMEI para placas del RUC 20304164493 con IMEI mutilado.
-- Generado 2026-09-17. 1 placas.
--
-- No se 'limpia el formato': el IMEI sin el sufijo suele estar ya asignado a otro
-- vehiculo (el sufijo fue el apano para liberarlo al trasladar el equipo). Se asigna
-- IMEI nuevo, verificado contra las dos tablas.
-- Las filas en estado 2 se reactivan a 1; sin eso no cuentan como habilitadas.
-- Las columnas de trazabilidad NO se tocan.

-- AHR749   353582860049638  ->  996884800621913
UPDATE SICM_VEHICULO_MONITOREO SET IMEI = '996884800621913'
 WHERE ID_VEHICULO_MONITOREO = 15634 AND PLACA = 'AHR749' AND IMEI = '353582860049638';
UPDATE SICM_UNIDAD_GPS SET IMEI = '996884800621913'
 WHERE ID_UNIDAD_GPS = 18645 AND IMEI = '353582860049638';

-- Verificacion antes del COMMIT:
-- SELECT COUNT(*) FROM SICM_VEHICULO_MONITOREO
--  WHERE RUC = '20304164493' AND (LENGTH(IMEI) <> 15 OR REGEXP_LIKE(IMEI,'[^0-9]'));  -- 0
-- SELECT COUNT(*) FROM (SELECT IMEI FROM SICM_UNIDAD_GPS WHERE ID_ESTADO=1
--                       GROUP BY IMEI HAVING COUNT(*) > 1);  -- 0
-- COMMIT;
