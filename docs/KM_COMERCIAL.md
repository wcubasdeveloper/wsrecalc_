# KM Comercial (Subsidio) — Especificación funcional y técnica

> Versión del nuevo modelo · 2026-06-04
> Aplica a: `Infrastructure/Services/KmComercialService.cs`, `KmComercialCalculator.cs`,
> `Background/RouteValidationWorker.cs`, `Background/KmComercialTimeoutWorker.cs`,
> paquete Oracle `PKG_SICM_KM_COMERCIAL`, tablas `SICM_KM_SERVICIO` / `SICM_KM_TRAZA`.

---

## 1. Objetivo

Medir los **kilómetros comerciales** efectivamente recorridos por cada vehículo **dentro del
corredor de su ruta autorizada**, por viaje, para servir de base al cálculo del **subsidio**.

**Definición operativa:**

> KM comercial = suma de la distancia real (Haversine) recorrida entre tramas GPS consecutivas
> de un mismo viaje, contando únicamente los tramos que ocurren **dentro del corredor de 1 km**
> y que pasan los filtros de calidad (sin saltos de GPS, sin micro-ruido).

No es distancia en línea recta inicio→fin, ni avance teórico sobre el eje de la ruta.

---

## 2. Reglas de negocio

| # | Regla |
|---|---|
| R1 | **Un viaje = un `tsinitialtrip`** (fechahora inicio viaje). Es el único identificador del viaje. |
| R2 | **Regla monótona:** `tsinitialtrip` mayor = viaje nuevo; igual = continúa; **menor = se ignora la trama**. |
| R3 | **Corredor de 1 km:** la trama está "dentro" si su distancia mínima a la polilínea de **ida o vuelta** es ≤ 1000 m. |
| R4 | **El conteo arranca en la primera trama** del viaje (sin ventana de calibración). |
| R5 | Solo se suma km **entre dos tramas ambas dentro** del corredor. |
| R6 | **El sentido (I/V) NO se usa para contar** (los dispositivos lo reportan mal); se guarda solo informativo. |
| R7 | **Saltos de GPS** (> 2 km por tramo) se descartan. |
| R8 | **Detenido / ruido GPS** (< 10 m y velocidad 0) no suma. |
| R9 | **No** se calcula % de adherencia ni se estima el largo de ruta (se cruza en el reporte final). |
| R10 | Cada trama produce **exactamente una traza** → la cabecera siempre cuadra con el detalle. |

---

## 3. Arquitectura del flujo

```
WebSocket  →  IngestTrackUseCase  →  Channel<Track>  →  TrackBufferService (bulk insert Oracle)
                                                              │
                                                              ▼
                                              Channel<RouteValidationRequest>
                                                              │
                                                              ▼
                                        RouteValidationWorker  (por batch)
                                          1. Pérdida de transmisión
                                          2. Despacho automático
                                          3. Fuera de ruta
                                          4. Headway
                                          5. Parada no autorizada
                                          6. ► KM COMERCIAL ◄  (este documento)
```

En el paso 6, las tramas del batch se procesan **agrupadas por placa y ordenadas por timestamp**,
de modo que el cálculo Haversine entre tramas consecutivas sea cronológico.

---

## 4. Máquina de estados (por placa)

El estado vivo del viaje se guarda en **Redis** (`km_comercial:{placa}`, TTL 12 h).

```
┌──────────────────────────── llega una trama (placa, ruta, tsinitialtrip) ───────────────────────────┐
│                                                                                                       │
│  ¿hay viaje activo en Redis?                                                                           │
│     ├─ ts <  activo  ──────────────► IGNORAR (trama vieja / desordenada)                               │
│     ├─ ts >  activo  ──────────────► CERRAR viaje activo (NUEVO_SERVICIO) ─┐                           │
│     └─ ts == activo  ──────────────► continuar                            │                           │
│                                                                            ▼                           │
│  ¿existe geometría (corredor) de la ruta?  ── No ─► no se procesa (no se crea servicio)                │
│                                                                                                       │
│  dist = min(dist a polilínea IDA, dist a polilínea VUELTA);   dentro = dist ≤ 1000 m                   │
│                                                                                                       │
│  ¿PRIMERA trama del viaje? (no había estado)                                                           │
│     └─ Sí ─► crear servicio (SP_INICIAR_SERVICIO idempotente)                                          │
│              guardar ANCLA (lat/lon)                                                                   │
│              TramasTotal=1; traza "INICIO_VIAJE" (km=0)                                                │
│              FIN                                                                                       │
│                                                                                                       │
│     └─ No  ─► TramasTotal++                                                                            │
│              haversine = dist(ancla → punto actual)                                                    │
│              ┌────────────────────────────────────────────────────────────┐                          │
│              │ fuera del corredor          → FUERA_BUFFER     (no suma)      │                          │
│              │ la anterior estaba fuera     → REENTRADA        (no suma)      │                          │
│              │ haversine > 2 km             → GPS_SALTO        (no suma)      │                          │
│              │ < 10 m y velocidad 0         → VELOCIDAD_CERO   (no suma)      │                          │
│              │ en otro caso                 → KM += haversine  (CONTABILIZADO)│                          │
│              └────────────────────────────────────────────────────────────┘                          │
│              mover ANCLA al punto actual (siempre)                                                     │
│              guardar traza                                                                             │
│                                                                                                       │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘

Al final de cada batch:
   • volcar todas las trazas a Oracle (1 insert batch)
   • actualizar EN VIVO la cabecera de los viajes abiertos (km y contadores)   ← Opción A
```

### Cierre del viaje
- **Nuevo viaje** (llega `tsinitialtrip` mayor) → `MOTIVO_CIERRE = NUEVO_SERVICIO`.
- **Timeout**: 4 h sin tramas (worker cada 15 min) → `MOTIVO_CIERRE = TIMEOUT`.

Al cerrar se escribe la cabecera final (`SP_CERRAR_SERVICIO`, `ID_ESTADO = 2`).

---

## 5. Progreso en vivo de la cabecera (Opción A)

Mientras el viaje está **abierto** (`ID_ESTADO = 1`), al final de cada batch se actualiza su
cabecera con el km y los contadores acumulados (`SP_ACTUALIZAR_PROGRESO`, que solo actúa si el
servicio sigue abierto). Así un viaje en curso ya muestra `TRAMAS_TOTAL` y `KM_COMERCIALES` reales
sin esperar al cierre. `HORA_FIN` en un viaje abierto refleja la hora de la última trama vista.

---

## 6. Parámetros y umbrales

| Parámetro | Valor | Dónde | Significado |
|---|---|---|---|
| Buffer del corredor | 1000 m | `KmComercialService` | Tolerancia lateral a cada lado de la ruta. |
| Salto GPS máx/tramo | 2 km | `KmComercialService` | Por encima se descarta el tramo. |
| Micro-movimiento | 10 m | `KmComercialService` | Bajo eso + velocidad 0 → no suma. |
| Timeout de cierre | 4 h | `KmComercialTimeoutWorker` | Sin tramas, se cierra el viaje. |
| Chequeo de timeout | 15 min | `KmComercialTimeoutWorker` | Frecuencia del worker. |
| Refresco de geometría | 1 h | `RutaGeometriaRefreshWorker` | Recarga de polilíneas desde Postgres. |
| TTL estado en Redis | 12 h | `RedisKmComercialCache` | Vida del estado del viaje. |

> Hoy estos umbrales están en código. Si se requiere ajustarlos sin recompilar, mover a
> `appsettings` (sección `KmComercial`) — mejora opcional pendiente.

---

## 7. Motivos de traza

| Motivo | ¿Suma km? | Significado |
|---|---|---|
| *(vacío)* / CONTABILIZADO | **Sí** | Tramo válido dentro del corredor. |
| `INICIO_VIAJE` | No | Ancla; primera trama dentro del corredor. |
| `INICIO_FUERA_BUFFER` | No | Primera trama, pero fuera del corredor. |
| `FUERA_BUFFER` | No | Punto a > 1 km de la ruta. |
| `REENTRADA` | No | Volvió al corredor; no se cuenta el tramo de cruce. |
| `GPS_SALTO` | No | Salto > 2 km (descartada). |
| `VELOCIDAD_CERO` | No | Detenido / ruido GPS. |

---

## 8. Modelo de datos

### `SICM_KM_SERVICIO` (cabecera, 1 fila por viaje)
Columnas en uso: `ID_SERVICIO`, `PLACA`, `IMEI`, `CODIGO_RUTA`, `SENTIDO` (informativo),
`RUC_EMPRESA`, `DNI_CONDUCTOR`, `TSINITIALTRIP`, `FECHA_SERVICIO`, `HORA_INICIO`, `HORA_FIN`,
`KM_COMERCIALES`, `KM_TOTALES_HAVERSINE`, `TRAMAS_TOTAL`, `TRAMAS_EN_RUTA`, `TRAMAS_FUERA_RUTA`,
`TRAMAS_DESCARTADAS`, `PORCENTAJE_EN_RUTA` (informativo), `ID_ESTADO` (1=abierto, 2=cerrado),
`MOTIVO_CIERRE`.

Columnas **conservadas pero ya no pobladas** (quedan NULL): `LARGO_RUTA_KM`, `FRACCION_INICIO`,
`FRACCION_FIN`, `SENTIDO_CORREGIDO`, `RESULTADO_SERVICIO` (= 'CERRADO').

### `SICM_KM_TRAZA` (detalle, 1 fila por trama)
`ID`, `ID_SERVICIO`, `PLACA`, `IMEI`, `CODIGO_RUTA`, `SENTIDO`, `FECHA_HORA`, `LATITUD`,
`LONGITUD`, `VELOCIDAD`, `DENTRO_BUFFER`, `DISTANCIA_RUTA` (dist. mín. al corredor),
`KM_TRAMO`, `KM_ACUMULADO`, `CONTABILIZADO`, `MOTIVO_DESCARTE`, `TSINITIALTRIP`.
(`FRACCION_RUTA` ya no se usa, queda 0.)

### Procedimientos `PKG_SICM_KM_COMERCIAL`
- `SP_INICIAR_SERVICIO` — idempotente por `(PLACA, TSINITIALTRIP)`.
- `SP_ACTUALIZAR_PROGRESO` — progreso en vivo (solo si `ID_ESTADO = 1`).
- `SP_CERRAR_SERVICIO` — cierre final.
- `SP_INSERT_TRAZA` — inserción de traza (en batch desde C#).

---

## 9. Garantías de calidad (invariantes)

Por construcción, en cada servicio:

1. `TRAMAS_TOTAL` (cabecera) = `COUNT(*)` de trazas (detalle).
2. `KM_COMERCIALES` (cabecera) = `Σ KM_TRAMO` contabilizado (detalle) = `MAX(KM_ACUMULADO)`.
3. No existen viajes con 0 tramas (cada servicio tiene ≥ 1 trama).

Monitoreo permanente con la vista **`V_KM_SERVICIO_RECON`**:

```sql
SELECT COUNT(*) FROM V_KM_SERVICIO_RECON WHERE CUADRA = 'NO';  -- debe ser 0
```

---

## 10. Casos prácticos

| Caso | Comportamiento |
|---|---|
| Bus parado 10 min en paradero | Tramas con velocidad 0 y sin movimiento → `VELOCIDAD_CERO`. No infla el km. |
| Bus se desvía 1.5 km de su ruta | Mientras está a > 1 km → `FUERA_BUFFER`, ese trayecto **no cuenta**. Al volver, `REENTRADA` y sigue contando. |
| GPS reporta un punto en otra ciudad (1 trama) | Tramo > 2 km → `GPS_SALTO`, descartado; el ancla avanza y se mide desde el siguiente punto real. |
| Dispositivo manda sentido equivocado | Indiferente: el corredor se evalúa contra ida **y** vuelta; el km es distancia real. No se pierde ni se infla. |
| Dispositivo retransmite tramas viejas (otro viaje) | `tsinitialtrip` menor al activo → tramas ignoradas. No fragmenta ni ensucia. |

---

## 11. Alcance / límites conscientes

- No determina si el viaje fue "completo" ni calcula cobertura (eso es del reporte final, cruzando
  km recorridos vs. longitud autorizada que vive en otra base).
- No corrige el sentido.
- En un arranque en frío (FLUSHALL + wipe), el único viaje en curso por bus en ese instante queda
  parcial (ancla a mitad de ruta). Esperado; conviene hacer el arranque en horario de baja operación.
- Requiere **Redis persistente** (AOF) en producción para que los viajes en curso sobrevivan a un
  reinicio sin descuadrar la cabecera.

---

## 12. Despliegue (orden)

1. Aplicar el paquete `db/01_pkg_sicm_km_comercial_body.sql` (incluye `SP_ACTUALIZAR_PROGRESO`).
2. (Reinicio de pruebas) `db/00_wipe_data.sql` + `FLUSHALL` de Redis (o borrar solo `km_comercial:*`).
3. Aplicar `db/02_post_wipe_constraint.sql` (UNIQUE `PLACA,TSINITIALTRIP` + índice).
4. Aplicar `db/03_view_reconciliacion.sql` (vista de cuadre).
5. Desplegar la aplicación.
6. Verificar: `SELECT COUNT(*) FROM V_KM_SERVICIO_RECON WHERE CUADRA='NO';` → 0.
