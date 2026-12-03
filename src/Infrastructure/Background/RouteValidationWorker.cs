using Application.Abstractions;
using Domain.Common;
using Domain.Entities;
using Domain.Enums;
using Domain.Utils;
using Infrastructure.Options;
using Infrastructure.Redis;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Channels;
using System.Threading.Tasks;

namespace Infrastructure.Background
{
    public class RouteValidationWorker : BackgroundService
    {
        private readonly Channel<RouteValidationRequest> _channel;
        private readonly IServiceProvider _serviceProvider;
        private readonly ILogger<RouteValidationWorker> _logger;
        private readonly int _batchSize;
        private readonly TimeSpan _batchInterval;
        private readonly Channel<HeadwayResult> _headwayChannel;
        private readonly IHeadwayService _headwayService;
        private readonly RedisHeadwayCache _headwayCache;

        private readonly IStopStateCache _stopStateCache;
        private readonly IAuthorizedStopCacheService _authorizedStopCache;
        private readonly IParadaNoAutorizadaService _paradaService;
        public RouteValidationWorker(
            Channel<RouteValidationRequest> channel,
            IServiceProvider serviceProvider,
            ILogger<RouteValidationWorker> logger,
            IOptions<RouteValidationOptions> options,
            Channel<HeadwayResult> headwayChannel,
            IHeadwayService headwayService,
            IHeadwayCache headwayCache,
            IParadaNoAutorizadaService paradaService)
        {
            _channel = channel;
            _serviceProvider = serviceProvider;
            _logger = logger;
            _batchSize = options.Value.BatchSize;           // ej: 500
            _batchInterval = TimeSpan.FromSeconds(options.Value.IntervalSeconds); // ej: 2
            _headwayService = headwayService;
            _headwayCache = (RedisHeadwayCache)headwayCache;
            _headwayChannel = headwayChannel;
            _paradaService = paradaService;
        }

        protected override async Task ExecuteAsync(CancellationToken stoppingToken)
        {
            _logger.LogInformation("RouteValidationWorker iniciado");
            var batch = new List<RouteValidationRequest>(_batchSize);
            //
            while (!stoppingToken.IsCancellationRequested)
            {
                try
                {
                    // Esperar hasta tener datos o timeout
                    using var cts = CancellationTokenSource.CreateLinkedTokenSource(stoppingToken);
                    cts.CancelAfter(_batchInterval);
                    //
                    try
                    {
                        while (batch.Count < _batchSize)
                        {
                            var request = await _channel.Reader.ReadAsync(cts.Token);
                            batch.Add(request);
                        }
                    }
                    catch (OperationCanceledException) when (!stoppingToken.IsCancellationRequested)
                    {
                        // Timeout alcanzado, procesar lo que tengamos
                    }

                    if (batch.Count > 0)
                    {
                        await ProcessBatchAsync(batch, stoppingToken);
                        batch.Clear();
                    }
                }
                catch (Exception ex) when (ex is not OperationCanceledException)
                {
                    _logger.LogError(ex, "Error en RouteValidationWorker");
                    await Task.Delay(1000, stoppingToken); // Esperar antes de reintentar
                }
            }
        }

        private async Task ProcessBatchAsync(List<RouteValidationRequest> batch, CancellationToken ct)
        {
            _logger.LogDebug("Validando batch de {count} posiciones", batch.Count);
            try
            {
                using var scope = _serviceProvider.CreateScope();
                var routeValidator = scope.ServiceProvider.GetRequiredService<IRouteValidationRepository>();
                var alertaRepo = scope.ServiceProvider.GetRequiredService<IAlertaOperacionalRepository>();
                var despachoService = scope.ServiceProvider.GetRequiredService<IDespachoAutomaticoService>();
                var cache = scope.ServiceProvider.GetRequiredService<IDespachoCache>();
                var bitacoraCache = scope.ServiceProvider.GetRequiredService<IBitacoraCache>();
                var bitacoraRepo = scope.ServiceProvider.GetRequiredService<IBitacoraTransmisionRepository>();
       
                // ═══════════════════════════════════════════════════════════════
                // 0. DETECTAR PÉRDIDA DE TRANSMISIÓN (comparar actual vs anterior)
                // ═══════════════════════════════════════════════════════════════
                foreach (var request in batch)
                {
                    try
                    {
                        var tramaAnterior = await bitacoraCache.GetUltimaTramaValidadaAsync(request.Imei);
                         
                        if (tramaAnterior != null)
                        {
                            var diferencia = request.Timestamp - tramaAnterior.FechaHoraTrack;

                            if (diferencia.TotalMinutes > 10)
                            {
                                var mismoViaje = tramaAnterior.FechaInicioServicio.HasValue && tramaAnterior.FechaInicioServicio.Value == request.FechaHoraInicioViaje;

                                if (mismoViaje)
                                {
                                    _logger.LogWarning(
                                        "PERDIDA TRANSMISION - IMEI:{imei} Placa:{placa} - " +
                                        "Última: {anterior} | Actual: {actual} | Diferencia: {min:F1} min",
                                        request.Imei, request.Placa,
                                        tramaAnterior.FechaHoraTrack, request.Timestamp,
                                        diferencia.TotalMinutes);

                                    await bitacoraRepo.InsertAsync(new BitacoraTransmision
                                    {
                                        Placa = request.Placa,
                                        Imei = request.Imei,
                                        DniConductor = request.Conductor,
                                        CodigoRuta = request.RutaCodigo,
                                        FechaUltimaTransmision = tramaAnterior.FechaHoraTrack,
                                        LatitudUltimaTransmision = (decimal)tramaAnterior.Latitud,
                                        LongitudUltimaTransmision = (decimal)tramaAnterior.Longitud,
                                        VelocidadUltimaTransmision = tramaAnterior.Velocidad,
                                        OrientacionUltimaTransmision = tramaAnterior.Sentido,
                                        FechaInicioServicio = tramaAnterior.FechaInicioServicio,
                                        FechaRestablecimiento = request.Timestamp,
                                        LatitudRestablecimiento = (decimal)request.Latitude,
                                        LongitudRestablecimiento = (decimal)request.Longitude,
                                        TiempoPerdidaTransmision = (decimal)diferencia.TotalMinutes,
                                        RucOperador = request.RucEmpresa,
                                        FechaInicioServicioRestabl = request.FechaHoraInicioViaje
                                    }, ct);
                                }
                            }
                        }
                        // Actualizar última trama validada (siempre)
                        await bitacoraCache.SetUltimaTramaValidadaAsync(request.Imei, new TramaValidada
                        {
                            Placa = request.Placa,
                            Imei = request.Imei,
                            CodigoRuta = request.RutaCodigo,
                            DniConductor = request.Conductor,
                            Latitud = request.Latitude,
                            Longitud = request.Longitude,
                            Velocidad = request.Velocidad,
                            Sentido = request.Sentido,
                            FechaHoraTrack = request.Timestamp,
                            FechaInicioServicio = request.FechaHoraInicioViaje
                        });
                    }
                    catch (Exception ex)
                    {
                        _logger.LogError(ex, "Error en bitácora para IMEI {imei}", request.Imei);
                    }
                }

                // ═══════════════════════════════════════════════════════════════
                // 1. PROCESAR DESPACHO AUTOMÁTICO (NUEVO)
                // ═══════════════════════════════════════════════════════════════
                //_logger.LogWarning("----- PROCESANDO DESPACHO AUTOMATICO cantidad tramas {count}  ----", batch.Count);
                var placasConViajeEnCurso = new HashSet<string>();
                var placasValidarFueraRuta = new HashSet<string>(); //
                foreach (var request in batch)
                {
                    try
                    {
                        // Solo procesar si tiene ruta asignada
                        if (string.IsNullOrEmpty(request.RutaCodigo))
                            continue;

                        var resultado = await despachoService.ProcesarTramaAsync(new TramaDespacho(
                            request.Placa,
                            request.Imei,
                            request.RutaCodigo,
                            request.Sentido,
                            request.RucEmpresa,
                            request.Latitude,
                            request.Longitude,
                            request.Timestamp,
                            request.Conductor
                        ), ct);


                        // Si tiene viaje en curso, agregarlo a la lista
                        if (resultado.IdViaje.HasValue && !resultado.ViajeCompletado)
                        {
                            placasConViajeEnCurso.Add(request.Placa);

                            var estadoViaje = await cache.GetEstadoViajeAsync(request.Placa);
                            if (estadoViaje != null)
                            {
                                // ═══════════════════════════════════════════════════════
                                // ⭐ ACUMULAR KM RECORRIDOS
                                // ═══════════════════════════════════════════════════════
                                if (estadoViaje.UltimaLatCalculoKm != 0 && estadoViaje.UltimaLonCalculoKm != 0)
                                {
                                    var distanciaKm = GeoUtils.HaversineDistance(
                                        estadoViaje.UltimaLatCalculoKm, estadoViaje.UltimaLonCalculoKm,
                                        (double)request.Latitude, (double)request.Longitude
                                    ) / 1000.0;  // metros → km

                                    // Filtrar saltos GPS irreales
                                    if (distanciaKm <= 2.0)  //para filtrar saltos de 2 KM
                                    {
                                        estadoViaje.KmRecorridos += distanciaKm;
                                    }
                                }

                                estadoViaje.UltimaLatCalculoKm = (double)request.Latitude;
                                estadoViaje.UltimaLonCalculoKm = (double)request.Longitude;
                                await cache.SetEstadoViajeAsync(request.Placa, estadoViaje);
                                // ═══════════════════════════════════════════════════════



                                var cpActual = estadoViaje.CheckpointActual;
                                if (cpActual >= 2 && cpActual <= 4)
                                {
                                    placasValidarFueraRuta.Add(request.Placa);
                                }
                            }
                        }

                        if (resultado.ViajeIniciado)
                        {
                            placasConViajeEnCurso.Add(request.Placa);
                            //_logger.LogInformation("VIAJE INICIADO - Placa:{placa} Ruta:{ruta} ID:{id}",
                            //    request.Placa, request.RutaCodigo, resultado.IdViaje);
                        }
                        else if (resultado.ViajeCompletado)
                        {
                            placasConViajeEnCurso.Remove(request.Placa); // Ya no está en curso
                            placasValidarFueraRuta.Remove(request.Placa);
                            //_logger.LogInformation("VIAJE COMPLETADO - Placa:{placa} ID:{id}",
                            //    request.Placa, resultado.IdViaje);
                        }
                    }
                    catch (Exception ex)
                    {
                        _logger.LogError(ex, "Error procesando despacho para {placa}", request.Placa);
                    }
                }

                // ═══════════════════════════════════════════════════════════════
                // 2. VALIDAR FUERA DE RUTA  ( PostgreSQL )
                // ═══════════════════════════════════════════════════════════════ 

                // Filtrar solo las tramas de vehículos con viaje en curso
                //var tramasParaValidar = batch
                //    .Where(t => placasConViajeEnCurso.Contains(t.Placa))
                //    .ToList();

                var tramasParaValidar = batch
                    .Where(t => placasValidarFueraRuta.Contains(t.Placa))
                    .ToList();
                try
                {
                    var fueraDeRuta = await routeValidator.ValidateBatchAsync(tramasParaValidar, ct);

                    if (fueraDeRuta.Any())
                    {
                        //_logger.LogWarning("Detectadas {count} alertas fuera de ruta", fueraDeRuta.Count);
                        // Convertir a AlertaOperacional
                        var alertas = fueraDeRuta.Select(f => new AlertaOperacional
                        {
                            Placa = f.Placa,
                            CodigoRuta = f.RutaCodigo,
                            FechaAlerta = DateTime.Now,
                            RucEmpresa = f.RucEmpresa,
                            HoraAlerta = DateTime.Now.ToString("HH:mm:ss"),
                            IdTipoAlerta = (int)TipoAlerta.Fuera_Ruta,
                            DescripcionAlerta = $"Vehículo fuera de ruta. Ruta esperada: {f.RutaCodigo}, Sentido: {f.Sentido}",
                            FechaHoraTrack = f.FechaTrama,
                            Latitud = (decimal)f.Latitud,
                            Longitud = (decimal)f.Longitud,
                            Velocidad = f.Velocidad,
                            IdEstado = (int)EstadoAlerta.Pendiente,
                            conductor = f.Conductor,
                            FechaHoraInicioViaje = f.FechaHoraSalida,
                            sentido = f.Sentido
                        }).ToList();

                        // Guardar en Oracle
                        await alertaRepo.InsertBatchAsync(alertas, ct);
                    }
                }
                catch (Exception ex)
                {
                    _logger.LogError(ex, "Error validando las rutas");
                    throw;
                }


                // ═══════════════════════════════════════════════════════════════
                // 3. EVALUAR HEADWAY / CORRETEO
                // ═══════════════════════════════════════════════════════════════
                foreach (var request in batch)
                {
                    try
                    {
                        if (string.IsNullOrEmpty(request.RutaCodigo)) continue;

                        var resultado = await _headwayService.EvaluarProximidadAsync(new Track(
                            Imei: request.Imei,
                            License_plate: request.Placa,
                            ts: request.Timestamp,
                            Latitude: (decimal)request.Latitude,
                            Longitude: (decimal)request.Longitude,
                            Speed: request.Velocidad ?? 0,
                            tsinitialtrip: request.FechaHoraInicioViaje,
                            Route_id: request.RutaCodigo,
                            Direction_id: request.directionId,
                            Driver_id: request.Conductor,
                            isTramaDesfasada: 0,
                            Identifier: null,
                            Operador: request.RucEmpresa ?? "",
                            emptransporteprovgps : ""
                        ));

                        if (resultado != null)
                        {
                            var existeCooldown = await _headwayCache.ExisteCooldownAsync(
                                resultado.PlacaActual, resultado.PlacaCercana);
                            if (!existeCooldown)
                            {
                                await _headwayChannel.Writer.WriteAsync(resultado, ct);
                                await _headwayCache.SetCooldownAsync(
                                    resultado.PlacaActual, resultado.PlacaCercana);
                            }
                        }
                    }
                    catch (Exception ex)
                    {
                        _logger.LogError(ex, "Error evaluando headway para {Placa}", request.Placa);
                    }
                }


                // ═══════════════════════════════════════════════════════════════
                // 4. DETECTAR PARADAS NO AUTORIZADAS
                // ═══════════════════════════════════════════════════════════════
                //var paradaRepo = scope.ServiceProvider.GetRequiredService<IAlertaParadaRepository>();
                //var paraderos = await _authorizedStopCache.GetStopsAsync(ct);

                foreach (var request in batch)
                {
                    try
                    {
                        await _paradaService.ProcesarTramaAsync(request, ct);
                    }
                    catch (Exception ex)
                    {
                        _logger.LogError(ex, "Error detectando parada no autorizada para {Placa}", request.Placa);
                    }
                }

                // ═══════════════════════════════════════════════════════════════
                // 5. KM COMERCIALES — DESACTIVADO EN VIVO (2026-06-07)
                //    El cálculo de KM comercial se movió a un proceso batch diario
                //    (reproceso del día anterior). Ver contexto-recalculo.md.
                //    Se deja deshabilitado aquí para no calcular ni capturar en vivo.
                // ═══════════════════════════════════════════════════════════════

                //var kmComercialService = scope.ServiceProvider.GetRequiredService<IKmComercialService>();

                //foreach (var request in batch)
                //{
                //    try
                //    {
                //        if (string.IsNullOrEmpty(request.RutaCodigo)) continue;

                //        await kmComercialService.ProcesarTramaAsync(request, ct);
                //    }
                //    catch (Exception ex)
                //    {
                //        _logger.LogError(ex, "Error calculando KM comercial para {Placa}", request.Placa);
                //    }
                //}


            }
            catch (Exception ex)
            {
                _logger.LogDebug("No hay vehículos con viaje en curso para validar fuera de ruta");
            }
        }

    }

}
