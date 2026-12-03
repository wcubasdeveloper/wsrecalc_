-- Correccion puntual de FLAG_PROGRAMADO para la ruta 1251 (empresa RUC 20141235045,
-- EMPRESA DE TRANSPORTES Y SERVICIOS SAN JOSE SA), dias 11, 21 y 27 de julio de 2026.
--
-- CONTEXTO: estos servicios YA tienen KM_COMERCIALES_APROBADO calculado en SICM_KM_SERVICIO_RECALC
-- (el motor _recalc corrio normalmente esos dias, GPS transmitio bien), pero quedaron con
-- FLAG_PROGRAMADO=0 porque VEHICULOS.PLACAS_OPERATIVAS no tiene NINGUN registro de programacion
-- para esta ruta en esos 3 dias especificos. Verificado:
--   - Las 54 placas de esta ruta tuvieron programacion normal (54/54) TODOS los demas dias de
--     julio -- 11, 21 y 27 son 3 dias sueltos y NO consecutivos, no un cierre continuo.
--   - Las 54 placas estan activas en TM_VEHICULO (ID_ESTADO=1).
--
-- La vista oficial V_SICM_KM_SERVICIO_RECALC (Rama 2, FECHA_SERVICIO >= 03-jul-2026) filtra
-- DIRECTAMENTE por "s.FLAG_PROGRAMADO = 1" (el INNER JOIN en vivo a PLACAS_OPERATIVAS que existia
-- antes esta comentado en la vista actual) -- por eso estos 363 servicios (21,543.434 km) no
-- aparecen hoy en el subsidio, aunque el calculo de KM si existe y es correcto.
--
-- IMPORTANTE -- NO EJECUTAR SIN CONFIRMAR PRIMERO:
--   1) Que el area correspondiente confirme que esta ruta/empresa SI debia estar programada esos
--      3 dias.
--   2) Confirmacion explicita del usuario antes de correr el UPDATE en PROD (tabla oficial).
--
-- ALCANCE EXACTO: SOLO CODIGO_RUTA = '1251' Y SOLO FECHA_SERVICIO IN (11,21,27-jul-2026).
-- No toca ningun otro dia, ruta, placa, ni columna (no toca FECHA_PROGRAMACION_REGISTRO -- no hay
-- una fecha de registro real que poner ahi, esto es una correccion manual, no una programacion
-- tardia detectada en PLACAS_OPERATIVAS).

-- ============================================================================
-- 1) VERIFICACION ANTES -- correr y revisar antes de aplicar el UPDATE
--    Esperado: 363 filas, CON_FLAG_1 = 0, KM_APROBADO = 21543.434
-- ============================================================================
SELECT FECHA_SERVICIO, COUNT(*) FILAS, SUM(NVL(FLAG_PROGRAMADO,0)) CON_FLAG_1,
       SUM(KM_COMERCIALES_APROBADO) KM_APROBADO
FROM SICM_KM_SERVICIO_RECALC
WHERE CODIGO_RUTA = '1251'
  AND FECHA_SERVICIO IN (DATE '2026-07-11', DATE '2026-07-21', DATE '2026-07-27')
GROUP BY FECHA_SERVICIO
ORDER BY 1;

-- ============================================================================
-- 2) UPDATE -- alcance exacto: 1 ruta x 3 dias, nada mas. Esperado: 363 filas afectadas.
-- ============================================================================
UPDATE SICM_KM_SERVICIO_RECALC
SET FLAG_PROGRAMADO = 1
WHERE CODIGO_RUTA = '1251'
  AND FECHA_SERVICIO IN (DATE '2026-07-11', DATE '2026-07-21', DATE '2026-07-27');

-- COMMIT;
-- ^ Descomentar y ejecutar SOLO despues de confirmar que "filas afectadas" del UPDATE = 363.
--   Si el numero no coincide, hacer ROLLBACK en vez de COMMIT e investigar antes de reintentar.

-- ============================================================================
-- 3) VERIFICACION DESPUES (correr tras el COMMIT) -- confirmar que la vista oficial ya devuelve
--    estas filas. Esperado: mismos totales que el paso 1 (363 filas, 21543.434 km), ahora
--    visibles en V_SICM_KM_SERVICIO_RECALC.
-- ============================================================================
SELECT FECHA_SERVICIO, COUNT(*) FILAS, SUM(KM_COMERCIALES_APROBADO) KM_APROBADO
FROM V_SICM_KM_SERVICIO_RECALC
WHERE CODIGO_RUTA = '1251'
  AND FECHA_SERVICIO IN (DATE '2026-07-11', DATE '2026-07-21', DATE '2026-07-27')
GROUP BY FECHA_SERVICIO
ORDER BY 1;
