# PLAN — Carga Extemporánea de Data GPS para Recálculo de KM Comercial

**Proyecto:** WebSocket GPS / `_recalc` (Subsidio ATU).
**Fecha:** 2026-06-19.
**Objetivo:** Permitir que una empresa que **no transmitió** (total o parcialmente) un día de servicio entregue su data GPS cruda para que la ATU **recalcule** su KM Comercial con el mismo motor, de forma controlada, trazable y auditable.

---

## 1. Principio rector
1. **La empresa envía GPS crudo (posteos), NO KM calculado.** El KM lo calcula la ATU con el **mismo motor `_recalc`** → reglas uniformes; la empresa no puede inflar el resultado.
2. **El padrón manda igual que en vivo:** solo se aceptan placas/IMEI/rutas de la propia empresa con **TUC vigente** (misma validación de pertenencia del WebSocket).
3. **Extemporáneo = excepción gobernada:** ventana de plazo, una sola carga válida por (RUC, día), y **aprobación** del área de subsidio antes de contar para el pago.

## 2. El problema del DELAY
La regla `DELAY_REGISTRO` (rechaza si `FECHA_REGISTRO − FECHA_HORA_TRACK > 20 min`) protege contra registros tardíos **en tiempo real**. En backfill no aplica: la `FECHA_REGISTRO` sería la fecha de subida (días después) y rechazaría todo.
**Solución:** en modo extemporáneo se **neutraliza únicamente el gate de DELAY**; **todas las demás reglas se mantienen** (buffer 1 km, salto de distancia 1 km, velocidad cero, reentrada, compactación, cuadre cabecera–detalle). Como compensación se agregan **validaciones temporales a nivel de archivo** (fechas dentro del día, no futuras, orden cronológico por viaje).

## 3. Formato exigido (1 archivo por RUC y por día de servicio)
- CSV **UTF-8**, separador `|`, **encabezado exacto** (orden de columnas igual), decimal con **punto**, fecha `YYYY-MM-DD HH24:MI:SS`.
- Nombre: `EXT_<RUC>_<YYYYMMDD>.csv` (comprimir en `.zip` si supera ~50 MB).
- Una empresa con varias rutas/vehículos manda **todo en el mismo archivo** del día (varias placas, varias rutas, miles de posteos).
- Orden: `PLACA, FECHORA_INI_VIAJE, FECHA_HORA_TRACK`. Sin filas duplicadas exactas.

| Campo | Tipo | Oblig. | Descripción | Ejemplo |
|---|---|---|---|---|
| RUC_EMPRESA | texto(11) | Sí | Empresa que sube | 20259783152 |
| PLACA | texto | Sí | Placa (debe estar en su padrón) | F2L754 |
| IMEI | texto | Sí | IMEI del GPS (SICM_UNIDAD_GPS) | 867144061010854 |
| CODIGO_RUTA | texto | Sí | Ruta autorizada de esa placa | 1037 |
| FECHORA_INI_VIAJE | datetime | Sí | **Identifica el viaje** (inicio del despacho) | 2026-06-03 05:30:00 |
| FECHA_HORA_TRACK | datetime | Sí | Hora del posteo GPS | 2026-06-03 05:30:12 |
| LATITUD | decimal(9,6) | Sí | Grados decimales WGS84 | -12.045623 |
| LONGITUD | decimal(9,6) | Sí | Grados decimales WGS84 | -77.031245 |
| VELOCIDAD | número | Sí | km/h | 23.5 |
| SENTIDO | I/V o 0/1 | Opcional | Si lo tienen; si no, lo infiere el motor | I |

> **Por qué estos campos:** el motor agrupa el viaje por `(PLACA, FECHORA_INI_VIAJE)`, ubica cada posteo contra el corredor de su ruta (lat/lon) y suma km punto a punto. Sin `FECHORA_INI_VIAJE` no hay forma de separar viajes → es obligatorio (es su “despacho”).

Plantilla de ejemplo: `recursos/plantilla_carga_extemporanea_EJEMPLO.csv`.

## 4. Validaciones antes de procesar (se rechaza lo que no cumple)
1. **Formato/estructura:** encabezado, tipos, fechas válidas, coordenadas dentro de Lima/Perú.
2. **Pertenencia (misma del WebSocket):** PLACA↔IMEI↔RUC↔RUTA contra padrón con TUC vigente. Filas ajenas → rechazadas con motivo.
3. **Anti-doble conteo:** si la empresa **ya transmitió** ese día/placa en vivo, no se permite (o solo rellena huecos) → evita pagar dos veces.
4. **Ventana/plazo:** solo dentro de N días del día de servicio (parámetro de negocio).
5. Se devuelve **reporte de validación** (filas aceptadas/rechazadas por motivo) antes de calcular.

## 5. Arquitectura de procesamiento (decisión)
- **Ingesta: aparte.** Tabla *staging* `SICM_CARGA_EXTEMPORANEA` (no se toca la transmisión en vivo) + tabla de control `SICM_CARGA_EXT_BITACORA`.
- **Motor: el mismo `_recalc`**, parametrizado con `--origen extemporaneo`: (a) lee del staging, (b) **apaga solo el gate de DELAY**, (c) mantiene el resto idéntico. **No se crea otro recalc** (evita divergencia de algoritmos).
- **Tablas de resultado: las mismas** (`SICM_KM_SERVICIO_RECALC` / `SICM_KM_TRAZA_RECALC`) con columnas **`FUENTE`** (`VIVO`/`EXTEMPORANEO`) e **`ID_CARGA`**. Fuente única, cuadre uniforme, y separable en reportes/aprobación.

## 6. Cambios técnicos necesarios
1. Tablas `SICM_CARGA_EXTEMPORANEA` (staging) y `SICM_CARGA_EXT_BITACORA` (control).
2. Columnas `FUENTE` e `ID_CARGA` en servicio y traza (default `VIVO`).
3. Cargador/validador de archivo (opción del `_dbtool` o componente nuevo) → reporte de validación.
4. En `_recalc`: parámetro `--origen` + lector alterno + **gate de DELAY condicional** (off en extemporáneo).
5. Estado de resultado `PARA_APROBACION` + vista de revisión (KM vs ficha técnica, % en ruta, comparación con días normales) → aprobación habilita para subsidio.

## 7. Flujo operativo
```
Empresa solicita carga del día X (dentro de plazo)
  → sube EXT_<RUC>_<YYYYMMDD>.csv por canal definido (SFTP/portal)
  → ingesta a staging + bitácora (estado PENDIENTE, hash, usuario)
  → validación: formato + pertenencia + anti-doble conteo
       ├─ falla → reporte de rechazo a la empresa
       └─ ok → _recalc --origen extemporaneo (DELAY off, resto igual)
             → resultado con FUENTE=EXTEMPORANEO, estado PARA_APROBACION
             → subsidio revisa indicadores y APRUEBA / RECHAZA
             → aprobado entra al consolidado, marcado como extemporáneo
```

## 8. Gobernanza / anti-fraude
- Conservar **archivo original + hash + auditoría** (quién/cuándo subió).
- **Tope de plausibilidad:** KM reconocido no puede exceder ficha técnica × viajes razonables; alertar outliers.
- **Aprobación obligatoria** antes de pagar; nada extemporáneo entra automático.
- **Versionado:** una sola carga válida por (RUC, día); los reemplazos quedan trazados.

## 9. Riesgos
| Riesgo | Mitigación |
|---|---|
| Datos fabricados/inflados | Recálculo con motor propio + tope vs ficha + aprobación manual |
| Doble pago (vivo + extemporáneo) | Bloqueo anti-doble conteo por (placa, día) |
| Coordenadas/tiempos manipulados | Validaciones de plausibilidad (buffer, salto, rango temporal) |
| Carga fuera de plazo | Ventana de negocio aplicada en la validación |

---

## Anexo A — DDL referencial (Oracle)

```sql
-- Staging: posteos crudos subidos por la empresa
CREATE TABLE SICM_CARGA_EXTEMPORANEA (
  ID_CARGA            NUMBER          NOT NULL,
  RUC_EMPRESA         VARCHAR2(11)    NOT NULL,
  PLACA               VARCHAR2(10)    NOT NULL,
  IMEI                VARCHAR2(20)    NOT NULL,
  CODIGO_RUTA         VARCHAR2(10)    NOT NULL,
  FECHORA_INI_VIAJE   TIMESTAMP       NOT NULL,
  FECHA_HORA_TRACK    TIMESTAMP       NOT NULL,
  LATITUD             NUMBER(9,6)     NOT NULL,
  LONGITUD            NUMBER(9,6)     NOT NULL,
  VELOCIDAD           NUMBER          DEFAULT 0,
  SENTIDO             VARCHAR2(2),
  FECHA_SERVICIO      DATE            NOT NULL,
  CONSTRAINT PK_SICM_CARGA_EXT PRIMARY KEY (ID_CARGA, PLACA, FECHORA_INI_VIAJE, FECHA_HORA_TRACK)
);
CREATE INDEX IX_CARGA_EXT_SERV ON SICM_CARGA_EXTEMPORANEA (FECHA_SERVICIO, RUC_EMPRESA);

-- Control / bitácora de cargas
CREATE TABLE SICM_CARGA_EXT_BITACORA (
  ID_CARGA          NUMBER          NOT NULL,
  RUC_EMPRESA       VARCHAR2(11)    NOT NULL,
  FECHA_SERVICIO    DATE            NOT NULL,
  ARCHIVO           VARCHAR2(200),
  HASH_ARCHIVO      VARCHAR2(64),
  USUARIO           VARCHAR2(50),
  FECHA_CARGA       TIMESTAMP       DEFAULT SYSTIMESTAMP,
  FILAS_TOTAL       NUMBER,
  FILAS_OK          NUMBER,
  FILAS_RECHAZADAS  NUMBER,
  ESTADO            VARCHAR2(20)    DEFAULT 'PENDIENTE',  -- PENDIENTE/VALIDADO/PROCESADO/PARA_APROBACION/APROBADO/RECHAZADO
  MENSAJE           VARCHAR2(2000),
  CONSTRAINT PK_SICM_CARGA_EXT_BIT PRIMARY KEY (ID_CARGA)
);

-- Marcado de origen en las tablas de resultado existentes
ALTER TABLE SICM_KM_SERVICIO_RECALC ADD (FUENTE VARCHAR2(15) DEFAULT 'VIVO', ID_CARGA NUMBER);
ALTER TABLE SICM_KM_TRAZA_RECALC    ADD (FUENTE VARCHAR2(15) DEFAULT 'VIVO', ID_CARGA NUMBER);
```
