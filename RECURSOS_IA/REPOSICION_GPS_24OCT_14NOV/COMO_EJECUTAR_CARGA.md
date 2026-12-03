# Carga de CSV de reposición GPS → SICM_VEHICULO_TRANSMISIONES_MUESTRA

Por defecto carga en la tabla de muestra `SICM_VEHICULO_TRANSMISIONES_MUESTRA` (sin trigger, no la lee ningún proceso de subsidio).
La tabla oficial solo con `--tabla SICM_VEHICULO_TRANSMISIONES`, y únicamente para tramas GPS reales.

## 1. Requisitos (una sola vez)
- Python 3.10 o superior.
- Librerías:
  ```
  pip install oracledb openpyxl
  ```
- Copiar la carpeta `REPOSICION_GPS_24OCT_14NOV` completa (el script necesita `PADRON_POR_EMPRESA/` a su lado).

## 2. Conexión
La pide el script por consola (la clave no se muestra al escribir). Para no escribirla cada vez,
se puede definir en la sesión de consola:

PowerShell:
```
$env:ORA_HOST="172.18.0.156"; $env:ORA_SID="ORCL"; $env:ORA_USER="SISSUBSIDIO"
```
CMD:
```
set ORA_HOST=172.18.0.156
set ORA_SID=ORCL
set ORA_USER=SISSUBSIDIO
```
(`ORA_PWD` también puede definirse, pero es preferible que el script la pida.)

## 3. Uso
Desde la carpeta `REPOSICION_GPS_24OCT_14NOV`:

**Paso 1 — solo validar (no inserta nada):**
```
python carga_transmisiones.py "D:\ruta\20612389862_REPOSICION_GPS_20261024_20261114.csv"
```

**Paso 2 — cargar:**
```
python carga_transmisiones.py "D:\ruta\20612389862_REPOSICION_GPS_20261024_20261114.csv" --ejecutar
```
Antes de insertar muestra cuántas filas va a cargar y en qué base, y pide escribir `SI`.

## 4. Qué hace
1. Toma el RUC del nombre del archivo y el padrón `PADRON_POR_EMPRESA/PADRON_<RUC>.xlsx`
   (otro padrón: `--padron <ruta>`).
2. Valida cabecera, RUC, placa del padrón, IMEI de la placa, fechas (24/10–14/11/2026), coordenadas y duplicados.
3. Avisa si las tramas tienen patrón de remuestreo (60 s exactos / segundos :00).
4. Omite las tramas que ya existen en la tabla (misma placa + FECHA_HORA_TRACK): se puede re-ejecutar sin duplicar.
5. Inserta en una sola transacción (si falla, no queda nada a medias) con `ORIGEN='WebSocket 5.0'`
   y `FECHA_REGISTRO=SYSTIMESTAMP`, y al final muestra tramas/días/viajes por placa leídos de la base.

## 5. Notas
- Archivos grandes (3 millones de filas) necesitan ~2–3 GB de RAM y varios minutos.
- Error `DPY-3015 password verifier`: esa base usa claves antiguas; requiere Oracle Instant Client
  (modo thick). PROD conecta sin él.
- Las tramas cargadas así **no suman km** en `_recalc` mientras siga la regla DELAY_REGISTRO (20 min).
- Para revisar lo cargado:
  ```sql
  SELECT PLACA, COUNT(*) FROM SICM_VEHICULO_TRANSMISIONES_MUESTRA
   WHERE ORIGEN = 'WebSocket 5.0' GROUP BY PLACA ORDER BY PLACA;
  ```
