-- ============================================================================
-- VISTA DE DIAGNÓSTICO: placas con TSINITIALTRIP inestable (CHURN)
--
-- Detecta dispositivos que NO envían un tsinitialtrip estable por viaje, sino
-- que lo cambian casi en cada trama. Esos generan muchos servicios de 1 trama
-- y 0 km (no se puede calcular su KM comercial). Sirve para reclamar al proveedor GPS.
--
-- Granularidad: por PLACA + IMEI + RUC_EMPRESA + FECHA_SERVICIO (día de operación).
-- Criterio de inestabilidad: >= 5 servicios en el día y promedio de tramas < 2.
--
-- Uso:
--   SELECT * FROM V_KM_PLACAS_TS_INESTABLE WHERE ES_INESTABLE='SI'
--   ORDER BY FECHA_SERVICIO DESC, N_SERVICIOS DESC;
-- ============================================================================
CREATE OR REPLACE VIEW V_KM_PLACAS_TS_INESTABLE AS
SELECT
    s.PLACA,
    s.IMEI,
    s.RUC_EMPRESA,
    s.CODIGO_RUTA,
    s.FECHA_SERVICIO,
    COUNT(*)                                                       AS N_SERVICIOS,
    COUNT(DISTINCT s.TSINITIALTRIP)                                AS TS_DISTINTOS,
    SUM(NVL(s.TRAMAS_TOTAL, 0))                                    AS TRAMAS_TOTAL,
    ROUND(AVG(NVL(s.TRAMAS_TOTAL, 0)), 2)                          AS TRAMAS_PROM,
    SUM(CASE WHEN NVL(s.TRAMAS_TOTAL, 0) <= 1 THEN 1 ELSE 0 END)   AS SERV_1_TRAMA,
    ROUND(SUM(CASE WHEN NVL(s.TRAMAS_TOTAL, 0) <= 1 THEN 1 ELSE 0 END)
          / COUNT(*) * 100, 1)                                    AS PCT_1_TRAMA,
    ROUND(SUM(NVL(s.KM_COMERCIALES, 0)), 2)                        AS KM_TOTAL,
    MIN(s.HORA_INICIO)                                            AS PRIMER_INICIO,
    MAX(s.HORA_INICIO)                                            AS ULTIMO_INICIO,
    CASE
        WHEN COUNT(*) >= 5 AND AVG(NVL(s.TRAMAS_TOTAL, 0)) < 2
        THEN 'SI' ELSE 'NO'
    END                                                           AS ES_INESTABLE
FROM SICM_KM_SERVICIO s
GROUP BY s.PLACA, s.IMEI, s.RUC_EMPRESA, s.CODIGO_RUTA, s.FECHA_SERVICIO;

-- ----------------------------------------------------------------------------
-- Consultas útiles:
--
-- 1) Placas inestables del día (para reportar):
--    SELECT * FROM V_KM_PLACAS_TS_INESTABLE
--    WHERE ES_INESTABLE='SI' AND FECHA_SERVICIO = TRUNC(SYSDATE)
--    ORDER BY N_SERVICIOS DESC;
--
-- 2) Resumen por empresa (RUC) de placas inestables:
--    SELECT RUC_EMPRESA, COUNT(*) PLACAS_DIA, SUM(N_SERVICIOS) SERV_BASURA
--    FROM V_KM_PLACAS_TS_INESTABLE
--    WHERE ES_INESTABLE='SI'
--    GROUP BY RUC_EMPRESA ORDER BY SERV_BASURA DESC;
-- ----------------------------------------------------------------------------
