-- Correccion puntual de FLAG_PROGRAMADO para las rutas 1025, 1111, 1244 (empresa RUC 20134161176,
-- EMPRESA DE TRANSPORTES UNIDOS DE PASAJEROS S.A 73), dias 17, 18 y 19 de julio de 2026.
--
-- CONTEXTO: estos servicios YA tienen KM_COMERCIALES_APROBADO calculado en SICM_KM_SERVICIO_RECALC
-- (el motor _recalc corrio normalmente esos dias, GPS transmitio bien), pero quedaron con
-- FLAG_PROGRAMADO=0 porque VEHICULOS.PLACAS_OPERATIVAS no tiene NINGUN registro de programacion
-- para esta empresa en esos 3 dias especificos. Verificado:
--   - Las mismas placas SI tuvieron programacion normal todos los demas dias de julio (1-16 y 20-31).
--   - Otras empresas SI tuvieron programacion normal esos mismos 3 dias (no es una falla del sistema).
--   -> Es un hueco puntual de esta empresa, de exactamente 3 dias.
--
-- La vista oficial V_SICM_KM_SERVICIO_RECALC (Rama 2, FECHA_SERVICIO >= 03-jul-2026) filtra
-- DIRECTAMENTE por "s.FLAG_PROGRAMADO = 1" (el INNER JOIN en vivo a PLACAS_OPERATIVAS que existia
-- antes esta comentado en la vista actual) -- por eso estos 1312 servicios (54,038.133 km) no
-- aparecen hoy en el subsidio, aunque el calculo de KM si existe y es correcto.
-- El otro filtro de la vista (INNER JOIN TM_VEHICULO ON ID_ESTADO=1) ya se verifico: las 160
-- placas involucradas estan activas, asi que no hay riesgo de que se sigan cayendo por ahi.
--
-- IMPORTANTE -- NO EJECUTAR SIN CONFIRMAR PRIMERO:
--   1) Que el area correspondiente confirme que esta empresa SI debia estar programada esos 3 dias.
--   2) Confirmacion explicita del usuario antes de correr el UPDATE en PROD (tabla oficial).
--
-- ALCANCE EXACTO: SOLO CODIGO_RUTA IN ('1025','1111','1244') Y SOLO
-- FECHA_SERVICIO IN (17,18,19-jul-2026). No toca ningun otro dia, ruta, placa, ni columna
-- (no toca FECHA_PROGRAMACION_REGISTRO -- no hay una fecha de registro real que poner ahi,
-- esto es una correccion manual, no una programacion tardia detectada en PLACAS_OPERATIVAS).

-- ============================================================================
-- 1) VERIFICACION ANTES -- correr y revisar antes de aplicar el UPDATE
--    Esperado: 1312 filas, CON_FLAG_1 = 0, KM_APROBADO = 54038.133
-- ============================================================================
SELECT CODIGO_RUTA, FECHA_SERVICIO, COUNT(*) FILAS, SUM(NVL(FLAG_PROGRAMADO,0)) CON_FLAG_1,
       SUM(KM_COMERCIALES_APROBADO) KM_APROBADO
FROM SICM_KM_SERVICIO_RECALC
WHERE CODIGO_RUTA IN ('1025','1111','1244')
  AND FECHA_SERVICIO IN (DATE '2026-07-17', DATE '2026-07-18', DATE '2026-07-19')
GROUP BY CODIGO_RUTA, FECHA_SERVICIO
ORDER BY 1,2;

-- ============================================================================
-- 2) UPDATE -- alcance exacto: 3 rutas x 3 dias, nada mas. Esperado: 1312 filas afectadas.
-- ============================================================================
UPDATE SICM_KM_SERVICIO_RECALC
SET FLAG_PROGRAMADO = 1
WHERE CODIGO_RUTA IN ('1025','1111','1244')
  AND FECHA_SERVICIO IN (DATE '2026-07-17', DATE '2026-07-18', DATE '2026-07-19');

-- COMMIT;
-- ^ Descomentar y ejecutar SOLO despues de confirmar que "filas afectadas" del UPDATE = 1312.
--   Si el numero no coincide, hacer ROLLBACK en vez de COMMIT e investigar antes de reintentar.

-- ============================================================================
-- 3) VERIFICACION DESPUES (correr tras el COMMIT) -- confirmar que la vista oficial ya devuelve
--    estas filas. Esperado: mismos totales que el paso 1 (1312 filas, 54038.133 km), ahora
--    visibles en V_SICM_KM_SERVICIO_RECALC.
-- ============================================================================
SELECT CODIGO_RUTA, FECHA_SERVICIO, COUNT(*) FILAS, SUM(KM_COMERCIALES_APROBADO) KM_APROBADO
FROM V_SICM_KM_SERVICIO_RECALC
WHERE CODIGO_RUTA IN ('1025','1111','1244')
  AND FECHA_SERVICIO IN (DATE '2026-07-17', DATE '2026-07-18', DATE '2026-07-19')
GROUP BY CODIGO_RUTA, FECHA_SERVICIO
ORDER BY 1,2;
