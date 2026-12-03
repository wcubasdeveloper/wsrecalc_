-- Incremental para DEV, donde SICM_REPO_* ya fue creada con ddl_reposicion.sql (version vieja).
-- Agrega las columnas de tope de viajes / precedencia sobre KM oficial.
-- Para una instalacion NUEVA (p.ej. PROD, que aun no tiene SICM_REPO_*) usar directamente
-- ddl_reposicion.sql (ya incluye estas columnas + el ALTER de la tabla oficial).

ALTER TABLE SICM_REPO_VIAJE ADD (
  TOPE_KM_PLACA          NUMBER,
  KM_OFICIAL_DIA         NUMBER,
  FLAG_EXCEDE_TOPE       NUMBER(1) DEFAULT 0,
  FLAG_VALIDO_REPOSICION NUMBER(1) DEFAULT 0,
  OBSERVACION_AUTOMATICA VARCHAR2(500)
)
;;
-- Columna en la tabla OFICIAL: marca los viajes que quedaron superados por una reposicion
-- aprobada (ver docs/implementacionreposicion.md). Unico ALTER de este script que toca una
-- tabla oficial -- en DEV se corre directo, en PROD confirmar con el usuario antes.
ALTER TABLE SICM_KM_SERVICIO_RECALC ADD FLAG_VIAJE_REPUESTO NUMBER(1) DEFAULT 0 NOT NULL
