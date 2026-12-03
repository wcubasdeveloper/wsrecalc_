-- ============================================================================
-- PKG_SICM_KM_COMERCIAL  (SPEC + BODY)
--
-- Cambios respecto al original:
--   * SP_INICIAR_SERVICIO     : idempotente por (PLACA, TSINITIALTRIP).
--   * SP_ACTUALIZAR_PROGRESO  : NUEVO. Actualiza en vivo la cabecera de un viaje
--                               ABIERTO (km y contadores) en cada flush de batch.
--   * SP_CERRAR_SERVICIO      : sin cambios (columnas obsoletas llegan NULL).
--   * SP_INSERT_TRAZA         : sin cambios.
--
-- El esquema NO cambia (decisión: conservar columnas).
-- Desplegar: primero el SPEC, luego el BODY (ya están en orden en este archivo).
-- ============================================================================

CREATE OR REPLACE PACKAGE PKG_SICM_KM_COMERCIAL AS

    PROCEDURE SP_INICIAR_SERVICIO(
        p_placa             IN  VARCHAR2,
        p_imei              IN  VARCHAR2,
        p_codigo_ruta       IN  VARCHAR2,
        p_sentido           IN  VARCHAR2,
        p_sentido_original  IN  VARCHAR2,
        p_ruc_empresa       IN  VARCHAR2,
        p_dni_conductor     IN  VARCHAR2,
        p_tsinitialtrip     IN  NUMBER,
        p_hora_inicio       IN  TIMESTAMP,
        p_id_servicio       OUT NUMBER
    );

    PROCEDURE SP_ACTUALIZAR_PROGRESO(
        p_id_servicio           IN NUMBER,
        p_hora_ultima_trama     IN TIMESTAMP,
        p_km_comerciales        IN NUMBER,
        p_km_totales_haversine  IN NUMBER,
        p_tramas_total          IN NUMBER,
        p_tramas_en_ruta        IN NUMBER,
        p_tramas_fuera_ruta     IN NUMBER,
        p_tramas_descartadas    IN NUMBER
    );

    PROCEDURE SP_CERRAR_SERVICIO(
        p_id_servicio           IN NUMBER,
        p_hora_fin              IN TIMESTAMP,
        p_sentido               IN VARCHAR2,
        p_sentido_corregido     IN NUMBER,
        p_largo_ruta_km         IN NUMBER,
        p_km_comerciales        IN NUMBER,
        p_km_totales_haversine  IN NUMBER,
        p_fraccion_inicio       IN NUMBER,
        p_fraccion_fin          IN NUMBER,
        p_resultado_servicio    IN VARCHAR2,
        p_tramas_total          IN NUMBER,
        p_tramas_en_ruta        IN NUMBER,
        p_tramas_fuera_ruta     IN NUMBER,
        p_tramas_descartadas    IN NUMBER,
        p_porcentaje_en_ruta    IN NUMBER,
        p_motivo_cierre         IN VARCHAR2
    );

    PROCEDURE SP_INSERT_TRAZA(
        p_id_servicio       IN NUMBER,
        p_placa             IN VARCHAR2,
        p_imei              IN VARCHAR2,
        p_codigo_ruta       IN VARCHAR2,
        p_sentido           IN VARCHAR2,
        p_fecha_hora        IN TIMESTAMP,
        p_latitud           IN NUMBER,
        p_longitud          IN NUMBER,
        p_velocidad         IN NUMBER,
        p_dentro_buffer     IN NUMBER,
        p_distancia_ruta    IN NUMBER,
        p_fraccion_ruta     IN NUMBER,
        p_km_tramo          IN NUMBER,
        p_km_acumulado      IN NUMBER,
        p_contabilizado     IN NUMBER,
        p_motivo_descarte   IN VARCHAR2,
        p_tsinitialtrip     IN NUMBER
    );

END PKG_SICM_KM_COMERCIAL;
/

CREATE OR REPLACE PACKAGE BODY PKG_SICM_KM_COMERCIAL AS

    -- ---------------------------------------------------
    -- INICIAR SERVICIO (idempotente por placa + tsinitialtrip)
    -- ---------------------------------------------------
    PROCEDURE SP_INICIAR_SERVICIO(
        p_placa             IN  VARCHAR2,
        p_imei              IN  VARCHAR2,
        p_codigo_ruta       IN  VARCHAR2,
        p_sentido           IN  VARCHAR2,
        p_sentido_original  IN  VARCHAR2,
        p_ruc_empresa       IN  VARCHAR2,
        p_dni_conductor     IN  VARCHAR2,
        p_tsinitialtrip     IN  NUMBER,
        p_hora_inicio       IN  TIMESTAMP,
        p_id_servicio       OUT NUMBER
    ) AS
    BEGIN
        -- Idempotencia: si ya existe el servicio para este viaje, devolver su id
        BEGIN
            SELECT ID_SERVICIO
              INTO p_id_servicio
              FROM SICM_KM_SERVICIO
             WHERE PLACA = p_placa
               AND TSINITIALTRIP = p_tsinitialtrip;
            RETURN;
        EXCEPTION
            WHEN NO_DATA_FOUND THEN
                NULL; -- no existe, continuar con el INSERT
            WHEN TOO_MANY_ROWS THEN
                SELECT MIN(ID_SERVICIO)
                  INTO p_id_servicio
                  FROM SICM_KM_SERVICIO
                 WHERE PLACA = p_placa
                   AND TSINITIALTRIP = p_tsinitialtrip;
                RETURN;
        END;

        INSERT INTO SICM_KM_SERVICIO (
            PLACA, IMEI, CODIGO_RUTA, SENTIDO, SENTIDO_ORIGINAL,
            RUC_EMPRESA, DNI_CONDUCTOR, TSINITIALTRIP,
            FECHA_SERVICIO, HORA_INICIO,
            ID_ESTADO, RESULTADO_SERVICIO
        ) VALUES (
            p_placa, p_imei, p_codigo_ruta, p_sentido, p_sentido_original,
            p_ruc_empresa, p_dni_conductor, p_tsinitialtrip,
            TRUNC(CAST(p_hora_inicio AS DATE)), p_hora_inicio,  -- fecha del inicio del viaje (tsinitialtrip), solo día
            1, 'ABIERTO'
        ) RETURNING ID_SERVICIO INTO p_id_servicio;

        COMMIT;
    END SP_INICIAR_SERVICIO;

    -- ---------------------------------------------------
    -- ACTUALIZAR PROGRESO (viaje ABIERTO, en vivo por batch)
    -- Solo actualiza si sigue abierto (ID_ESTADO = 1) para no pisar un cierre.
    -- ---------------------------------------------------
    PROCEDURE SP_ACTUALIZAR_PROGRESO(
        p_id_servicio           IN NUMBER,
        p_hora_ultima_trama     IN TIMESTAMP,
        p_km_comerciales        IN NUMBER,
        p_km_totales_haversine  IN NUMBER,
        p_tramas_total          IN NUMBER,
        p_tramas_en_ruta        IN NUMBER,
        p_tramas_fuera_ruta     IN NUMBER,
        p_tramas_descartadas    IN NUMBER
    ) AS
    BEGIN
        UPDATE SICM_KM_SERVICIO SET
            HORA_FIN                = p_hora_ultima_trama,  -- última trama vista (avance)
            KM_COMERCIALES          = p_km_comerciales,
            KM_TOTALES_HAVERSINE    = p_km_totales_haversine,
            TRAMAS_TOTAL            = p_tramas_total,
            TRAMAS_EN_RUTA          = p_tramas_en_ruta,
            TRAMAS_FUERA_RUTA       = p_tramas_fuera_ruta,
            TRAMAS_DESCARTADAS      = p_tramas_descartadas
        WHERE ID_SERVICIO = p_id_servicio
          AND ID_ESTADO   = 1;
        -- No commit aquí; lo hace el batch en C#
    END SP_ACTUALIZAR_PROGRESO;

    -- ---------------------------------------------------
    -- CERRAR SERVICIO  (sin cambios; columnas obsoletas llegan NULL)
    -- ---------------------------------------------------
    PROCEDURE SP_CERRAR_SERVICIO(
        p_id_servicio           IN NUMBER,
        p_hora_fin              IN TIMESTAMP,
        p_sentido               IN VARCHAR2,
        p_sentido_corregido     IN NUMBER,
        p_largo_ruta_km         IN NUMBER,
        p_km_comerciales        IN NUMBER,
        p_km_totales_haversine  IN NUMBER,
        p_fraccion_inicio       IN NUMBER,
        p_fraccion_fin          IN NUMBER,
        p_resultado_servicio    IN VARCHAR2,
        p_tramas_total          IN NUMBER,
        p_tramas_en_ruta        IN NUMBER,
        p_tramas_fuera_ruta     IN NUMBER,
        p_tramas_descartadas    IN NUMBER,
        p_porcentaje_en_ruta    IN NUMBER,
        p_motivo_cierre         IN VARCHAR2
    ) AS
    BEGIN
        UPDATE SICM_KM_SERVICIO SET
            HORA_FIN                = p_hora_fin,
            SENTIDO                 = p_sentido,
            SENTIDO_CORREGIDO       = p_sentido_corregido,
            LARGO_RUTA_KM           = p_largo_ruta_km,
            KM_COMERCIALES          = p_km_comerciales,
            KM_TOTALES_HAVERSINE    = p_km_totales_haversine,
            FRACCION_INICIO         = p_fraccion_inicio,
            FRACCION_FIN            = p_fraccion_fin,
            RESULTADO_SERVICIO      = p_resultado_servicio,
            TRAMAS_TOTAL            = p_tramas_total,
            TRAMAS_EN_RUTA          = p_tramas_en_ruta,
            TRAMAS_FUERA_RUTA       = p_tramas_fuera_ruta,
            TRAMAS_DESCARTADAS      = p_tramas_descartadas,
            PORCENTAJE_EN_RUTA      = p_porcentaje_en_ruta,
            ID_ESTADO               = 2,
            MOTIVO_CIERRE           = p_motivo_cierre
        WHERE ID_SERVICIO = p_id_servicio;

        COMMIT;
    END SP_CERRAR_SERVICIO;

    -- ---------------------------------------------------
    -- INSERT TRAZA (individual, para uso desde batch C#) - sin cambios
    -- ---------------------------------------------------
    PROCEDURE SP_INSERT_TRAZA(
        p_id_servicio       IN NUMBER,
        p_placa             IN VARCHAR2,
        p_imei              IN VARCHAR2,
        p_codigo_ruta       IN VARCHAR2,
        p_sentido           IN VARCHAR2,
        p_fecha_hora        IN TIMESTAMP,
        p_latitud           IN NUMBER,
        p_longitud          IN NUMBER,
        p_velocidad         IN NUMBER,
        p_dentro_buffer     IN NUMBER,
        p_distancia_ruta    IN NUMBER,
        p_fraccion_ruta     IN NUMBER,
        p_km_tramo          IN NUMBER,
        p_km_acumulado      IN NUMBER,
        p_contabilizado     IN NUMBER,
        p_motivo_descarte   IN VARCHAR2,
        p_tsinitialtrip     IN NUMBER
    ) AS
    BEGIN
        INSERT INTO SICM_KM_TRAZA (
            ID_SERVICIO, PLACA, IMEI, CODIGO_RUTA, SENTIDO,
            FECHA_HORA, LATITUD, LONGITUD, VELOCIDAD,
            DENTRO_BUFFER, DISTANCIA_RUTA, FRACCION_RUTA,
            KM_TRAMO, KM_ACUMULADO, CONTABILIZADO,
            MOTIVO_DESCARTE, TSINITIALTRIP
        ) VALUES (
            p_id_servicio, p_placa, p_imei, p_codigo_ruta, p_sentido,
            p_fecha_hora, p_latitud, p_longitud, p_velocidad,
            p_dentro_buffer, p_distancia_ruta, p_fraccion_ruta,
            p_km_tramo, p_km_acumulado, p_contabilizado,
            p_motivo_descarte, p_tsinitialtrip
        );
        -- No commit aquí, se hace desde el batch en C#
    END SP_INSERT_TRAZA;

END PKG_SICM_KM_COMERCIAL;
/
