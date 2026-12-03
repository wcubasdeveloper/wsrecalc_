using Application.Abstractions;
using Domain.Entities;
using Domain.Utils;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Postgres;

/// <summary>
/// Servicio principal de evaluación de Headway/Correteo.
/// 
/// Lógica:
/// 1. Actualiza la posición del bus actual en Redis (por zona geográfica/geohash)
/// 2. Busca otros buses cercanos (de CUALQUIER ruta) en la misma zona
/// 3. Calcula distancia Haversine entre el bus actual y cada bus cercano
/// 4. Si la distancia es menor al umbral Y ambos están en movimiento → ALERTA
/// 5. Consulta PostGIS para obtener el nombre de la vía donde ocurre el evento
/// </summary>
public class HeadwayService : IHeadwayService
{
    private readonly IHeadwayCache _cache;
    private readonly IRedVialRepository _redVialRepository;
    private readonly ILogger<HeadwayService> _logger;
    private readonly IOptions<RouteValidationOptions> _options;

    // ═══════════════════════════════════════
    // UMBRALES CONFIGURABLES
    // ═══════════════════════════════════════

    /// <summary>Distancia mínima en metros para considerar correteo</summary>
    private double DISTANCIA_CORRETEO_METROS = 0;

    /// <summary>Velocidad mínima (km/h) para considerar que ambos buses están en movimiento (no parados en semáforo)</summary>
    private decimal VELOCIDAD_MINIMA_CORRETEO = 0;
    private int UMBRAL_AMONTONAMIENTO = 0;  // 4+ buses en la zona = amontonamiento

    public HeadwayService(
        IHeadwayCache cache,
        IRedVialRepository redVialRepository,
        ILogger<HeadwayService> logger,
        IOptions<RouteValidationOptions> options)
    {
        _cache = cache;
        _redVialRepository = redVialRepository;
        _logger = logger;
        _options = options;

        DISTANCIA_CORRETEO_METROS = _options.Value.DistanciaMinimaCorreteoMetros;
        VELOCIDAD_MINIMA_CORRETEO = _options.Value.VelocidadMinimaCorreteo;
        UMBRAL_AMONTONAMIENTO = _options.Value.UmbralAmontonamiento;
    }

    public async Task<HeadwayResult?> EvaluarProximidadAsync(Track track)
    {
        if (string.IsNullOrEmpty(track.Route_id))
            return null;

        try
        {
            // 1. ACTUALIZAR POSICIÓN EN REDIS
            var posicionActual = new BusPosicion
            {
                Placa = track.License_plate,
                Imei = track.Imei,
                RouteId = track.Route_id,
                DirectionId = track.Direction_id.ToString(),
                Latitud = (double)track.Latitude,
                Longitud = (double)track.Longitude,
                Velocidad = track.Speed,
                DniConductor = track.Driver_id,
                TsUnixMs = track.ts.ToUnixTimeMilliseconds()
            };

            await _cache.ActualizarPosicionBusAsync(track.License_plate, posicionActual);

            // 2. BUSCAR BUSES CERCANOS
            var busesCercanos = await _cache.GetBusesCercanosAsync(
                (double)track.Latitude, (double)track.Longitude, track.License_plate);

            if (busesCercanos.Count == 0)
                return null;

            // 3. FILTRAR SOLO LOS QUE ESTÁN DENTRO DEL RADIO del mismo sentido

            var busesEnRadio = busesCercanos
                .Where(b => b.DirectionId == track.Direction_id.ToString())  // ← MISMO SENTIDO
                .Select(b => new
                {
                    Bus = b,
                    Distancia = GeoUtils.HaversineDistance(
                        posicionActual.Latitud, posicionActual.Longitud,
                        b.Latitud, b.Longitud)
                })
                .Where(x => x.Distancia <= DISTANCIA_CORRETEO_METROS)
                .OrderBy(x => x.Distancia)
                .ToList();

            if (busesEnRadio.Count == 0)
                return null;

            // Total de buses en la zona (incluyendo el actual)
            int totalBusesEnZona = busesEnRadio.Count + 1;

            // 4. SOLO ALERTAR SI HAY 4+ BUSES (AMONTONAMIENTO)
            if (totalBusesEnZona < UMBRAL_AMONTONAMIENTO)
                return null;

            var busMasCercano = busesEnRadio.First();

            // 5. OBTENER NOMBRE DE VÍA
            string? nombreVia = null;
            try
            {
                nombreVia = await _redVialRepository.GetNombreViaCercanaAsync(
                    posicionActual.Latitud, posicionActual.Longitud);
            }
            catch (Exception ex)
            {
                _logger.LogWarning(ex, "No se pudo obtener nombre de vía");
            }

            // Rutas involucradas
            var rutasEnZona = busesEnRadio
                .Select(x => x.Bus.RouteId)
                .Where(r => !string.IsNullOrEmpty(r))
                .Distinct()
                .ToList();

            if (!string.IsNullOrEmpty(track.Route_id))
                rutasEnZona.Add(track.Route_id);

            var resultado = new HeadwayResult
            {
                PlacaActual = track.License_plate,
                PlacaCercana = busMasCercano.Bus.Placa,
                ImeiActual = track.Imei,
                ImeiCercano = busMasCercano.Bus.Imei,
                RouteIdActual = track.Route_id,
                RouteIdCercano = busMasCercano.Bus.RouteId ?? "",
                DirectionIdActual = track.Direction_id.ToString(),
                DirectionIdCercano = busMasCercano.Bus.DirectionId,
                DistanciaMetros = Math.Round(busMasCercano.Distancia, 2),
                VelocidadActual = track.Speed,
                VelocidadOtroBus = busMasCercano.Bus.Velocidad,
                LatActual = posicionActual.Latitud,
                LonActual = posicionActual.Longitud,
                LatCercano = busMasCercano.Bus.Latitud,
                LonCercano = busMasCercano.Bus.Longitud,
                EsInterRuta = false,
                TipoAlerta = "CONCENTRACION VEHICULAR",
                NombreTramo = nombreVia,
                DniConductorActual = track.Driver_id,
                DniConductorCercano = busMasCercano.Bus.DniConductor,
                FechaHoraTrack = track.ts,
                TotalBusesEnZona = totalBusesEnZona,
                RutasInvolucradas = string.Join(",", rutasEnZona.Distinct()),
                BusesInvolucrados = new List<BusPosicion> { posicionActual }
                    .Concat(busesEnRadio.Select(x => x.Bus))
                    .ToList()
            };

            _logger.LogInformation(
                "CONCENTRACION_VEHICULAR {PlacaA} ({RutaA}) | Buses en zona: {Total} | {Via}",
                resultado.PlacaActual, resultado.RouteIdActual,
                totalBusesEnZona, resultado.NombreTramo ?? "vía desconocida");

            return resultado;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error evaluando headway para {Placa}", track.License_plate);
            return null;
        }
    }
}
