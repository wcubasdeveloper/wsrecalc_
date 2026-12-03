# Procedimiento — Recálculo de KM Comercial (Subsidio) con `_recalc`

> Instructivo para recalcular el KM comercial del subsidio, **día por día**, con la herramienta
> `_recalc`. Pensado para que **inicialmente lo ejecute una persona (dev)** y **luego un worker**
> automático a una hora fija. Última actualización: 2026-06-08.
> Documentos relacionados: `contexto-recalculo.md` (lógica del reproceso), `docs/KM_COMERCIAL.md`
> (reglas del KM comercial), `bitacora_transmisiones_sql.md` (trazabilidad de conciliación).

---

## 1. Qué hace
Reconstruye el KM comercial de un día a partir de los **posteos GPS crudos**
(`SICM_VEHICULO_TRANSMISIONES`), aplicando la lógica nueva, y **escribe SOLO en las tablas copia
`_RECALC`** (`SICM_KM_SERVICIO_RECALC`, `SICM_KM_TRAZA_RECALC`). **No toca las tablas oficiales**
ni el servicio WebSocket (el cálculo en vivo está desactivado; este batch es el que produce el KM).

Reglas que aplica (resumen):
- Viaje = `(PLACA, tsinitialtrip)` (= `FECHORA_INI_VIAJE`).
- KM = distancia Haversine entre posteos consecutivos, **dentro del corredor de 1 km** (distancia
  mínima a la polilínea ida/vuelta).
- **Sentido de la foto:** el sentido del viaje se fija con la primera trama (despacho); si una trama
  reporta un sentido distinto, no se contabiliza (`CAMBIO_SENTIDO`).
- Filtros: **gap de tiempo > 5 min** (`GAP_TIEMPO`, reemplaza al salto por distancia),
  **delay registro > 20 min** (`DELAY_REGISTRO`), velocidad 0 / < 10 m, fuera de corredor, reentrada.
- **Opción 2:** descarta viajes basura de 1 trama / 0 km (churn).
- **Opción B (anti-duplicidad):** procesa por **`FECHORA_INI_VIAJE`** → un viaje que cruza
  medianoche entra COMPLETO en la corrida de su día de inicio (no se parte en 2).
- `FECHA_SERVICIO = TRUNC(tsinitialtrip)` (día de inicio del viaje).
- Invariante: `TRAMAS_TOTAL = nº trazas` y `KM_COMERCIALES = Σ km_tramo`.

---

## 2. Estado actual (dónde quedamos — 2026-06-08)

- **Ambiente:** PRODUCCIÓN Oracle `SISSUBSIDIO@172.18.0.156:1521/ORCL` (cadena embebida en `_recalc/Program.cs`).
- **Días ya cargados en `_RECALC`:** **03, 04, 05, 06 y 07 de junio 2026**.
- **Consolidación hecha:** se fusionaron los viajes que estaban partidos por cambio de día
  (4,729 filas → 0 duplicados). `_RECALC` quedó con ~91,181 servicios, cuadre perfecto.
- **`_recalc` ya refactorizado** a "cargador diario": `--fecha` por defecto = AYER, **idempotente por
  día** (borra el día y reinserta), aplica **opción B** y escribe la **bitácora `SICM_KM_CARGA`**.
- **Tabla `SICM_KM_CARGA` creada** en prod (bitácora de cargas).
- **FK `FK_KM_TRAZA_SERV_R`** sobre `SICM_KM_TRAZA_RECALC`: **DESHABILITADO** (se deja así; un proceso
  diario continuo no tiene "fin" para validarlo; la integridad se verifica por construcción/cuadre).
- ⚠️ **PENDIENTE (probar mañana):** el cargador refactorizado **aún no se probó**. La prueba es
  **re-correr un día** (ej. `--fecha 2026-06-07`) y verificar: que no haya duplicados, que la
  bitácora marque OK, y el cuadre. (El binario compila correctamente.)
- Los días 03–07 cargados con la versión anterior + consolidación; al re-correr un día con el tool
  nuevo, ese día se **reemplaza** limpio (idempotente).

---

## 3. La herramienta `_recalc`
- **Ubicación:** carpeta `_recalc/` del proyecto (ejecutable suelto, **no toca el proyecto WebSocket**).
- **Conexión:** embebida en `_recalc/Program.cs` (constante `CS`) → prod `172.18.0.156/ORCL`.
- **Compilar:** `dotnet build -c Release` dentro de `_recalc/`.
- **Flags:**
  - `--fecha YYYY-MM-DD` → día a procesar. **Si se omite, usa AYER.**
  - `--ruta XXXX` → acotar a una ruta (para pruebas).
  - `--create-tables` → crea las tablas `_RECALC` si no existen (solo primera vez / ambiente nuevo).

---

## 4. PROCEDIMIENTO MANUAL (lo que hace la persona / dev)

### 4.1 Correr el día anterior (rutina diaria)
```
cd _recalc
dotnet run -c Release            # procesa AYER automáticamente
```
o un día específico:
```
dotnet run -c Release -- --fecha 2026-06-08
```
El tool:
1. Marca la carga `EN_PROCESO` en `SICM_KM_CARGA`.
2. **Borra** lo de ese día en `_RECALC` (idempotente; no toca otros días).
3. Carga geometría + procesa los posteos (por `FECHORA_INI_VIAJE`).
4. Escribe a `_RECALC`.
5. Marca la carga `OK` con métricas (posteos, servicios, trazas, km).
- Duración típica: **~12–15 min** (~18–20M posteos/día).
- Si el proceso falla a mitad, la fila queda en **`EN_PROCESO`** (señal de fallo) → recargar.

### 4.2 Verificar que cargó bien
```sql
-- Estado de la carga del día
SELECT * FROM SICM_KM_CARGA WHERE DIA = DATE '2026-06-08';
-- ESTADO debe ser 'OK', CUADRA = 'S'

-- Días con problema (no OK)
SELECT DIA, ESTADO, INTENTOS, MENSAJE FROM SICM_KM_CARGA WHERE ESTADO <> 'OK' ORDER BY DIA;

-- No debe haber viajes duplicados (mismo placa+tsinitialtrip) ese día
SELECT COUNT(*) DUPLICADOS FROM (
  SELECT PLACA, TSINITIALTRIP FROM SICM_KM_SERVICIO_RECALC
  WHERE FECHA_SERVICIO = DATE '2026-06-08' GROUP BY PLACA, TSINITIALTRIP HAVING COUNT(*) > 1);
-- debe dar 0

-- Cuadre cabecera vs detalle del día (debe dar 0 descuadres)
WITH d AS (SELECT ID_SERVICIO, COUNT(*) CNT, SUM(CASE WHEN CONTABILIZADO=1 THEN KM_TRAMO ELSE 0 END) KMSUM
           FROM SICM_KM_TRAZA_RECALC GROUP BY ID_SERVICIO)
SELECT SUM(CASE WHEN s.TRAMAS_TOTAL<>d.CNT THEN 1 ELSE 0 END) TRAMAS_MISMATCH,
       SUM(CASE WHEN ABS(NVL(s.KM_COMERCIALES,0)-NVL(d.KMSUM,0))>=0.01 THEN 1 ELSE 0 END) KM_MISMATCH
FROM SICM_KM_SERVICIO_RECALC s JOIN d ON d.ID_SERVICIO=s.ID_SERVICIO
WHERE s.FECHA_SERVICIO = DATE '2026-06-08';
```

### 4.3 Recargar un día (si falló o quedó EN_PROCESO)
Simplemente **volver a correr el mismo día** — es idempotente (borra y reinserta ese día):
```
dotnet run -c Release -- --fecha 2026-06-08
```

---

## 5. Tablas involucradas

| Tabla | Rol |
|---|---|
| `SICM_VEHICULO_TRANSMISIONES` | Fuente: posteos GPS crudos (la llena el WS). |
| `TR_EMPRESA_RUTA@DBL_ORCLATU` + `TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU` | Geometría de rutas (puntos por ruta/sentido, última versión, A→I/B→V) + RUC por ruta. |
| `SICM_KM_SERVICIO_RECALC` | Salida: cabecera de servicios (1 por viaje). |
| `SICM_KM_TRAZA_RECALC` | Salida: detalle (1 traza por posteo). |
| `SICM_KM_CARGA` | **Bitácora de cargas** (1 fila por día). |

### Columnas de `SICM_KM_CARGA`
`DIA (PK), ESTADO (EN_PROCESO/OK/ERROR), FECHA_INICIO, FECHA_FIN, POSTEOS, SERVICIOS, TRAZAS,
KM_TOTAL, CUADRA (S/N), INTENTOS, USUARIO, HOST, MENSAJE`.

---

## 6. Camino a la automatización (worker)
- **Hoy:** la persona corre `dotnet run -c Release` (= ayer) y revisa `SICM_KM_CARGA`.
- **Luego:** agendar el **mismo ejecutable** (`_recalc/bin/Release/net8.0/recalc.exe`) con
  **Windows Task Scheduler** (o cron / `DBMS_SCHEDULER` que dispare el exe) a la hora fija (ej. 05:00,
  procesando "ayer" por defecto). **No hay que reescribir nada**: ya es idempotente y deja bitácora.
- Monitoreo del worker = consultar `SICM_KM_CARGA` (días OK / EN_PROCESO / ERROR).

---

## 7. Consideraciones importantes
- **FK deshabilitado:** `FK_KM_TRAZA_SERV_R` queda DISABLED (no reactivar mientras sea un proceso
  diario continuo). La integridad se garantiza por construcción y se verifica con el cuadre.
- **Opción B:** ya no se parten viajes que cruzan medianoche (se procesa por `FECHORA_INI_VIAJE`).
  Por eso `FECHA_SERVICIO` es un día exacto (sin spill) y el borrado idempotente por
  `FECHA_SERVICIO = D` es correcto.
- **Requisito de tiempo:** procesar un día **después de que termine** (ej. ayer), para que estén
  todos sus posteos, incluida la cola de viajes que cruzan medianoche.
- **Geometría:** se lee de Oracle vía el DB link `DBL_ORCLATU`. Si una ruta no tiene geometría, esos
  viajes no se calculan (quedan sin corredor).
- **Adherencia / % no se calcula aquí** — se cruza después contra la longitud de ruta autorizada.
- **Swap a tablas oficiales:** NO se hace (la data corregida vive en `_RECALC`). Si en el futuro se
  decide publicar a `SICM_KM_SERVICIO`/`TRAZA`, es un paso aparte y con respaldo.

---

## 8. PENDIENTES
1. **Probar mañana** el cargador refactorizado: re-correr un día (`--fecha 2026-06-07`) y verificar
   con las consultas de la sección 4.2 (0 duplicados, ESTADO=OK, cuadre 0).
2. Continuar cargando los días siguientes (08-jun en adelante) con el cargador nuevo.
3. (Más adelante) crear el **worker/job** que ejecute el `.exe` a la hora fija.
