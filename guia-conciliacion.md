# Guía de Conciliación con Proveedores GPS

> Herramientas y consultas para **defender la data recibida** y **evidenciar fallas de los
> proveedores GPS**. Basado en las tablas de control de recepción. Reemplazar `:fecha`
> (formato `DATE '07-06-2026'`)  dia-mes-anio  y `:ruc` según el caso.

---

## 1. Qué prueba cada tabla

| Tabla | Qué responde | Uso en conciliación |
|---|---|---|
| `SICM_HEARTBEAT` | El sistema estuvo **activo** (latido cada 5 min) | Rebatir "tu sistema estaba caído" |
| `SICM_BITACORA_CONEXION` | Quién **se conectó** y si su **token** era válido | Probar si el proveedor se conectó / con credencial mala |
| `SICM_RECEPCION_RESUMEN` | Qué **tramas llegaron** y **cómo terminaron** (aceptada / motivo de rechazo) por proveedor/IMEI/placa/ruta/día | Núcleo: "te recibimos N, M rechazadas por X" |
| `SICM_VEHICULO_TRANSMISIONES` | Tramas **aceptadas y almacenadas** (lat/lon/fecha) | Evidencia positiva de lo que sí entró |
| `SICM_VEHICULO_MONITOREO` | Catálogo de **IMEI→PLACA autorizados** (`ID_ESTADO=1`) | Comparar lo enviado vs lo registrado |

## 2. Catálogo de códigos de resultado (`CODIGO_RESULTADO`)

| Código | Significado | ¿De quién es la falla? |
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
| 16 | ts anterior al inicio de viaje | Proveedor (reloj/tsinitialtrip) |
| 17 | ts difiere >1h de la hora real | Proveedor (reloj desincronizado) |
| **18** | **IMEI no registrado/activo** | Proveedor (dispositivo no dado de alta) |
| **19** | **Placa no coincide con el IMEI** | Proveedor (placa mal configurada) |

---

## 3. DEFENDER LA DATA

### 3.1 ¿El sistema estuvo activo ese día?
```sql
SELECT COUNT(*) LATIDOS,
       TO_CHAR(MIN(FECHA_HORA),'HH24:MI') PRIMER,
       TO_CHAR(MAX(FECHA_HORA),'HH24:MI') ULTIMO,
       MAX(CLIENTES_CONECTADOS) MAX_CLIENTES,
       SUM(TRAMAS_INTERVALO) TRAMAS_DIA
FROM SICM_HEARTBEAT
WHERE TRUNC(FECHA_HORA) = :fecha;
-- ~288 latidos = día completo (cada 5 min). Pocos latidos o huecos = revisar 3.2
```

### 3.2 Detectar huecos de actividad (caídas)
```sql
SELECT TO_CHAR(FECHA_HORA,'HH24:MI:SS') DESDE,
       TO_CHAR(LEAD(FECHA_HORA) OVER (ORDER BY FECHA_HORA),'HH24:MI:SS') HASTA,
       ROUND((LEAD(FECHA_HORA) OVER (ORDER BY FECHA_HORA) - FECHA_HORA)*24*60,1) MIN_SIN_LATIDO
FROM SICM_HEARTBEAT
WHERE TRUNC(FECHA_HORA) = :fecha
ORDER BY FECHA_HORA;
-- MIN_SIN_LATIDO > ~6 indica una posible interrupción en ese tramo.
```

### 3.3 Qué recibimos de un proveedor ese día (resumen)
```sql
SELECT SUM(CANTIDAD) RECIBIDAS,
       SUM(CASE WHEN CODIGO_RESULTADO=0 THEN CANTIDAD ELSE 0 END) ACEPTADAS,
       SUM(CASE WHEN CODIGO_RESULTADO<>0 THEN CANTIDAD ELSE 0 END) RECHAZADAS,
       ROUND(SUM(CASE WHEN CODIGO_RESULTADO=0 THEN CANTIDAD ELSE 0 END)/NULLIF(SUM(CANTIDAD),0)*100,1) PCT_OK
FROM SICM_RECEPCION_RESUMEN
WHERE FECHA = :fecha AND RUC_PROVEEDOR = :ruc;
```

### 3.4 Evidencia positiva: tramas aceptadas y almacenadas
```sql
SELECT COUNT(*) TRAMAS_ALMACENADAS, COUNT(DISTINCT IMEI_GPS) IMEIS, COUNT(DISTINCT PLACA) PLACAS
FROM SICM_VEHICULO_TRANSMISIONES
WHERE FECHA_HORA_TRACK >= :fecha AND FECHA_HORA_TRACK < :fecha + 1;
-- Lo que SÍ entró (prueba irrefutable de recepción).
```

---

## 4. EVIDENCIAR FALLAS DEL PROVEEDOR

### 4.1 Tablero maestro: calidad por proveedor (el día)
```sql
SELECT RUC_PROVEEDOR,
       MAX(OPERADOR) OPERADOR,
       SUM(CANTIDAD) RECIBIDAS,
       SUM(CASE WHEN CODIGO_RESULTADO=0  THEN CANTIDAD ELSE 0 END) ACEPTADAS,
       SUM(CASE WHEN CODIGO_RESULTADO=18 THEN CANTIDAD ELSE 0 END) IMEI_NO_REG,
       SUM(CASE WHEN CODIGO_RESULTADO=19 THEN CANTIDAD ELSE 0 END) PLACA_NO_COINCIDE,
       SUM(CASE WHEN CODIGO_RESULTADO IN (2,16,17) THEN CANTIDAD ELSE 0 END) TIMESTAMP_MAL,
       SUM(CASE WHEN CODIGO_RESULTADO IN (1,6,7,8,9,11,12,13,15) THEN CANTIDAD ELSE 0 END) FORMATO_MAL,
       ROUND(SUM(CASE WHEN CODIGO_RESULTADO=0 THEN CANTIDAD ELSE 0 END)/NULLIF(SUM(CANTIDAD),0)*100,1) PCT_OK
FROM SICM_RECEPCION_RESUMEN
WHERE FECHA = :fecha
GROUP BY RUC_PROVEEDOR
ORDER BY (SUM(CANTIDAD)-SUM(CASE WHEN CODIGO_RESULTADO=0 THEN CANTIDAD ELSE 0 END)) DESC;
-- Ranking de los que más basura mandan. PCT_OK bajo = proveedor problemático.
```

### 4.2 Desglose de rechazos por motivo (un proveedor)
```sql
SELECT CODIGO_RESULTADO, SUM(CANTIDAD) TRAMAS, COUNT(DISTINCT IMEI) IMEIS
FROM SICM_RECEPCION_RESUMEN
WHERE FECHA = :fecha AND RUC_PROVEEDOR = :ruc AND CODIGO_RESULTADO <> 0
GROUP BY CODIGO_RESULTADO ORDER BY TRAMAS DESC;
```

### 4.3 IMEI NO REGISTRADOS (cód 18) — dispositivos no dados de alta
```sql
SELECT RUC_PROVEEDOR, IMEI, PLACA_RECIBIDA, RUTA, SUM(CANTIDAD) TRAMAS,
       TO_CHAR(MIN(PRIMERA_HORA),'HH24:MI') DESDE, TO_CHAR(MAX(ULTIMA_HORA),'HH24:MI') HASTA
FROM SICM_RECEPCION_RESUMEN
WHERE FECHA = :fecha AND CODIGO_RESULTADO = 18
GROUP BY RUC_PROVEEDOR, IMEI, PLACA_RECIBIDA, RUTA
ORDER BY TRAMAS DESC;
-- "Tu IMEI X envió N tramas pero no está registrado/activo en el sistema."
```

### 4.4 PLACA NO COINCIDE (cód 19) — placa enviada vs registrada
```sql
SELECT r.RUC_PROVEEDOR, r.IMEI,
       r.PLACA_RECIBIDA  PLACA_ENVIADA,
       v.PLACA           PLACA_REGISTRADA,
       SUM(r.CANTIDAD)   TRAMAS
FROM SICM_RECEPCION_RESUMEN r
LEFT JOIN SISSUBSIDIO.SICM_VEHICULO_MONITOREO v ON v.IMEI = r.IMEI AND v.ID_ESTADO = 1
WHERE r.FECHA = :fecha AND r.CODIGO_RESULTADO = 19
GROUP BY r.RUC_PROVEEDOR, r.IMEI, r.PLACA_RECIBIDA, v.PLACA
ORDER BY TRAMAS DESC;
-- "Tu IMEI X mandó la placa ABC123 pero está registrado con XYZ789."
```

### 4.5 RELOJ DESINCRONIZADO (cód 16/17/2) — timestamps mal
```sql
SELECT RUC_PROVEEDOR, IMEI, PLACA_RECIBIDA, CODIGO_RESULTADO, SUM(CANTIDAD) TRAMAS
FROM SICM_RECEPCION_RESUMEN
WHERE FECHA = :fecha AND CODIGO_RESULTADO IN (2,16,17)
GROUP BY RUC_PROVEEDOR, IMEI, PLACA_RECIBIDA, CODIGO_RESULTADO
ORDER BY TRAMAS DESC;
-- "Tu dispositivo envía la hora desfasada (reloj GPS mal configurado)."
```

### 4.6 CONEXIONES CON TOKEN INVÁLIDO (por IP, porque sin token no hay RUC)
```sql
SELECT IP, MOTIVO_RECHAZO, COUNT(*) INTENTOS,
       TO_CHAR(MIN(FECHA_HORA_CONEXION),'HH24:MI') DESDE,
       TO_CHAR(MAX(FECHA_HORA_CONEXION),'HH24:MI') HASTA
FROM SICM_BITACORA_CONEXION
WHERE TRUNC(FECHA_HORA_CONEXION) = :fecha AND TOKEN_VALIDO = 0
GROUP BY IP, MOTIVO_RECHAZO ORDER BY INTENTOS DESC;
-- "Tu cliente intentó conectarse N veces con token inválido desde la IP X."
```

### 4.7 ¿El proveedor realmente se conectó (autenticado)?
```sql
SELECT RUC, MAX(OPERADOR) OPERADOR, COUNT(*) CONEXIONES_VALIDAS,
       SUM(TRAMAS_RECIBIDAS) TRAMAS, TO_CHAR(MIN(FECHA_HORA_CONEXION),'HH24:MI') PRIMERA,
       TO_CHAR(MAX(FECHA_HORA_CONEXION),'HH24:MI') ULTIMA
FROM SICM_BITACORA_CONEXION
WHERE TRUNC(FECHA_HORA_CONEXION) = :fecha AND TOKEN_VALIDO = 1 AND RUC = :ruc
GROUP BY RUC;
-- 0 filas + 0 en SICM_RECEPCION_RESUMEN = el proveedor NO llegó autenticado ese día.
```

### 4.8 Reconexiones excesivas (cliente inestable)
```sql
SELECT RUC, COUNT(*) CONEXIONES
FROM SICM_BITACORA_CONEXION
WHERE TRUNC(FECHA_HORA_CONEXION) = :fecha AND TOKEN_VALIDO = 1
GROUP BY RUC HAVING COUNT(*) > 100 ORDER BY CONEXIONES DESC;
-- Muchas reconexiones = cliente del proveedor mal implementado.
```

---

## 5. Evidencia complementaria: `tsinitialtrip` inestable (KM comercial)
Algunos proveedores envían un `tsinitialtrip` que cambia casi por trama (rompe el cálculo de
viajes). Esa evidencia vive en las tablas de KM / la vista `V_KM_PLACAS_TS_INESTABLE`
(ver `contexto-recalculo.md`). Útil para mostrar que el dispositivo no marca bien el inicio de viaje.

---

## 6. Ficha de conciliación (orden recomendado)
Para atender un reclamo *"ese día sí te envié"* del proveedor con RUC `:ruc`, día `:fecha`:
1. **3.1 / 3.2** → demostrar que el sistema estuvo activo (sin huecos).
2. **4.7** → ¿se conectó autenticado? Si no, **4.6** (¿intentó con token malo?).
3. **3.3** → cuánto recibimos de él y cuánto se aceptó.
4. **4.2** → si rechazamos, por qué motivos.
5. **4.3 / 4.4 / 4.5** → el detalle de la falla (IMEI no registrado, placa equivocada, reloj).
6. **3.4** → lo que sí entró (evidencia positiva).

Con eso se responde con datos: *"el día D el sistema estuvo arriba 24h; te conectaste a las HH;
recibimos N tramas de tus IMEIs; M se rechazaron porque tu IMEI no estaba registrado / mandaste
placa equivocada / tu reloj estaba desfasado."*

---

## 7. FICHA POR PROVEEDOR (para usar directo en la reunión)
Reemplazar `:ruc` y `:fecha` (`DATE 'YYYY-MM-DD'`). Ejecutar en orden:

```sql
-- A) Resumen del proveedor
SELECT SUM(CANTIDAD) RECIBIDAS,
       SUM(CASE WHEN CODIGO_RESULTADO=0 THEN CANTIDAD ELSE 0 END) ACEPTADAS,
       SUM(CASE WHEN CODIGO_RESULTADO<>0 THEN CANTIDAD ELSE 0 END) RECHAZADAS,
       ROUND(SUM(CASE WHEN CODIGO_RESULTADO=0 THEN CANTIDAD ELSE 0 END)/NULLIF(SUM(CANTIDAD),0)*100,1) PCT_OK,
       COUNT(DISTINCT IMEI) IMEIS
FROM SICM_RECEPCION_RESUMEN WHERE FECHA = :fecha AND RUC_PROVEEDOR = :ruc;

-- B) Motivos de rechazo
SELECT CODIGO_RESULTADO, SUM(CANTIDAD) TRAMAS, COUNT(DISTINCT IMEI) IMEIS
FROM SICM_RECEPCION_RESUMEN WHERE FECHA = :fecha AND RUC_PROVEEDOR = :ruc AND CODIGO_RESULTADO <> 0
GROUP BY CODIGO_RESULTADO ORDER BY TRAMAS DESC;

-- C) Detalle por IMEI (cuáles equipos fallan y cuáles no)
SELECT IMEI, PLACA_RECIBIDA, SUM(CANTIDAD) RECIB,
       SUM(CASE WHEN CODIGO_RESULTADO=0 THEN CANTIDAD ELSE 0 END) ACEPTADAS,
       SUM(CASE WHEN CODIGO_RESULTADO<>0 THEN CANTIDAD ELSE 0 END) RECHAZADAS
FROM SICM_RECEPCION_RESUMEN WHERE FECHA = :fecha AND RUC_PROVEEDOR = :ruc
GROUP BY IMEI, PLACA_RECIBIDA ORDER BY RECHAZADAS DESC;

-- D) Placa enviada vs registrada (solo cód 19)
SELECT r.IMEI, r.PLACA_RECIBIDA ENVIADA, v.PLACA REGISTRADA, SUM(r.CANTIDAD) TRAMAS
FROM SICM_RECEPCION_RESUMEN r
LEFT JOIN SISSUBSIDIO.SICM_VEHICULO_MONITOREO v ON v.IMEI = r.IMEI AND v.ID_ESTADO = 1
WHERE r.FECHA = :fecha AND r.RUC_PROVEEDOR = :ruc AND r.CODIGO_RESULTADO = 19
GROUP BY r.IMEI, r.PLACA_RECIBIDA, v.PLACA ORDER BY TRAMAS DESC;

-- E) ¿Se conectó y autenticó?
SELECT COUNT(*) CONEXIONES, SUM(TOKEN_VALIDO) VALIDAS, SUM(TRAMAS_RECIBIDAS) TRAMAS,
       TO_CHAR(MIN(FECHA_HORA_CONEXION),'HH24:MI') PRIMERA, TO_CHAR(MAX(FECHA_HORA_CONEXION),'HH24:MI') ULTIMA
FROM SICM_BITACORA_CONEXION WHERE TRUNC(FECHA_HORA_CONEXION) = :fecha AND RUC = :ruc AND TOKEN_VALIDO = 1;

-- F) ¿El sistema estuvo activo ese día?
SELECT COUNT(*) LATIDOS, TO_CHAR(MIN(FECHA_HORA),'HH24:MI') PRIMER, TO_CHAR(MAX(FECHA_HORA),'HH24:MI') ULTIMO
FROM SICM_HEARTBEAT WHERE TRUNC(FECHA_HORA) = :fecha;
```
