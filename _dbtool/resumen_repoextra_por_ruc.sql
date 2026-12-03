SELECT v.RUC_EMPRESA,
       (SELECT MAX(te.RAZON_SOCIAL)
          FROM TM_EMPRESA@DBL_ORCLATU te
         WHERE te.RUC = v.RUC_EMPRESA AND te.ID_ESTADO = 1)      OPERADOR,
       COUNT(DISTINCT v.CODIGO_RUTA)                             RUTAS,
       COUNT(DISTINCT v.PLACA)                                   PLACAS,
       COUNT(DISTINCT v.PLACA || '|' ||
             TO_CHAR(v.FECHA_SERVICIO, 'YYYYMMDD'))              PLACA_DIA,
       COUNT(*)                                                  VIAJES,
       ROUND(SUM(v.KM_COMERCIALES), 2)                           KM_CALCULADO,
       ROUND(SUM(v.KM_COMERCIALES_APROBADO), 2)                  KM_APROBADO,
       ROUND(SUM(v.KM_COMERCIALES) - SUM(v.KM_COMERCIALES_APROBADO), 2) KM_RECORTADO_FICHA,
       ROUND(SUM(v.MONTO_COMERCIAL_APROBADO), 2)                 MONTO
  FROM SICM_REPOEXTRA_VIAJE v
 WHERE v.FLAG_VALIDO_REPOSICION = 1
 GROUP BY v.RUC_EMPRESA
 ORDER BY MONTO DESC
;;
SELECT CASE WHEN GROUPING(v.RUC_EMPRESA) = 1 AND GROUPING(v.CARROCERIA_SUBSIDIO) = 1
              THEN '== TOTAL GENERAL =='
            WHEN GROUPING(v.RUC_EMPRESA) = 1
              THEN '-- subtotal tipologia'
            ELSE v.RUC_EMPRESA
       END                                                       NIVEL,
       CASE WHEN GROUPING(v.CARROCERIA_SUBSIDIO) = 1 THEN 'TODAS'
            ELSE v.CARROCERIA_SUBSIDIO
       END                                                       CARROCERIA,
       COUNT(DISTINCT v.PLACA)                                   PLACAS,
       COUNT(*)                                                  VIAJES,
       ROUND(SUM(v.KM_COMERCIALES_APROBADO), 2)                  KM_APROBADO,
       ROUND(SUM(v.MONTO_COMERCIAL_APROBADO), 2)                 MONTO
  FROM SICM_REPOEXTRA_VIAJE v
 WHERE v.FLAG_VALIDO_REPOSICION = 1
 GROUP BY GROUPING SETS ((v.RUC_EMPRESA, v.CARROCERIA_SUBSIDIO),
                         (v.CARROCERIA_SUBSIDIO),
                         ())
 ORDER BY GROUPING(v.RUC_EMPRESA), v.RUC_EMPRESA,
          GROUPING(v.CARROCERIA_SUBSIDIO), MONTO DESC
