# Gestión de Reposición de GPS — guía técnica para implementar la parte visual

> Audiencia: programador que va a construir la UI/API de gestión (pantallas de carga, revisión y reporte) sobre lo que ya existe en el backend. Este documento explica la lógica de negocio, el modelo de datos y el motor de cálculo para que la parte visual pueda consumirlos correctamente, sin necesidad de leer el código de `_recalcreposicion`.

## 1. Qué es esto y por qué existe

Algunas empresas de transporte no transmitieron GPS (o no quedaron programadas) entre el **03 y el 13 de junio de 2026**, y por lo tanto no tienen KM oficial esos días en el sistema de subsidio. Este módulo permite que esas empresas entreguen su GPS crudo vía **CSV**, se calcule el KM con las mismas reglas de negocio que usa el motor oficial (`_recalc`), y el resultado pase por una revisión humana antes de considerarse para el subsidio.

**Principio de aislamiento (con una excepción explícita, ver abajo): este módulo es paralelo.**
- No modifica el motor oficial `_recalc` ni una línea.
- **Excepción deliberada (desde la fase de tope de viajes/precedencia)**: sí escribe un único campo en una tabla oficial — `SICM_KM_SERVICIO_RECALC.FLAG_VIAJE_REPUESTO` — para marcar los viajes oficiales que quedaron superados por una reposición. Fuera de eso, no escribe nada más en tablas oficiales (`SICM_KM_CARGA`, `SICM_KM_TRAZA_RECALC` nunca se tocan). Ver sección 5.4 y el riesgo operativo en la sección 10.
- Todo el resto del resultado vive en 3 tablas propias de este módulo: `SICM_REPO_CARGA`, `SICM_REPO_VIAJE`, `SICM_REPO_TRAZA`.
- Incorporar el KM aprobado al consolidado de pago del subsidio es un paso de negocio **externo** a este módulo (no lo hace este sistema).

El motor de cálculo (backend) ya existe: proyecto `_recalcreposicion/` (hermano de `_recalc/` y `_dbtool/` en la raíz del repo), un ejecutable .NET 8 de consola. Este documento describe qué hace y qué tablas usa, para que la UI se construya encima.

## 2. Flujo de negocio (2 roles)

```
Usuario EMPRESA sube un CSV (1 archivo por RUC, puede traer varias placas/rutas y varios días)
        │
        ▼
_recalcreposicion --modo cargar
  1. Valida formato, RUC del solicitante, rango de fechas (solo 03-12 jun 2026) y pertenencia (padrón)
  2. Calcula el KM de las filas que pasaron todas las validaciones (mismas reglas que _recalc + desvíos autorizados)
  3. Guarda en SICM_REPO_TRAZA SOLO las filas que pasaron validación y se calcularon (ver nota abajo)
  4. Crea 1 fila en SICM_REPO_CARGA, N filas en SICM_REPO_VIAJE (una por viaje)
  → SICM_REPO_CARGA.ESTADO = 'EN_REVISION'
        │
        ▼
Usuario DIRECCIÓN DE OPERACIONES revisa el paquete YA CALCULADO
  - Ve el detalle de viajes (KM, tramas, % en ruta, etc.)
  - Puede EXCLUIR viajes o placas puntuales por anomalía (queda con motivo)
  - Aprueba el resto (o rechaza toda la carga)
        │
        ▼
_recalcreposicion --modo revisar
  → SICM_REPO_CARGA.ESTADO = 'APROBADO' / 'APROBADO_PARCIAL' / 'RECHAZADO'
  → SICM_REPO_CARGA.KM_TOTAL_APROBADO = suma solo de los viajes con ESTADO_REVISION='APROBADO'
        │
        ▼
(Fuera de este sistema) El área de subsidio decide si incorpora el KM aprobado al consolidado de pago.
```

**Importante para la UI**: el cálculo de KM es **automático e inmediato** al cargar el CSV — no hay aprobación previa al cómputo. La revisión humana ocurre **después**, sobre el resultado ya calculado. Esto es intencional: el revisor necesita ver el KM calculado para poder juzgar si hay una anomalía que amerite excluir un viaje o placa puntual.

**Cambio 2026-07-14 — no se persisten las filas rechazadas**: al principio el diseño guardaba en `SICM_REPO_TRAZA` **todas** las filas del CSV, incluso las rechazadas (fuera de rango, fuera de padrón, RUC ajeno, formato inválido), para trazabilidad punto a punto. Con archivos reales de hasta ~2.5M filas y tasas de rechazo de 30-50%+, esto sobrecargaba la base de datos con filas que nunca se iban a usar. Ahora `SICM_REPO_TRAZA` **solo contiene las filas que pasaron todas las validaciones y llegaron a calcularse** (formaron parte de un viaje, contabilizado o no). Las filas rechazadas **no se guardan fila por fila** — se cuentan (`FILAS_FUERA_RANGO`, `FILAS_RECHAZO_TECNICO` en `SICM_REPO_CARGA`) y el detalle de motivos/cantidades queda documentado en el `RESUMEN_PROCESAMIENTO.md` de cada carga (ver sección 6), no en la base. Si en el futuro hace falta trazabilidad fila por fila de un rechazo puntual, hay que re-parsear el CSV original (que se conserva en `csv_entrada/`).

## 3. Las 3 tablas (Oracle, esquema `SISSUBSIDIO`)

Espejo deliberado de la estructura oficial de 3 niveles (`SICM_KM_CARGA` → `SICM_KM_SERVICIO_RECALC` → `SICM_KM_TRAZA_RECALC`), para que sea familiar a quien ya conoce el modelo de datos del subsidio.

### 3.1 `SICM_REPO_CARGA` — cabecera / bitácora de cada archivo subido

Una fila por cada CSV subido (independientemente de cuántos días/placas/viajes contenga).

| Columna | Tipo | Descripción |
|---|---|---|
| `ID_CARGA` | NUMBER (PK, identity) | Identificador de la carga. Es el que se usa en `--modo revisar --id-carga`. |
| `RUC_EMPRESA` | VARCHAR2(11) | RUC de la empresa que sube el archivo. |
| `ARCHIVO` | VARCHAR2(200) | Nombre del archivo CSV original. |
| `HASH_ARCHIVO` | VARCHAR2(64) | SHA-256 del contenido del archivo — para auditoría (detectar si se volvió a subir el mismo archivo). |
| `USUARIO_CARGA` | VARCHAR2(50) | Usuario/identificador de la empresa que subió el archivo. |
| `FECHA_CARGA` | TIMESTAMP | Cuándo se subió. |
| `FECHA_SERVICIO_MIN` / `FECHA_SERVICIO_MAX` | DATE | Rango de fechas que trae el CSV (informativo, puede incluir fechas fuera del rango autorizado). |
| `FILAS_CSV_TOTAL` | NUMBER | Total de filas leídas del archivo. |
| `FILAS_GUARDADAS` | NUMBER | Filas insertadas en `SICM_REPO_TRAZA` (siempre = `FILAS_CSV_TOTAL`, porque **todas** se guardan). |
| `FILAS_PROCESADAS` | NUMBER | Filas que pasaron todas las validaciones y entraron al cálculo. |
| `FILAS_FUERA_RANGO` | NUMBER | Filas descartadas por estar fuera del rango 03-13 jun 2026. |
| `FILAS_RECHAZO_TECNICO` | NUMBER | Filas descartadas por formato inválido, fuera de padrón, o ya con KM oficial (anti-doble-conteo). |
| `SERVICIOS_TOTAL` | NUMBER | Cantidad de viajes generados (filas en `SICM_REPO_VIAJE`). |
| `KM_TOTAL_CALCULADO` | NUMBER | Suma de `KM_COMERCIALES` de todos los viajes, **antes** de exclusiones del revisor. |
| `KM_TOTAL_APROBADO` | NUMBER | Suma de `KM_COMERCIALES` solo de los viajes con `ESTADO_REVISION='APROBADO'`. Se calcula recién en `--modo revisar`. |
| `ESTADO` | VARCHAR2(20) | Ver catálogo de estados abajo. |
| `USUARIO_REVISOR` | VARCHAR2(50) | Quién hizo la revisión (Dirección de Operaciones). |
| `FECHA_REVISION` | TIMESTAMP | Cuándo se revisó. |
| `OBSERVACION_REVISOR` | VARCHAR2(2000) | Comentario libre del revisor. |
| `MENSAJE` | VARCHAR2(2000) | Mensaje de error de proceso, si el `--modo cargar` falló a mitad de camino. |

**Catálogo `ESTADO`** (ciclo de vida de una carga):
`CARGADO` → `EN_REVISION` (tras terminar el cálculo) → `APROBADO` / `APROBADO_PARCIAL` / `RECHAZADO` (tras `--modo revisar`).

### 3.2 `SICM_REPO_VIAJE` — un viaje calculado (equivalente a `SICM_KM_SERVICIO_RECALC`)

Una fila por cada viaje real detectado y calculado (agrupado por `PLACA` + `FECHORA_INI_VIAJE`, igual criterio que el motor oficial).

| Columna | Tipo | Descripción |
|---|---|---|
| `ID_VIAJE` | NUMBER (PK, identity) | Identificador del viaje. Se usa en `--modo revisar --excluir-viajes`. |
| `ID_CARGA` | NUMBER (FK) | A qué carga pertenece. |
| `PLACA`, `IMEI`, `CODIGO_RUTA`, `SENTIDO`, `RUC_EMPRESA` | — | Identificación del vehículo/servicio. `SENTIDO` es `'I'` o `'V'`, decidido por mayoría de las primeras 100 tramas del viaje (igual que `_recalc`). |
| `TSINITIALTRIP` | NUMBER | Timestamp (epoch ms) de inicio del viaje — clave de agrupación. |
| `FECHA_SERVICIO` | DATE | Día del viaje (`TRUNC` del inicio). Siempre entre 03 y 13 jun 2026. |
| `HORA_INICIO` / `HORA_FIN` | TIMESTAMP | Primera y última trama del viaje. |
| `KM_COMERCIALES` | NUMBER | **El KM calculado que importa para el subsidio.** Suma de los tramos contabilizados (tope 1 km/tramo, igual que `_recalc`). |
| `KM_TOTALES_HAVERSINE` | NUMBER | Suma de TODOS los tramos (contabilizados o no) — solo informativo/diagnóstico. |
| `TRAMAS_TOTAL` | NUMBER | Cantidad de tramas del viaje. |
| `TRAMAS_EN_RUTA` | NUMBER | Tramas que matchearon contra el corredor **oficial** de la ruta (buffer 1 km). |
| `TRAMAS_EN_DESVIO` | NUMBER | Tramas que matchearon contra un **desvío autorizado** (buffer 500 m) — ver sección 4.3. |
| `TRAMAS_FUERA_RUTA` | NUMBER | Tramas que no matchearon ni con la ruta ni con un desvío. |
| `TRAMAS_DESCARTADAS` | NUMBER | Tramas que no contabilizaron KM (por cualquier motivo — ver catálogo `MOTIVO_DESCARTE`). |
| `PORCENTAJE_EN_RUTA` | NUMBER | `(TRAMAS_EN_RUTA + TRAMAS_EN_DESVIO) / TRAMAS_TOTAL * 100`. |
| `RESULTADO_SERVICIO` | VARCHAR2(20) | Siempre `'REPOSICION'` (para distinguirlo de `'RECALC'` si algún reporte llegara a unir ambas fuentes). |
| `ESTADO_REVISION` | VARCHAR2(20) | Ver catálogo abajo. Arranca en `'PENDIENTE'`. |
| `MOTIVO_EXCLUSION` | VARCHAR2(500) | Texto libre que ingresa el revisor al excluir el viaje. |
| `USUARIO_REVISOR` / `FECHA_REVISION` | — | Quién y cuándo lo revisó (a nivel de viaje, puede diferir de la carga si se revisó parcialmente). |
| `TOPE_KM_PLACA` | NUMBER | Informativo: tope de KM/día aplicado a esta placa (máximo de `KM_COMERCIALES` acumulado en un mismo día que tuvo en el período de referencia 13-jun a 02-jul). |
| `KM_OFICIAL_DIA` | NUMBER | Informativo: `KM_COMERCIALES_APROBADO` oficial (`V_SICM_KM_SERVICIO_RECALC`) consultado para esa placa+día. 0 si no había KM oficial ese día (caso A). |
| `FLAG_EXCEDE_TOPE` | NUMBER (0/1) | 1 si este viaje quedó fuera del tope de KM/día (ranking por `KM_COMERCIALES`, se suman los de mayor KM hasta cruzar el tope; el que lo cruza se incluye completo). No se descarta la fila, solo no cuenta. |
| `FLAG_VALIDO_REPOSICION` | NUMBER (0/1) | 1 si el viaje efectivamente cuenta para la reposición (pasó el tope y, en caso B, superó el KM oficial). Es la bandera automática del motor, independiente de `ESTADO_REVISION` (que es la decisión humana). |
| `OBSERVACION_AUTOMATICA` | VARCHAR2(500) | Motivo automático cuando `FLAG_VALIDO_REPOSICION=0`: `EXCEDE_TOPE_VIAJES (...)` o `NO_SUPERA_KM_OFICIAL (calculado=X vs oficial=Y)`. |

**Catálogo `ESTADO_REVISION`**: arranca en `PENDIENTE` si `FLAG_VALIDO_REPOSICION=1`, o directo en `NO_APLICA` si `FLAG_VALIDO_REPOSICION=0` (descartado automáticamente, nunca entra al flujo de revisión humana). Desde `PENDIENTE` pasa a `APROBADO` (si Dirección de Operaciones no lo excluyó explícitamente) o `EXCLUIDO` (con `MOTIVO_EXCLUSION` obligatorio en la práctica).

> Nota: un viaje con solo 1 trama (churn de GPS) **no genera fila en `SICM_REPO_VIAJE`** — sus trazas igual se guardan en `SICM_REPO_TRAZA` (porque sí pasó todas las validaciones), pero con `ID_VIAJE = NULL` (ver 3.3).

### 3.3 `SICM_REPO_TRAZA` — detalle punto a punto (equivalente a `SICM_KM_TRAZA_RECALC`)

**Para atender reclamos de operadores** ("¿por qué no se contó este punto/viaje?"). **Desde 2026-07-14 contiene solo las filas del CSV que pasaron todas las validaciones y llegaron a calcularse** (formato, RUC del solicitante, rango de fechas, padrón) — las filas rechazadas ya NO se persisten fila por fila (ver nota en sección 2), solo se cuentan. `OBS_NO_GUARDADO` queda como columna vestigial: para las filas que sí están en esta tabla, siempre es `NULL` (si una fila llegó a guardarse es porque pasó validación).

| Columna | Tipo | Descripción |
|---|---|---|
| `ID` | NUMBER (PK, identity) | — |
| `ID_CARGA` | NUMBER (FK) | A qué carga pertenece. |
| `ID_VIAJE` | NUMBER (FK, nullable) | A qué viaje pertenece. **`NULL`** si la fila nunca llegó a formar parte de un viaje calculado (rechazada, o viaje de 1 sola trama). |
| `NRO_FILA_CSV` | NUMBER | Número de línea en el archivo original (2 = primera fila de datos, la 1 es el encabezado). **Clave para trazabilidad ante un reclamo.** |
| `RUC_EMPRESA`, `PLACA`, `IMEI`, `CODIGO_RUTA`, `SENTIDO` | — | Tal como venían en el CSV (placa ya normalizada: mayúsculas, sin guiones). |
| `FECHA_HORA` | TIMESTAMP | `FECHA_HORA_TRACK` del CSV (la hora del posteo GPS). |
| `FECHORA_INI_VIAJE` | TIMESTAMP | Tal como venía en el CSV (clave de agrupación del viaje). |
| `LATITUD`, `LONGITUD`, `VELOCIDAD` | — | Tal como venían en el CSV. |
| `DENTRO_BUFFER` | NUMBER (0/1) | 1 si el punto matcheó contra el corredor oficial **o** un desvío autorizado. |
| `DISTANCIA_RUTA` | NUMBER | Distancia en metros al punto más cercano del corredor **oficial** (no del desvío). |
| `ORIGEN_MATCH` | VARCHAR2(10) | `'RUTA'`, `'DESVIO'`, o `NULL` si no matcheó con ninguno. |
| `KM_TRAMO` | NUMBER | KM que aportó este punto (Haversine contra el punto anterior), 0 si no contabilizó. |
| `KM_ACUMULADO` | NUMBER | KM acumulado del viaje hasta este punto. |
| `CONTABILIZADO` | NUMBER (0/1) | 1 si este tramo sumó KM. |
| `MOTIVO_DESCARTE` | VARCHAR2(100) | Por qué NO contabilizó KM esta trama (`FUERA_BUFFER`, `SALTO_DISTANCIA`, etc., ver catálogo abajo). `NULL` si contabilizó. |
| `OBS_NO_GUARDADO` | VARCHAR2(200) | Columna vestigial (ver nota de la sección 3.3) — siempre `NULL` para las filas que llegan a esta tabla, porque las rechazadas ya no se guardan. |

**Regla de lectura para la UI**: toda fila presente en `SICM_REPO_TRAZA` ya pasó validación. Mirar `CONTABILIZADO` y `MOTIVO_DESCARTE` para saber si esa trama sumó KM o no. Para saber **cuántas** filas se rechazaron y por qué (sin el detalle línea por línea), consultar `SICM_REPO_CARGA.FILAS_FUERA_RANGO`/`FILAS_RECHAZO_TECNICO` o el `RESUMEN_PROCESAMIENTO.md` de la carga.

## 4. Reglas de negocio del motor de cálculo

Idénticas a `_recalc` (el motor oficial) salvo 3 diferencias explícitas marcadas abajo. Constantes:

| Constante | Valor | Uso |
|---|---|---|
| `BUFFER_M` | 1000 m | Distancia máxima al corredor oficial de la ruta para considerar un punto "dentro". |
| `BUFFER_DESVIO_M` | 500 m | Igual, pero para el corredor de desvío autorizado (más estricto). |
| `SALTO_MAX_KM` | 1.0 km | Si la distancia entre un punto y el anterior supera esto, no cuenta (`SALTO_DISTANCIA`). |
| `MIN_KM` | 0.01 km (10 m) | Movimiento mínimo para no considerarlo "parado". |
| `SENTIDO_MUESTRA` | 100 tramas | Cuántas tramas se usan para decidir el sentido del viaje (mayoría simple; empate → sentido de la primera trama). |

### 4.1 Agrupación de viajes

Un "viaje" = todas las tramas consecutivas de una misma `PLACA` con el mismo `FECHORA_INI_VIAJE` (igual que `_recalc`). Las filas del CSV se ordenan por `PLACA`, `FECHA_HORA_TRACK` antes de procesar.

### 4.2 Clasificación de cada trama (columna `MOTIVO_DESCARTE`)

Por orden de evaluación:

| Motivo | Cuándo aplica |
|---|---|
| `INICIO_VIAJE` | Es la primera trama del viaje y está dentro del corredor (ruta o desvío). Nunca contabiliza (no hay punto anterior con el cual medir distancia). |
| `INICIO_FUERA_BUFFER` | Es la primera trama del viaje y está fuera de todo corredor. Nunca contabiliza. |
| `FUERA_BUFFER` | El punto no está dentro del corredor oficial ni de un desvío autorizado. |
| `REENTRADA` | El punto SÍ está dentro de un corredor, pero el punto anterior estaba fuera (se resetea la medición, ese tramo no cuenta). |
| `SALTO_DISTANCIA` | El punto está dentro, el anterior también, pero la distancia entre ambos supera 1 km (salto de GPS / dato corrupto). |
| `VELOCIDAD_CERO` | Movimiento menor a 10 m y velocidad reportada = 0 (vehículo detenido). |
| `NULL` (sin motivo) | Contabiliza: se suma como `KM_TRAMO`. |

### 4.3 Corredor de desvíos autorizados (regla nueva, no existe en `_recalc`)

Si un punto **no** matchea con el corredor oficial (buffer 1 km), se prueba contra el trazado de **desvíos autorizados vigentes** ese día, para esa ruta y sentido — fuente: tablas `TM_DESVIO_RUTA` / `TM_DESVIO_RUTA_COORDENADA` (mismo criterio que expone el procedure `UP_API_DESVIOS_MAPA_X_RUTA`, pero consultado como `SELECT` de solo lectura). Buffer más estricto: **500 m**.

Si matchea por desvío: `DENTRO_BUFFER=1`, `ORIGEN_MATCH='DESVIO'`, cuenta como tramo normal (puede contabilizar KM si además pasa las demás reglas). Esta es la única regla de negocio que existe en `_recalcreposicion` y **no** en el motor oficial.

### 4.4 Diferencias intencionales respecto a `_recalc`

1. **No hay gate `DELAY_REGISTRO`**: el motor oficial rechaza tramas si el registro llegó más de 20 min después del track real. En una carga por CSV el archivo siempre se sube días después, así que ese gate rechazaría todo — se omite por completo.
2. **No se compacta**: el motor oficial fusiona filas consecutivas de "parada" para reducir el tamaño de la tabla de detalle. Acá se guarda **1 fila de traza por cada fila de CSV que pasó validación**, para que el operador pueda ver punto por punto por qué se contó o no cada trama (trazabilidad ante reclamos) — las filas rechazadas no se guardan (ver sección 2).
3. **Corredor de desvíos autorizados** (sección 4.3), que no existe en `_recalc`.

## 5. Validaciones antes de calcular (columna `OBS_NO_GUARDADO`)

Se aplican en este orden; la primera que falla determina el motivo (una fila no acumula dos motivos):

1. **Formato** (`FORMATO_INVALIDO: <detalle>` o `columnas_invalidas: ...` o `campo_obligatorio_vacio ...`): el CSV debe tener exactamente 11 columnas separadas por `|`, con `RUC_EMPRESA`, `PLACA`, `CODIGO_RUTA` no vacíos, fechas en formato `yyyy-MM-dd HH:mm:ss`, latitud/longitud numéricas y dentro de rango (-90/90, -180/180).
2. **RUC coincide con el solicitante** (`RUC_NO_COINCIDE_SOLICITANTE (fila trae RUC=X, la carga es para RUC=Y)`): la carga es de **un** RUC (`--ruc`, el que pidió la reposición). Si una fila del CSV trae un `RUC_EMPRESA` distinto, se rechaza **aunque esa fila sea data real y válida para su propio padrón** — evita que una empresa cuele (a propósito o por error, "vivos") data de otra empresa dentro de su carga. La carpeta `csv_entrada/<orden>_<RUC>/` identifica el RUC esperado de cada carga.
3. **Rango de fechas** (`FUERA_RANGO_AUTORIZADO (solo se repone 03-12 jun 2026)`): la fecha del viaje (`FECHORA_INI_VIAJE`) debe caer entre el 03 y el 12 de junio de 2026, inclusive. Este rango está **hardcodeado** en el backend (constantes `RANGO_MIN`/`RANGO_MAX`) — si cambia el período autorizado, hay que recompilar `_recalcreposicion`.
4. **Pertenencia / padrón** (`FUERA_DE_PADRON (...)`): la combinación `(RUC, PLACA, CODIGO_RUTA)` debe existir en el padrón autoritativo — mismo criterio que usa el WebSocket en vivo: `TM_VEHICULO` (activo) + `TR_EMPRESA_RUTA` (activa) + `TM_TARJETA_CIRCULACION` con TUC vigente (`ID_ESTADO IN (1,4)`).

Estas 3 validaciones rechazan la fila entera (no se calcula, `OBS_NO_GUARDADO` queda seteado). La comparación contra el KM oficial y el tope de viajes **ya no rechaza filas** — se aplica después de calcular, a nivel viaje/día (ver sección 5.4).

### 5.4 Precedencia sobre KM oficial y tope de viajes/vueltas (reemplaza la anti-doble-conteo binaria anterior)

Reemplaza la regla vieja ("si ya hay KM oficial > 0 ese día, se rechaza todo"). Ahora se calculan **todos** los viajes válidos del CSV, y recién después se decide cuáles cuentan, por combinación `(PLACA, FECHA_SERVICIO)`:

**Paso 0 — Tope de KM por placa** (una vez por placa): `MAX` del `KM_COMERCIALES` acumulado en un mismo `FECHA_SERVICIO`, dentro del período de referencia **13-jun al 02-jul de 2026**, contra la tabla base `SICM_KM_SERVICIO_RECALC` (no la vista — cuenta todo lo transmitido realmente, sin filtrar por programación). Placas sin ningún viaje en ese período quedan con tope = 0 km (se avisa por consola). Ese máximo es el tope diario aplicable a **todos** los días de reposición de esa placa.

Se usa **KM acumulado**, no cantidad de viajes: contar viajes es engañoso porque tanto en el histórico como en el CSV puede haber micro-viajes (fragmentación de GPS) que inflan el conteo sin representar recorrido real. El KM del día es la medida directa de cuánto es físicamente plausible que recorra ese vehículo en un día.

**Paso 1-2 — Aplicar el tope**: los viajes calculados de esa placa+día se ordenan por `KM_COMERCIALES` descendente y se van sumando; se incluyen mientras el acumulado no supere el tope. El viaje que hace que el acumulado **cruce** el tope se incluye **completo** (así una placa nunca queda en 0 km reponibles solo porque su viaje más grande ya superaba el histórico) — de ahí en adelante (viajes de menor KM) queda `FLAG_EXCEDE_TOPE=1` (no se descarta la fila/traza, solo no cuenta para la reposición).

**Paso 3 — KM oficial del día**: `SUM(KM_COMERCIALES_APROBADO)` de la vista `V_SICM_KM_SERVICIO_RECALC` para esa placa+día (si la vista no devuelve fila — no programada o sin transmisión — se trata como 0).

**Paso 4 — Caso A/B**:
- **Caso A (oficial = 0)**: todos los viajes que sobrevivieron el tope quedan `FLAG_VALIDO_REPOSICION=1` (cuentan). No se toca la tabla oficial.
- **Caso B (oficial > 0)**: se suma `KM_COMERCIALES` de los viajes que sobrevivieron el tope (`kmCapped`).
  - Si `kmCapped <= oficial`: no se considera — los viajes quedan `FLAG_VALIDO_REPOSICION=0`, `OBSERVACION_AUTOMATICA='NO_SUPERA_KM_OFICIAL (...)'`. No se toca la tabla oficial.
  - Si `kmCapped > oficial`: sí se considera — viajes sobrevivientes quedan `FLAG_VALIDO_REPOSICION=1`, y se marca **inmediatamente** (mismo `--modo cargar`, no se espera revisión humana) `SICM_KM_SERVICIO_RECALC.FLAG_VIAJE_REPUESTO=1` para **todos** los viajes oficiales de esa placa+día (quedan superados en conjunto).

Si más tarde esa carga se rechaza (`--modo revisar --decision RECHAZADO`), `_recalcreposicion` revierte `FLAG_VIAJE_REPUESTO=0` para las combinaciones placa+día que había marcado (identificadas por `SICM_REPO_VIAJE.FLAG_VALIDO_REPOSICION=1 AND KM_OFICIAL_DIA>0` de esa carga). `APROBADO_PARCIAL` **no** revierte el flag — la marca se decidió a nivel placa+día en la carga, no viaje por viaje.

## 6. Comandos del backend (`_recalcreposicion`)

Ejecutable de consola, mismo estilo que `_recalc`. Requiere las variables de entorno `RECALC_CS_PROD` / `RECALC_CS_DEV` (mismas que usa `_recalc`, no hay credenciales nuevas). Los CSV a cargar se colocan en `_recalcreposicion/csv_entrada/<orden>_<RUC>/` — una carpeta por empresa solicitante (51 empresas, numeradas según el Excel de seguimiento del área de subsidio), carga controlada, un archivo a la vez, cuando el área de subsidio lo indique (no hay detección/carga automática de la carpeta). Tras procesar una carpeta: se renombra a `<orden>_<RUC>_procesado` (y el CSV dentro a `<archivo>_procesado.csv`), y se deja un `RESUMEN_PROCESAMIENTO.md` dentro con el resultado de esa carga (filas totales/procesadas/fuera de rango/RUC ajeno/rechazo técnico, servicios, KM calculado, combinaciones placa+día marcadas con `FLAG_VIAJE_REPUESTO`) para trazabilidad.

```bash
# Cargar un CSV (hace TODO: guardar, validar, calcular)
dotnet recalcreposicion.dll --modo cargar --csv csv_entrada/<archivo.csv> --ruc <ruc> --usuario <usuario_empresa> --env dev|prod

# Revisar una carga (aprobar todo, o excluir puntualmente)
dotnet recalcreposicion.dll --modo revisar --id-carga <id> --usuario-revisor <usuario> \
    --decision APROBADO|APROBADO_PARCIAL|RECHAZADO \
    [--excluir-viajes id1,id2,id3 --motivo "texto de la anomalia"] \
    [--excluir-placas PLACA1,PLACA2 --motivo "texto"] \
    --env dev|prod
```

`--modo revisar` se puede invocar varias veces sobre la misma carga (por ejemplo, primero excluir un par de viajes, después excluir una placa completa, y recién al final mandar la `--decision` final) — cada invocación recalcula `KM_TOTAL_APROBADO` desde cero sumando los viajes que en ESE momento tengan `ESTADO_REVISION='APROBADO'`.

**Nota para quien construya la API/UI**: hoy esto es un binario de consola que alguien ejecuta manualmente. Para integrarlo a un sistema con interfaz visual, lo más directo es envolver estos dos modos en endpoints de un backend (ej. un servicio que reciba el CSV subido por HTTP, lo guarde a disco temporalmente, y ejecute el proceso `recalcreposicion.dll --modo cargar ...`, leyendo su salida/código de retorno). El motor no fue diseñado como librería embebible — es un proceso batch que se invoca por línea de comandos.

## 7. Qué necesita la parte visual (sugerencia de pantallas)

### 7.1 Pantalla "Empresa — Cargar reposición"
- Subir CSV (formato en sección 8).
- Mostrar RUC de la empresa (login/sesión) y validar que coincide con el que trae el archivo, si aplica.
- Tras cargar: mostrar el resumen de `SICM_REPO_CARGA` recién creada (filas totales/guardadas/procesadas/fuera de rango/rechazo técnico, servicios generados, KM calculado).
- Historial de cargas de la empresa: listar `SICM_REPO_CARGA` filtrado por `RUC_EMPRESA`, con su `ESTADO` y fechas.

### 7.2 Pantalla "Dirección de Operaciones — Bandeja de revisión"
- Listar cargas con `ESTADO='EN_REVISION'` (pendientes de decisión).
- Al entrar a una carga: tabla de `SICM_REPO_VIAJE` de esa `ID_CARGA` — placa, fecha, KM, % en ruta, tramas descartadas, `ESTADO_REVISION`.
- Selección múltiple de viajes (o de placas) para excluir, con campo de texto obligatorio para `MOTIVO_EXCLUSION`.
- Botón final: Aprobar todo lo pendiente / Rechazar toda la carga.
- Idealmente, poder entrar al detalle de un viaje puntual y ver su traza (`SICM_REPO_TRAZA` filtrado por `ID_VIAJE`) para decidir si hay anomalía — un mapa con los puntos coloreados por `MOTIVO_DESCARTE`/`ORIGEN_MATCH` ayuda mucho acá.

### 7.3 Pantalla "Consulta de trazas" (para atender reclamos)
- Buscar por `ID_CARGA`, `PLACA` y/o rango de fechas.
- Mostrar `SICM_REPO_TRAZA` fila por fila con `NRO_FILA_CSV`, coordenadas, `DENTRO_BUFFER`, `ORIGEN_MATCH`, `CONTABILIZADO`, `MOTIVO_DESCARTE`.
- Esto responde "¿por qué esta fila de mi CSV no sumó KM?" para filas que **sí llegaron a procesarse**. Para filas rechazadas antes de calcular (fuera de rango, fuera de padrón, RUC ajeno, formato inválido), la tabla ya no tiene el detalle fila por fila — solo los conteos en `SICM_REPO_CARGA` y el `RESUMEN_PROCESAMIENTO.md` de la carga (ver sección 2).

### 7.4 Reporte comparativo (pendiente de construir en el backend — Fase 3 del diseño original)
KM oficial (de `SICM_KM_SERVICIO_RECALC`, normalmente 0 para estos días) vs KM calculado vs KM aprobado, por empresa/ruta/placa. Hoy no existe un endpoint/script para esto — habría que construirlo (ver `_dbtool/build_*.py` del repo como referencia de patrón ya usado para reportes similares en Excel).

## 8. Formato del CSV de entrada

Mismo formato ya usado en `PLAN_CARGA_EXTEMPORANEA.md`, plantilla real en `recursos/plantilla_carga_extemporanea_EJEMPLO.csv`:

```
RUC_EMPRESA|PLACA|IMEI|CODIGO_RUTA|FECHORA_INI_VIAJE|FECHA_HORA_TRACK|LATITUD|LONGITUD|VELOCIDAD|SENTIDO|NRO_DOC_CONDUCTOR
```

- Separador `|`, codificación UTF-8, primera línea = encabezado (se ignora su contenido, solo se cuenta como línea 1).
- Fechas: `yyyy-MM-dd HH:mm:ss`.
- `LATITUD`/`LONGITUD`: decimales, punto como separador.
- `SENTIDO`: `0` = Ida (`I`), `1` = Vuelta (`V`) — también acepta `I`/`V` directamente.
- `VELOCIDAD`: numérico, vacío se interpreta como 0.
- Un archivo por RUC; puede traer varias placas, varias rutas y varios días — el "día" se determina fila por fila (no por el nombre del archivo), y solo se procesan los que caen en 03-12 jun 2026.

## 9. Estado actual y pendientes

- ✅ **Fase 1** (`--modo cargar`, `--modo revisar`, las 3 tablas): implementado y probado en DEV.
- ✅ **Fase 2** (desvíos autorizados, buffer 500 m): implementado y probado en DEV con un desvío real (ruta 1272).
- ✅ **Fase 3** (tope de viajes por placa + precedencia sobre KM oficial, `FLAG_VIAJE_REPUESTO` en la tabla oficial): implementado, ver sección 5.4. Reemplaza la anti-doble-conteo binaria anterior.
- ⬜ **Reporte comparativo** (Excel o pantalla) y **la parte visual/API descrita en la sección 7** — pendiente.
- ⬜ **Pendiente de diseño**: anti-doble-conteo entre **distintas cargas de reposición** (hoy si dos CSV distintos traen la misma placa/día, ambos generan viaje — no hay bloqueo cruzado entre cargas, solo contra la tabla oficial).
- Todo lo construido hasta ahora corrió solo contra **DEV** (`10.100.104.87/ORCLATU`). Las tablas `SICM_REPO_*` **no existen en PROD** (verificado 2026-07-13); `_dbtool/ddl_reposicion.sql` ya incluye el `ALTER TABLE` de `FLAG_VIAJE_REPUESTO` para una instalación nueva.

## 10. Riesgo operativo: `BorrarDia` de `_recalc` resetea `FLAG_VIAJE_REPUESTO`

`_recalc` borra y reinserta **todas** las filas de `SICM_KM_SERVICIO_RECALC` de un día antes de recalcular (`BorrarDia`, idempotente por diseño — ver `_recalc/reglas.md`). Si en el futuro alguien re-corre `dotnet recalc.dll --fecha <día 03-12 jun>` para algún día ya repuesto, **se pierden todos los `FLAG_VIAJE_REPUESTO=1`** puestos por reposición para ese día (vuelven al default 0), aunque las cargas de reposición aprobadas en `SICM_REPO_*` sigan intactas (son tablas distintas).

Mitigación: si esto llega a pasar, el flag se puede re-aplicar manualmente con un `UPDATE` dirigido, usando `SICM_REPO_VIAJE` como fuente de verdad — `SELECT DISTINCT PLACA, FECHA_SERVICIO FROM SICM_REPO_VIAJE WHERE FLAG_VALIDO_REPOSICION=1 AND KM_OFICIAL_DIA>0` para las cargas relevantes, y volver a marcar `FLAG_VIAJE_REPUESTO=1` para esas combinaciones. No hay todavía un modo de consola dedicado para esto (`--modo reaplicar-flags`); se resuelve con SQL manual si el caso se presenta.
