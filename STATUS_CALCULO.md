# STATUS — Cálculo de KM Comercial (Subsidio) / Recálculo `_recalc`

> Estado de avance para retomar sin perder contexto. **Última actualización: 2026-06-15.**
> Docs relacionados: `consideracioneskmcomercial.md`, `procedimientocalculokmcomercial.md`,
> `contexto-recalculo.md`. Herramientas: `_recalc/` (motor de cálculo), `_dbtool/` (runner SQL).

---

## 1. Resumen en una línea
El motor nuevo de KM Comercial está **probado a escala de producción** (5 días, ~92M posteos,
cuadre perfecto, evidencia completa). Listo en lo técnico; queda **una decisión de negocio**
(viajes anómalos >24h) para la adherencia.

---

## 2. Reglas vigentes del algoritmo (en `_recalc/Program.cs`)
- **Viaje** = `(PLACA, FECHORA_INI_VIAJE)` (tsinitialtrip). Se respeta la data del proveedor GPS.
- **Buffer 1 km** sobre el recorrido oficial de la ruta (distancia mínima Haversine a la polilínea).
- **Sentido de la foto del despacho**: el sentido se fija con la **primera trama**; una trama con
  sentido distinto NO contabiliza (`CAMBIO_SENTIDO`).
- **Delay de registro > 20 min** (`FECHA_REGISTRO` − `FECHA_HORA_TRACK`) → `DELAY_REGISTRO`.
- **Gap de tiempo > 5 min** entre tramas consecutivas → `GAP_TIEMPO` (reemplazó al filtro de salto por distancia).
- Se conservan `VELOCIDAD_CERO` (parado, <10 m) y `REENTRADA`. Fuera del buffer → `FUERA_BUFFER`.
- **Compactación** (reduce filas SIN cambiar el KM): colapsa duplicados de mismo `FECHA_HORA_TRACK`
  y corridas de parada (<10 m). El umbral de movimiento sigue en 10 m (no se pierde KM).
- Try/catch: si una carga falla → bitácora `ESTADO='ERROR'`, `CUADRA='N'`, detalle en `MENSAJE`.

Motivos posibles en `MOTIVO_DESCARTE`: `DELAY_REGISTRO`, `CAMBIO_SENTIDO`, `FUERA_BUFFER`,
`REENTRADA`, `GAP_TIEMPO`, `VELOCIDAD_CERO`, `INICIO_VIAJE`, `INICIO_FUERA_BUFFER` (NULL = contabilizado).

---

## 3. Cambios de esquema aplicados (DEV y PROD ya alineados)
**`SICM_KM_TRAZA_RECALC`** — columnas nuevas:
- `FECHA_HORA_RECEPCION_TRAMA` (DATE) — respaldo del delay (= `FECHA_REGISTRO` de la fuente).
- `SENTIDO_TRAMA` (VARCHAR2(10)) — sentido real reportado por la trama (vs `SENTIDO` = despacho).
- `TRAMAS_AGRUPADAS` (NUMBER, default 1) — cuántos posteos resume la fila compactada.
- `FECHA_HORA_FIN` (DATE) — hasta cuándo (duración de la parada compactada).

**`SICM_KM_SERVICIO_RECALC`** — columna nueva:
- `POSTEOS_TOTAL` (NUMBER) — total real de posteos (conciliación). `TRAMAS_TOTAL` ahora = nº de filas
  del detalle (cabecera == detalle). `EN_RUTA/FUERA/DESCARTADAS` recalculadas sobre filas reales.
  *(También existen `FLAG_ESTADO`, `KM_RECALCULADO` por paridad con DEV; el algoritmo no las usa.)*

**`SICM_KM_CARGA`** (bitácora) — se **eliminaron** `INTENTOS`, `USUARIO`, `HOST`.
Columnas: `DIA, ESTADO, FECHA_INICIO, FECHA_FIN, POSTEOS, SERVICIOS, TRAZAS, KM_TOTAL, CUADRA, MENSAJE`.

> Script idempotente de migración PROD: `_dbtool/migracion_prod_kmcomercial.sql`.
> Conteo de columnas PROD == DEV: CARGA 10, SERVICIO 30, TRAZA 23.

---

## 4. Estado de la data

### PRODUCCIÓN (`172.18.0.156/ORCL`) — tablas `_RECALC`
Solo días con **algoritmo nuevo** (los viejos 08/09 fueron eliminados el 2026-06-15):

| Día | Estado | Posteos | Servicios | Trazas | KM Comercial | >24h | 0 km |
|---|---|---|---|---|---|---|---|
| 03/06 | OK | 19,717,202 | 18,064 | 14,298,524 | 642,506 | 97 | 208 |
| 04/06 | OK | 19,459,350 | 19,549 | 14,985,751 | 679,491 | 105 | 254 |
| 05/06 | OK | 21,637,277 | 21,029 | 16,032,689 | 717,734 | 120 | 303 |
| 06/06 | OK | 18,827,557 | 19,783 | 14,706,236 | 700,530 | 262 | 378 |
| 07/06 | OK | 12,216,298 | 12,311 | 8,895,448 | 428,818 | 54 | 400 |
| **TOTAL** | **5 OK** | **91.86 M** | **90,736** | **68.92 M** | **3,169,080** | **638** | **1,543** |

Validación independiente (cabecera vs detalle): **0 descuadres** en filas, posteos y KM; evidencia
poblada al **100%**; 0 duplicados. **08/06 y 09/06 NO existen** (eliminados; eran algoritmo viejo).

### DESARROLLO (`10.100.104.87/ORCLATU`) — tablas `_RECALC`
Entorno parcial. La fuente DEV solo tiene volumen real en **10/06 (1.85M)** y **11/06 (1.40M)**;
03 (9.3k) y 06 (2) casi vacíos; 04/05/07 sin data. Cargas 03–07 corridas (cuadre OK pero casi vacías).

---

## 5. Pendientes
1. **Negocio (no cálculo):** definir tratamiento de los **~638 viajes >24h** (equipos que no
   reinician `FECHORA_INI_VIAJE`; ej. A5J085 llegó a 94 h). Distorsionan la **adherencia** (>1000%).
   Acordado: el cálculo respeta la data del proveedor; el ajuste va en el cruce con longitud de ruta.
2. **Desplegar el binario nuevo** en el entorno que corre la carga diaria de PROD (hoy se corrió manual).
3. (Opcional) Reponer 08/09 en PROD con el algoritmo nuevo si se necesitan.
4. (Opcional) Igualar diferencias cosméticas en `SICM_KM_CARGA` PROD: `ESTADO` VARCHAR2(15) vs (20),
   `CUADRA` CHAR vs VARCHAR2(1). No afectan el funcionamiento.

---

## 6. Cómo correr / verificar

### Variables de entorno (las cadenas reales NO van en el repo)
- `RECALC_CS_PROD` / `RECALC_CS_DEV` — usadas por `_recalc`.
- `DBTOOL_CS` — usada por `_dbtool` (apunta a PROD o DEV según la cadena).

### Compilar y correr un día
```
cd _recalc
dotnet build -c Release
dotnet bin/Release/net8.0/recalc.dll --env prod --fecha 2026-06-03   # o --env dev
```
- Idempotente por día (borra y recarga ese día). Default `--fecha` = AYER. `--ruta XXXX` para acotar.

### Verificación de cuadre (correr con `_dbtool`, ajustar la fecha)
```sql
WITH d AS (SELECT t.ID_SERVICIO, COUNT(*) FILAS, SUM(t.TRAMAS_AGRUPADAS) AGR,
                  SUM(CASE WHEN t.CONTABILIZADO=1 THEN t.KM_TRAMO ELSE 0 END) KMSUM
           FROM SICM_KM_TRAZA_RECALC t JOIN SICM_KM_SERVICIO_RECALC s ON s.ID_SERVICIO=t.ID_SERVICIO
           WHERE s.FECHA_SERVICIO = DATE '2026-06-03' GROUP BY t.ID_SERVICIO)
SELECT SUM(CASE WHEN s.TRAMAS_TOTAL<>d.FILAS THEN 1 ELSE 0 END)  CAB_VS_DET,
       SUM(CASE WHEN s.POSTEOS_TOTAL<>d.AGR THEN 1 ELSE 0 END)   POSTEOS_VS_AGR,
       SUM(CASE WHEN ABS(NVL(s.KM_COMERCIALES,0)-NVL(d.KMSUM,0))>=0.01 THEN 1 ELSE 0 END) KM_MISMATCH
FROM SICM_KM_SERVICIO_RECALC s JOIN d ON d.ID_SERVICIO=s.ID_SERVICIO WHERE s.FECHA_SERVICIO=DATE '2026-06-03';
-- esperado: 0 | 0 | 0
```
- Delay (min): `(CAST(FECHA_HORA_RECEPCION_TRAMA AS DATE) - CAST(FECHA_HORA AS DATE))*24*60`.
- Cambio de sentido: filas donde `SENTIDO <> SENTIDO_TRAMA`.

### Scripts útiles en `_dbtool/`
`migracion_prod_kmcomercial.sql` (ALTERs idempotentes), `analisis_prod_03.sql`,
`valida_prod_batch.sql` / `valida_prod_detalle.sql` (cuadre), `limpia_prod_0809.sql` (ejemplo de
borrado por día con commit por paso).

---

## 7. Tablas (rol)
| Tabla | Rol |
|---|---|
| `SICM_VEHICULO_TRANSMISIONES` | Fuente: posteos GPS crudos (la llena el WebSocket). |
| `TR_EMPRESA_RUTA(_RECORRIDO)@DBL_ORCLATU` | Geometría de rutas + RUC por ruta. |
| `SICM_KM_SERVICIO_RECALC` | Salida: cabecera (1 fila por viaje). |
| `SICM_KM_TRAZA_RECALC` | Salida: detalle (1 fila por posteo, ya compactada). |
| `SICM_KM_CARGA` | Bitácora de cargas (1 fila por día). |
