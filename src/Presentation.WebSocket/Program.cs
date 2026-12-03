using Application.Abstractions;
using Application.Options;
using Application.UseCases;
using Domain.Entities;
using Domain.Enums;
using Infrastructure.Background;
using Infrastructure.Options;
using Infrastructure.Oracle;
using Infrastructure.Postgres;
using Infrastructure.Redis;
using Infrastructure.Services;
using Microsoft.AspNetCore.StaticFiles;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Presentation.WebSocket.Dtos;
using Presentation.WebSocket.Helpers;
using Presentation.WebSocket.Managers;
using Presentation.WebSocket.Parsers;
using Presentation.WebSocket.Service;
using System.Net.WebSockets;
using System.Runtime.ConstrainedExecution;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.Json;
using System.Threading.Channels;

var builder = WebApplication.CreateBuilder(args);

// Configuración
builder.Services.Configure<RedisOptions>(builder.Configuration.GetSection("Redis"));
builder.Services.Configure<OracleOptions>(builder.Configuration.GetSection("Oracle"));
builder.Services.Configure<PostgresOptions>(builder.Configuration.GetSection("Postgres"));
builder.Services.Configure<BatchOptions>(builder.Configuration.GetSection("Batch"));
builder.Services.Configure<LoggingOptions>(builder.Configuration.GetSection("LoggingOptions"));
builder.Services.Configure<RouteValidationOptions>(builder.Configuration.GetSection("RouteValidation"));
builder.Services.Configure<DebugOptions>(builder.Configuration.GetSection("DebugOptions"));
builder.Services.Configure<DespachoOptions>(builder.Configuration.GetSection("DespachoOptions"));
builder.Services.Configure<ParaderoNoAutorizadoOptions>(builder.Configuration.GetSection("ParaderoNoAutorizado"));



builder.Services.AddSingleton<IJwtValidationService, JwtValidationService>();

// Infraestructura
builder.Services.AddSingleton<ISessionCache, RedisSessionCache>();
builder.Services.AddSingleton<ITrackRepository, OracleTrackRepository>();
builder.Services.AddScoped<ITokenRepository, OracleTokenRepository>();

// Catálogo IMEI→PLACA (validación de IMEI registrado al ingreso, cacheado en Redis)
builder.Services.AddSingleton<IVehiculoMonitoreoRepository, OracleVehiculoMonitoreoRepository>();
builder.Services.AddSingleton<IVehiculoMonitoreoCache, RedisVehiculoMonitoreoCache>();
builder.Services.AddHostedService<VehiculoMonitoreoRefreshWorker>();

// Endpoint /monitoreo/activos (consulta puntual, Basic Auth) — vehiculos transmitiendo en los ultimos N minutos
builder.Services.Configure<MonitoreoActivoOptions>(builder.Configuration.GetSection("MonitoreoActivoAuth"));
builder.Services.AddSingleton<IVehiculoActivoRepository, OracleVehiculoActivoRepository>();
builder.Services.AddSingleton<IRouteValidationRepository, PostgresRouteValidationRepository>(); //para las alertas fuera de recorrido
builder.Services.AddSingleton<IAlertaOperacionalRepository,OracleAlertaOperacionalRepository>(); //para las alertas fuera de recorrido
builder.Services.AddSingleton<IBitacoraCache, RedisBitacoraCache>();
builder.Services.AddSingleton<IHeadwayCache, RedisHeadwayCache>();
builder.Services.AddSingleton<IHeadwayService, HeadwayService>();
builder.Services.AddSingleton<IRedVialRepository, RedVialRepository>();

//para el despacho automático
builder.Services.AddSingleton<IDespachoCache, RedisDespachoCache>();//redis para el despacho automático 
builder.Services.AddScoped<IDespachoAutomaticoService, DespachoAutomaticoService>();//implementación del despachoAutomático
builder.Services.AddScoped<ICheckpointRepository, PostgresCheckpointRepository>();
builder.Services.AddScoped<IViajeRepository, OracleViajeRepository>();
builder.Services.AddScoped<IHeadwayAlertRepository, OracleHeadwayAlertRepository>();


//bitacora
builder.Services.AddScoped<IBitacoraTransmisionRepository, OracleBitacoraTransmisionRepository>();

// Repositorios
//builder.Services.AddScoped<ICheckpointRepository, PostgresCheckpointRepository>();
//builder.Services.AddScoped<IViajeRepository, OracleViajeRepository>();

// Application
builder.Services.AddSingleton<Channel<Track>>(_ => Channel.CreateBounded<Track>(
    new BoundedChannelOptions(100_000) { FullMode = BoundedChannelFullMode.Wait }));

// Canal para validación de rutas
builder.Services.AddSingleton<Channel<RouteValidationRequest>>(_ =>
    Channel.CreateBounded<RouteValidationRequest>(
        new BoundedChannelOptions(50_000)
        {
            FullMode = BoundedChannelFullMode.DropOldest
        }));

// Channel para headway
builder.Services.AddSingleton(Channel.CreateBounded<HeadwayResult>(
    new BoundedChannelOptions(10_000)
    {
        FullMode = BoundedChannelFullMode.DropOldest,
        SingleReader = true,
        SingleWriter = false
    }));


builder.Services.AddSingleton<IngestTrackUseCase>();
builder.Services.AddScoped<ValidateTokenUseCase>();

// Servicios de fondo y health
builder.Services.AddHostedService<TrackBufferService>();
builder.Services.AddSingleton<TrackBufferMonitor>();

// Worker de validación
builder.Services.AddHostedService<RouteValidationWorker>();
builder.Services.AddHostedService<HeadwayAlertWorker>();

builder.Services.AddHealthChecks();

/**** alerta de concentración vehicular ***/

// Singleton — solo lectura, no tiene estado
builder.Services.AddSingleton<IAuthorizedStopRepository, OracleAuthorizedStopRepository>();
builder.Services.AddSingleton<IAuthorizedStopCacheService, RedisAuthorizedStopCacheService>();

// Singleton — maneja estado en Redis por IMEI
builder.Services.AddSingleton<IStopStateCache, RedisStopStateCache>();

// Scoped — escribe en Oracle
builder.Services.AddScoped<IAlertaParadaRepository, OracleAlertaParadaRepository>();

// Singleton — lo consume el worker (Singleton)
builder.Services.AddSingleton<IParadaNoAutorizadaService, ParadaNoAutorizadaService>();

/******/

// Worker para viajes timeout
builder.Services.AddHostedService<ViajeTimeoutWorker>();

//Wesocket manager
builder.Services.AddSingleton<WebSocketConnectionManager>();
builder.Services.AddSingleton<LogControlService>();
//builder.Services.AddSingleton<IInvalidImeiLogService, MongoInvalidImeiLogService>();

builder.Services.AddSingleton<TramaLogService>();
builder.Services.AddSingleton<ITramaLogService>(provider =>
provider.GetRequiredService<TramaLogService>());

// Purga automática de archivos de log antiguos (retención = LoggingOptions.daysLogs)
builder.Services.AddHostedService<LogRetentionWorker>();

// ═══════════════════════════════════════════════════════════════
// TRAZABILIDAD PARA CONCILIACIÓN (proveedores GPS)
// ═══════════════════════════════════════════════════════════════
builder.Services.AddSingleton<IRecepcionResumenRepository, OracleRecepcionResumenRepository>();
builder.Services.AddSingleton<IRecepcionLedger, RecepcionLedger>();
builder.Services.AddSingleton<IConexionLogService, ConexionLogService>();
builder.Services.AddScoped<IHeartbeatRepository, OracleHeartbeatRepository>();
builder.Services.AddHostedService<RecepcionFlushWorker>();
builder.Services.AddHostedService<Presentation.WebSocket.Service.HeartbeatWorker>();


// ═══════════════════════════════════════════════════════════════
// KM COMERCIALES - DESACTIVADO EN VIVO (2026-06-07)
// El cálculo de KM comercial se movió a un proceso batch diario
// (reproceso del día anterior). Ver contexto-recalculo.md.
// Se dejan deshabilitados los registros y workers del cálculo en vivo.
// ═══════════════════════════════════════════════════════════════

//// Cache de geometría de rutas (Singleton - una sola instancia en memoria)
//builder.Services.AddSingleton<IRutaGeometriaCache, RutaGeometriaCache>();

//// Repositorio PostgreSQL (solo para carga de geometrías)
//builder.Services.AddScoped<IRutaGeometriaRepository, PostgresRutaGeometriaRepository>();

//// Cache Redis para estado de servicios
//builder.Services.AddScoped<IKmComercialCache, RedisKmComercialCache>();

//// Repositorio Oracle para persistencia
//builder.Services.AddScoped<IKmComercialServicioRepository, OracleKmComercialServicioRepository>();

//// Servicio principal
//builder.Services.AddScoped<IKmComercialService, KmComercialService>();

//// Workers
//builder.Services.AddHostedService<RutaGeometriaRefreshWorker>();
//builder.Services.AddHostedService<KmComercialTimeoutWorker>();



// Configuración SSL
builder.Services.Configure<SslOptions>(builder.Configuration.GetSection("SSL"));
builder.Configuration
    .SetBasePath(Directory.GetCurrentDirectory())
    .AddJsonFile("appsettings.json", optional: false, reloadOnChange: true)
    .AddJsonFile($"appsettings.{builder.Environment.EnvironmentName}.json", optional: true, reloadOnChange: true)
    .AddEnvironmentVariables();

builder.Services.Configure<ValidationOptions>(
builder.Configuration.GetSection("Validation"));

builder.WebHost.ConfigureKestrel((context, options) =>
{
    var sslOptions = context.Configuration.GetSection("SSL").Get<SslOptions>();

    if (sslOptions?.Enabled == true)
    {
        options.ListenAnyIP(sslOptions.HttpsPort, listenOptions =>
        {
            if (context.HostingEnvironment.IsDevelopment() &&
                sslOptions.Development?.UseDevelopmentCertificate == true)
            {
                listenOptions.UseHttps();
            }
            else
            {
                // Certificado desde archivo (Linux/Producción)
                if (string.IsNullOrEmpty(sslOptions.CertificatePath))
                {
                    throw new InvalidOperationException(
                        "SSL está habilitado pero no se especificó CertificatePath en la configuración");
                }

                if (!File.Exists(sslOptions.CertificatePath))
                {
                    throw new FileNotFoundException(
                        $"No se encontró el archivo de certificado: {sslOptions.CertificatePath}");
                }

                if (string.IsNullOrEmpty(sslOptions.CertificatePassword))
                {
                    // Sin contraseña
                    listenOptions.UseHttps(sslOptions.CertificatePath);
                }
                else
                {
                    // Con contraseña
                    listenOptions.UseHttps(sslOptions.CertificatePath, sslOptions.CertificatePassword);
                }
            }
        });
    }
    else
    {
        // Solo HTTP si SSL está deshabilitado
        Console.WriteLine("http");
        Console.WriteLine(sslOptions?.HttpPort);
        options.ListenAnyIP(sslOptions?.HttpPort ?? 5000);
    }
});


var app = builder.Build();
app.MapHealthChecks("/health");

/******************************************************** SOLO PARA EL LOGGGG ******************************************************************/
var logPath = builder.Configuration.GetSection("LoggingOptions:FailureLogPath").Value ?? "D:/LogTramasGPS/";

if (Directory.Exists(logPath))
{
    var fileProvider = new PhysicalFileProvider(logPath);

    // Habilitar navegación de directorio (Index of /logs)
    app.UseDirectoryBrowser(new DirectoryBrowserOptions
    {
        FileProvider = fileProvider,
        RequestPath = "/logs"
    });

    // Habilitar descarga de archivos
    app.UseStaticFiles(new StaticFileOptions
    {
        FileProvider = fileProvider,
        RequestPath = "/logs",
        ServeUnknownFileTypes = true, // Para servir .jsonl
        DefaultContentType = "application/json"
    });
}
/******************************************************** END SOLO PARA EL LOGGGG ******************************************************************/


// Configurar MIME types personalizados
//var provider = new FileExtensionContentTypeProvider();
//provider.Mappings[".geojson"] = "application/geo+json";
//provider.Mappings[".qmd"] = "application/octet-stream";

//// Habilitar archivos estáticos con los MIME types personalizados
//app.UseStaticFiles(new StaticFileOptions
//{
//    ContentTypeProvider = provider
//});

// ═══════════════════════════════════════════════════════════════
// ENDPOINTS PARA LOGS
// ═══════════════════════════════════════════════════════════════

// Listar archivos de logs

/*************************************************************************************/
var wsOptions = new WebSocketOptions { KeepAliveInterval = TimeSpan.FromSeconds(30) };
app.UseWebSockets(wsOptions);
app.MapPost("/proxy-monitoreo", async (HttpRequest request) =>
{
    try
    {
        using var client = new HttpClient();
        // Leer el body original tal cual
        using var reader = new StreamReader(request.Body);
        var body = await reader.ReadToEndAsync();
        var httpContent = new StringContent(body, Encoding.UTF8, "application/json");

        // Hacer la petición POST al API externo
        var response = await client.PostAsync("http://10.100.104.207/APIMonitoreo/Monitoreo/obtenerDatosMonitoreoTrack", httpContent);

        // Leer la respuesta tal cual (sin parsear)
        var responseContent = await response.Content.ReadAsStringAsync();

        return Results.Content(responseContent, "application/json");
    }
    catch (Exception ex)
    {
        return Results.Problem($"Error en proxy: {ex.Message}");
    }
});

app.MapGet("/obtenerStatusWebSocket", (
    Channel<Track> channel,
    TrackBufferMonitor monitor,
    IOptions<ValidationOptions> optionsValidations,
    WebSocketConnectionManager wsManager,
    LogControlService logControl) =>
{
    var count = channel.Reader.Count;
    var status = new
    {
        PendingItems = monitor.GetCountTrackInBuffer(),
        LastTrack = monitor.GetLastTrack(), // Aquí podrías guardar el último en un singleton
        optsBuffer = monitor.GetBatchOptions(),
        MinTrackIntervalSeconds = optionsValidations.Value.MinTrackIntervalSeconds,
        WebSocketClients = wsManager.Count,
        Clients = wsManager.GetClients(),
        TramaLogsEnabled = logControl.ShowTramaLogs,  // Agregar estado de logs
        TramaLogsStatus = logControl.GetStatus()      // Estado legible
    };
    return Results.Json(status);
});

// ═══════════════════════════════════════════════════════════════
// MONITOREO EN VIVO — vehiculos transmitiendo GPS en los ultimos N minutos
// (SICM_VEHICULO_MONITOREO, ultima posicion conocida por vehiculo).
// Protegido con Basic Auth (credencial unica en appsettings, no es por empresa).
// ═══════════════════════════════════════════════════════════════
app.MapPost("/monitoreo/activos", async (
    HttpContext context,
    IVehiculoActivoRepository repo,
    IOptions<MonitoreoActivoOptions> monitoreoOptions,
    CancellationToken ct) =>
{
    var opts = monitoreoOptions.Value;

    if (!BasicAuthHelper.IsAuthorized(context.Request, opts.Username, opts.Password))
    {
        context.Response.Headers.WWWAuthenticate = "Basic realm=\"monitoreo-activos\"";
        return Results.StatusCode(StatusCodes.Status401Unauthorized);
    }

    // Body opcional: { "minutosVentana": 10 }. Sin body o invalido -> se usa el default configurado.
    var minutos = opts.VentanaMinutosDefault;
    if (context.Request.ContentLength is > 0)
    {
        try
        {
            var body = await JsonSerializer.DeserializeAsync<MonitoreoActivoRequest>(
                context.Request.Body,
                new JsonSerializerOptions { PropertyNameCaseInsensitive = true },
                ct);
            if (body?.MinutosVentana is int m && m > 0)
                minutos = Math.Min(m, opts.VentanaMinutosMax);
        }
        catch (JsonException)
        {
            // body invalido -> se ignora, se usa el default
        }
    }

    var vehiculos = await repo.GetActivosAsync(minutos, ct);

    return Results.Json(new
    {
        ventanaMinutos = minutos,
        total = vehiculos.Count,
        vehiculos = vehiculos.Select(v => new
        {
            ruc = v.Ruc,
            placa = v.Placa,
            codigoRuta = v.CodigoRuta,
            fechaHoraTrack = v.FechaHoraTrack,
            latitud = v.Latitud,
            longitud = v.Longitud,
            velocidad = v.Velocidad,
            fechoraIniViaje = v.FechoraIniViaje,
            sentido = v.Sentido
        })
    });
});

app.MapPost("/habilitarLogs", (LogControlService logControl) =>
{
    logControl.EnableTramaLogs();

    return Results.Json(new
    {
        Success = true,
        Message = "Logs de tramas habilitados",
        ShowTramaLogs = true,
        Status = "Habilitado"
    });
});

app.MapPost("/deshabilitarLogs", (LogControlService logControl) =>
{
    logControl.DisableTramaLogs();

    return Results.Json(new
    {
        Success = true,
        Message = "Logs de tramas deshabilitados",
        ShowTramaLogs = false,
        Status = "Deshabilitado"
    });
});


app.Map("/ws", async ctx =>
{
    var logger = ctx.RequestServices.GetRequiredService<ILogger<Program>>();
    var tramaLogService = ctx.RequestServices.GetRequiredService<ITramaLogService>(); 
    var debugOptions = ctx.RequestServices.GetRequiredService<IOptions<DebugOptions>>().Value; 

    static string? ExtractIdentifierFromJson(string json)
    {
        try
        {
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.TryGetProperty("identifier", out var identifierElement))
            {
                return identifierElement.GetString();
            }
        }
        catch
        {
            // Si no se puede parsear, retornamos null
        }
        return null;
    }

    static string? ExtractImeiFromJson(string json)
    {
        try
        {
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.TryGetProperty("imei", out var imeiElement))
                return imeiElement.ValueKind == JsonValueKind.String ? imeiElement.GetString() : imeiElement.ToString();
        }
        catch { }
        return null;
    }

    if (!ctx.WebSockets.IsWebSocketRequest)
    {
        ctx.Response.StatusCode = 400;
        return;
    }

    // Aceptamos la conexión del cliente
    using var ws = await ctx.WebSockets.AcceptWebSocketAsync();
    var token = ctx.Request.Query["token"].ToString();
    var validateToken = ctx.RequestServices.GetRequiredService<ValidateTokenUseCase>();
    var logControl = ctx.RequestServices.GetRequiredService<LogControlService>(); //  Inyectar
    var nombreOperadorOrigen = "";
    var rucOperadorOrigen = "";
    string[] rutasBytoken = [];
    var jwtValidator = ctx.RequestServices.GetRequiredService<IJwtValidationService>(); // Nuevo

    // Trazabilidad para conciliación
    var clientId = Guid.NewGuid().ToString();
    var ip = ctx.Connection.RemoteIpAddress?.ToString() ?? "unknown";
    var conexionLog = ctx.RequestServices.GetRequiredService<IConexionLogService>();
    var ledger = ctx.RequestServices.GetRequiredService<IRecepcionLedger>();
    long tramasConexion = 0;

    // Validación del token
    try
    {
        // MEJORA: Timeout aumentado a 30 segundos
        using var validationCts = new CancellationTokenSource(TimeSpan.FromSeconds(30));

        var jwtResult = jwtValidator.ValidateToken(token);

        if (!jwtResult.IsValid)
        {
            //await ws.CloseAsync(
            //    WebSocketCloseStatus.PolicyViolation,
            //    jwtResult.ErrorMessage,
            //    CancellationToken.None);
            var closeMsg = "Token inválido";  // corto y dentro del límite
            conexionLog.RegistrarConexion(clientId, ip, null, null, false, "JWT inválido", null);
            await ws.CloseAsync(
                WebSocketCloseStatus.PolicyViolation,
                closeMsg,
                CancellationToken.None);
            return;
        }

        if (debugOptions.enable) logger.LogInformation("---VALIDANDO TOKEN DE AUTENTICACIÓN----");

        // MEJORA: El repositorio ahora tiene reintentos internos
        var isValidToken = await validateToken.ExecuteAsync(token, validationCts.Token);

        if (debugOptions.enable) logger.LogInformation("1.- Token activo " + isValidToken?.IsActive.ToString());

        if (isValidToken != null && isValidToken.IsActive)
        {
            if (debugOptions.enable) logger.LogInformation("2.- Pertenece a operador: " + isValidToken.Operador);
            if (debugOptions.enable) logger.LogInformation("3.- Cantidad de rutas asociadas : " + isValidToken.Rutas.Length);

            nombreOperadorOrigen = isValidToken.Operador;
            rucOperadorOrigen = isValidToken.RUC;
            if (isValidToken.Rutas.Length > 0)
            {
                rutasBytoken = isValidToken.Rutas;
            }
            conexionLog.RegistrarConexion(clientId, ip, rucOperadorOrigen, nombreOperadorOrigen, true, null, string.Join(",", rutasBytoken));
        }

        if (isValidToken == null || !isValidToken.IsActive)
        {
            conexionLog.RegistrarConexion(clientId, ip, null, null, false, "Token inactivo/no encontrado", null);
            await WebSocketResponseHelper.SendResponseAsync(ws, TrackErrorCode.InvalidToken, CancellationToken.None, logger, debugOptions.enable);

            if (ws.State == WebSocketState.Open)
            {
                using var closeCts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
                await ws.CloseAsync(WebSocketCloseStatus.PolicyViolation, "Invalid Token", closeCts.Token);
            }
            return;
        }
    }
    catch (OperationCanceledException)
    {
        // MEJORA: Logging más descriptivo
        if (debugOptions.enable)  logger.LogWarning("Token validation timeout - Posible problema de conexión con Oracle. " +
                         "Verificar: 1) Estado del servidor Oracle, 2) Conexión de red, 3) Pool de conexiones");

        await WebSocketResponseHelper.SendResponseAsync(ws, TrackErrorCode.InvalidToken, CancellationToken.None, logger, debugOptions.enable);

        if (ws.State == WebSocketState.Open)
        {
            using var closeCts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
            await ws.CloseAsync(WebSocketCloseStatus.PolicyViolation, "Validation Timeout", closeCts.Token);
        }
        return;
    }
    catch (Oracle.ManagedDataAccess.Client.OracleException ex)
    {
        logger.LogError("[ORACLE] Error de base de datos. Código: {Code}, Mensaje: {Message}",
            ex.Number, ex.Message);

        await WebSocketResponseHelper.SendResponseAsync(ws, TrackErrorCode.InvalidToken, CancellationToken.None, logger, debugOptions.enable);

        if (ws.State == WebSocketState.Open)
        {
            using var closeCts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
            await ws.CloseAsync(WebSocketCloseStatus.InternalServerError, "Database Error", closeCts.Token);
        }
        return;
    }
    catch (Exception ex)
    {
        logger.LogError("[UNEXPECTED] Error inesperado en validación: {Message}", ex.Message);

        if (ws.State == WebSocketState.Open)
        {
            using var closeCts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
            await ws.CloseAsync(WebSocketCloseStatus.InternalServerError, "Internal Error", closeCts.Token);
        }
        return;
    }

    // Token válido → procesar mensajes
    var useCase = ctx.RequestServices.GetRequiredService<IngestTrackUseCase>();
    var buffer = new byte[64 * 1024];
    using var messageStream = new MemoryStream(); // ← agregar esta línea

    // clientId / ip ya creados arriba (para la bitácora de conexión)
    // Guardar la referencia en el manager
    var wsManager = ctx.RequestServices.GetRequiredService<WebSocketConnectionManager>();
    wsManager.AddSocket(clientId, ws, ip);
    //
    if (debugOptions.enable) logger.LogInformation("4.- ip origen: " + ip);

    try
    {
        while (ws.State == WebSocketState.Open)
        {
            WebSocketReceiveResult result;
            try
            {
                // Usar timeout para evitar esperas indefinidas
                using var cts = CancellationTokenSource.CreateLinkedTokenSource(ctx.RequestAborted);
                cts.CancelAfter(TimeSpan.FromMinutes(5)); // Timeout de 5 minutos
                result = await ws.ReceiveAsync(buffer, cts.Token);
            }
            catch (OperationCanceledException)
            {
                //logger.LogInformation("WebSocket receive timeout or cancelled for client {clientId}", clientId);
                break;
            }
            catch (WebSocketException ex) when (ex.WebSocketErrorCode == WebSocketError.ConnectionClosedPrematurely)
            {
                //logger.LogInformation("Client {clientId} disconnected abruptly", clientId);
                break;
            }

            if (result.MessageType == WebSocketMessageType.Close)
            {
                //logger.LogInformation("Client {clientId} initiated close", clientId);
                break;
            }


            // ═══════════════════════════════════════════════════════════════
            // ACUMULAR FRAGMENTOS (mensajes grandes llegan en múltiples frames)
            // ═══════════════════════════════════════════════════════════════
            messageStream.Write(buffer, 0, result.Count);

            if (!result.EndOfMessage)
                continue; // Esperar más fragmentos

            var json = Encoding.UTF8.GetString(
                messageStream.GetBuffer(), 0, (int)messageStream.Length);
            messageStream.SetLength(0); // Reset para el siguiente mensaje

            if (debugOptions.enable) logger.LogInformation("5.- Trama recibida: {json}", json);

            if (logControl.ShowTramaLogs)
            {
                logger.LogInformation("Trama recibida: {json}", json);
            }

            // ═══════════════════════════════════════════════════════════════
            // DETECTAR SI ES LOTE (array) O TRAMA INDIVIDUAL (objeto)
            // ═══════════════════════════════════════════════════════════════
            var isBatch = json.TrimStart().StartsWith('[');
            if (isBatch)
            {
                // ══════════════════════════════════════════════════
                // MODO LOTE: procesar array de tramas
                // ══════════════════════════════════════════════════
                JsonElement[] elementos;
                try
                {
                    elementos = JsonSerializer.Deserialize<JsonElement[]>(json)!;
                }
                catch (JsonException ex)
                {
                    logger.LogWarning("JSON array inválido desde {clientId}: {error}", clientId, ex.Message);

                    if (ws.State == WebSocketState.Open)
                    {
                        var errorResponse = JsonSerializer.Serialize(new
                        {
                            status = "error",
                            message = "JSON array inválido",
                            code = "INVALID_BATCH_FORMAT"
                        });
                        var errorBytes = Encoding.UTF8.GetBytes(errorResponse);
                        await ws.SendAsync(errorBytes, WebSocketMessageType.Text, true, ctx.RequestAborted);
                    }
                    continue;
                }

                int accepted = 0, rejected = 0, parseErrors = 0;
                var erroresDetalle = new List<object>();

                if (debugOptions.enable)
                    logger.LogInformation("Procesando lote de {count} tramas desde {clientId}",
                        elementos.Length, clientId);

                foreach (var elemento in elementos)
                {
                    var tramaJson = elemento.GetRawText();

                    if (TrackParser.TryParse(tramaJson, out var track, out var errorCode,
                        nombreOperadorOrigen, rutasBytoken))
                    {
                        var resultTrama = await useCase.IngestAsync(track, ctx.RequestAborted);
                        var cod = resultTrama.Accepted ? 0 : (int)(resultTrama.Code ?? TrackErrorCode.TrackRejected);
                        ledger.Registrar(rucOperadorOrigen, nombreOperadorOrigen, track.Imei, track.License_plate, track.Route_id, cod, track.ts);
                        tramasConexion++;

                        if (resultTrama.Accepted)
                        {
                            accepted++;
                        }
                        else
                        {
                            rejected++;
                            if (debugOptions.enable)
                            {
                                erroresDetalle.Add(new
                                {
                                    identifier = track.Identifier,
                                    reason = (resultTrama.Code?.ToString()) ?? "TrackRejected"
                                });
                            }
                        }
                    }
                    else
                    {
                        parseErrors++;
                        ledger.Registrar(rucOperadorOrigen, nombreOperadorOrigen, ExtractImeiFromJson(tramaJson), null, null,
                            (int)(errorCode ?? TrackErrorCode.InvalidFormat), DateTimeOffset.Now);
                        tramasConexion++;
                        if (debugOptions.enable)
                        {
                            var ident = ExtractIdentifierFromJson(tramaJson);
                            erroresDetalle.Add(new
                            {
                                identifier = ident,
                                reason = errorCode?.ToString() ?? "ParseError"
                            });
                        }
                    }
                }

                // Respuesta única para todo el lote
                if (ws.State == WebSocketState.Open)
                {
                    var batchResponse = new Dictionary<string, object>
                    {
                        ["status"] = "batch_processed",
                        ["total"] = elementos.Length,
                        ["accepted"] = accepted,
                        ["rejected"] = rejected,
                        ["parse_errors"] = parseErrors
                    };

                    if (debugOptions.enable && erroresDetalle.Count > 0)
                        batchResponse["errors"] = erroresDetalle;

                    var responseJson = JsonSerializer.Serialize(batchResponse);
                    var responseBytes = Encoding.UTF8.GetBytes(responseJson);
                    await ws.SendAsync(responseBytes, WebSocketMessageType.Text, true, ctx.RequestAborted);
                }

                logger.LogInformation(
                    "Lote procesado - Cliente:{clientId} Total:{total} Aceptadas:{ok} Rechazadas:{rej} ErrorParseo:{err}",
                    clientId, elementos.Length, accepted, rejected, parseErrors);
            }
            else
            {
                // ══════════════════════════════════════════════════
                // MODO INDIVIDUAL: código actual sin cambios
                // ══════════════════════════════════════════════════
                if (TrackParser.TryParse(json, out var track, out var errorCode, nombreOperadorOrigen, rutasBytoken))
                {
                    var operadorEnviaTrama = nombreOperadorOrigen;
                    var resultTrama = await useCase.IngestAsync(track, ctx.RequestAborted);
                    ledger.Registrar(rucOperadorOrigen, nombreOperadorOrigen, track.Imei, track.License_plate, track.Route_id,
                        resultTrama.Accepted ? 0 : (int)(resultTrama.Code ?? TrackErrorCode.TrackRejected), track.ts);
                    tramasConexion++;
                    //
                    if (!resultTrama.Accepted)
                    {
                        if (debugOptions.enable) logger.LogWarning("Trama rechazada {json}", json);

                        if (ws.State == WebSocketState.Open)
                        {
                            if (debugOptions.enable) logger.LogWarning("respondiendo al cliente {ws}", ws);

                            var codigo = resultTrama.Code ?? TrackErrorCode.TrackRejected;

                            var responseJson = await WebSocketResponseHelper.SendResponseAsync(
                                ws, codigo, track.Identifier, ctx.RequestAborted, logger, debugOptions.enable);

                            // No se registran en archivo los rechazos por IMEI no registrado / placa no coincide:
                            // el cliente ya recibe el código de error en la respuesta al inicio (evita ruido con miles de dispositivos).
                            if (codigo != TrackErrorCode.ImeiNotRegistered && codigo != TrackErrorCode.LicensePlateMismatch)
                            {
                                await tramaLogService.LogTramaAsync(
                                    clientId, ip, json, responseJson, codigo.ToString(), false);
                            }
                        }
                    }
                    else
                    {
                        if (debugOptions.enable) logger.LogInformation("Trama aceptada {json}", json);

                        if (ws.State == WebSocketState.Open)
                        {
                            var responseJson = await WebSocketResponseHelper.SendResponseAsync(
                                ws, TrackErrorCode.Success, track.Identifier, ctx.RequestAborted, logger, debugOptions.enable);
                        }
                    }
                }
                else
                {
                    string? identifier = ExtractIdentifierFromJson(json);
                    ledger.Registrar(rucOperadorOrigen, nombreOperadorOrigen, ExtractImeiFromJson(json), null, null,
                        (int)errorCode.Value, DateTimeOffset.Now);
                    tramasConexion++;

                    if (ws.State == WebSocketState.Open)
                    {
                        var responseJson = await WebSocketResponseHelper.SendResponseAsync(
                            ws, errorCode.Value, identifier, ctx.RequestAborted, logger, debugOptions.enable);

                        await tramaLogService.LogTramaAsync(
                            clientId, ip, json, responseJson, errorCode.Value.ToString(), false);
                    }
                }
            }


        }
    }
    catch (OperationCanceledException)
    {
        // La operación fue cancelada, no intentamos cerrar
        logger.LogInformation("WebSocket operation cancelled for client {clientId}", clientId);
    }
    catch (WebSocketException ex)
    {
        // Error de WebSocket, loguear pero no intentar cerrar
        logger.LogWarning("WebSocket error for client {clientId}: {message}", clientId, ex.Message);
    }
    finally
    {
        // Bitácora: registrar la desconexión (conciliación)
        conexionLog.RegistrarDesconexion(clientId, tramasConexion);

        // Al cerrar/quitar, removemos el cliente
        wsManager.RemoveSocket(clientId);

        // SOLO cerrar si el WebSocket está en un estado que permite cerrarlo
        if (ws.State == WebSocketState.Open || ws.State == WebSocketState.CloseReceived)
        {
            try
            {
                await ws.CloseAsync(WebSocketCloseStatus.NormalClosure, "bye", CancellationToken.None);
            }
            catch (Exception ex)
            {
                // Si falla el cierre, solo loguear - no propagar la excepción
                logger.LogWarning("Failed to close WebSocket gracefully for client {clientId}: {message}", clientId, ex.Message);
            }
        }
    }
});

app.Run();
