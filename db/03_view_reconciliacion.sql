-- ============================================================================
-- VISTA DE RECONCILIACIÓN CABECERA vs DETALLE
-- Permite verificar de forma permanente que la data es "contrarrestable":
--   - TRAMAS_TOTAL (cabecera) == nº de trazas (detalle)
--   - KM_COMERCIALES (cabecera) == Σ KM_TRAMO contabilizado (detalle)
--   - KM_COMERCIALES (cabecera) == MAX(KM_ACUMULADO) (detalle)
-- Una fila con CUADRA = 'NO' indica un servicio cuyo detalle no concuerda.
-- ============================================================================
CREATE OR REPLACE VIEW V_KM_SERVICIO_RECON AS
SELECT
    s.ID_SERVICIO,
    s.PLACA,
    s.CODIGO_RUTA,
    s.TSINITIALTRIP,
    s.MOTIVO_CIERRE,
    s.TRAMAS_TOTAL                              AS TRAMAS_CAB,
    NVL(d.TRAZAS_CNT, 0)                        AS TRAMAS_DET,
    ROUND(s.KM_COMERCIALES, 3)                  AS KM_CAB,
    ROUND(NVL(d.KM_TRAMO_SUM, 0), 3)            AS KM_DET_SUMA,
    ROUND(NVL(d.KM_ACUM_MAX, 0), 3)             AS KM_DET_ACUM,
    CASE
        WHEN s.TRAMAS_TOTAL = NVL(d.TRAZAS_CNT, 0)
         AND ABS(NVL(s.KM_COMERCIALES,0) - NVL(d.KM_TRAMO_SUM,0)) < 0.01
         AND ABS(NVL(s.KM_COMERCIALES,0) - NVL(d.KM_ACUM_MAX,0)) < 0.01
        THEN 'SI' ELSE 'NO'
    END                                         AS CUADRA
FROM SICM_KM_SERVICIO s
LEFT JOIN (
    SELECT
        ID_SERVICIO,
        COUNT(*)                                              AS TRAZAS_CNT,
        SUM(CASE WHEN CONTABILIZADO = 1 THEN KM_TRAMO ELSE 0 END) AS KM_TRAMO_SUM,
        MAX(KM_ACUMULADO)                                    AS KM_ACUM_MAX
    FROM SICM_KM_TRAZA
    GROUP BY ID_SERVICIO
) d ON d.ID_SERVICIO = s.ID_SERVICIO;

-- Consulta rápida de descuadres:
--   SELECT COUNT(*) FROM V_KM_SERVICIO_RECON WHERE CUADRA = 'NO';
