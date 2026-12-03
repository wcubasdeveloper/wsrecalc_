# Bitácora de Transmisiones / Trazabilidad de Conciliación — Objetos de Base de Datos

> Todo lo relacionado a la **base de datos** de la trazabilidad para conciliación con
> proveedores GPS: tablas de control, índices, particionamiento, purga y job.
> Script idempotente y reproducible (DEV `ORCLATU` / PROD `ORCL`, usuario `SISSUBSIDIO`).
> Última actualización: 2026-06-07.

---

## 1. Resumen de objetos

| Objeto | Tipo | Propósito | Retención |
|---|---|---|---|
| `SICM_RECEPCION_RESUMEN` | Tabla | Conteo agregado por día/proveedor/imei/placa/ruta/código de **toda trama recibida** (aceptada o rechazada) | Permanente |
| `SICM_BITACORA_CONEXION` | Tabla (particionada por día) | Una fila por **conexión WebSocket** (token válido/inválido, desconexión, nº tramas) | **90 días** (purga automática) |
| `SICM_HEARTBEAT` | Tabla | Latido de actividad del sistema (cada 5 min) | Permanente |
| `SP_PURGA_BITACORA_CONEXION` | Procedimiento | Elimina particiones de conexión con > N días | — |
| `JOB_PURGA_BITACORA_CONEXION` | Job (DBMS_SCHEDULER) | Ejecuta la purga diariamente 04:00 | — |

Estado actual: **creados en DEV y en PROD** (vacíos, listos para que la app los llene).

---

## 2. Catálogo de `CODIGO_RESULTADO` (en `SICM_RECEPCION_RESUMEN`)

| Código | Significado | Falla de |
|---|---|---|
| 0 | Aceptada | — |
| 1 | Formato/JSON inválido | Proveedor |
| 2 | Timestamp inválido | Proveedor |
| 3 | Token no corresponde / ruta no en token | Proveedor |
| 6 | IMEI inválido (formato) | Proveedor |
| 7 | Placa inválida (formato) | Proveedor |
| 8 | Coordenadas inválidas | Proveedor |
| 9 | Velocidad inválida | Proveedor |
| 11 | Identificador inválido | Proveedor |
| 12 | Ruta inválida | Proveedor |
| 13 | Sentido inválido | Proveedor |
| 15 | Mensaje > 10KB | Proveedor |
| 16 | ts anterior al inicio de viaje | Proveedor |
| 17 | ts difiere > 1h de la hora real | Proveedor |
| 18 | IMEI no registrado/activo | Proveedor |
| 19 | Placa no coincide con el IMEI | Proveedor |

---

## 3. DDL — Tablas de control

### 3.1 `SICM_RECEPCION_RESUMEN`
```sql
CREATE TABLE SICM_RECEPCION_RESUMEN (
  FECHA            DATE          NOT NULL,                 -- día (TRUNC)
  RUC_PROVEEDOR    VARCHAR2(20)  DEFAULT '-' NOT NULL,     -- proveedor GPS (del token)
  OPERADOR         VARCHAR2(150),                          -- nombre operador (informativo)
  IMEI             VARCHAR2(50)  DEFAULT '-' NOT NULL,
  PLACA_RECIBIDA   VARCHAR2(20)  DEFAULT '-' NOT NULL,     -- placa que envió el dispositivo
  RUTA             VARCHAR2(50)  DEFAULT '-' NOT NULL,
  CODIGO_RESULTADO NUMBER(4)     NOT NULL,                 -- 0=aceptada; resto = ver catálogo
  CANTIDAD         NUMBER(12)    DEFAULT 0 NOT NULL,        -- conteo de tramas
  PRIMERA_HORA     TIMESTAMP,
  ULTIMA_HORA      TIMESTAMP,
  CONSTRAINT PK_RECEPCION_RESUMEN PRIMARY KEY
    (FECHA, RUC_PROVEEDOR, IMEI, PLACA_RECIBIDA, RUTA, CODIGO_RESULTADO)
);

CREATE INDEX IDX_RECEP_RUC_FECHA ON SICM_RECEPCION_RESUMEN (RUC_PROVEEDOR, FECHA);
```
> La app actualiza esta tabla con **MERGE (suma)** cada ~60 s (no por trama). Los `'-'` representan
> valores ausentes (para permitir la PK con columnas no nulas).

### 3.2 `SICM_BITACORA_CONEXION` (particionada por día)
```sql
CREATE TABLE SICM_BITACORA_CONEXION (
  CLIENT_ID              VARCHAR2(50)  NOT NULL,           -- GUID por conexión (clave de correlación)
  FECHA_HORA_CONEXION    TIMESTAMP     NOT NULL,           -- clave de particionamiento
  IP                     VARCHAR2(50),
  RUC                    VARCHAR2(20),                     -- null si token inválido
  OPERADOR               VARCHAR2(150),
  TOKEN_VALIDO           NUMBER(1),                        -- 1=válido, 0=inválido
  MOTIVO_RECHAZO         VARCHAR2(200),                    -- p.ej. 'JWT inválido', 'Token inactivo/no encontrado'
  RUTAS_TOKEN            VARCHAR2(1000),
  FECHA_HORA_DESCONEXION TIMESTAMP,                        -- se actualiza al desconectar
  TRAMAS_RECIBIDAS       NUMBER(12)                        -- tramas de esa conexión
)
PARTITION BY RANGE (FECHA_HORA_CONEXION)
INTERVAL (NUMTODSINTERVAL(1,'DAY'))
( PARTITION P_INI VALUES LESS THAN (TIMESTAMP '2026-06-01 00:00:00') );

ALTER TABLE SICM_BITACORA_CONEXION
  ADD CONSTRAINT PK_BITACORA_CONEXION PRIMARY KEY (CLIENT_ID);          -- índice GLOBAL

CREATE INDEX IDX_CONEX_RUC_FECHA ON SICM_BITACORA_CONEXION (RUC, FECHA_HORA_CONEXION) LOCAL;
```
> Particionada por día (INTERVAL) → crea particiones automáticamente, consultas por fecha rápidas,
> y purga por `DROP PARTITION` instantánea. La app: INSERT al conectar + UPDATE al desconectar,
> **en lotes cada ~5 s** (no por evento).

### 3.3 `SICM_HEARTBEAT`
```sql
CREATE TABLE SICM_HEARTBEAT (
  FECHA_HORA          TIMESTAMP NOT NULL,
  CLIENTES_CONECTADOS NUMBER(8),
  TRAMAS_INTERVALO    NUMBER(12),
  CONSTRAINT PK_HEARTBEAT PRIMARY KEY (FECHA_HORA)
);
```
> La app inserta una fila cada 5 min (clientes conectados + tramas del intervalo).

---

## 4. Purga automática (solo `SICM_BITACORA_CONEXION`)

### 4.1 Procedimiento
```sql
CREATE OR REPLACE PROCEDURE SP_PURGA_BITACORA_CONEXION(p_dias IN NUMBER DEFAULT 90) AS
  v_hv_str VARCHAR2(4000);
  v_hv     TIMESTAMP;
BEGIN
  FOR p IN (SELECT partition_name, high_value
            FROM user_tab_partitions
            WHERE table_name = 'SICM_BITACORA_CONEXION'
            ORDER BY partition_position) LOOP
    v_hv_str := p.high_value;
    BEGIN
      EXECUTE IMMEDIATE 'SELECT CAST(' || v_hv_str || ' AS TIMESTAMP) FROM dual' INTO v_hv;
    EXCEPTION WHEN OTHERS THEN v_hv := NULL;
    END;
    IF v_hv IS NOT NULL AND v_hv <= SYSTIMESTAMP - NUMTODSINTERVAL(p_dias, 'DAY') THEN
      EXECUTE IMMEDIATE 'ALTER TABLE SICM_BITACORA_CONEXION DROP PARTITION '
                        || p.partition_name || ' UPDATE GLOBAL INDEXES';
    END IF;
  END LOOP;
END;
/
```

### 4.2 Job diario (04:00)
```sql
BEGIN
  BEGIN DBMS_SCHEDULER.DROP_JOB('JOB_PURGA_BITACORA_CONEXION', TRUE); EXCEPTION WHEN OTHERS THEN NULL; END;
  DBMS_SCHEDULER.CREATE_JOB(
    job_name        => 'JOB_PURGA_BITACORA_CONEXION',
    job_type        => 'PLSQL_BLOCK',
    job_action      => 'BEGIN SP_PURGA_BITACORA_CONEXION(90); END;',
    start_date      => TRUNC(SYSTIMESTAMP) + 1 + 4/24,
    repeat_interval => 'FREQ=DAILY;BYHOUR=4;BYMINUTE=0;BYSECOND=0',
    enabled         => TRUE,
    comments        => 'Purga particiones mayores a 90 dias de SICM_BITACORA_CONEXION'
  );
END;
/
```
> Retención = **90 días** (parámetro). Para cambiarla, ajustar `SP_PURGA_BITACORA_CONEXION(N)` en
> el `job_action`. Ejecución manual: `BEGIN SP_PURGA_BITACORA_CONEXION(90); END;`

---

## 5. Cómo escribe la aplicación (resumen, sin golpear la BD por trama)

| Tabla | Cadencia de escritura | Mecanismo |
|---|---|---|
| `SICM_RECEPCION_RESUMEN` | 1 vez/min | Contadores en memoria → MERGE por lote (`RecepcionLedger` + `RecepcionFlushWorker`) |
| `SICM_BITACORA_CONEXION` | 1 lote/~5 s | Cola → INSERT/UPDATE múltiple array binding (`ConexionLogService`) |
| `SICM_HEARTBEAT` | 1 vez/5 min | `HeartbeatWorker` |

Ninguna escribe por trama/por evento → carga mínima y acotada.

---

## 6. Consultas de verificación

```sql
-- Objetos existen y válidos
SELECT object_name, object_type, status FROM user_objects
WHERE object_name IN ('SICM_RECEPCION_RESUMEN','SICM_BITACORA_CONEXION','SICM_HEARTBEAT',
                      'SP_PURGA_BITACORA_CONEXION') ORDER BY object_type;

-- Particionamiento de la bitácora
SELECT partitioning_type, interval FROM user_part_tables WHERE table_name='SICM_BITACORA_CONEXION';
SELECT partition_name, high_value FROM user_tab_partitions
WHERE table_name='SICM_BITACORA_CONEXION' ORDER BY partition_position;

-- Job de purga programado
SELECT job_name, enabled, repeat_interval, next_run_date
FROM user_scheduler_jobs WHERE job_name='JOB_PURGA_BITACORA_CONEXION';

-- Conteos rápidos
SELECT 'RECEPCION_RESUMEN' T, COUNT(*) N FROM SICM_RECEPCION_RESUMEN
UNION ALL SELECT 'BITACORA_CONEXION', COUNT(*) FROM SICM_BITACORA_CONEXION
UNION ALL SELECT 'HEARTBEAT', COUNT(*) FROM SICM_HEARTBEAT;
```

> Las **consultas de conciliación** (defender data / evidenciar proveedores) están en
> `guia-conciliacion.md`.

---

## 7. Estado de despliegue

| Ambiente | Conexión | Objetos | Notas |
|---|---|---|---|
| Desarrollo | `SISSUBSIDIO@10.100.104.87/ORCLATU` | Creados | `SICM_BITACORA_CONEXION` recreada particionada |
| **Producción** | `SISSUBSIDIO@172.18.0.156/ORCL` | **Creados** (2026-06-07) | Creada particionada de origen; tablas vacías esperando el pase de la app |

Pendiente: **desplegar la app** con los hooks de trazabilidad (proyecto `gps-ws-clean-architecture-full`)
para que las tablas comiencen a poblarse. Verificar que `appsettings` de producción apunte a `ORCL`.
