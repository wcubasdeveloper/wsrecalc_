# Reglas de cálculo de KM comercial — motor `_recalc`

> Basado en la lógica real de `_recalc/Program.cs` (función `ClasificarTrama` y alrededores).
> Este motor NO toca las tablas originales; escribe en `SICM_KM_SERVICIO_RECALC` / `SICM_KM_TRAZA_RECALC`.

## 1. Parámetros / constantes del motor

| Constante | Valor | Significado |
|---|---|---|
| `BUFFER_M` | 1000 m | Ancho del corredor de la ruta (buffer alrededor de la geometría) |
| `MIN_KM` | 0.01 km (10 m) | Umbral de micro-movimiento |
| `CELL` | 0.01° (~1.1 km) | Tamaño de celda de la grilla espacial (solo optimización de búsqueda) |
| `DELAY_MAX_MIN` | 20 min | Rezago máximo permitido entre `FECHA_HORA_TRACK` (hora real del GPS) y `FECHA_REGISTRO` (hora de recepción) |
| `SENTIDO_MUESTRA` | 100 tramas | Nº de primeras tramas del viaje usadas para decidir el SENTIDO de cabecera (ya no filtra tramas) |
| `SALTO_MAX_KM` | 1 km | Único filtro de "salto": distancia máxima admitida entre un punto y el punto anterior |

Nota histórica (ver commits del repo): antes existían también un filtro por `GAP_TIEMPO` (hueco de 5 min) y un filtro por `SALTO_VELOCIDAD` (>140 km/h); **ambos fueron eliminados** — hoy el único filtro de salto es `SALTO_DISTANCIA` (>1 km). El cambio de sentido tampoco descarta: se contabiliza igual, el sentido solo define la cabecera del viaje.

## 2. Unidad de análisis: el viaje

- Un viaje se identifica por `PLACA` + `TSINITIALTRIP` (timestamp de inicio de viaje), y debe ser monótono creciente. Una trama con `tsIni` menor a la del viaje en curso se ignora (trama vieja).
- El **sentido del viaje** (I/V) se decide por mayoría simple (>50%) de las primeras `SENTIDO_MUESTRA` (100) tramas; en empate gana el sentido de la primera trama. Es solo un dato de cabecera, no afecta si el KM cuenta o no.
- La **primera fila** de cada viaje es el "ancla" (`INICIO_VIAJE` o `INICIO_FUERA_BUFFER`): fija el punto de referencia (última lat/lon) pero **nunca contabiliza KM** por sí misma.
- Un viaje con **1 sola trama total** se descarta por completo (no se emite servicio) — se considera "viaje basura" / churn de `tsinitialtrip`.

## 3. Cuándo SÍ se contabiliza KM

Una trama contabiliza KM (`CONTABILIZADO=1`) solo si, en orden, **no** cae en ninguno de los motivos de descarte de la sección 4, es decir cuando simultáneamente:

- El registro llegó a tiempo (`delay ≤ 20 min`).
- El punto actual está **dentro** del corredor de la ruta (buffer de 1000 m).
- El punto **anterior** también estaba dentro del corredor (no es una reentrada).
- La distancia Haversine al punto anterior es **≤ 1 km** (no hay salto).
- No es un "punto detenido" (distancia < 10 m **y** velocidad = 0).

En ese caso: `kmTramo = distancia Haversine al punto anterior` y se suma a `KM_COMERCIALES` del servicio.

## 4. Cuándo NO se contabiliza KM (motivos de descarte)

El motor evalúa las condiciones **en este orden** (la primera que se cumple gana):

| Orden | Motivo (`MOTIVO_DESCARTE`) | Condición | Explicación |
|---|---|---|---|
| 1 | `DELAY_REGISTRO` | `FECHA_REGISTRO - FECHA_HORA_TRACK > 20 min` | La trama llegó demasiado tarde al servidor; no es confiable en tiempo real |
| 2 | `FUERA_BUFFER` | El punto actual está a más de 1000 m de la geometría de la ruta | El vehículo se salió del corredor comercial |
| 3 | `REENTRADA` | El punto anterior estaba fuera del buffer (aunque el actual esté dentro) | Evita contar el "salto" de reingreso al corredor como KM recorrido |
| 4 | `SALTO_DISTANCIA` | Distancia Haversine al punto anterior > 1 km | Salto de posición no plausible entre dos tramas consecutivas (único filtro de salto que queda) |
| 5 | `VELOCIDAD_CERO` | Distancia < 10 m **y** velocidad reportada = 0 | Vehículo detenido / ruido GPS sin desplazamiento real |
| — | (ancla) | Primera trama del viaje | No tiene punto anterior con el cual comparar; solo fija el punto de partida |

Adicional (no es un motivo de descarte de KM, pero afecta el resultado global):
- **Viajes de 1 sola trama**: se descartan enteramente (no generan servicio ni KM).

## 5. Compactación (no afecta el KM, solo reduce filas)

Filas consecutivas con el mismo motivo de descarte (`VELOCIDAD_CERO` o `FUERA_BUFFER`) y desplazamiento menor a 10 m se **agrupan** en una sola fila de traza (incrementando `TRAMAS_AGRUPADAS` y extendiendo `FECHA_HORA_FIN`), igual que las tramas con timestamp idéntico (reenvíos duplicados). Esto reduce ruido en el detalle pero **no cambia el KM contabilizado** ni los conteos de cabecera (que se calculan sobre las filas ya compactadas).

## 6. Resumen visual del flujo de decisión por trama

```
¿Es la 1ra trama del viaje?
 └─ Sí → INICIO_VIAJE / INICIO_FUERA_BUFFER (0 km, fija punto de referencia)
 └─ No → evaluar en orden:
     1. delay > 20 min?            → DELAY_REGISTRO      (no cuenta)
     2. fuera del buffer (1km)?    → FUERA_BUFFER         (no cuenta)
     3. punto anterior fuera?      → REENTRADA            (no cuenta)
     4. salto > 1 km?              → SALTO_DISTANCIA      (no cuenta)
     5. mov < 10m y vel = 0?       → VELOCIDAD_CERO       (no cuenta)
     6. ninguna de las anteriores  → CONTABILIZADO (suma Haversine al KM)
```

## 7. Ojo con `BorrarDia` y `FLAG_VIAJE_REPUESTO`

`_recalcreposicion` (motor aparte, ver `docs/implementacionreposicion.md`) marca `SICM_KM_SERVICIO_RECALC.FLAG_VIAJE_REPUESTO=1` en los viajes oficiales que quedaron superados por una reposición aprobada. Como `BorrarDia` (sección 2, `Program.cs`) borra y reinserta **todo** el día antes de recalcular, **re-correr `_recalc --fecha` sobre un día ya repuesto (03-12 jun) resetea ese flag a 0**. Si eso pasa, hay que re-aplicarlo manualmente desde `SICM_REPO_VIAJE` (ver sección 10 de `docs/implementacionreposicion.md`).

## 8. `FLAG_PROGRAMADO` — congelado al momento del cálculo, no un valor "en vivo"

Desde 2026-07-16, `_recalc` consulta `PLACAS_OPERATIVAS@DBL_ORCLATU` (schema **SISSIT**, otro sistema, **solo lectura**) una vez por corrida, con el mismo criterio de match que usa hoy `V_SICM_KM_SERVICIO_RECALC` (`PLACA` + `FECHA_OPERATIVA = FECHA_SERVICIO`), y graba el resultado en `SICM_KM_SERVICIO_RECALC.FLAG_PROGRAMADO` / `FECHA_PROGRAMACION_REGISTRO`. Esto existe porque se detectó que SISSIT permite registrar programación **retroactivamente** (semanas después de la fecha operativa) — como la vista antes consultaba en vivo, el mismo período ya cerrado podía mostrar un KM oficial distinto según cuándo se generara el reporte (ver hallazgo del 2026-07-16 sobre RUC 20126076101/20135037967/20536007785).

**Importante — no hay plazo de gracia aplicado (decisión explícita)**: el flag se graba tal cual está PLACAS_OPERATIVAS **en el momento exacto en que corre `_recalc`**, sin exigir que la programación se haya registrado dentro de ningún plazo. Esto significa que **una futura re-corrida de `_recalc --fecha` sobre un día ya calculado puede volver a capturar una programación registrada tarde**, si alguien la edita en SISSIT entre una corrida y la siguiente — el mismo problema de fondo, solo que ahora limitado a cuándo se re-corre `_recalc` (que es poco frecuente) en vez de cada vez que alguien lee un reporte (que es constante). Si se necesita blindar también contra esto, la opción es agregar una regla de plazo fijo (`FECHA_REGISTRO <= FECHA_OPERATIVA + N días`) a la consulta — pendiente de definición de negocio.

**La corrección retroactiva de datos ya calculados** (03-jun a 02-jul-2026, afectados por la habilitación retroactiva que se extendió hasta el 15-jul cuando debía cerrar el 07-jul) usa un corte fijo (`FECHA_REGISTRO <= 2026-07-07 23:59:59`) vía `_dbtool/corrige_flag_programado_03jun_02jul.py` — ver ese script para el detalle.

## 9. Candado de corrida — una sola instancia por día, y días ya calculados protegidos

**Incidente que lo motivó (2026-09-08, día 07-set).** Dos instancias de `_recalc` corrieron a la vez sobre el mismo día. Como los IDs se asignan con `SELECT MAX(ID_SERVICIO)+1` en memoria (no con una secuencia Oracle), la segunda reventó con `ORA-00001` (`PK_KM_SERVICIO_RECALC`) y dejó un log encabezado por `== ERROR ==`, mientras la otra terminaba `OK` 11 minutos después. Ese log de error hizo reprocesar un día que en realidad estaba bien — y como `BorrarDia` (sección 2) elimina el día entero antes de recalcular, cada reproceso fallido dejó el día **vacío**. Se perdieron los 64,194 servicios / 1,552,687.9 km ya calculados.

Agravante: `CargaLogInicio` solo reseteaba `ESTADO`/`FECHA_INICIO`/`FECHA_FIN`/`MENSAJE`, dejando intactos `POSTEOS`/`SERVICIOS`/`TRAZAS`/`KM_TOTAL`/`CUADRA`. El día quedó sin una sola fila en las tablas, pero la bitácora seguía mostrando `KM_TOTAL=1,552,687.94` y `CUADRA='S'` de la corrida buena — es decir, **un día vacío que se leía como correcto**.

**Qué hace ahora `CargaLogInicio`** (se ejecuta ANTES de `BorrarDia`, así que si aborta no se borra nada):

1. **Limpia las métricas** al marcar `EN_PROCESO`: `POSTEOS`, `SERVICIOS`, `TRAZAS`, `KM_TOTAL`, `CUADRA` y `FLAG_PRESUPUESTO_ALCANZA` quedan en `NULL`. Un día en proceso o fallido ya no puede mostrar números de una corrida anterior.
2. **Toma el día con un `UPDATE` condicional** (atómico por el bloqueo de fila de Oracle: si dos instancias compiten, exactamente una afecta 1 fila). No lo toma si:
   - hay otra corrida `EN_PROCESO` con `FECHA_INICIO` de menos de **6 h** (una corrida normal tarda 1–2 h; pasada la ventana se asume proceso muerto), o
   - el día ya está en `OK` o `PENDIENTE` — ambos son días completamente calculados.
3. **Registra `INTENTOS`, `USUARIO` y `HOST`** (columnas que ya existían sin usar). Con esto, dos corridas simultáneas se ven en la bitácora.

**Flags nuevos:**

| Flag | Para qué |
|---|---|
| `--force` | Recalcular un día que ya está en `OK` o `PENDIENTE`. Sigue respetando el candado de corrida viva. |
| `--force-lock` | Además, destrabar un día que quedó `EN_PROCESO` por una corrida muerta (implica `--force`). |

> **Ojo con `--force-lock`**: no usarlo si la otra corrida sigue viva. Dos instancias sobre el mismo día chocan en el PK porque los IDs salen de `MAX(...)+1`, no de una secuencia. Antes de usarlo, verificar que no haya un proceso `recalc` corriendo.

**Pendiente (no hecho aquí)**: cambiar la asignación de IDs a una secuencia Oracle (`SICM_KM_SERVICIO_RECALC.ID_SERVICIO` y `SICM_KM_TRAZA_RECALC.ID`) eliminaría la causa de raíz del `ORA-00001`. Requiere DDL en PROD.

**Regla de operación**: si un log dice `== ERROR ==`, verificar el estado real en `SICM_KM_CARGA` y contar filas del día **antes** de reprocesar. Un log con error no significa que el día esté mal — puede ser una segunda instancia que chocó contra una corrida buena.
