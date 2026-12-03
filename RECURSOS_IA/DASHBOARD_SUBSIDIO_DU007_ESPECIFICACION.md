# Especificación — Dashboard ejecutivo Subsidio META Lima y Callao (DU N.° 007-2026)

> Documento de handoff para construir un dashboard ejecutivo sobre el subsidio
> META - Lima y Callao (Decreto de Urgencia N.° 007-2026), a partir de la data
> ya calculada por el motor `_recalc` del proyecto GPS/SICM (schema Oracle
> `SISSUBSIDIO`, mismo esquema en DEV y PROD). Todo lo descrito aquí ya está
> implementado y corriendo en producción — este documento solo explica qué hay
> y cómo consultarlo, no requiere ningún cambio adicional en el backend.

---

## 1. Contexto del negocio

El subsidio reconoce un monto en soles por cada kilómetro que un vehículo
recorre dentro del corredor autorizado de su ruta, calculado **una vez al
día** por lote (no en tiempo real), sobre la data cruda de GPS ya validada.

**Períodos oficiales del ciclo actual (art. 17 del Lineamiento Operativo)**:

| Período | Inicio | Fin |
|---|---|---|
| 1 | 16-ago-2026 | 14-set-2026 |
| 2 | 15-set-2026 | 14-oct-2026 |
| 3 | 15-oct-2026 | 13-nov-2026 |

**Importante**: la data anterior al 16-ago-2026 (ej. junio-julio 2026)
pertenece a un régimen distinto (subsidio ECO, DU N.° 006-2026) y **debe
excluirse** de cualquier reporte del DU 007-2026 filtrando
`FECHA_SERVICIO >= TO_DATE('2026-08-16','YYYY-MM-DD')`. Esos registros
antiguos tienen las columnas de monto (ver §3) intencionalmente en `NULL`
porque no aplican a este subsidio.

**Franja Horaria de Contabilización**: desde el **23-ago-2026** en adelante,
solo cuenta el kilometraje recorrido entre las **03:00 y las 23:59:59** del
día calendario. Los días 16→22-ago corrieron en un régimen transitorio (sin
franja horaria, autorizado por la Novena Disposición Complementaria Final del
Lineamiento, mientras no se publicaba formalmente). Esto no requiere ningún
filtro adicional en las consultas — ya está reflejado en el resultado
calculado (ver `ID_ESTADO` en §3).

---

## 2. Cómo se calcula (para entender qué significa cada columna)

Todos los días, un proceso batch (`_recalc`) lee los posteos GPS crudos del
día anterior, valida cada trama contra el corredor de 1km de la ruta
autorizada (tope +2km sobre la ficha técnica), aplica la Franja Horaria, y
calcula por cada viaje:

1. `KM_COMERCIALES_APROBADO` — km reconocidos para el subsidio (ya con el
   tope +2km aplicado).
2. `MONTO_COMERCIAL_APROBADO` — el monto en soles: `KM_COMERCIALES_APROBADO ×
   PAGO_POR_KM`, donde la tarifa depende del tipo de carrocería del vehículo
   (`OMNIBUS`=S/0.50, `MINIBUS`=S/0.40, `MICROBUS`=S/0.30 — ver tabla
   `SICM_TARIFAS_KILOMETRAJE`). Congelado en el momento del cálculo, no
   depende de ninguna tabla externa para leerlo después.
3. `CARROCERIA_SUBSIDIO_REGISTRO` — la carrocería del vehículo usada para esa
   tarifa, también congelada. Sirve para saber por qué un viaje tiene tal
   monto sin tener que cruzar con el padrón vehicular.

**Caso especial — vehículo sin carrocería clasificada**: si el vehículo no
tenía `CARROCERIA_SUBSIDIO` asignada en el padrón ATU el día que se calculó,
`MONTO_COMERCIAL_APROBADO` queda en `NULL` (no se inventa una tarifa por
defecto). Esto es un indicador de calidad de dato útil para el dashboard: **%
de km/viajes sin tarifa determinada**, para que el área pueda pedir que se
complete la clasificación en el padrón. No es un error del sistema.

---

## 3. Tabla principal: `SICM_KM_SERVICIO_RECALC`

Una fila = un viaje ya calculado. Esta es la fuente de verdad para el
dashboard — no requiere joins remotos (dblink) para nada relacionado al
monto/carrocería, ya están congelados en la fila.

Columnas relevantes para el dashboard:

| Columna | Tipo | Significado |
|---|---|---|
| `ID_SERVICIO` | NUMBER | PK del viaje |
| `PLACA` | VARCHAR2 | Placa del vehículo |
| `CODIGO_RUTA` | VARCHAR2 | Ruta autorizada |
| `RUC_EMPRESA` | VARCHAR2 | RUC del operador — **dimensión principal para filtrar por empresa** |
| `SENTIDO` | VARCHAR2 | `I` (ida) / `V` (vuelta) |
| `FECHA_SERVICIO` | DATE | Día calendario del viaje — **dimensión de período** |
| `HORA_INICIO` / `HORA_FIN` | TIMESTAMP | Inicio/fin real del viaje |
| `KM_COMERCIALES` | NUMBER | Km crudo calculado, sin tope |
| `KM_COMERCIALES_APROBADO` | NUMBER | Km reconocido (con tope +2km) — **base del subsidio** |
| `MONTO_COMERCIAL_APROBADO` | NUMBER(10,2) | Monto en soles calculado automáticamente (puede ser `NULL`, ver §2) |
| `MONTO_ADICIONAL_APROBADO` | NUMBER(10,2) | Ajuste manual por revisión del área de negocio; **`0` por defecto**, no lo toca el cálculo automático |
| `CARROCERIA_SUBSIDIO_REGISTRO` | VARCHAR2(50) | Carrocería usada para la tarifa (`OMNIBUS`/`MINIBUS`/`MICROBUS`, o `NULL`) |
| `ID_ESTADO` | NUMBER | **Filtro obligatorio: usar `WHERE ID_ESTADO = 2`** para reportes de subsidio. `2` = viaje válido. `0` = viaje ocurrió 100% antes de las 03:00 (fuera de la Franja Horaria) — se guarda para auditoría pero **no** debe contarse como servicio subsidiable. |
| `TRAMAS_TOTAL` | NUMBER | Tramas GPS del viaje (indicador de calidad de señal) |
| `PORCENTAJE_EN_RUTA` | NUMBER | % de tramas dentro del corredor |

**Monto reconocido total por viaje** (fórmula a usar en el dashboard):
`MONTO_COMERCIAL_APROBADO + MONTO_ADICIONAL_APROBADO`.

---

## 4. Tabla de bitácora: `SICM_KM_CARGA`

Una fila por día procesado. Útil para un widget de "estado de procesamiento"
(qué días ya están calculados, cuáles faltan, si cuadraron).

| Columna | Significado |
|---|---|
| `DIA` | Día calendario (PK) |
| `ESTADO` | `OK` / `ERROR` / `EN_PROCESO` |
| `KM_TOTAL` | Suma de km del día (todas las empresas) |
| `CUADRA` | `S`/`N` — si la cabecera cuadra exactamente con el detalle (garantía de integridad) |
| `POSTEOS`, `SERVICIOS`, `TRAZAS` | Volumen procesado ese día |

---

## 5. Tabla de tarifas: `SICM_TARIFAS_KILOMETRAJE`

Estática, 3 filas activas hoy (`ESTADO=1`): `OMNIBUS` S/0.50/km, `MINIBUS`
S/0.40/km, `MICROBUS` S/0.30/km. Útil para mostrar la tarifa vigente en el
dashboard, o para simular escenarios.

---

## 6. Nombre de empresa (opcional, requiere dblink)

`SICM_KM_SERVICIO_RECALC` solo guarda `RUC_EMPRESA` (RUC), no la razón
social. Si el dashboard necesita mostrar el nombre comercial, cruzar contra
`TM_EMPRESA@DBL_ORCLATU` (columna `RAZON_SOCIAL`, `RUC` como llave) — es una
tabla pequeña, conviene cachear el mapeo RUC→nombre en vez de hacer el join
en cada consulta del dashboard.

---

## 7. Consultas de referencia

**Radiografía por empresa y período** (la vista principal pedida):

```sql
SELECT
  RUC_EMPRESA,
  CASE
    WHEN FECHA_SERVICIO BETWEEN DATE '2026-08-16' AND DATE '2026-09-14' THEN 'PERIODO 1'
    WHEN FECHA_SERVICIO BETWEEN DATE '2026-09-15' AND DATE '2026-10-14' THEN 'PERIODO 2'
    WHEN FECHA_SERVICIO BETWEEN DATE '2026-10-15' AND DATE '2026-11-13' THEN 'PERIODO 3'
  END AS PERIODO,
  COUNT(*) AS VIAJES,
  SUM(KM_COMERCIALES_APROBADO) AS KM_TOTAL,
  SUM(MONTO_COMERCIAL_APROBADO) AS MONTO_COMERCIAL,
  SUM(MONTO_ADICIONAL_APROBADO) AS MONTO_ADICIONAL,
  SUM(MONTO_COMERCIAL_APROBADO) + SUM(MONTO_ADICIONAL_APROBADO) AS MONTO_TOTAL,
  SUM(CASE WHEN MONTO_COMERCIAL_APROBADO IS NULL THEN KM_COMERCIALES_APROBADO ELSE 0 END) AS KM_SIN_TARIFA
FROM SICM_KM_SERVICIO_RECALC
WHERE ID_ESTADO = 2
  AND FECHA_SERVICIO >= DATE '2026-08-16'
GROUP BY RUC_EMPRESA,
  CASE
    WHEN FECHA_SERVICIO BETWEEN DATE '2026-08-16' AND DATE '2026-09-14' THEN 'PERIODO 1'
    WHEN FECHA_SERVICIO BETWEEN DATE '2026-09-15' AND DATE '2026-10-14' THEN 'PERIODO 2'
    WHEN FECHA_SERVICIO BETWEEN DATE '2026-10-15' AND DATE '2026-11-13' THEN 'PERIODO 3'
  END
ORDER BY RUC_EMPRESA, PERIODO;
```

**Total general del ciclo** (quitar el `GROUP BY RUC_EMPRESA` y agrupar solo
por período, o sin agrupar para el total absoluto).

**Tendencia diaria** (para un gráfico de línea):

```sql
SELECT FECHA_SERVICIO, RUC_EMPRESA,
       SUM(KM_COMERCIALES_APROBADO) KM_DIA,
       SUM(MONTO_COMERCIAL_APROBADO) MONTO_DIA
FROM SICM_KM_SERVICIO_RECALC
WHERE ID_ESTADO = 2 AND FECHA_SERVICIO >= DATE '2026-08-16'
GROUP BY FECHA_SERVICIO, RUC_EMPRESA
ORDER BY FECHA_SERVICIO;
```

**Estado de procesamiento** (widget de bitácora):

```sql
SELECT DIA, ESTADO, KM_TOTAL, CUADRA
FROM SICM_KM_CARGA
WHERE DIA >= DATE '2026-08-16'
ORDER BY DIA;
```

**Indicador de calidad — % sin tarifa determinada por empresa**:

```sql
SELECT RUC_EMPRESA,
       COUNT(*) VIAJES_TOTAL,
       SUM(CASE WHEN MONTO_COMERCIAL_APROBADO IS NULL THEN 1 ELSE 0 END) VIAJES_SIN_TARIFA,
       ROUND(SUM(CASE WHEN MONTO_COMERCIAL_APROBADO IS NULL THEN 1 ELSE 0 END) / COUNT(*) * 100, 1) PCT_SIN_TARIFA
FROM SICM_KM_SERVICIO_RECALC
WHERE ID_ESTADO = 2 AND FECHA_SERVICIO >= DATE '2026-08-16'
GROUP BY RUC_EMPRESA
HAVING SUM(CASE WHEN MONTO_COMERCIAL_APROBADO IS NULL THEN 1 ELSE 0 END) > 0
ORDER BY PCT_SIN_TARIFA DESC;
```

---

## 8. Filtros sugeridos para el dashboard

- **Empresa** (`RUC_EMPRESA`, con nombre comercial si se resuelve vía TM_EMPRESA).
- **Período** (1/2/3, o rango de fechas libre dentro de `FECHA_SERVICIO >= '2026-08-16'`).
- **Ruta** (`CODIGO_RUTA`), opcional, para drill-down dentro de una empresa.
- Todos los filtros deben combinarse siempre con `ID_ESTADO = 2` (fijo, no
  opcional para el usuario) para no mezclar viajes fantasma (100% antes de
  franja horaria).

## 9. KPIs sugeridos para la vista ejecutiva

- Monto total reconocido (comercial + adicional) — global y por empresa.
- Km total reconocido — global y por empresa.
- Tarifa promedio efectiva (monto/km) por empresa — sirve para detectar
  anomalías (una empresa con ratio muy por debajo de S/0.30/km probablemente
  tiene vehículos sin carrocería clasificada, ver §2 y la consulta de calidad).
- % de avance del período (días ya procesados en `SICM_KM_CARGA` vs. días
  transcurridos del período).
- Ranking de empresas por monto acumulado.
- Tendencia diaria (línea) de monto y km.

## 10. Fuera de alcance de este documento

- El módulo de reposición extemporánea (`SICM_REPO2_VIAJE`/`SICM_REPO2_TRAZA`)
  es un flujo separado (carga manual de CSV para huecos del Periodo 1 antiguo,
  bajo revisión caso por caso) — no es parte del cálculo diario automático
  descrito acá. Si el dashboard necesita incluirlo, es una fuente de datos
  aparte con su propio flujo de aprobación.
- El prorrateo por agotamiento de presupuesto (regla del DU 007-2026 que
  limita el monto total pagadle por período) todavía no está implementado —
  hoy `MONTO_COMERCIAL_APROBADO` refleja el 100% del cálculo sin ningún tope
  presupuestal aplicado. Cuando se implemente, probablemente se agregue como
  columna adicional (ej. `MONTO_PRORRATEADO`) sin romper lo ya descrito acá.
