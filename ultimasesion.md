# Última sesión — estado y pendientes

> Handoff para retomar sin perder contexto. **Última actualización: 2026-06-25.**
> Repo: `webSocketGPS_Recalc`. Componentes: **WebSocket** (ingesta GPS en vivo) + **`_recalc`** (cálculo del KM Comercial / subsidio, batch) + **`_dbtool`** (runner SQL).
> Conexiones por variable de entorno (NO en repo): `RECALC_CS_PROD`/`RECALC_CS_DEV` y `DBTOOL_CS`. PROD = `172.18.0.156/ORCL`, DEV = `10.100.104.87/ORCLATU` (user SISSUBSIDIO). Ver también `STATUS_CALCULO.md`.

---

## 1. `_recalc` — reglas vigentes del algoritmo (las más nuevas)
- **Viaje** = `(PLACA, FECHORA_INI_VIAJE)` (lo determina el equipo; no hay timeout). `FECHA_SERVICIO = TRUNC(tsinitialtrip)`. Cruza medianoche OK (Opción B). Idempotente por día (`BorrarDia`).
- **Buffer 1 km** (distancia mínima a la polilínea, ambas direcciones I+V).
- **Sentido de la cabecera = MAYORÍA de las primeras 100 tramas** (empate → 1ra). **YA NO filtra** tramas; es solo informativo (cabecera/buffer).
- **DELAY_REGISTRO** > 20 min (`FECHA_REGISTRO − FECHA_HORA_TRACK`).
- **GAP_TIEMPO: ELIMINADO** (ya no hay gate de 5 min — flexibilizado).
- **SALTO_VELOCIDAD (dinámico por velocidad): ELIMINADO**. Reemplazado por:
- **SALTO_DISTANCIA** (único filtro de salto): `dist entre puntos > 1 km` → no cuenta. Sigue atrapando teleports grandes (ej. APF827 ~20 km), pero ya no hay componente de tiempo/velocidad.
- **CAMBIO_SENTIDO: ELIMINADO** — ahora se contabiliza (el corredor ya cubre ambos sentidos).
- **VELOCIDAD_CERO** (<10 m parado), **REENTRADA**, **FUERA_BUFFER**.
- **Compactación** (no cambia KM): colapsa duplicados de mismo `FECHA_HORA_TRACK` y corridas de parada (<10 m) → `TRAMAS_AGRUPADAS` + `FECHA_HORA_FIN`.
- **Cabecera = detalle**: `TRAMAS_TOTAL` = nº filas del detalle; `POSTEOS_TOTAL` = posteos reales (conciliación). `EN_RUTA/FUERA/DESCARTADAS` sobre filas reales.
- **Bitácora `SICM_KM_CARGA`**: try/catch → si falla, `ESTADO='ERROR'` + detalle en `MENSAJE`. Se quitaron `INTENTOS/USUARIO/HOST`.

## 2. Columnas nuevas en `_RECALC` (DEV y PROD ya migrados)
- `SICM_KM_TRAZA_RECALC`: `FECHA_HORA_RECEPCION_TRAMA`, `SENTIDO_TRAMA`, `TRAMAS_AGRUPADAS`, `FECHA_HORA_FIN`.
- `SICM_KM_SERVICIO_RECALC`: `POSTEOS_TOTAL` (+ `FLAG_ESTADO`, `KM_RECALCULADO` heredadas de DEV, sin uso).
- `SICM_KM_CARGA`: quitadas `INTENTOS/USUARIO/HOST`. Script: `_dbtool/migracion_prod_kmcomercial.sql`.

## 3. Estado de la data en PRODUCCIÓN
- **PROD cargado y validado para 03/06→24/06 (22 días consecutivos)** con el algoritmo flexibilizado. **Cuadre perfecto** (TRAMAS_CAB=TRAMAS_DET, KM_MISMATCH=0, DUPLICADOS=0) en los 22 días. Falta solo el día en curso.
  - Logs por lote en `_recalc/run_PROD_*.log`. Comando: `dotnet bin/Release/net8.0/recalc.dll --env prod --fecha YYYY-MM-DD`.
  - Validación por día: `_dbtool/valida_prod_NN.sql`; estado general `_dbtool/estado_prod_recalc.sql` y `bitacora_prod.sql`.
  - KM por día (oficial vista): 22/06 = 956,673; 23/06 = 1,070,166; 24/06 = 1,064,817 (servicios ~60–71k/día por la inflación de viajes ya conocida).
- ⚠️ **Incidente 23/06 (RESUELTO)**: el motor falló con `ORA-01438` (lote DML) porque `KM_TOTALES_HAVERSINE` era `NUMBER(8,3)` y un GPS malogrado generó ~397,686 km de haversine en un viaje. **Fix SIN tocar el motor**: se ampliaron 3 columnas a `NUMBER(12,3)` (`_dbtool/amplia_cols_recalc.sql`): `KM_TOTALES_HAVERSINE` y `KM_COMERCIALES` en SERVICIO, `KM_ACUMULADO` en TRAZA. No afecta el KM de subsidio (KM_COMERCIALES usa tope 1 km/tramo). Re-corrida OK (`run_PROD_23_v2.log`).
- **DEV**: 17/18/19 recargado y validado (`truncate_dev_recalc.sql`, `valida_dev_17_19.sql`). Se truncó la tabla legacy `TRACK_GPS_API_UTI` (liberó ~2.3 GB); pendiente evaluar `GPS_UNIDAD_TRACK` (1.75 GB, legacy).
- ⚠️ Inflación de viajes del 13/06 en adelante (54k→69k) por fragmentación de `FECHORA_INI_VIAJE` (viajes 0-km); **no afecta el KM** (cuadre intacto). Pendiente conciliación de negocio.

## 4. WebSocket — validación de pertenencia (commit en `main`)
- **Rechaza (código 19)** tramas cuyo vehículo NO pertenece a la empresa/ruta autoritativa (`TM_VEHICULO→TR_EMPRESA_RUTA`, con TUC vigente `TTC.ID_ESTADO IN (1,4)`). IMEI vía `SICM_UNIDAD_GPS`.
- Catálogo enriquecido en Redis: HASH `cat:vehiculos_monitoreo`, valor `PLACA|RUC|RUTAS`. Refresco worker cada 30 min. Blindaje de transición (flag `Enriquecido`).
- Flags por código (no appsettings): `ValidarPertenenciaVehiculo=true`, `PertenenciaSoloObservar=false` (rechazo).
- **Desplegado en DEV** (funcionando; se vieron rechazos código 19 en vivo). **NO desplegado en PROD** todavía.

## 5. Hallazgos clave
- **Pertenencia**: ~1.95% de tramas/día en ruta ajena, **dominado por ABEXA (~84%)**; vehículos de una empresa entran por token de otra (ej. ALAMO sin token propio). Evidencia: `_dbtool/infractores_15.csv`, `dimensiona_prod_15.out`.
- **SALTO_VELOCIDAD**: `APF827` (IMEI 351536637277987, ruta 1481) GPS malogrado, rebota ~20 km cada 2 s (618 saltos el 03/06). **Cluster ruta 1228** = flota/operador con falla sistemática de saltos. Consulta: `_dbtool/buscar_salto_placa.sql`, `casos_salto_03.sql`.
- **Quiebre 12→16**: explosión de viajes 0 km (de ~300 a ~30k/día) y adherencia por servicio baja (98%→64-77%). NO afecta el KM (cuadre perfecto, ~76% posteos contabilizados estable); es **inflación de viajes** por fragmentación de `FECHORA_INI_VIAJE` y/o pertenencia. Pendiente investigar/conciliar.
- **Caso ruta 1336 (token ajeno, sub-conteo)**: la 1336 (RUC 20111250856, NOR LIMA) tiene **0 KM** porque 25 de sus 27 vehículos transmiten bajo la **ruta 1021** (RUC 20548632766, CKF) y otros bajo 1019/1110 — empresas distintas. Su KM (~72,821 en el periodo, ej. ALZ944 = 3,076 KM) se acredita a las otras rutas (1021 sobre-subsidiada). El campo `RUTA` de la trama NO es confiable; la verdad es el padrón (IMEI→ruta). Scripts: `analiza_1236.sql` (patrón), `flota_1336_donde_cayo.sql`, `km_misdirigido_1336.sql`. Pendiente: estrategia de recuperación (recalcular por flota del padrón / corregir sobre-crédito) — diseño pendiente, NO ejecutado.
- **Vista `V_SICM_KM_SERVICIO_RECALC`** (reporte a usuarios): hace **INNER JOIN a `VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU`** (`po.PLACA=s.PLACA AND po.FECHA_OPERATIVA=s.FECHA_SERVICIO`) → solo muestra servicios de vehículos **programados** ese día, y `KM_COMERCIALES_APROBADO` (tope = largo de ruta + 2). Por eso rutas que transmitieron pero NO estaban programadas no aparecen aunque el KM exista en la tabla base: ej. **1236** (transmitió 16–20 pero programada desde 21 → vista la muestra solo desde el 22, que es donde coinciden transmisión+programación; el 21 no transmitieron) y **1144** (06 transmitió sin programación → vista desde el 07). Diagnóstico: `_dbtool/diag_1236*.sql`, `prog_1236.sql`, `diag_1144.sql`, `ddl_vista.sql`. Es tema de **programación** (otra schema), no del recálculo.
- **Reporte proveedor ABEXA**: `recursos/ABEXA_INFO_enriquecido.xlsx` (531 placas) cruzado con padrón → 419 OK, 104 ruta NO coincide, 8 sin padrón. ABEXA manda placas a ruta ajena (26 a 1021 que son de 1336, etc.). Scripts: `gen_abexa_sql.py`, `merge_abexa.py`, `abexa_autoridad.sql`.

## 6. Pendientes
1. **Mantener PROD al día**: ya cargado 03→24. Correr los días nuevos a medida que cierran (`--env prod --fecha`).
2. **Desplegar la validación de pertenencia al WebSocket de PROD** (hoy solo en DEV).
3. **Negocio**: definir tratamiento de viajes **>24h** y **0 km** para la adherencia.
4. **Conciliar con proveedores**: saltos (APF827, cluster 1228) y pertenencia (ABEXA principal, ver `ABEXA_INFO_enriquecido.xlsx`).
5. **Ruta 1336 (y similares)**: definir estrategia para recuperar KM de rutas cuyo flota transmite bajo ruta ajena (recalcular por flota del padrón) y corregir el sobre-crédito en 1021/1019. Diseño pendiente.
6. **Programación (PLACAS_OPERATIVAS)**: coordinar con el área que completen la programación de días con transmisión sin programar (ej. 1236 días 16–20, 1144 día 06) para que aparezcan en la vista.

## 7. Scripts útiles en `_dbtool/`
- Cuadre/validación: `valida_final_03_16.sql`, `valida_det_final_03_16.sql`, `analisis_03_v2.sql`.
- Salto velocidad: `buscar_salto_placa.sql` (cambiar PLACA), `casos_salto_03.sql`.
- Pertenencia: `dimensiona_prod_15.sql`, `detalle_infractores_15.sql`, `infractores_15.csv`.
- Operación: `truncate_prod_recalc.sql`, `migracion_prod_kmcomercial.sql`, `carga_prod_full.sql`, `amplia_cols_recalc.sql` (fix precisión columnas).
- Reporte ejecutivo: `reporte_ejec_empresa_dia.sql` + `build_reporte_ejec.py` → `recursos/REPORTE_EJECUTIVO_KM_03al22jun.xlsx`; PDF: `build_pdf_reporte.py` → `recursos/REPORTE_EJECUTIVO_KM_03al22jun.pdf` (KM oficial de la vista, por empresa y por día). Requiere `reportlab` (pip).
- Casuística por ruta: `analiza_1236.sql`, `diag_1144.sql`, `flota_1336_donde_cayo.sql`, `km_misdirigido_1336.sql`, `ddl_vista.sql`.
