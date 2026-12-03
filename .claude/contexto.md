# Contexto del Proyecto — GpsWs (WebSocket de Tracking GPS)

> Documento de contexto generado para preservar el entendimiento del proyecto entre sesiones.
> Última actualización: 2026-06-04

## 1. Qué es

**GpsWs** es un servicio backend en **.NET 8 (C#)** que recibe tramas de posición GPS de buses
de transporte público (Lima y Callao, Perú) a través de **WebSockets**, las valida, las persiste
y ejecuta sobre ellas una serie de procesos de negocio en tiempo real (validación de ruta,
despacho automático, headway/intervalos, km comerciales, paradas no autorizadas, alertas operacionales).

Está organizado siguiendo **Clean Architecture** con 4 proyectos.

## 2. Arquitectura (solución `GpsWs.sln`)

```
src/
├── Domain/                    → Entidades, enums, value objects, utils. SIN dependencias externas.
├── Application/               → Casos de uso + interfaces (Abstractions/). Depende solo de Domain.
├── Infrastructure/            → Implementaciones concretas: Oracle, Postgres, Redis, Workers. Depende de Application/Domain.
└── Presentation.WebSocket/    → Host ASP.NET Core (Program.cs), endpoint /ws, parsers, managers. Punto de entrada.
```

**Regla de dependencias:** Presentation → Infrastructure → Application → Domain.
Las interfaces (`I*Repository`, `I*Cache`, `I*Service`) viven en `Application/Abstractions`;
sus implementaciones en `Infrastructure`. El cableado (DI) está todo en `Program.cs`.

### Almacenes de datos
- **Oracle** (`Infrastructure/Oracle/`): persistencia principal — tracks, tokens, viajes, bitácora, alertas, headway, km comercial. Usa `Oracle.ManagedDataAccess`.
- **PostgreSQL** (`Infrastructure/Postgres/`): geometría de rutas, checkpoints, validación de ruta, red vial.
- **Redis** (`Infrastructure/Redis/`): caché de sesión/última trama por IMEI, estado de despacho, headway, km comercial, paradas autorizadas, bitácora.

## 3. Flujo principal de una trama (pipeline)

1. **Conexión WebSocket** en `/ws?token=...` (`Program.cs`).
2. **Validación del token**:
   - `IJwtValidationService` valida el JWT (estructura/firma).
   - `ValidateTokenUseCase` valida contra Oracle (token activo, operador, RUC, rutas asociadas).
   - Timeout de 30s; maneja errores de Oracle y timeouts.
3. **Recepción de mensajes** (loop): soporta **trama individual (objeto JSON)** y **lote (array JSON)**.
   Acumula fragmentos de frames hasta `EndOfMessage`. Timeout de recepción 5 min.
4. **Parseo y validación estricta** (`TrackParser.TryParse`):
   - Tamaño máx 10KB, campos extra rechazados (`Disallow`).
   - Sanitiza/valida: IMEI (alfanum 4-20), placa (alfanum ≤6 sin guiones), lat/long, velocidad (0-999.99),
     timestamps (ts, tsinitialtrip; rango años 2000-2100; ts≥tsinitialtrip; ±1h respecto a hora actual),
     identifier, route_id, direction_id (0=ida/1=vuelta), driver_id.
   - **Verifica que la ruta de la trama exista en las rutas del token** (si no → `InvalidToken`).
5. **Caso de uso `IngestTrackUseCase.IngestAsync`**:
   - Re-valida lat/long/velocidad.
   - Valida formato de **placa peruana** (varios formatos: ABC123, ABC1234, A1B234, diplomáticas CD, oficiales OF).
   - Valida que el punto esté **dentro del polígono de Lima-Callao** (ray casting).
   - Marca `isTramaDesfasada` si el intervalo respecto a la última trama supera `MinTrackIntervalSeconds`.
   - Separa `Operador` (`proveedorGPS|RUC`), arma `trackFinal` con placa limpia.
   - Guarda última trama en Redis (`ISessionCache.UpsertLastAsync`) y escribe en el **Channel<Track>**.
6. **`TrackBufferService`** (BackgroundService) consume el Channel:
   - Acumula en batch (`MaxBatchSize`, default 1000) o por intervalo (`MaxFlushInterval`, default 4 min).
   - `PrevalidarYBulkInsertAsync` inserta en Oracle en bloque y devuelve las tramas válidas.
   - Las tramas válidas con ruta se reenvían al **Channel<RouteValidationRequest>** para validación de ruta.
7. **Respuesta al cliente**: JSON con código de resultado (`TrackErrorCode`) por trama, o resumen del lote.

### Channels (colas en memoria, `System.Threading.Channels`)
- `Channel<Track>` — bounded 100.000, `FullMode=Wait` (backpressure).
- `Channel<RouteValidationRequest>` — bounded 50.000, `DropOldest`.
- `Channel<HeadwayResult>` — bounded 10.000, `DropOldest`, single reader.

## 4. Procesos de negocio (Background Workers en `Infrastructure/Background/`)

| Worker | Función |
|---|---|
| `TrackBufferService` | Bulk insert de tracks en Oracle por lotes + reenvío a validación de ruta. |
| `TrackBufferMonitor` | Estado/métricas del buffer (expuesto en `/obtenerStatusWebSocket`). |
| `RouteValidationWorker` | Consume `RouteValidationRequest`, valida si el bus está fuera de ruta / desvío (Postgres red vial). |
| `HeadwayAlertWorker` | Calcula intervalos entre buses (headway) y genera alertas. |
| `ViajeTimeoutWorker` | Cierra viajes por inactividad/timeout. |
| `KmComercialTimeoutWorker` | Cierra/cierra cálculo de km comerciales por timeout. |
| `RutaGeometriaRefreshWorker` | Refresca en caché la geometría de rutas desde Postgres. |
| `TramaLogService` | Logging asíncrono de tramas (aceptadas/rechazadas) a archivo. |

### Servicios de dominio destacados
- **Despacho automático** (`DespachoAutomaticoService`, `RedisDespachoCache`, `PostgresCheckpointRepository`): detecta paso por checkpoints e inicia/gestiona viajes.
- **Km comerciales** (`KmComercialService`, `KmComercialCalculator`): acumula distancia recorrida sobre la geometría de la ruta.
- **Parada no autorizada** (`ParadaNoAutorizadaService`, `RedisStopStateCache`, `OracleAuthorizedStopRepository`): detecta concentración/parada de vehículos fuera de paraderos autorizados.
- **Headway** (`HeadwayService`, `RedisHeadwayCache`): intervalos entre vehículos de una misma ruta.

## 5. Endpoints HTTP (además de `/ws`)
- `GET /health` — health check.
- `GET /obtenerStatusWebSocket` — estado del buffer, clientes conectados, config de validación, estado de logs.
- `POST /habilitarLogs` / `POST /deshabilitarLogs` — activa/desactiva logging de tramas en runtime (`LogControlService`).
- `POST /proxy-monitoreo` — proxy hacia API externa de monitoreo (`http://10.100.104.207/APIMonitoreo/...`).
- `/logs` — navegación y descarga de archivos de log (DirectoryBrowser + StaticFiles), si existe la ruta.

## 6. Configuración (Options pattern, secciones de appsettings)
`Redis`, `Oracle`, `Postgres`, `Batch`, `LoggingOptions`, `RouteValidation`, `DebugOptions`,
`DespachoOptions`, `ParaderoNoAutorizado`, `SSL`, `Validation`, `MongoDb`.

- **SSL** configurable en Kestrel: cert desde archivo (.pfx) en producción o cert de desarrollo. Si está deshabilitado → solo HTTP.
- **DebugOptions.enable**: activa logging detallado del flujo de validación.
- Lee `appsettings.json` + `appsettings.{Environment}.json` + variables de entorno.

## 7. Despliegue
- **Docker**: `docker-compose.yml` levanta `dotnet-app` (puerto 8001) + `redis` (7.2-alpine, appendonly).
  Oracle es externo (configurado por variables de entorno `ORACLE_HOST/PORT/SID/USER/PASSWORD`).
  Volumen de logs: `/opt/ws-gps/logs`.
- Hay un `docker/docker-compose.yml` adicional.

## 8. Códigos de error (`Domain/Enums/TrackErrorCode.cs`)
0=Success, 1=InvalidFormat, 2=InvalidTimestamp, 3=InvalidToken, 4=TrackRejected,
5=IdentifierNull, 6=InvalidImei, 7=InvalidLicensePlate, 8=InvalidCoordinates, 9=InvalidSpeed,
10=InvalidOperator, 11=InvalidIdentifier, 12=InvalidRouteId, 13=InvalidDirectionId,
14=InvalidDriverId, 15=MessageTooLarge, 16=TimestampBeforeTrip, 17=TimestampOutOfRange.
Cada uno tiene descripción en español (`GetDescription`) y código de 2 dígitos (`GetCode`).

**Tipos de alerta** (`TipoAlerta`): Exceso_Velocidad, Parada_No_Autorizada, Desvio_Ruta, Fuera_Ruta, Sin_Señal.
**Estados de alerta** (`EstadoAlerta`): Pendiente, Revisada, Atendida, Descartada.

## 9. Notas / observaciones técnicas
- Lifetimes DI mezclados: `IngestTrackUseCase` es **Singleton** (consume Channel directamente), repos Oracle como Singleton o Scoped según uso.
- El `README.md` está prácticamente vacío (solo título). Este documento es la referencia principal.
- Polígono Lima-Callao está hardcodeado en `IngestTrackUseCase.IsInLimaCallaoAreaPrecise`.
- El proyecto **no es un repositorio git** (no hay `.git`).
- Hay código comentado abundante (versiones previas de validación, registros de DI alternativos).

## 10. Estructura de la trama de entrada (JSON)
Campos esperados (ver `Presentation.WebSocket/Dtos/IncomingTrack.cs` y `Domain/Entities/Track.cs`):
`imei, license_plate, ts (epoch ms), tsinitialtrip (epoch ms), latitude, longitude, speed,
identifier?, route_id?, direction_id? (0/1), driver_id?`.
Se puede enviar como objeto único o como array (lote).

---

## 11. Rediseño del KM Comercial (Subsidio) — 2026-06-04

> 📄 Especificación funcional completa (reglas, algoritmo, casos, despliegue): **`docs/KM_COMERCIAL.md`**

### Problema detectado en la versión anterior (analizando data de DEV)
- 91.5% de servicios con `TRAMAS_TOTAL=0` (basura); 94% `TRUNCO`. Causa: fragmentación masiva
  porque el servicio se cerraba/recreaba ante cualquier cambio de `tsinitialtrip` (y el origen
  enviaba `tsinitialtrip` históricos e intercalados).
- `TRAMAS_TOTAL` inflado en +4 (doble conteo durante la validación de sentido, por `return;` comentados).
- KM no reconstruible desde el detalle (gap del "km de calibración" ~0.93 km, guardado en traza con km_tramo=0).
- Sobre-conteo por retroceso de fracción (`Math.Abs`), 3.4% flota, hasta 25% individual.
- `LARGO_RUTA_KM` irreal (back-estimado desde km/fracción).

### Nuevo modelo (implementado)
- **Identidad de viaje = `tsinitialtrip` y solo eso.** Regla monótona: ts mayor = viaje nuevo;
  ts menor o igual al activo → se ignora la trama (mata fragmentación y desorden).
- **KM = distancia real Haversine** entre tramas consecutivas, contabilizada **solo dentro del
  corredor de 1 km**. Sin fracción.
- **Corredor sin sentido**: distancia mínima a CUALQUIERA de las polilíneas (I y V). El sentido
  reportado por el dispositivo NO se usa para contar (solo se guarda informativo).
- **Ancla desde la PRIMERA trama** del viaje (sin ventana de calibración de 4 tramas).
- Saltos GPS (>2 km) y micro-movimiento con velocidad 0 se descartan.
- **Invariantes garantizados**: `TRAMAS_TOTAL == nº trazas` y `KM_COMERCIALES == Σ km_tramo == MAX(km_acumulado)`.
- Sin % de adherencia ni estimación de largo (se cruza en el reporte final contra la longitud autorizada).

### Archivos tocados (aplicación)
- `Domain/Entities/EstadoKmComercialRedis.cs` — estado simplificado (sin campos de fracción/sentido).
- `Infrastructure/Services/KmComercialService.cs` — reescritura completa de la máquina de estados.
- `Infrastructure/Services/KmComercialCalculator.cs` — `DistanciaMinimaACorredor` (sin fracción).
- `Infrastructure/Redis/RutaGeometriaCache.cs` + `IRutaGeometriaCache` — `GetCorredor(ruta)` (ambos sentidos).
- `Infrastructure/Oracle/OracleKmComercialServicioRepository.cs` — deja columnas obsoletas en NULL.
- `Infrastructure/Background/RouteValidationWorker.cs` — procesa KM por placa y ordenado por Timestamp.

### Scripts de base de datos (carpeta `db/`)
- `00_wipe_data.sql` — TRUNCATE de SICM_KM_TRAZA y SICM_KM_SERVICIO (el usuario lo corre al reiniciar pruebas).
- `01_pkg_sicm_km_comercial_body.sql` — `SP_INICIAR_SERVICIO` idempotente por (placa, tsinitialtrip).
- `02_post_wipe_constraint.sql` — UNIQUE(PLACA, TSINITIALTRIP) + índice en TRAZA(ID_SERVICIO). Correr DESPUÉS del wipe.
- `03_view_reconciliacion.sql` — vista `V_KM_SERVICIO_RECON` (columna `CUADRA = SI/NO`).

### Orden de despliegue (pendiente de coordinar con el usuario)
1. Aplicar `01` (paquete, seguro aunque la app vieja siga corriendo).
2. Usuario corre `00` (wipe).
3. Aplicar `02` (constraint) y `03` (vista).
4. Desplegar la app nueva.
5. Validar: `SELECT COUNT(*) FROM V_KM_SERVICIO_RECON WHERE CUADRA='NO';` debe dar 0.

### Decisiones tomadas (usuario, 2026-06-04)
- km = Haversine dentro del corredor · corredor = min distancia a I/V · histórico: el usuario borra la data ·
  esquema: conservar columnas y dejar de poblar las obsoletas.

### Opción A — progreso en vivo de cabecera (2026-06-04)
- Los viajes ABIERTOS ahora reflejan km/contadores en la cabecera sin esperar al cierre.
- DB: nuevo `SP_ACTUALIZAR_PROGRESO` (en `db/01...sql`, spec+body) — UPDATE solo si `ID_ESTADO=1`.
- App: `KmComercialService` mantiene `_progresoPendiente` (snapshot por placa) y
  `FlushProgresoCabecerasAsync` (se llama en `RouteValidationWorker` tras `FlushAllTrazasAsync`);
  el repo añade `ActualizarProgresoBatchAsync`. Al cerrar, la placa se quita de `_progresoPendiente`.
- `HORA_FIN` en abiertos = hora de la última trama vista (avance); en el cierre se fija la final.
- **Despliegue:** aplicar `db/01` (paquete con el nuevo SP) ANTES de desplegar la app nueva.

## 12. Validación de IMEI al ingreso + caché Redis del catálogo — 2026-06-04

### Antes
- IMEI: formato en `TrackParser` (rechazo inmediato) + registro/placa en el **batch** (`OracleTrackRepository.FiltrarPorImeiYPlacaAsync`), que consultaba Oracle por batch y **descartaba en silencio** (el cliente recibía Success).

### Ahora
- La validación de **IMEI registrado** y **placa coincide** se hace **al ingreso** (`IngestTrackUseCase`),
  síncrona, con **respuesta de error al cliente**.
- Nuevos códigos: `ImeiNotRegistered = 18`, `LicensePlateMismatch = 19` (`Domain/Enums/TrackErrorCode.cs`).
- Catálogo IMEI→PLACA cacheado en **Redis** (hash `cat:vehiculos_monitoreo`), **sin golpear Oracle por trama**:
  - `IVehiculoMonitoreoRepository` / `OracleVehiculoMonitoreoRepository` (lee `SICM_VEHICULO_MONITOREO` ID_ESTADO=1).
  - `IVehiculoMonitoreoCache` / `RedisVehiculoMonitoreoCache` (lazy load + reconstrucción atómica temp+rename).
  - `VehiculoMonitoreoRefreshWorker` (carga inicial + refresco cada 30 min).
- `IngestResult` ahora lleva `TrackErrorCode? Code`; el handler `/ws` responde ese código (individual y batch).
- `OracleTrackRepository.PrevalidarYBulkInsertAsync` simplificado: ya no valida contra Oracle (las tramas llegan pre-validadas); usa la placa canónica del catálogo.
- Resiliencia: si Oracle está caído con caché fría, la carga no se propaga (fail-closed → `ImeiNotRegistered`).
- DI registrado en `Program.cs`.

## 13. Optimización del sistema de logs (.json) — 2026-06-04

### Problema
- `TramaLogService` escribía con `WriteIndented=true` (pretty), payload crudo con `\r\n`, y **sin purga**
  (`SetupDailyCleanup` estaba comentado, `daysLogs` no se usaba) → archivos enormes y acumulación infinita.
  Crítico con **4000 dispositivos** en producción.

### Solución implementada
- `TramaLogService` reescrito: **JSONL compacto** (1 línea/registro), **minifica** el JSON de entrada,
  y escribe en **background con cola no bloqueante** (`Channel` bounded 100k, `DropOldest`) → el logging
  nunca frena el ingreso de tramas; escrituras agrupadas (~0.5s) para reducir I/O.
- `LogRetentionWorker` (nuevo, HostedService): purga archivos `*.json` > `daysLogs` en `FailureLogPath`,
  corre al inicio y cada 12 h. `daysLogs = 7` en `appsettings.json` (producción lo hereda del base).
- Registrado en `Program.cs`.

### Pendiente/decisiones
- Payload: se eligió **minificar JSON completo** (no solo campos clave). Si el volumen sigue alto con 4000
  dispositivos, considerar **solo campos clave** o **dedup/sampling** de errores repetitivos (los devices con
  `tsinitialtrip` inestable generan rechazos constantes).
- ⚠️ `FailureLogPath = D:/LogTramasGPS/` (Windows). En contenedor Linux el volumen es `/opt/ws-gps/logs`;
  revisar que la ruta coincida en producción.

## 14. KM Comercial en vivo DESACTIVADO — pasa a batch diario (2026-06-07)

- **Decisión:** el KM comercial deja de calcularse **en vivo** en el WS y pasará a un **proceso
  batch diario (5 AM)** que reprocesa el **día anterior** desde los posteos crudos
  (`SICM_VEHICULO_TRANSMISIONES`), con la lógica del recálculo. Motivo: el batch es determinista,
  siempre cuadra, es reprocesable e idempotente, y desacopla el cálculo del camino crítico de ingesta.
  (El batch aún **no** está implementado; ver `contexto-recalculo.md` para el procedimiento del reproceso.)
- **Desactivado en el WS (comentado, reversible):**
  - `RouteValidationWorker` — paso 5 (todo el cálculo/captura de KM comercial + flush de trazas y progreso).
  - `Program.cs` — registros DI (`IRutaGeometriaCache`, `IRutaGeometriaRepository`, `IKmComercialCache`,
    `IKmComercialServicioRepository`, `IKmComercialService`) y HostedServices
    (`RutaGeometriaRefreshWorker`, `KmComercialTimeoutWorker`).
- **Efecto:** el WS ya NO escribe en `SICM_KM_SERVICIO`/`SICM_KM_TRAZA` ni usa el estado Redis
  `km_comercial:*`; servicio más liviano. La ingesta de tramas sigue llenando `SICM_VEHICULO_TRANSMISIONES`
  (fuente del batch).
- **Sigue activo en vivo:** ingesta + validación IMEI, pérdida de transmisión/bitácora, despacho
  automático, fuera de ruta, headway, parada no autorizada, timeouts de viaje, logs.
- El código del KM comercial (`KmComercialService`, calculadora, workers) queda en el proyecto **sin
  registrar/usar** por si se reaprovecha para el batch.

### Utilidad de verificación
- `_dbtool/` — consola .NET con `Oracle.ManagedDataAccess.Core`. Escribir SQL en `_dbtool/query.sql`
  (sentencias separadas por `;;`) y correr `dotnet run -c Release`. Conexión DEV: SISSUBSIDIO@10.100.104.87/ORCLATU.
  (El driver thin de Python falla por verifier 0x939; por eso se usa .NET.)
