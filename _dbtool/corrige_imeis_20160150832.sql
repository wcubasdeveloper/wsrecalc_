-- Reasignacion de IMEI para las 2 placas del RUC 20160150832 que quedaron con IMEI mutilado.
-- Generado 2026-09-09.
--
-- Por que NO se puede solo 'limpiar el formato': el IMEI sin el sufijo ya esta
-- asignado y activo en otros vehiculos (A6A780 y F3Q724, RUC 20160314452). El
-- sufijo fue un apano manual para liberar el IMEI al trasladar los equipos.
-- Limpiarlo crearia un IMEI duplicado entre dos empresas.
--
-- Se asigna IMEI nuevo (prefijo 996, 15 digitos), verificado contra las dos tablas.
-- ABD597 ademas pasa a ID_ESTADO=1: hoy esta en 2 y por eso no cuenta como habilitada.
-- Las columnas de trazabilidad (ORIGEN, ORIGEN_MODIFICA, ID_USUARIO_MOD) NO se tocan.

-- ABD597   863238071727764----  ->  996020016071481
UPDATE SICM_VEHICULO_MONITOREO SET IMEI = '996020016071481', ID_ESTADO = 1
 WHERE ID_VEHICULO_MONITOREO = 7687 AND PLACA = 'ABD597' AND IMEI = '863238071727764----';
UPDATE SICM_UNIDAD_GPS SET IMEI = '996020016071481', ID_ESTADO = 1
 WHERE ID_UNIDAD_GPS = 7595 AND IMEI = '863238071727764----';

-- D9M939   863238071745535_080726_1411  ->  996497262893647
UPDATE SICM_VEHICULO_MONITOREO SET IMEI = '996497262893647'
 WHERE ID_VEHICULO_MONITOREO = 7672 AND PLACA = 'D9M939' AND IMEI = '863238071745535_080726_1411';
UPDATE SICM_UNIDAD_GPS SET IMEI = '996497262893647'
 WHERE ID_UNIDAD_GPS = 7580 AND IMEI = '863238071745535_080726_1411';

-- Verificacion antes del COMMIT:
--   a) sin IMEI malformado en el RUC (debe dar 0):
-- SELECT COUNT(*) FROM SICM_VEHICULO_MONITOREO
--  WHERE RUC = '20160150832' AND (LENGTH(IMEI) <> 15 OR REGEXP_LIKE(IMEI,'[^0-9]'));
--   b) ningun IMEI duplicado en toda la tabla (debe dar 0):
-- SELECT COUNT(*) FROM (SELECT IMEI FROM SICM_UNIDAD_GPS WHERE ID_ESTADO=1
--                       GROUP BY IMEI HAVING COUNT(*) > 1);
-- COMMIT;
