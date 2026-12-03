-- Habilitacion de IMEIs para el RUC 20259783152 (EMP.DE TRANS.Y SERV.LIMA CHORRILLOS S.A.)
-- Generado 2026-09-18. 1 vehiculos habilitados sin IMEI activo.
--
-- Los IMEI son sinteticos (prefijo 996, 15 digitos), verificados uno por uno contra
-- el universo completo de SICM_UNIDAD_GPS: ninguno colisiona con los existentes.
--
-- Hacen falta DOS inserts por vehiculo, porque ninguna de estas placas tiene fila
-- en SICM_VEHICULO_MONITOREO todavia:
--   1) SICM_VEHICULO_MONITOREO  (la fila padre; IMEI y PLACA son NOT NULL)
--   2) SICM_UNIDAD_GPS          (el equipo, apuntando a la fila padre)
-- Los IDs salen de las secuencias que ya usa el sistema, NO de MAX()+1.
--
-- REVISAR ANTES DE EJECUTAR.
-- Las columnas de trazabilidad (ORIGEN, ORIGEN_CREA, ID_USUARIO_CREA) se dejan
-- deliberadamente SIN poblar: quedan en NULL.
-- Ejecutar dentro de una transaccion y revisar los conteos antes del COMMIT.

-- C6Z744
INSERT INTO SICM_VEHICULO_MONITOREO (ID_VEHICULO_MONITOREO, IMEI, PLACA, RUC, ID_ESTADO, FECHA_REGISTRO)
  VALUES (SEQ_SICM_VEHICULO_MONITOREO.NEXTVAL, '996873728221556', 'C6Z744', '20259783152', 1, SYSDATE);
INSERT INTO SICM_UNIDAD_GPS (ID_UNIDAD_GPS, ID_VEHICULO_MONITOREO, IMEI, ID_ESTADO, FECHA_CREACION)
  VALUES (SEQ_SICM_UNIDAD_GPS.NEXTVAL,
          (SELECT ID_VEHICULO_MONITOREO FROM SICM_VEHICULO_MONITOREO WHERE PLACA = 'C6Z744' AND IMEI = '996873728221556'),
          '996873728221556', 1, SYSDATE);

-- Verificacion antes del COMMIT (deben salir 1 y 1):
-- SELECT COUNT(*) FROM SICM_VEHICULO_MONITOREO
--  WHERE RUC = '20259783152' AND IMEI LIKE '996%';
-- SELECT COUNT(*) FROM SICM_UNIDAD_GPS g
--  JOIN SICM_VEHICULO_MONITOREO vm ON vm.ID_VEHICULO_MONITOREO = g.ID_VEHICULO_MONITOREO
--  WHERE vm.RUC = '20259783152' AND g.IMEI LIKE '996%';
-- COMMIT;
