using Application.Abstractions;
using Domain.Entities;
using Domain.Utils;
using Infrastructure.Options;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Services;

public class ParadaNoAutorizadaService : IParadaNoAutorizadaService
{
    private  decimal VelocidadUmbral = 0;
    private  double RadioParaderoM = 0.0;
    private  TimeSpan UmbralParada = TimeSpan.FromMinutes(0);

    private readonly IStopStateCache _stopStateCache;
    private readonly IAuthorizedStopCacheService _authorizedStopCache;
    //private readonly IAlertaParadaRepository _alertaRepo;
    private readonly IServiceProvider _serviceProvider;  // ← reemplaza IAlertaParadaRepository

    private readonly ILogger<ParadaNoAutorizadaService> _logger;

    public ParadaNoAutorizadaService(
        IStopStateCache stopStateCache,
        IAuthorizedStopCacheService authorizedStopCache,
        //IAlertaParadaRepository alertaRepo,
        IServiceProvider serviceProvider,
        ILogger<ParadaNoAutorizadaService> logger,
        IOptions<ParaderoNoAutorizadoOptions> _options
        )
    {
        VelocidadUmbral = _options.Value.VelocidadMinimaUmbral;
        RadioParaderoM = _options.Value.RadioParaderoAutorizado;
        UmbralParada = TimeSpan.FromMinutes(_options.Value.UmbralParadaMinutos);
        //
        _stopStateCache = stopStateCache;
        _authorizedStopCache = authorizedStopCache;
        _serviceProvider = serviceProvider;
        _logger = logger;
    }

    public async Task ProcesarTramaAsync(RouteValidationRequest request, CancellationToken ct = default)
    {
        var detenido = request.Velocidad.HasValue && request.Velocidad.Value <= VelocidadUmbral;

        if (!detenido)
        {
            await HandleMovimientoAsync(request, ct);
            return;
        }

        await HandleDetenidoAsync(request, ct);
    }

    // ── Vehículo en movimiento ────────────────────────────────────────────
    private async Task HandleMovimientoAsync(RouteValidationRequest request, CancellationToken ct)
    {
        var prev = await _stopStateCache.GetAsync(request.Imei, ct);
        if (prev?.AlertFired == true && prev.AlertId is not null)
        {
            var totalSeg = (long)(request.Timestamp - prev.StopStartedAt).TotalSeconds;
            using var scope = _serviceProvider.CreateScope();
            var repo = scope.ServiceProvider.GetRequiredService<IAlertaParadaRepository>();
            await repo.ResolveAsync(prev.AlertId, request.Timestamp, totalSeg, ct);

            _logger.LogInformation(
                "Parada resuelta. Placa:{Placa} Duración:{Min:F1}min",
                request.Placa, totalSeg / 60.0);
        }
        await _stopStateCache.RemoveAsync(request.Imei, ct);
    }

    // ── Vehículo detenido ─────────────────────────────────────────────────
    private async Task HandleDetenidoAsync(RouteValidationRequest request, CancellationToken ct)
    {
        var state = await _stopStateCache.GetAsync(request.Imei, ct);

        if (state is null)
        {
            await _stopStateCache.SetAsync(request.Imei, new StopState(
                StopStartedAt: request.Timestamp,
                Latitude: (decimal)request.Latitude,
                Longitude: (decimal)request.Longitude,
                LastSpeed: request.Velocidad ?? 0,
                AlertFired: false,
                AlertId: null
            ), ct);
            return;
        }

        if (state.AlertFired) return;

        var tiempoDetenido = request.Timestamp - state.StopStartedAt;
        if (tiempoDetenido < UmbralParada) return;

        var paraderos = await _authorizedStopCache.GetStopsAsync(ct);
        var (enParadero, cercano) = BuscarParadero(state.Latitude, state.Longitude, paraderos);
        if (enParadero) return;

        await GenerarAlertaAsync(request, state, tiempoDetenido, cercano, ct);
    }

    // ── Generar y persistir alerta ────────────────────────────────────────
    private async Task GenerarAlertaAsync(
        RouteValidationRequest request,
        StopState state,
        TimeSpan tiempoDetenido,
        (AuthorizedStop stop, double distancia)? cercano,
        CancellationToken ct)
    {
        var alertId = Guid.NewGuid().ToString("N");

        var alerta = new AlertaParadaNoAutorizada
        {
            AlertId = alertId,
            Placa = request.Placa,
            Imei = request.Imei,
            RucEmpresa = request.RucEmpresa,
            CodigoRuta = request.RutaCodigo,
            Sentido = request.Sentido,
            Conductor = request.Conductor,
            Latitude = state.Latitude,
            Longitude = state.Longitude,
            DistritoAproximado = cercano?.stop.Distrito,
            StopStartedAt = state.StopStartedAt,
            DetectedAt = request.Timestamp,
            StoppedDurationSeconds = (long)tiempoDetenido.TotalSeconds,
            ParaderoMasCercanoId = cercano?.stop.CodigoParadero,
            ParaderoMasCercanoNombre = cercano?.stop.NombreParadero,
            ParaderoInterseccion = cercano?.stop.InterseccionVial,
            DistanciaParaderoMetros = cercano?.distancia,
            FechaHoraInicioViaje = request.FechaHoraInicioViaje
        };
        using var scope = _serviceProvider.CreateScope();
        var repo = scope.ServiceProvider.GetRequiredService<IAlertaParadaRepository>();
        await repo.InsertAsync(alerta, ct);
        //await _alertaRepo.InsertAsync(alerta, ct);

        await _stopStateCache.SetAsync(request.Imei, state with
        {
            AlertFired = true,
            AlertId = alertId
        }, ct);

        _logger.LogWarning(
            "PARADA NO AUTORIZADA · Placa:{Placa} Ruta:{Ruta} | {Min:F1}min | " +
            "Cercano:{Paradero} a {Dist:F0}m",
            request.Placa, request.RutaCodigo, tiempoDetenido.TotalMinutes,
            cercano?.stop.NombreParadero ?? "N/A", cercano?.distancia ?? 0);
    }

    // ── Helpers geoespaciales ─────────────────────────────────────────────
    private (bool enParadero, (AuthorizedStop stop, double distancia)? cercano)
        BuscarParadero(decimal lat, decimal lon, IReadOnlyList<AuthorizedStop> paraderos)
    {
        (AuthorizedStop stop, double dist)? nearest = null;
        double minDist = double.MaxValue;

        foreach (var p in paraderos)
        {
            var d = GeoUtils.HaversineDistance((double)lat, (double)lon, (double)p.Latitud, (double)p.Longitud);
            if (d < minDist) { minDist = d; nearest = (p, d); }
            if (d <= RadioParaderoM) return (true, (p, d));
        }

        return (false, nearest);
    }
}