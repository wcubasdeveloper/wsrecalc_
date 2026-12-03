-- Congela el estado de programacion (PLACAS_OPERATIVAS, schema SISSIT) al momento en que _recalc
-- calcula cada dia, para que el KM oficial no cambie despues solo porque alguien edito la programacion
-- retroactivamente. Ver plan y contexto en _recalc/reglas.md seccion 8 y docs de la sesion.
-- Unico ALTER de este script: toca la tabla oficial SICM_KM_SERVICIO_RECALC (nuestro schema SISSUBSIDIO).
ALTER TABLE SICM_KM_SERVICIO_RECALC ADD (
  FLAG_PROGRAMADO NUMBER(1) DEFAULT 0 NOT NULL,
  FECHA_PROGRAMACION_REGISTRO TIMESTAMP
)
