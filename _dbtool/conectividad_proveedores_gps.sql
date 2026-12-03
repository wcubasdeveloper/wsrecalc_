-- ============================================================================
-- CONECTIVIDAD POR PROVEEDOR GPS
-- Empresas y vehiculos que estan transmitiendo, con ventanas de 24 horas,
-- 1 semana y 1 mes.
--
-- FUENTES Y POR QUE:
--   TM_VEHICULO + TR_EMPRESA_RUTA  -> padron de la AUTORIDAD. Define a que
--       empresa y ruta pertenece cada vehiculo. Es la fuente valida.
--   GPS_EMP_TRANSPORTE_TOKEN       -> proveedor (OPERADOR_TECNOLOGICO) de cada
--       empresa, solo tokens activos y vigentes.
--   SICM_VEHICULO_MONITOREO        -> UNICAMENTE IMEI y ultimo posteo
--       (FECHA_HORA_TRACK). Su columna RUC NO se usa: puede estar desfasada
--       respecto al padron.
--
-- NOTA SOBRE LAS VENTANAS: son ACUMULADAS. Un vehiculo que posteo hace dos
-- horas cuenta en las tres (24H, 7D y 30D).
--
-- NOTA SOBRE FECHA_HORA_TRACK: es TIMESTAMP. Restarle SYSDATE directamente
-- devuelve un INTERVAL y rompe con ORA-00932, por eso va CAST(... AS DATE).
-- ============================================================================


-- ----------------------------------------------------------------------------
-- 1) RESUMEN POR PROVEEDOR
-- ----------------------------------------------------------------------------
WITH token AS (
    -- proveedor de cada empresa, solo con token activo y vigente.
    -- El nombre se normaliza en acentos y mayusculas para que SATELITE PERU
    -- y SATELITE PERU (con tilde) no salgan como dos proveedores distintos.
    SELECT DISTINCT
           TRIM(RUC_EMPRESA) AS RUC_EMPRESA,
           UPPER(TRIM(TRANSLATE(OPERADOR_TECNOLOGICO,
                 'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUNAEIOUUN'))) AS PROVEEDOR
    FROM   GPS_EMP_TRANSPORTE_TOKEN
    WHERE  ID_ESTADO = 1
      AND  FECHA_VENCIMIENTO > SYSDATE
),
flota AS (
    -- un registro por vehiculo del padron, con su ultimo posteo
    SELECT t.PROVEEDOR,
           TRIM(er.RUC)              AS RUC_EMPRESA,
           er.EMPRESA,
           TO_CHAR(er.CODIGO_RUTA)   AS RUTA,
           UPPER(TRIM(v.PLACA))      AS PLACA,
           vm.IMEI,
           vm.FECHA_HORA_TRACK,
           CASE WHEN vm.PLACA IS NULL THEN 0 ELSE 1 END AS EN_MONITOREO,
           CASE WHEN vm.FECHA_HORA_TRACK IS NOT NULL
                 AND CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 1
                THEN 1 ELSE 0 END AS EN_24H,
           CASE WHEN vm.FECHA_HORA_TRACK IS NOT NULL
                 AND CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 7
                THEN 1 ELSE 0 END AS EN_7D,
           CASE WHEN vm.FECHA_HORA_TRACK IS NOT NULL
                 AND CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 30
                THEN 1 ELSE 0 END AS EN_30D
    FROM   TM_VEHICULO@DBL_ORCLATU v
    JOIN   TR_EMPRESA_RUTA@DBL_ORCLATU er
           ON er.ID_EMPRESA_RUTA = v.ID_EMPRESA_RUTA
    JOIN   token t
           ON t.RUC_EMPRESA = TRIM(er.RUC)
    LEFT   JOIN SICM_VEHICULO_MONITOREO vm
           ON UPPER(TRIM(vm.PLACA)) = UPPER(TRIM(v.PLACA))
    WHERE  er.ID_ESTADO = 1          -- solo rutas vigentes
)
SELECT PROVEEDOR,
       COUNT(DISTINCT RUC_EMPRESA) AS EMPRESAS,
       COUNT(DISTINCT RUTA)        AS RUTAS,
       COUNT(DISTINCT PLACA)       AS VEHICULOS,
       -- empresas con AL MENOS un vehiculo transmitiendo en la ventana
       COUNT(DISTINCT CASE WHEN EN_24H = 1 THEN RUC_EMPRESA END) AS EMPRESAS_24H,
       COUNT(DISTINCT CASE WHEN EN_7D  = 1 THEN RUC_EMPRESA END) AS EMPRESAS_7D,
       COUNT(DISTINCT CASE WHEN EN_30D = 1 THEN RUC_EMPRESA END) AS EMPRESAS_30D,
       -- vehiculos transmitiendo en la ventana
       SUM(EN_24H) AS VEH_24H,
       SUM(EN_7D)  AS VEH_7D,
       SUM(EN_30D) AS VEH_30D,
       SUM(CASE WHEN FECHA_HORA_TRACK IS NULL THEN 1 ELSE 0 END) AS VEH_NUNCA,
       SUM(CASE WHEN EN_MONITOREO = 0 THEN 1 ELSE 0 END)         AS VEH_SIN_IMEI,
       ROUND(SUM(EN_24H) * 100 / NULLIF(COUNT(DISTINCT PLACA), 0), 1) AS PCT_VEH_24H
FROM   flota
GROUP BY PROVEEDOR
ORDER BY VEHICULOS DESC;


-- ----------------------------------------------------------------------------
-- 2) DETALLE POR EMPRESA
--    Misma logica, abriendo por empresa. Para filtrar un proveedor concreto,
--    descomentar la linea del HAVING o agregar el filtro en el WHERE final.
-- ----------------------------------------------------------------------------
WITH token AS (
    SELECT DISTINCT TRIM(RUC_EMPRESA) AS RUC_EMPRESA,
           UPPER(TRIM(TRANSLATE(OPERADOR_TECNOLOGICO,
                 'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUNAEIOUUN'))) AS PROVEEDOR
    FROM   GPS_EMP_TRANSPORTE_TOKEN
    WHERE  ID_ESTADO = 1 AND FECHA_VENCIMIENTO > SYSDATE
)
SELECT t.PROVEEDOR,
       TRIM(er.RUC)            AS RUC_EMPRESA,
       MAX(er.EMPRESA)         AS EMPRESA,
       COUNT(DISTINCT TO_CHAR(er.CODIGO_RUTA)) AS RUTAS,
       COUNT(DISTINCT UPPER(TRIM(v.PLACA)))    AS VEHICULOS,
       SUM(CASE WHEN CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 1  THEN 1 ELSE 0 END) AS VEH_24H,
       SUM(CASE WHEN CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 7  THEN 1 ELSE 0 END) AS VEH_7D,
       SUM(CASE WHEN CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 30 THEN 1 ELSE 0 END) AS VEH_30D,
       SUM(CASE WHEN vm.FECHA_HORA_TRACK IS NULL THEN 1 ELSE 0 END) AS VEH_NUNCA,
       ROUND(SUM(CASE WHEN CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 1 THEN 1 ELSE 0 END)
             * 100 / NULLIF(COUNT(DISTINCT UPPER(TRIM(v.PLACA))), 0), 1) AS PCT_VEH_24H
FROM   TM_VEHICULO@DBL_ORCLATU v
JOIN   TR_EMPRESA_RUTA@DBL_ORCLATU er ON er.ID_EMPRESA_RUTA = v.ID_EMPRESA_RUTA
JOIN   token t ON t.RUC_EMPRESA = TRIM(er.RUC)
LEFT   JOIN SICM_VEHICULO_MONITOREO vm
       ON UPPER(TRIM(vm.PLACA)) = UPPER(TRIM(v.PLACA))
WHERE  er.ID_ESTADO = 1
--  AND  t.PROVEEDOR = 'ABEXA'            -- <== filtrar un proveedor
GROUP BY t.PROVEEDOR, TRIM(er.RUC)
ORDER BY t.PROVEEDOR, VEHICULOS DESC;


-- ----------------------------------------------------------------------------
-- 3) DETALLE POR VEHICULO
--    Cambiar el valor de la variable de ventana para filtrar.
--    Para ver TODOS los vehiculos, quitar el filtro del WHERE final.
-- ----------------------------------------------------------------------------
WITH token AS (
    SELECT DISTINCT TRIM(RUC_EMPRESA) AS RUC_EMPRESA,
           UPPER(TRIM(TRANSLATE(OPERADOR_TECNOLOGICO,
                 'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUNAEIOUUN'))) AS PROVEEDOR
    FROM   GPS_EMP_TRANSPORTE_TOKEN
    WHERE  ID_ESTADO = 1 AND FECHA_VENCIMIENTO > SYSDATE
)
SELECT t.PROVEEDOR,
       TRIM(er.RUC)            AS RUC_EMPRESA,
       er.EMPRESA,
       TO_CHAR(er.CODIGO_RUTA) AS RUTA,
       UPPER(TRIM(v.PLACA))    AS PLACA,
       NVL(vm.IMEI, '(sin IMEI)') AS IMEI,
       CASE WHEN vm.PLACA IS NULL THEN 'NO REGISTRADO EN MONITOREO'
            ELSE 'REGISTRADO' END AS EN_MONITOREO,
       vm.ID_ESTADO            AS ESTADO_MONITOREO,
       TO_CHAR(vm.FECHA_HORA_TRACK, 'DD/MM/YYYY HH24:MI:SS') AS ULTIMO_POSTEO,
       ROUND((SYSDATE - CAST(vm.FECHA_HORA_TRACK AS DATE)) * 24, 1) AS HORAS_SIN_POSTEAR,
       CASE WHEN vm.FECHA_HORA_TRACK IS NULL                           THEN 'NUNCA'
            WHEN CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 1       THEN '24H'
            WHEN CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 7       THEN '7D'
            WHEN CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 30      THEN '30D'
            ELSE 'MAS DE 30D' END AS VENTANA,
       -- deja ver los casos en que el RUC de monitoreo quedo desfasado
       CASE WHEN vm.PLACA IS NULL                   THEN '-'
            WHEN TRIM(vm.RUC) = TRIM(er.RUC)        THEN 'OK'
            ELSE 'RUC DESFASADO EN MONITOREO' END AS COHERENCIA_RUC
FROM   TM_VEHICULO@DBL_ORCLATU v
JOIN   TR_EMPRESA_RUTA@DBL_ORCLATU er ON er.ID_EMPRESA_RUTA = v.ID_EMPRESA_RUTA
JOIN   token t ON t.RUC_EMPRESA = TRIM(er.RUC)
LEFT   JOIN SICM_VEHICULO_MONITOREO vm
       ON UPPER(TRIM(vm.PLACA)) = UPPER(TRIM(v.PLACA))
WHERE  er.ID_ESTADO = 1
  --   ventana: descomentar UNA de las tres
  AND  CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 1     -- ultimas 24 horas
  --   AND CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 7    -- ultima semana
  --   AND CAST(vm.FECHA_HORA_TRACK AS DATE) >= SYSDATE - 30   -- ultimo mes
ORDER BY t.PROVEEDOR, RUC_EMPRESA, PLACA;


-- ----------------------------------------------------------------------------
-- 4) VEHICULOS QUE NO TRANSMITEN
--    Los que llevan mas de 30 dias sin postear o nunca lo hicieron.
-- ----------------------------------------------------------------------------
WITH token AS (
    SELECT DISTINCT TRIM(RUC_EMPRESA) AS RUC_EMPRESA,
           UPPER(TRIM(TRANSLATE(OPERADOR_TECNOLOGICO,
                 'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUNAEIOUUN'))) AS PROVEEDOR
    FROM   GPS_EMP_TRANSPORTE_TOKEN
    WHERE  ID_ESTADO = 1 AND FECHA_VENCIMIENTO > SYSDATE
)
SELECT t.PROVEEDOR,
       TRIM(er.RUC) AS RUC_EMPRESA,
       er.EMPRESA,
       TO_CHAR(er.CODIGO_RUTA) AS RUTA,
       UPPER(TRIM(v.PLACA))    AS PLACA,
       NVL(vm.IMEI, '(sin IMEI)') AS IMEI,
       CASE WHEN vm.PLACA IS NULL THEN 'NUNCA SE REGISTRO EN MONITOREO'
            WHEN vm.FECHA_HORA_TRACK IS NULL THEN 'REGISTRADO PERO NUNCA POSTEO'
            ELSE 'DEJO DE POSTEAR' END AS SITUACION,
       TO_CHAR(vm.FECHA_HORA_TRACK, 'DD/MM/YYYY HH24:MI') AS ULTIMO_POSTEO,
       ROUND(SYSDATE - CAST(vm.FECHA_HORA_TRACK AS DATE)) AS DIAS_SIN_POSTEAR
FROM   TM_VEHICULO@DBL_ORCLATU v
JOIN   TR_EMPRESA_RUTA@DBL_ORCLATU er ON er.ID_EMPRESA_RUTA = v.ID_EMPRESA_RUTA
JOIN   token t ON t.RUC_EMPRESA = TRIM(er.RUC)
LEFT   JOIN SICM_VEHICULO_MONITOREO vm
       ON UPPER(TRIM(vm.PLACA)) = UPPER(TRIM(v.PLACA))
WHERE  er.ID_ESTADO = 1
  AND (vm.FECHA_HORA_TRACK IS NULL
       OR CAST(vm.FECHA_HORA_TRACK AS DATE) < SYSDATE - 30)
ORDER BY t.PROVEEDOR, DIAS_SIN_POSTEAR DESC NULLS FIRST;
