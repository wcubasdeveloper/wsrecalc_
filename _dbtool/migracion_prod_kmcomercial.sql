-- ============================================================================
-- Migracion PROD - Alinear tablas KM Comercial (subsidio) con DEV.
-- SOLO estructura (ALTER). NO toca datos. Idempotente (se puede re-correr).
-- Tablas: SICM_KM_TRAZA_RECALC, SICM_KM_SERVICIO_RECALC, SICM_KM_CARGA.
-- ============================================================================
DECLARE
  PROCEDURE add_col(p_tab VARCHAR2, p_col VARCHAR2, p_def VARCHAR2) IS
    n NUMBER;
  BEGIN
    SELECT COUNT(*) INTO n FROM USER_TAB_COLUMNS WHERE TABLE_NAME = p_tab AND COLUMN_NAME = p_col;
    IF n = 0 THEN
      EXECUTE IMMEDIATE 'ALTER TABLE ' || p_tab || ' ADD (' || p_def || ')';
      DBMS_OUTPUT.PUT_LINE('ADD  ' || p_tab || '.' || p_col);
    ELSE
      DBMS_OUTPUT.PUT_LINE('skip ' || p_tab || '.' || p_col || ' (ya existe)');
    END IF;
  END;
  PROCEDURE drop_col(p_tab VARCHAR2, p_col VARCHAR2) IS
    n NUMBER;
  BEGIN
    SELECT COUNT(*) INTO n FROM USER_TAB_COLUMNS WHERE TABLE_NAME = p_tab AND COLUMN_NAME = p_col;
    IF n > 0 THEN
      EXECUTE IMMEDIATE 'ALTER TABLE ' || p_tab || ' DROP (' || p_col || ')';
      DBMS_OUTPUT.PUT_LINE('DROP ' || p_tab || '.' || p_col);
    ELSE
      DBMS_OUTPUT.PUT_LINE('skip ' || p_tab || '.' || p_col || ' (no existe)');
    END IF;
  END;
BEGIN
  -- Detalle: evidencia (delay / sentido) y compactacion
  add_col('SICM_KM_TRAZA_RECALC', 'FECHA_HORA_RECEPCION_TRAMA', 'FECHA_HORA_RECEPCION_TRAMA DATE');
  add_col('SICM_KM_TRAZA_RECALC', 'SENTIDO_TRAMA',              'SENTIDO_TRAMA VARCHAR2(10)');
  add_col('SICM_KM_TRAZA_RECALC', 'TRAMAS_AGRUPADAS',          'TRAMAS_AGRUPADAS NUMBER DEFAULT 1');
  add_col('SICM_KM_TRAZA_RECALC', 'FECHA_HORA_FIN',            'FECHA_HORA_FIN DATE');

  -- Cabecera: total real de posteos (conciliacion) + columnas que ya existian en DEV
  add_col('SICM_KM_SERVICIO_RECALC', 'POSTEOS_TOTAL',  'POSTEOS_TOTAL NUMBER');
  add_col('SICM_KM_SERVICIO_RECALC', 'FLAG_ESTADO',    'FLAG_ESTADO VARCHAR2(50)');
  add_col('SICM_KM_SERVICIO_RECALC', 'KM_RECALCULADO', 'KM_RECALCULADO NUMBER');

  -- Bitacora: quitar columnas eliminadas
  drop_col('SICM_KM_CARGA', 'INTENTOS');
  drop_col('SICM_KM_CARGA', 'USUARIO');
  drop_col('SICM_KM_CARGA', 'HOST');
END;
