# Traspaso de contexto — Subsidio GPS ATU / SICM

> Documento de entrega para un modelo nuevo que continúe el proyecto.
> **Todo lo numérico de aquí se midió contra PROD el 16/11/2026.** Lo que no se midió
> está marcado como tal. Antes de afirmar cualquier cifra nueva, vuelve a medirla.

---

## 1. Qué es este proyecto

La ATU (Autoridad de Transporte Urbano, Lima y Callao) paga un **subsidio por
kilómetro recorrido** a empresas de transporte público. El kilometraje se reconoce a
partir de las **tramas GPS** que los vehículos transmiten, y el cálculo lo hace este
repositorio, no el sistema SICM original.

Marco normativo vigente: **DU N.° 007-2026 (META Lima y Callao)**, con su Lineamiento
Operativo. El ciclo anterior fue el **DU 006-2026**, que sigue vivo sólo por los
expedientes de reposición pendientes.

El rol del usuario es técnico, del lado de la **SIGT** (Subdirección de Integración y
Gestión Tecnológica). La **SSTR** y la **DO** son las áreas que revisan y aprueban;
la SIGT calcula y sustenta.

### Periodos del ciclo DU 007 (tabla `SICM_META_PERIODO`)

| Periodo | Inicio | Fin |
|---|---|---|
| 1 | 16/08/2026 | 14/09/2026 |
| 2 | 15/09/2026 | 14/10/2026 |
| 3 | 15/10/2026 | 13/11/2026 |

Presupuesto total registrado: **S/ 44 550 000** para los tres periodos
(`SICM_META_PRESUPUESTO`, registrado el 27/08/2026).

---

## 2. REGLAS DEL USUARIO — leer antes de tocar nada

Estas no son sugerencias. Se han repetido y reforzado a lo largo de meses.

1. **Solo SELECT en la base, en PROD y en DEV.** Ningún `INSERT`, `UPDATE`, `DELETE`,
   `DROP`, `ALTER` ni `TRUNCATE` salvo pedido explícito para ese caso concreto.
2. **Avisar y esperar OK antes de cualquier borrado** (`TRUNCATE`/`DELETE`/`DROP`),
   sobre todo en producción.
3. **No modificar `_recalc/Program.cs`** sin petición explícita. El motor oficial está
   terminado y en producción.
4. **No inventar data que falta.** Si un CSV no trae la fecha de inicio de viaje, esa
   fila se descarta y se reporta; no se deduce ni se rellena.
5. **No tocar los viajes ya pagados.** `SICM_KM_SERVICIO_RECALC` se usa **solo como
   consulta** en los motores de reposición.
6. **No mencionar a Claude ni a la IA en datos que van a la base.** Las columnas
   `ORIGEN` / `ORIGEN_CREA` se dejan en `NULL`, sin ningún texto. El usuario rechazó
   incluso valores neutros como `HABILITACION_SIGT`.
7. **Los comentarios de aprobación o rechazo de observaciones no llevan números.**
   Texto genérico que explique el motivo, sin cifras.
8. **67 placas de "aerodirectos" están excluidas y no se tocan.** La relación está en
   `_recalcobservacion/16.10 RELACION de placas aerodirectos.xlsx`. Textual del
   usuario: *"por nada del mundo vamos a resolver esas observaciones de esas placas"*.
9. **Verificar PROD antes de afirmar.** Nada sobre esquema, IDs, conteos o montos se
   asegura sin un SELECT que lo respalde.
10. **No buscar al dueño de un RUC cruzado.** Basta confirmar que el RUC no coincide.

---

## 3. Entorno

- **Base PROD:** Oracle 19c, `172.18.0.156/ORCL`, usuario `SISSUBSIDIO`.
  Cadena en la variable de entorno **`RECALC_CS_PROD`**.
- **Base DEV:** `10.100.104.87/ORCLATU`, variable `RECALC_CS_DEV`.
- **Dblink `@DBL_ORCLATU`**: da acceso al padrón del sistema de la ATU
  (`TM_VEHICULO`, `TM_EMPRESA`, `TR_EMPRESA_RUTA`, `TR_EMPRESA_RUTA_RECORRIDO`).
- **`_dbtool`**: utilitario para correr SQL. `dotnet run -- archivo.sql`, con las
  sentencias separadas por una línea `;;`. Por defecto apunta a **PROD**; el archivo
  local `.env` (gitignored) tiene prioridad máxima.
  - Ojo: si una sentencia empieza con un comentario `--`, `_dbtool` no la reconoce
    como SELECT y la ejecuta como DML. Deja el `SELECT` en la primera línea.
- **.NET 8 con top-level statements** en todos los motores: **las declaraciones deben
  preceder al uso**. Si agregas una variable que usa una función local declarada más
  abajo, el compilador falla con CS0841/CS0165. `static readonly` no es válido para
  locales (CS0106).
- Windows 11. El shell de la herramienta Bash **colapsa los `\\` literales**: para
  generar un `\n` dentro de código C# desde un script Python usa `chr(92) + 'n'`, no
  `"\\n"`. Los heredocs con comillas triples anidadas fallan; usa la herramienta Write.
- Python disponible con `openpyxl`, `python-docx`, `python-pptx`, `matplotlib`, `pymupdf`.

---

## 4. Los cinco motores

Todos son proyectos .NET 8 independientes en la raíz del repo.

### `_recalc` — motor oficial
Recalcula los viajes del subsidio desde las tramas crudas y escribe en
`SICM_KM_SERVICIO_RECALC` + `SICM_KM_TRAZA_RECALC`. **Es el único que escribe en las
tablas oficiales.** No modificarlo sin permiso.

Constantes (`_recalc/Program.cs`, líneas 20-31):

| Constante | Valor | Qué hace |
|---|---|---|
| `BUFFER_M` | 1000 m | Corredor alrededor de la ruta oficial |
| `MIN_KM` | 0,01 km | Umbral de micro-movimiento (10 m) |
| `CELL` | 0,01 | Celda de la grilla espacial (~1,1 km) |
| `SALTO_MAX_KM` | 1,0 km | Salto entre puntos consecutivos que no cuenta |
| `DELAY_MAX_MIN` | 20 min | Delay máximo entre `FECHA_HORA_TRACK` y `FECHA_REGISTRO` |
| `SENTIDO_MUESTRA` | 100 | Primeras tramas que definen el sentido por mayoría simple |
| `FRANJA_INICIO` | 03:00 | Inicio de la franja horaria del DU 007 |
| `FECHA_INICIO_FRANJA_HORARIA` | 23/08/2026 | Desde cuándo aplica la franja |

**Motivos de descarte de trama**, en este orden de precedencia:
`DELAY_REGISTRO` → `INICIO_VIAJE` / `INICIO_FUERA_BUFFER` → `FUERA_BUFFER` →
`REENTRADA` → `SALTO_DISTANCIA` → `VELOCIDAD_CERO`.

**Identidad de un viaje:** `PLACA` + `TSINITIALTRIP` (monotónico). En los CSV de
reposición es `PLACA` + `FECHORA_INI_VIAJE`.

**Franja horaria:** un viaje 100 % anterior a las 03:00 se guarda igual, por auditoría,
pero con `ID_ESTADO = 0` para que los reportes que filtran `ID_ESTADO = 2` no lo cuenten.

**Candado de concurrencia** instalado el 08/09/2026: dos corridas del mismo día se
pisaban y dejaban trazas huérfanas.

### `_recalcobservacion` — resolución de observaciones
Aprueba o rechaza masivamente observaciones de `SICM_KM_OBSERVACION`. Argumentos
útiles: `--fecha-min`, `--area`, `--excluir-placas`, y una lista en formato
`id,km,metodo`. Tiene `ComentarioPorMotivo(metodo)` con los textos genéricos de
aprobación — sin cifras, por la regla 7.

### `_recalcreposicion` — reposición 1 del DU 006
Rango **03 al 12/06/2026**. Escribe en `SICM_REPO_CARGA` / `SICM_REPO_VIAJE` /
`SICM_REPO_TRAZA`. **58 cargas, 56 en `EN_REVISION` y 2 en `CARGADO`.** Nunca se aprobó.

### `_recalcrepodos` — reposición 2 del DU 006
Rango **13/06 al 02/07/2026**; periodo de referencia del tope 03/06 al 02/07.
Escribe en `SICM_REPO2_*`. Procesado en **tres jornadas de agosto de 2026**: el 14/08
(245 cargas, 19 empresas), el 15/08 (56 cargas, 1 empresa) y el 18/08 (124 cargas,
7 empresas). Total **425 cargas, 27 empresas, 19 087 viajes, 641 956,89 km, 919 placas**.
Análisis de 33 empresas: 26 favorables y 7 rechazadas por formato — las rechazadas
nunca se cargaron, de ahí que en base haya 27 y no 33. Reporte en
`_dbtool/REPORTE_REPODOS_33EMPRESAS_v3.xlsx`. **418 cargas en `EN_REVISION`, 7 en
`CARGADO`, ninguna revisada.**

### `_recalcreposicionextra` — reconsideraciones (el trabajo más reciente)
Copia de `_recalcreposicion` creada el 20/10/2026 para reevaluar expedientes que se
habían rechazado por formato. Rango **03 al 12/06/2026**. Escribe sólo en
`SICM_REPOEXTRA_CARGA` / `SICM_REPOEXTRA_VIAJE` / `SICM_REPOEXTRA_TRAZA`
(DDL en `_dbtool/ddl_reposicion_extra.sql`).

**Reglas propias, distintas al motor original:**

- **No escribe nada en tablas oficiales.** Se eliminó `MarcarFlagRepuesto()`.
- **Se repone sólo el faltante del día.** Por cada placa+día: techo del día menos lo
  ya contabilizado en `SICM_KM_SERVICIO_RECALC`.
- **Techo del día:** tope histórico de la placa; si no tiene historial, la longitud de
  la ficha técnica del viaje más `TOLERANCIA_FICHA_KM` = 2 km.
- **`PCT_DIA_YA_CUBIERTO` = 0,90**: si lo contabilizado alcanza el 90 % del techo, el
  día se considera capturado y no se repone nada.
- Los viajes del CSV entran por **ranking de KM descendente** hasta llenar el hueco; el
  viaje que lo cruza entra **completo** y el resto queda como excedente.
- **Parser flexible:** mapea columnas por **nombre de cabecera** con sinónimos
  (`RUTA`↔`CODIGO_RUTA`, etc.), admite 9 formatos de fecha, limpia comillas, y una fila
  sin `FECHORA_INI_VIAJE` se descarta sola sin tumbar el archivo.
- **`--modo lote --carpeta <dir>`:** una subcarpeta por RUC (sirve con los CSV sueltos o
  dentro de `RUTA####/`), una carga por archivo, y escribe un `resumen.md` en cada
  carpeta de RUC. **Guarda por hash:** un archivo ya cargado no se duplica y sus cifras
  se releen de la base.

**Corrida del 20/10/2026** sobre `D:\DU_006_REPO_RECONSIDERACION` — 6 empresas,
66 archivos, **0 errores**:

| Métrica | Valor |
|---|---:|
| Filas de CSV | 7 998 162 |
| Procesadas | 6 375 927 |
| Trazas guardadas | 6 375 927 (5 929 011 contabilizadas) |
| Viajes armados | 21 568 |
| Viajes válidos | 16 510 |
| KM calculados | 208 317,24 |
| **KM aprobados** | **186 309,66** |
| **Monto** | **S/ 76 928,11** |

Las 6 empresas: 20126968176, 20144539975, 20164563066, 20167341447, 20216085052,
20505103441. 237 placas, todas con tipología (107 MINIBUS, 100 OMNIBUS, 30 MICROBUS).
El tope de ficha recortó 22 007,58 km en 2 426 viajes.

El 20/10 se agregó la columna **`MONTO_COMERCIAL_APROBADO NUMBER(12,4)`** a
`SICM_REPOEXTRA_VIAJE` y se llenaron, para los 21 568 viajes, `KM_RUTA_SENTIDO`,
`KM_COMERCIALES_APROBADO`, `CARROCERIA_SUBSIDIO` y el monto, con la fórmula oficial.
**`MONTO_ADICIONAL_APROBADO` no se agregó**: su regla de cálculo no se conoce y no se
inventó. **Las 66 cargas siguen en `EN_REVISION`.**

---

## 5. Modelo de datos

### Tablas oficiales
- **`SICM_KM_SERVICIO_RECALC`** — un registro por viaje. Columnas clave:
  `ID_SERVICIO`, `PLACA`, `CODIGO_RUTA`, `SENTIDO`, `RUC_EMPRESA`, `TSINITIALTRIP`,
  `FECHA_SERVICIO`, `KM_COMERCIALES`, `KM_COMERCIALES_APROBADO`, `KM_ADICIONAL_APROBADO`,
  `MONTO_COMERCIAL_APROBADO`, `MONTO_ADICIONAL_APROBADO`, `CARROCERIA_SUBSIDIO_REGISTRO`,
  `LONGITUD_IDA_REGISTRO` / `LONGITUD_VUELTA_REGISTRO`, `FLAG_PROGRAMADO`,
  `FLAG_VIAJE_REPUESTO`, `ID_ESTADO`, `TRAMAS_TOTAL`.
- **`SICM_KM_TRAZA_RECALC`** — una fila por trama (compactada por `_recalc`).
- **`SICM_KM_CARGA`** — una fila por día procesado. `MAX(DIA)` dice hasta dónde llegó
  el pipeline. **En PROD esta tabla no tiene `INTENTOS`/`USUARIO`/`HOST`; los `.sql`
  de `_dbtool` suelen ser de DEV, los esquemas difieren.**
- **`SICM_KM_OBSERVACION`** — observaciones por viaje.
- **`SICM_TARIFAS_KILOMETRAJE`** — `OMNIBUS` 0,50 · `MINIBUS` 0,40 · `MICROBUS` 0,30
  (Art. 16.3 del Lineamiento).
- **`SICM_META_PERIODO`**, **`SICM_META_PRESUPUESTO`**.
- Vistas: `V_SICM_KM_SERVICIO_RECALC`, `V_SICM_REPO_VIAJE` (esta última **calcula**
  `KM_RUTA_SENTIDO`, `KM_COMERCIALES_APROBADO` y `CARROCERIA_SUBSIDIO` al vuelo).

### Filtros de un viaje válido
```sql
ID_ESTADO = 2 AND TRAMAS_TOTAL > 0 AND NVL(FLAG_VIAJE_REPUESTO,0) <> 1
-- y para "sólo lo programado":
AND FLAG_PROGRAMADO = 1
```

### Fórmula del monto (idéntica en `_recalc` y en `_recalcreposicionextra`)
```
km_ruta_sentido  = TR_EMPRESA_RUTA.LONGITUD_IDA / LONGITUD_VUELTA según SENTIDO
km_aprobado      = KM_COMERCIALES, topeado a km_ruta_sentido + 2 km
monto            = ROUND(km_aprobado × tarifa_de_la_carrocería, 2)
```
Tarifa y ficha técnica se **congelan al momento del cálculo**, para que editarlas
después no mueva montos ya calculados. Si el vehículo no tiene carrocería reconocida el
monto queda **`NULL`**, nunca 0 — `NULL` significa "sin tarifa", 0 significaría "cero soles".

### Semántica de observaciones
- `AREA_RESPONSABLE` pasa de `DO` a `DIR` cuando la observación se resuelve. Si un
  conteo "baja solo", probablemente es esto.
- **`ID_MOTIVO_RECHAZO IS NOT NULL` ⇒ rechazada**, aunque `FLAG_ESTADO` diga `PENDIENTE`.
  El estado efectivo necesita las dos condiciones.
- En el catálogo de motivos la columna es **`ID_MOTIVO`**, no `ID_MOTIVO_RECHAZO`.
- La vista de observaciones une PRIMERO + RECALC y puede **duplicar `ID_OBSERVACION`**;
  hay que deduplicar antes de aprobar.

---

## 6. ESTADO ACTUAL — medido el 16/11/2026

### 6.1 Alerta: el pipeline está detenido

**`MAX(DIA)` en `SICM_KM_CARGA` = 20/10/2026.** Son 126 días cargados en total, pero
**nada se ha procesado en las últimas cuatro semanas**. El periodo 3 cerró el 13/11 y
sólo tiene **6 de sus 30 días** calculados (15 al 20/10).

Faltan procesar **24 días del periodo 3**: del 21/10 al 13/11/2026.

### 6.2 Alerta: el presupuesto ya está sobregirado

| Periodo | Días procesados | Viajes | Monto comercial | Adicional | **Total** |
|---|---:|---:|---:|---:|---:|
| 1 | 30 / 30 | 2 384 913 | 18 415 219,85 | 224 946,83 | **18 640 166,68** |
| 2 | 30 / 30 | 1 958 377 | 21 478 880,54 | 204 455,59 | **21 683 336,13** |
| 3 | **6 / 30** | 413 355 | 4 471 504,38 | 5 367,75 | **4 476 872,13** |
| | | | | | **44 800 374,94** |

Presupuesto: **S/ 44 550 000**. Consumido: **S/ 44 800 374,94**.
**Sobregiro de S/ 250 374,94 — y con el periodo 3 apenas al 20 %.**

Contando sólo el monto comercial (sin adicional) serían S/ 44 365 604,77, es decir
S/ 184 395,23 de margen. La diferencia la hacen los S/ 434 770,17 de monto adicional.

Los 6 días procesados del periodo 3 van a **S/ 746 145 por día**. Si los 24 días que
faltan se parecen, agregarían alrededor de **S/ 17,9 millones** que no tienen respaldo
presupuestal. *(Esta última cifra es una proyección lineal mía, no un dato medido.)*

**Esto es lo primero que hay que poner sobre la mesa con el usuario.** No tomes
ninguna decisión por tu cuenta: no reproceses, no apruebes y no ajustes montos.

### 6.3 Observaciones pendientes

Criterio: `CARGO_VIAJE_OBSERVADO = 1 AND FLAG_ESTADO = 'PENDIENTE' AND ID_MOTIVO_RECHAZO IS NULL`.

| Periodo | Área | Pendientes |
|---|---|---:|
| 1 | DO | 61 |
| 2 | — | **0** |
| 3 | DO | **6 363** |

El periodo 2 quedó **limpio**: se bajó de 41 950 a 0 en cuatro corridas de
`_recalcobservacion` entre el 16 y el 17/10/2026, reconociendo S/ 188 856,22. Quedan
pendientes sólo las de las placas excluidas, que por regla no se tocan.

### 6.4 Cargas de reposición, todas sin aprobar

| Tabla | Motor | `EN_REVISION` | `CARGADO` |
|---|---|---:|---:|
| `SICM_REPO_CARGA` | `_recalcreposicion` | 56 | 2 |
| `SICM_REPO2_CARGA` | `_recalcrepodos` | 418 | 7 |
| `SICM_REPOEXTRA_CARGA` | `_recalcreposicionextra` | 66 | 0 |

**Ninguna de las 549 cargas tiene `FECHA_REVISION` ni `USUARIO_REVISOR`.** El cálculo
está hecho; la decisión por carga (`--modo revisar --id-carga <id> --decision ...`)
nunca se ejecutó. **No aprobar nada sin que el usuario lo pida.**

---

## 7. Hallazgo abierto: los montos no están uniformes

`MONTO_COMERCIAL_APROBADO` de `SICM_KM_SERVICIO_RECALC` tiene **dos convenciones
distintas** conviviendo. Medido el 23/10/2026 sobre 6 308 866 viajes:

| Periodo | Viajes | Guardados sin redondear (>2 decimales) | Con firma de redondeo bancario |
|---|---:|---:|---:|
| DU 006 | 1 488 564 | **1 163 959** | 0 |
| DU007 P1 | 2 443 090 | 0 | 29 083 |
| DU007 P2 | 1 962 690 | **1 755 512** | 780 |
| DU007 P3 | 414 522 | 0 | 8 659 |

- **P1 y P3 los escribió `_recalc`**: todo con 2 decimales. `Math.Round(x, 2)` de .NET
  usa `ToEven` (**redondeo bancario**), así que 37 742 viajes quedaron un céntimo por
  debajo del redondeo comercial — **S/ 377,42** en total.
- **DU 006 y P2 NO los escribió `_recalc`**: guardan el producto exacto, con 3 y 4
  decimales (la columna es `NUMBER(12,4)`). Ejemplos reales: `67,108 × 0,5 = 33,554`
  y `35,205 × 0,5 = 17,6025`, tal cual. **No se identificó qué proceso los escribe** —
  probablemente el SP o paquete del SICM, no este motor. Queda por rastrear.

Consecuencia práctica: sumar esa columna mezcla convenciones.
`SUM(ROUND(monto,2))` y `ROUND(SUM(monto),2)` **no dan lo mismo**. Para un acta hay que
decidir una sola y decir cuál.

En `SICM_REPOEXTRA_VIAJE` los montos se llenaron con `ROUND(...,2)` de Oracle
(half-up), mientras el `InsertViaje` parchado usa `Math.Round(...,2)` como `_recalc`.
**Están sin alinear entre sí**; el usuario sabe y no ha decidido cuál adoptar.

---

## 8. Temas en pausa — no retomar sin pedido

- **Ajuste de `MONTO_*` a 3 decimales.** Frenado el 12/10/2026. El diagnóstico de
  redondeo bancario vs Oracle ya está hecho (sección 7). **No reprocesar.**
- **Prorrateo presupuestal del DU 007.** No implementado; frenado por el efecto de las
  tipologías en el reparto.
- **Integrar `_recalc` al WebSocket.** Plan dado — un `BackgroundService` que corra a
  las 23 h. **No iniciado**, esperando luz verde. *(Dado el pipeline detenido desde el
  20/10, esto quizá vuelva a ser relevante.)*
- **Reposición a nivel de trama por las caídas del WebSocket.** Se analizó y se propuso
  una reposición delta con clave `(PLACA, TSINITIALTRIP)`: cuando la caída dura minutos,
  el viaje queda intacto con un hueco `SALTO_DISTANCIA`, así que no hay que anular el
  viaje sino rellenar el tramo. No implementado.
- **Las 273 observaciones con `CARGO_VIAJE_OBSERVADO = 0`** nunca se cerraron.

---

## 9. Entregables y scripts reutilizables

### Libros de Excel vivos (`RECURSOS_IA/EMPRESAS_/`)
- **`SEGUIMIENTO_VEHICULOS_P1_P2.xlsx`** — el usuario lo pide actualizado una y otra
  vez, con la frase *"hasta el último día procesado"*. Hojas: `PERIODO 1`, `RESUMEN`,
  `PERIODO 2`, `PERIODO 3`, `NOTAS`. Universo: **574 placas** de una lista fija, en la
  empresa y ruta declaradas. El nombre dice P1_P2 aunque ya trae tres periodos; el
  usuario decidió no renombrarlo.
- **`DETALLE_PAGO_POR_PLACA_PERIODO1.xlsx`** y **`...PERIODO2.xlsx`** — una pestaña por
  RUC con el detalle por placa. P1: 509 placas, 90 515 viajes, S/ 1 067 587,05.
  P2: 563 placas, 192 524 viajes, S/ 2 233 987,02, 14 empresas, y **cuadra exacto** con
  la hoja del libro de seguimiento. El del **periodo 3 no se ha generado**.

### Cómo se regeneran
Los scripts viven en el **scratchpad de la sesión**, que es temporal. Si ya no existen,
hay que rehacerlos; esto es lo que hacían:

1. Un programa C# (`scratchpad/qchk`) extrae de PROD a TSV usando `RECALC_CS_PROD`:
   - `agregado.csv` — `PLACA, RUC, RUTA, PERIODO, DIAS, VIAJES, KM_CALCULADO, KM_PAGADO,
     KM_ADICIONAL, MONTO, MONTO_ADICIONAL, CARROCERIA`, agrupado, con
     **`FLAG_PROGRAMADO = 1`**.
   - `programacion.csv` — lo mismo sin ese filtro, para calcular el % de programación.
   - `dias.csv` — `PERIODO, DIAS, DESDE, HASTA`, contando `DISTINCT DIA` de `SICM_KM_CARGA`.
   - Entrada fija: `placas.txt` (574 placas), `lista.csv` (placa+RUC+ruta declarados),
     `estado.csv`.
2. `build.py` arma el libro de seguimiento; `build_pago_periodo.py N` arma el de pago
   del periodo N, tomando los rangos de `dias.csv`.

**Trampa que ya costó un error:** si al extraer `agregado.csv` se olvida
`FLAG_PROGRAMADO = 1`, el porcentaje de programación sale 100 % en todas partes y el
libro queda mal. Control de cuadre: con el corte al 20/10, P1 debe dar **90 481 viajes
y S/ 1 067 205,06** en la hoja `PERIODO 1`.

Las 2 filas de "viajes fuera de la combinación declarada" que aparecen en las notas son
reales: placas de la lista operando en un RUC o ruta distinto al declarado. Están pagadas,
por eso se incluyen en el libro de pago y se resaltan.

### Otros entregables de la etapa
`CONCILIACION_KM_PERIODO1_DU007.xlsx`, `EVOLUCION_VEHICULOS_EMPRESAS_SUBSIDIO.xlsx`,
`Detallado km perdido por vehiculo_DU007_PERIODO1.xlsx`,
`REPOSICION2_DU006_ARCHIVOS_PROCESADOS.xlsx`,
`REPOSICION1_DU006_CASOS_NO_FAVORABLES.pptx`,
`OBSERVACIONES_PERIODO2_15set_14oct.xlsx`,
`Informe_SIGT_Observaciones_Pendientes_SSTR_P2_DU007.docx`.

### Consultas guardadas en `_dbtool`
- `resumen_repoextra_por_ruc.sql` — resumen por RUC y cruce con tipología, con
  subtotales por `GROUPING SETS`.
- `_presupuesto_estado.sql`, `_estado_handoff.sql` — el estado de la sección 6.
- `_diag_redondeo_monto.sql` — el diagnóstico de la sección 7.
- `ddl_reposicion_extra.sql` — DDL de las tablas `SICM_REPOEXTRA_*`.

---

## 10. Trampas conocidas

- **Usa `GROUPING()` y no `NVL()` para etiquetar subtotales.** `NVL` convierte en
  "TOTAL" cualquier NULL sin distinguir si es subtotal o dato, y salen varias filas
  iguales que no significan lo mismo.
- **Las uniones a `MV_VEHICULOS_AUTORIZADOS_SSTR` abren filas.** Agrega antes de unir
  los nombres, o un conteo de 2 011 viajes se convierte en 152 836.
- **`csv.DictReader` se come filas** cuando el texto libre trae comillas. Usa
  `quoting=csv.QUOTE_NONE`.
- **`TO_NUMBER` lanza ORA-01722 / ORA-43918** según la sesión. Precede con
  `ALTER SESSION SET NLS_NUMERIC_CHARACTERS = '.,'`.
- **Para cuadrar subtotales, mídelos en una sola sentencia con `GROUPING SETS`.** Si se
  calculan por separado no cuadran: ya pasó, con 40 326 contra 40 337.
- **Verifica fan-out antes de un `MERGE`.** `TR_EMPRESA_RUTA` es empresa+ruta, no sólo
  ruta, y puede duplicar. En el caso de las 7 rutas y 237 placas de la reconsideración
  salió 1:1, pero hay que comprobarlo cada vez o Oracle lanza ORA-30926.
- **Un ajuste de KM igual a 0 se rechaza, no se aprueba.** El usuario lo detectó con
  790 filas mal clasificadas.
- **Las tarifas no son planas.** Asumir S/ 0,50 para todos dio 75 545,49 contra
  75 125,59 oficial: había dos minibús a S/ 0,40.

---

## 11. Si tuvieras que empezar por algo

1. **Plantear el sobregiro presupuestal** (sección 6.2) y que el pipeline lleva
   detenido desde el 20/10 con 24 días del periodo 3 sin procesar (6.1). Son los dos
   hechos que condicionan todo lo demás y el usuario puede no tenerlos presentes.
2. Preguntar qué hacer con las **549 cargas de reposición en `EN_REVISION`**, que
   representan trabajo terminado y sin cobrar.
3. Las **6 363 observaciones pendientes del periodo 3**, con el mismo procedimiento que
   dejó el periodo 2 en cero.
4. El **`DETALLE_PAGO_POR_PLACA_PERIODO3.xlsx`**, que falta — pero conviene esperar a
   que el periodo 3 esté completo.

Y antes de cualquiera de las cuatro: **medir, no suponer**. El usuario corrige rápido y
con razón cuando una cifra no se sustenta en un SELECT.
