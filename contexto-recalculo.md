# Contexto — Recálculo de KM Comercial (Subsidio) por día

> Procedimiento EXACTO para reconstruir el KM comercial de **un día** a partir de los
> posteos GPS crudos, aplicando la **lógica nueva**, escribiendo en tablas copia `_RECALC`
> (sin tocar las tablas originales). Última actualización: 2026-06-07.

---

## 1. Objetivo y por qué

La data histórica fue calculada con la **lógica vieja** (fracción/sentido) que producía
descuadres cabecera↔detalle, rutas enteras en 0 km y fragmentación masiva por `tsinitialtrip`.
La **lat/lon de los posteos está bien**, así que se reconstruye desde cero re-ejecutando el
**motor nuevo** sobre los posteos crudos. El resultado queda en `_RECALC` para validar antes de
cualquier reemplazo (swap) en las tablas reales.

---

## 2. Ambiente y conexiones

- **Oracle producción:** `HOST=172.18.0.156 PORT=1521 SID=ORCL`, usuario `SISSUBSIDIO`.
  (cadena de conexión completa embebida en `_recalc/Program.cs`, variable `CS`).
- **DB link `DBL_ORCLATU`** (accesible desde ese Oracle) → trae la **geometría de rutas**.
- Herramienta de consulta de solo lectura/DDL: `_dbtool/` (escribir SQL en `_dbtool/query.sql`,
  sentencias separadas por `;;`, y `dotnet run -c Release`).
- Herramienta de reproceso: `_recalc/` (ejecutable suelto, **no toca el proyecto WebSocket**).

---

## 3. Fuentes de datos

| Qué | Tabla / objeto | Filtro |
|---|---|---|
| Posteos GPS crudos | `SICM_VEHICULO_TRANSMISIONES` | `FECHA_HORA_TRACK` dentro del día |
| Geometría rutas (base) | `TR_EMPRESA_RUTA@DBL_ORCLATU` | `ID_ESTADO = 1` (ruta activa); trae `CODIGO_RUTA`, `RUC` |
| Geometría rutas (puntos) | `TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU` | join por `ID_EMPRESA_RUTA`; `SSENTIDO`: A→I, B→V |
| Destino cabecera | `SICM_KM_SERVICIO_RECALC` | copia (estructura = `SICM_KM_SERVICIO`) |
| Destino detalle | `SICM_KM_TRAZA_RECALC` | copia (estructura = `SICM_KM_TRAZA`) |

Columnas relevantes de transmisiones: `PLACA, IMEI_GPS, RUTA, SENTIDO(0/1), LATITUD, LONGITUD,
VELOCIDAD, FECHA_HORA_TRACK, FECHORA_INI_VIAJE (=tsinitialtrip), DNI_CONDUCTOR`.

---

## 4. Reglas de la lógica nueva (las que aplica el reproceso)

1. **Viaje = `(PLACA, tsinitialtrip)`** donde `tsinitialtrip = FECHORA_INI_VIAJE`.
2. **Regla monótona:** procesando por placa en orden `FECHA_HORA_TRACK`:
   `tsinitialtrip` mayor = viaje nuevo; igual = continúa; menor = se ignora la trama.
3. **Ancla en la PRIMERA trama** del viaje (no hay ventana de calibración).
4. **Corredor de 1 km:** una trama está "dentro" si la distancia mínima a la polilínea de la ruta
   (cualquiera de los dos sentidos) es ≤ 1000 m. El sentido se mapea **0 = I, 1 = V**.
5. **Sentido de la foto:** el sentido del viaje se fija con la **primera trama** (despacho). Una trama
   cuyo sentido ≠ al despachado **no suma km** (`CAMBIO_SENTIDO`) → un mal despacho reduce el KM.
6. **KM = distancia real Haversine** entre posteos consecutivos, contabilizada solo si ambos están
   dentro del corredor.
7. **Filtros (no suman km):** `DELAY_REGISTRO` (FECHA_HORA_TRACK→FECHA_REGISTRO > 20 min),
   `GAP_TIEMPO` (> 5 min entre tramas; reemplaza al antiguo salto por distancia),
   `VELOCIDAD_CERO` (<10 m y velocidad 0), `FUERA_BUFFER` (>1 km de la ruta),
   `REENTRADA` (la trama previa estaba fuera).
8. **Sin adherencia / % / largo de ruta** — eso se cruza después contra la longitud de ruta
   autorizada (otra tabla). Aquí solo se calculan los **km recorridos**.
9. **Opción 2 (limpieza):** NO se persisten los viajes de **1 trama / 0 km** (fragmentos de churn).
10. **`FECHA_SERVICIO = TRUNC(tsinitialtrip)`** (día de inicio real del viaje, no la fecha de proceso).
11. **Invariantes (data contrarrestable):** `TRAMAS_TOTAL = nº de trazas` y
    `KM_COMERCIALES = Σ KM_TRAMO contabilizado = MAX(KM_ACUMULADO)`.

---

## 5. Cómo funciona el ejecutable `_recalc`

1. Carga la geometría de TODAS las rutas activas (vía DB link) a un **índice de grilla**
   (celdas ~0.01° ≈ 1.1 km) → para cada posteo solo evalúa puntos de las celdas vecinas
   (rápido; la polilínea es muy densa). También arma el mapa **ruta→RUC**.
2. Lee los IDs máximos actuales de `_RECALC` y **continúa la secuencia** de `ID_SERVICIO`/`ID`
   (permite AGREGAR otro día sin colisionar el PK).
3. Lee los posteos del día ordenados por `PLACA, FECHA_HORA_TRACK` y aplica las reglas (sección 4).
4. Escribe a `_RECALC` por lotes con `COMMIT` (servicios en lotes de 1000, trazas de 5000;
   **siempre servicios (padre) antes que trazas (hijo)**).
5. Caps de seguridad: `DISTANCIA_RUTA` ≤ 999999.99 (NUMBER(8,2)), `VELOCIDAD` ≤ 9999.9 (NUMBER(5,1)).

**Flags:** `--fecha YYYY-MM-DD` (día a procesar) · `--create-tables` (crea las `_RECALC` si no existen)
· `--truncate` (vacía las `_RECALC` — ⚠️ borra TODOS los días) · `--ruta XXXX` (acotar a una ruta, para pruebas).

---

## 6. PROCEDIMIENTO para reconstruir UN día

### 6.1 Preparación (una sola vez)
- Crear tablas copia + índices + PK + FK (ya hecho en este ambiente). Si hiciera falta recrearlas:
  - `recalc --create-tables` (crea `SICM_KM_SERVICIO_RECALC` / `SICM_KM_TRAZA_RECALC` vacías).
  - Índices (vía `_dbtool`): `IDX_KM_SERV_ESTADO_R(ID_ESTADO)`, `IDX_KM_SERV_FECHA_R(FECHA_SERVICIO)`,
    `IDX_KM_SERV_PLACA_R(PLACA)`, `IDX_KM_SERV_RUTA_R(CODIGO_RUTA)`, `IDX_KM_SERV_TSINI_R(PLACA,TSINITIALTRIP)`,
    `IDX_KM_TRZ_SERVICIO_R(ID_SERVICIO)`; PK `PK_KM_SERVICIO_RECALC(ID_SERVICIO)`.

### 6.2 ⚠️ El FK debe estar DESHABILITADO durante la carga
La carga masiva por lotes choca con el FK `FK_KM_TRAZA_SERV_R` (traza→servicio). Antes de cargar:
```sql
ALTER TABLE SICM_KM_TRAZA_RECALC DISABLE CONSTRAINT FK_KM_TRAZA_SERV_R;
```
> Mantenerlo deshabilitado mientras se vayan agregando más días. Al final de TODOS los días, recién
> reactivarlo (valida integridad): `ALTER TABLE SICM_KM_TRAZA_RECALC ENABLE CONSTRAINT FK_KM_TRAZA_SERV_R;`

### 6.3 Ejecutar el reproceso del día (APPEND, conserva días previos)
```
cd _recalc
dotnet run -c Release -- --fecha 2026-06-05
```
- **Sin `--truncate`** (conserva los días ya cargados).
- Los IDs continúan solos desde el máximo existente.
- Tarda **~14 min** por día (~20M posteos): carga geometría + cálculo + escritura.

### 6.4 Si la corrida falla a mitad (deja data parcial)
La escritura va commiteando por lotes, así que un fallo deja **parcial** ese día. Limpiarla por el
rango de IDs nuevos (no toca días previos). Tomar el "IDs continúan desde: servicio=N" que imprime
el log al inicio (= máximo de los días previos) y borrar lo superior:
```sql
DELETE FROM SICM_KM_TRAZA_RECALC    WHERE ID_SERVICIO > N;
DELETE FROM SICM_KM_SERVICIO_RECALC WHERE ID_SERVICIO > N;
COMMIT;
```
(con el FK deshabilitado el orden de borrado da igual). Luego repetir 6.3.

### 6.5 Validación post-carga
```sql
-- conteo por día
SELECT TO_CHAR(FECHA_SERVICIO,'YYYY-MM-DD') DIA, COUNT(*) SERV, ROUND(SUM(KM_COMERCIALES),1) KM
FROM SICM_KM_SERVICIO_RECALC GROUP BY TO_CHAR(FECHA_SERVICIO,'YYYY-MM-DD') ORDER BY 1;

-- cuadre cabecera vs detalle (debe dar 0 mismatches)
WITH d AS (SELECT ID_SERVICIO, COUNT(*) CNT,
                  SUM(CASE WHEN CONTABILIZADO=1 THEN KM_TRAMO ELSE 0 END) KMSUM,
                  MAX(KM_ACUMULADO) ACUM
           FROM SICM_KM_TRAZA_RECALC GROUP BY ID_SERVICIO)
SELECT SUM(CASE WHEN s.TRAMAS_TOTAL<>d.CNT THEN 1 ELSE 0 END) TRAMAS_MISMATCH,
       SUM(CASE WHEN ABS(NVL(s.KM_COMERCIALES,0)-NVL(d.KMSUM,0))>=0.01 THEN 1 ELSE 0 END) KM_MISMATCH
FROM SICM_KM_SERVICIO_RECALC s JOIN d ON d.ID_SERVICIO=s.ID_SERVICIO;

-- sin huérfanos (debe dar 0)
SELECT COUNT(*) FROM SICM_KM_TRAZA_RECALC t
 WHERE NOT EXISTS (SELECT 1 FROM SICM_KM_SERVICIO_RECALC s WHERE s.ID_SERVICIO=t.ID_SERVICIO);
```

### 6.6 Cierre (cuando ya estén TODOS los días)
```sql
ALTER TABLE SICM_KM_TRAZA_RECALC ENABLE CONSTRAINT FK_KM_TRAZA_SERV_R;  -- valida integridad
```
El **swap** a las tablas reales (respaldar → borrar día → insertar de `_RECALC`) es un paso
aparte y **solo con autorización explícita** (no forma parte de este reproceso).

---

## 7. Notas / consideraciones importantes

- **No usar `--truncate`** salvo que se quiera rehacer TODO desde cero (borra todos los días).
- **`FECHA_SERVICIO` = fecha del `tsinitialtrip`**, por eso un día procesado puede dejar un pequeño
  remanente de servicios con fecha de días previos (viajes con `tsinitialtrip` algo viejo pero estable).
  Es esperado; el grueso cae en el día correcto.
- **Churn:** ~300–540 placas (un proveedor GPS, p.ej. RUC `20458050261`) mandan `tsinitialtrip`
  inestable → con la opción 2 sus fragmentos de 1 trama no se persisten (sumaban 0 km). Reclamar al proveedor.
- **Originales intactas:** este procedimiento solo lee `SICM_VEHICULO_TRANSMISIONES` y escribe en `_RECALC`.
- **Tiempo:** ~14 min por día (referencia: 05-jun, 21.4M posteos → 22,034 servicios en 847 s).

---

## 8. Estado actual del reproceso (registro)

| Día | Servicios | KM |
|---|---|---|
| 2026-06-03 | 19,079 | 641,211 |
| 2026-06-04 | 20,683 | 682,456 |
| 2026-06-05 | 20,724 | 704,682 |

Total `_RECALC`: 61,486 servicios · 57,925,529 trazas · 0 huérfanos.
FK `FK_KM_TRAZA_SERV_R`: **DESHABILITADO** (se reactiva al terminar de cargar todos los días).
