PACKAGE BODY             PKG_SICM_DO_APROBACION AS

    PROCEDURE SP_GET_VIAJES (
	    p_fecha         IN DATE,
	    p_ruc           IN VARCHAR2,
	    p_codigo_ruta   IN VARCHAR2,
	    p_placa         IN VARCHAR2,
	    p_resultado     OUT SYS_REFCURSOR
	) AS
	BEGIN
	    OPEN p_resultado FOR
	        SELECT /*+ LEADING(sko s) USE_NL(s) INDEX(s PK_KM_SERVICIO_RECALC) */
	            sko.ID_OBSERVACION            AS IDOBSERVACION,
	            sko.FECHA_OBSERVACION         AS FECHAOBSERVACION,
	            sko.MOTIVO_OBSERVACION        AS MOTIVOOBSERVACION,
	            sko.FLAG_ESTADO               AS FLAGESTADO,
	            sko.FECHA_RESOLUCION_DO       AS FECHARESOLUCIONDO,
	            sko.COMENTARIO_RESOLUCION_DO  AS COMENTARIORESOLUCIONDO,
	            sko.FECHA_RESOLUCION_DIR      AS FECHARESOLUCIONDIR,
	            sko.COMENTARIO_RESOLUCION_DIR AS COMENTARIORESOLUCIONDIR,
	            sko.AREA_RESPONSABLE          AS AREA_RESPONSABLE,
	            s.RUC_EMPRESA        		  AS RUCEMPRESA,
	            s.RUC_EMPRESA || ' - ' || TE.RAZON_SOCIAL	AS NOMEMPRESA,
	            s.CODIGO_RUTA                 AS CODIGORUTA,
	            s.PLACA                       AS PLACA,
	            s.SENTIDO                     AS SENTIDO,
	            TO_CHAR(s.HORA_INICIO, 'DD/MM/YYYY HH24:MI:SS') AS FECHAINICIOSERVICIO,
	            TO_CHAR(s.HORA_FIN,    'DD/MM/YYYY HH24:MI:SS') AS FECHAFINSERVICIO,
	            s.KM_COMERCIALES               AS KMCOMERCIALES,
	            s.KM_COMERCIALES_APROBADO      AS KMCOMERCIALESAPROBADO,
	            CASE
			    	WHEN s.SENTIDO = 'I' THEN s.LONGITUD_IDA_REGISTRO 
			    	WHEN s.SENTIDO = 'V' THEN s.LONGITUD_VUELTA_REGISTRO 
			    	ELSE 0
			    END                             AS KMRUTASENTIDO,
	            sko.KM_AJUSTADO                 AS KMAJUSTADO,
	            sko.ID_SERVICIO                 AS IDSERVICIO
	        FROM SICM_KM_OBSERVACION sko
	        INNER JOIN SICM_KM_SERVICIO_RECALC s
	            ON s.ID_SERVICIO = sko.ID_SERVICIO
	        INNER JOIN TM_EMPRESA@DBL_ORCLATU te
	            ON te.RUC = s.RUC_EMPRESA
	        WHERE sko.CARGO_VIAJE_OBSERVADO = 1
	          AND sko.AREA_RESPONSABLE      = 'DO'
	          AND (p_fecha       IS NULL OR s.FECHA_SERVICIO = TRUNC(p_fecha))
	          AND (p_ruc         IS NULL OR s.RUC_EMPRESA    = p_ruc)
	          AND (p_codigo_ruta IS NULL OR s.CODIGO_RUTA    = p_codigo_ruta)
	          AND (p_placa       IS NULL OR s.PLACA          = p_placa)
	          AND s.FECHA_SERVICIO >= TO_DATE('03/07/2026','DD/MM/YYYY')	-- Para visualizacion de las observaciones solo del segundo grupo
			  AND NVL(s.TRAMAS_TOTAL,0) > 0
	          AND s.FLAG_PROGRAMADO = 1		-- Solo viajes programados
	          AND s.ID_ESTADO = 2; 			-- Solo viajes dentro del rango horario		
	END SP_GET_VIAJES;
    
    
    PROCEDURE SP_GET_EMPRESA(
		P_CURSOR			OUT SYS_REFCURSOR
	)
	AS
	BEGIN 
        OPEN P_CURSOR FOR
            SELECT
				TME.RUC AS RUC,
                TME.RUC||'-'||TME.RAZON_SOCIAL AS RazonSocial
            FROM 
                TM_EMPRESA@DBL_ORCLATU TME
            INNER JOIN 
                TR_EMPRESA_RUTA@DBL_ORCLATU TER ON TER.RUC = TME.RUC
			INNER JOIN 
				TM_VEHICULO@DBL_ORCLATU TV ON TV.ID_EMPRESA_RUTA = TER.ID_EMPRESA_RUTA 
            WHERE 
                TME.ID_ESTADO = 1
                AND TER.ID_ESTADO = 1
                AND TV.ID_ESTADO = 1
                AND EXISTS (
					SELECT 1
					FROM TM_RESOLUCION@DBL_ORCLATU TR
					WHERE 
					TR.ID_MODALIDAD_SERVICIO = 1
					AND TR.ID_ESTADO = 1
					AND TR.ID_TIPO_RESOLUCION IN (1,2,3,4)
					AND TR.NRO_DOCUMENTO_IDENTIDAD =  TME.RUC
                    AND COALESCE(TR.FECHA_PRORROGA,TR.FECHA_VIGENCIA) >= TRUNC(SYSDATE)
                    AND TR.ID_PLAN_REGULADOR_RUTAS IS NOT NULL
					    )
            GROUP BY TME.RUC,TME.RAZON_SOCIAL
            ORDER BY TME.RAZON_SOCIAL;
	END SP_GET_EMPRESA;
    
    PROCEDURE SP_GET_RUTA_X_RUC(
		P_CURSOR			OUT SYS_REFCURSOR,
	    P_RUC				IN VARCHAR2 DEFAULT NULL
    )
	AS
	BEGIN
		OPEN P_CURSOR FOR 
		    SELECT
		        TER.CODIGO_RUTA AS CodigoRuta,
		        TER.RUC AS RucEmpresa,
		        TER.ID_EMPRESA_RUTA AS IdEmpresaRuta,
		        TER.DISTRITO_ORIGEN AS DistritoOrigen,
		        TER.DISTRITO_DESTINO AS DistritoDestino
	        FROM TR_EMPRESA_RUTA@DBL_ORCLATU TER
	        WHERE (P_RUC IS NULL OR TER.RUC = P_RUC) 
	        AND TER.ID_ESTADO = 1 
	        AND EXISTS (
	            SELECT 1
	            FROM TM_RESOLUCION@DBL_ORCLATU TR
	            WHERE
	            TR.ID_MODALIDAD_SERVICIO = 1
	            AND TR.ID_ESTADO = 1
	            AND TR.ID_TIPO_RESOLUCION IN (1,2,3,4)
	            AND TR.ID_PLAN_REGULADOR_RUTAS IS NOT NULL
	            AND TR.NRO_DOCUMENTO_IDENTIDAD = TER.RUC AND TR.SRUTA = TER.CODIGO_RUTA
	            AND COALESCE(TR.FECHA_PRORROGA,TR.FECHA_VIGENCIA) >= TRUNC(SYSDATE)
	        )
	    	ORDER BY TER.CODIGO_RUTA;
	END SP_GET_RUTA_X_RUC;
    
    PROCEDURE SP_GET_TRAZAS_X_OBS(
		P_CURSOR			OUT SYS_REFCURSOR,
	    P_ID_OBSERVACION	IN NUMBER
    )
	AS
	BEGIN
		OPEN P_CURSOR FOR 
		    SELECT 
				sktc.ID_TRAZA_CORREGIDA	AS IDTRAZACORREGIDA,
				sktc.LATITUD 			AS LATITUD, 
				sktc.LONGITUD 			AS LONGITUD, 
				sktc.TIMESTAMP  		AS TIMESTAMP
			FROM SICM_KM_TRAZA_CORREGIDA sktc 
			WHERE sktc.ID_OBSERVACION = P_ID_OBSERVACION
			ORDER BY sktc.TIMESTAMP ASC;
	END SP_GET_TRAZAS_X_OBS;
    
    
    PROCEDURE SP_GET_MOTIVOS_OBS(
    	P_CURSOR OUT SYS_REFCURSOR
    )
    AS 
    BEGIN
	    OPEN P_CURSOR FOR
			SELECT 
				skom.ID_MOTIVO ,
				skom.NOM_MOTIVO ,
				skom.DES_MOTIVO 
			FROM SICM_KM_OBSERVACION_MOTIVO skom 
			WHERE ESTADO = 1;
	END SP_GET_MOTIVOS_OBS;
    
    PROCEDURE SP_OBTENER_KILOMETRAJE_TRAZA (
	    p_id_observacion IN  NUMBER,
	    p_resultado      OUT SYS_REFCURSOR
	) AS
	    v_id_servicio SICM_KM_OBSERVACION.ID_SERVICIO%TYPE;
	BEGIN
	    -- 1. Obtenemos el ID_SERVICIO de forma puntual (PK/índice), sin tocar la vista todavía
	    BEGIN
	        SELECT sko.ID_SERVICIO
	        INTO v_id_servicio
	        FROM SICM_KM_OBSERVACION sko
	        WHERE sko.ID_OBSERVACION = p_id_observacion;
	    EXCEPTION
	        WHEN NO_DATA_FOUND THEN
	            OPEN p_resultado FOR
	                SELECT NULL KM_RUTA_SENTIDO,
	                       NULL KM_COMERCIALES,
	                       NULL KM_COMERCIALES_APROBADO,
	                       NULL KM_CARGADO_CSV
	                FROM DUAL WHERE 1 = 0;
	            RETURN;
	    END;
	
	    -- 2. Ahora filtramos la vista DIRECTAMENTE por ID_SERVICIO (predicado explícito,
	    --    no depende de que Oracle empuje el filtro a través del join)
	    OPEN p_resultado FOR
	    WITH CALCULO_KILOMETRAJE AS (
	        SELECT
	            ID_OBSERVACION,
	            NVL(
	                ROUND(
	                    SUM(
	                        6371 * ACOS(
	                            GREATEST(-1, LEAST(1,
	                                COS(LATITUD * 0.0174532925199433) * COS(LAT_ANTERIOR * 0.0174532925199433)
	                                    * COS((LON_ANTERIOR - LONGITUD) * 0.0174532925199433) +
	                                SIN(LATITUD * 0.0174532925199433) * SIN(LAT_ANTERIOR * 0.0174532925199433)
	                            ))
	                        )
	                    ), 2
	                ), 0
	            ) AS KM_CALCULADO_TRAZAS
	        FROM (
	            SELECT
	                ID_OBSERVACION,
	                LATITUD,
	                LONGITUD,
	                LAG(LATITUD, 1)  OVER (ORDER BY TIMESTAMP ASC) AS LAT_ANTERIOR,
	                LAG(LONGITUD, 1) OVER (ORDER BY TIMESTAMP ASC) AS LON_ANTERIOR
	            FROM SICM_KM_TRAZA_CORREGIDA
	            WHERE ID_OBSERVACION = p_id_observacion
	        )
	        WHERE LAT_ANTERIOR IS NOT NULL AND LON_ANTERIOR IS NOT NULL
	        GROUP BY ID_OBSERVACION
	    )
	    SELECT
	        vsksr.KM_RUTA_SENTIDO,
	        vsksr.KM_COMERCIALES,
	        vsksr.KM_COMERCIALES_APROBADO,
	        NVL(ck.KM_CALCULADO_TRAZAS, 0) AS KM_CARGADO_CSV
	    FROM V_SICM_KM_SERVICIO_RECALC vsksr
	    LEFT JOIN CALCULO_KILOMETRAJE ck
	        ON ck.ID_OBSERVACION = p_id_observacion
	    WHERE vsksr.ID_SERVICIO = v_id_servicio;   -- filtro directo, sin depender del join
	
	END SP_OBTENER_KILOMETRAJE_TRAZA;
	
	
	PROCEDURE SP_ACTUALIZAR_OBSERVACION (
        p_id_observacion 			IN NUMBER,
        p_comentario_resolucion_do	IN VARCHAR2,
        p_km_ajustado 				IN NUMBER,
        p_id_motivo_rechazo 		IN NUMBER,
        p_usuario_do				IN VARCHAR2
    ) AS
    BEGIN
        UPDATE SICM_KM_OBSERVACION
        SET FECHA_RESOLUCION_DO      = SYSDATE,
            COMENTARIO_RESOLUCION_DO = p_comentario_resolucion_do,
            AREA_RESPONSABLE         = 'DIR',	
            KM_AJUSTADO              = p_km_ajustado,
            ID_MOTIVO_RECHAZO        = p_id_motivo_rechazo,
            FLAG_ESTADO  			 = 	CASE 
						                    WHEN p_id_motivo_rechazo IS NULL THEN 'APROBADO'
						                    ELSE 'PENDIENTE'
						                END,
            USUARIO_RESOLUCION_DO 	 = p_usuario_do
        WHERE ID_OBSERVACION = p_id_observacion;
	
		IF p_id_motivo_rechazo IS NULL THEN
	        
	        UPDATE SICM_KM_SERVICIO_RECALC sksr
			SET sksr.FLAG_ESTADO            = 'CORREGIDO',
			    sksr.KM_ADICIONAL_APROBADO  = p_km_ajustado,
			    sksr.MONTO_ADICIONAL_APROBADO = p_km_ajustado * (
		            SELECT st.PAGO_POR_KM
		            FROM SICM_TARIFAS_KILOMETRAJE st
		            WHERE st.TIPO_TRANSPORTE = sksr.CARROCERIA_SUBSIDIO_REGISTRO
		              AND st.ESTADO = 1
		        )
			WHERE sksr.ID_SERVICIO = (
			    SELECT sko.ID_SERVICIO 
			    FROM SICM_KM_OBSERVACION sko 
			    WHERE sko.ID_OBSERVACION = p_id_observacion
			);
	        
	    END IF;
        
    EXCEPTION
        WHEN OTHERS THEN
            RAISE_APPLICATION_ERROR(-20001, 'Error al actualizar la observación en el paquete: ' || SQLERRM);
    END SP_ACTUALIZAR_OBSERVACION;
    
    
    PROCEDURE UP_API_DESVIOS_MAPA_X_RUTA(
        P_CODIGO_RUTA       IN  VARCHAR2,
        P_CODIGO_SENTIDO    IN  VARCHAR2 DEFAULT NULL,
        P_FECHA             IN  VARCHAR2 DEFAULT NULL,
        P_CURSOR            OUT SYS_REFCURSOR
    ) AS
        V_FECHA DATE;
    BEGIN
        V_FECHA := NVL(TO_DATE(P_FECHA, 'DD/MM/YYYY'), TRUNC(SYSDATE));
 
        OPEN P_CURSOR FOR
            WITH VERSION_VALIDA AS (
                SELECT
                    C.ID_DESVIO_RUTA,
                    C.CODIGO_SENTIDO,
                    C.CODIGO_TIPO_TRAZO,
                    MAX(C.NRO_VERSION) AS NRO_VERSION_VALIDA
                  FROM TM_DESVIO_RUTA_COORDENADA@DBL_ORCLATU C
                 WHERE TRUNC(C.FECHA_CREA) <= V_FECHA
                   AND (C.ESTADO_VERSION = 'A' OR TRUNC(C.FECHA_MODIFICA) >= V_FECHA)
                 GROUP BY C.ID_DESVIO_RUTA, C.CODIGO_SENTIDO, C.CODIGO_TIPO_TRAZO
            )
            SELECT
                DR.ID_DESVIO_RUTA,
                DR.CODIGO_RUTA,
                DR.NUMERO_COMUNICACION,
                DR.ID_CLASIFICACION_DESVIO,
                CD.NOMBRE                              AS CLASIFICACION_DESVIO,
                TO_CHAR(DR.FECHA_INICIO, 'DD/MM/YYYY') AS FECHA_INICIO,
                TO_CHAR(DR.FECHA_FIN, 'DD/MM/YYYY')    AS FECHA_FIN,
                DR.ID_ESTADO_DESVIO,
                ED.NOMBRE                              AS ESTADO_DESVIO,
                C.ID_DESVIO_RUTA_COORDENADA,
                C.NRO_ORDEN,
                C.CODIGO_SENTIDO,
                C.CODIGO_TIPO_TRAZO,
                C.LATITUD,
                C.LONGITUD,
                C.NOMBRE_VIA,
                C.NRO_VERSION
              FROM TM_DESVIO_RUTA@DBL_ORCLATU DR
              INNER JOIN TM_ESTADO_DESVIO@DBL_ORCLATU ED
                 ON DR.ID_ESTADO_DESVIO = ED.ID_ESTADO_DESVIO
              INNER JOIN TM_CLASIFICACION_DESVIO@DBL_ORCLATU CD
                 ON DR.ID_CLASIFICACION_DESVIO = CD.ID_CLASIFICACION_DESVIO
              INNER JOIN VERSION_VALIDA VV
                 ON VV.ID_DESVIO_RUTA = DR.ID_DESVIO_RUTA
              INNER JOIN TM_DESVIO_RUTA_COORDENADA@DBL_ORCLATU C
                 ON C.ID_DESVIO_RUTA    = VV.ID_DESVIO_RUTA
                AND C.CODIGO_SENTIDO    = VV.CODIGO_SENTIDO
                AND C.CODIGO_TIPO_TRAZO = VV.CODIGO_TIPO_TRAZO
                AND C.NRO_VERSION       = VV.NRO_VERSION_VALIDA
             WHERE DR.CODIGO_RUTA = P_CODIGO_RUTA
               AND DR.ESTADO_REGISTRO = '1'                    -- Excluye anulados
               AND TRUNC(DR.FECHA_INICIO) <= V_FECHA           -- Ya había iniciado
               AND (DR.FECHA_FIN IS NULL OR TRUNC(DR.FECHA_FIN) >= V_FECHA) -- Aún no terminaba
               AND (P_CODIGO_SENTIDO IS NULL OR C.CODIGO_SENTIDO = P_CODIGO_SENTIDO)
             ORDER BY DR.ID_DESVIO_RUTA,
                      C.CODIGO_SENTIDO,
                      C.CODIGO_TIPO_TRAZO,
                      C.NRO_ORDEN;
    END UP_API_DESVIOS_MAPA_X_RUTA;

    
END PKG_SICM_DO_APROBACION;