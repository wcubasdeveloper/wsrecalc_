using Application.Abstractions;
using Application.Options;
using Domain.Entities;
using Domain.Enums;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading.Channels;

namespace Application.UseCases;

public sealed class IngestTrackUseCase
{
    private readonly ITrackRepository _repo;
    private readonly ISessionCache _cache;
    private readonly Channel<Track> _channel;
    private readonly ValidationOptions _options;
    private readonly IVehiculoMonitoreoCache _vehiculoCache;
    private readonly ILogger<IngestTrackUseCase> _logger;

    public record IngestResult(bool Accepted, string? Reason = null, TrackErrorCode? Code = null);

    public IngestTrackUseCase(
        ITrackRepository repo,
        ISessionCache cache,
        Channel<Track> channel,
        IOptions<ValidationOptions> options,
        IVehiculoMonitoreoCache vehiculoCache,
        ILogger<IngestTrackUseCase> logger)
    {
        _repo = repo; _cache = cache; _channel = channel; _options = options.Value;
        _vehiculoCache = vehiculoCache;
        _logger = logger;
    }

    //public async Task<bool> IngestAsync(Track track, CancellationToken ct = default)
    //{
    //    if (track.Latitude is < -90 or > 90) return false;
    //    if (track.Longitude is < -180 or > 180) return false;
    //    if (track.Speed < 0) return false;

    //    await _cache.UpsertLastAsync(track, ct);
    //    await _channel.Writer.WriteAsync(track, ct);
    //    return true;
    //}

    public async Task<IngestResult> IngestAsync(Track track, CancellationToken ct = default)
    {
        //var now = DateTimeOffset.UtcNow;
        //var ageSeconds = (now - track.ts).TotalSeconds;
        var tramaIsDesfasada = 0;
        //
        if (track.Latitude is < -90 or > 90) return new(false, "Latitud inválida");
        if (track.Longitude is < -180 or > 180) return new(false, "Longitud inválida");
        if (track.Speed < 0) return new(false, "Velocidad inválida");

        // NUEVA VALIDACIÓN: Validar y limpiar placa peruana
        var cleanedPlate = CleanAndValidatePeruvianLicensePlate(track.License_plate);
        if (string.IsNullOrEmpty(cleanedPlate))
        {
            return new(false, "Placa inválida - formato no corresponde a placa", TrackErrorCode.InvalidLicensePlate);
        }

        // VALIDACIÓN IMEI REGISTRADO + PLACA COINCIDE (catálogo en Redis, sin golpear Oracle)
        var vehiculo = await _vehiculoCache.GetVehiculoByImeiAsync(track.Imei, ct);
        if (vehiculo is null || string.IsNullOrEmpty(vehiculo.Placa))
        {
            return new(false, "IMEI no registrado o inactivo", TrackErrorCode.ImeiNotRegistered);
        }
        var placaRegistrada = vehiculo.Placa;
        if (!string.Equals(cleanedPlate, placaRegistrada.Trim(), StringComparison.OrdinalIgnoreCase))
        {
            return new(false, "Placa no coincide con el IMEI registrado", TrackErrorCode.LicensePlateMismatch);
        }

        // VALIDACIÓN DE PERTENENCIA vehículo↔empresa↔ruta (padrón autoritativo TM_*, con TUC vigente).
        // Opción B (estricto): la trama solo es válida si el vehículo está en el conjunto plenamente
        // autorizado (empresa+ruta+vehículo+tarjeta vigente+gps) Y reporta su ruta/empresa correcta.
        // Cubre: vehículo no registrado en TM_*, TUC vencido (tras configurar), y ruta/empresa ajena
        // (caso ABEXA). Reutiliza el código 19.
        // vehiculo.Enriquecido=false => catálogo aún en formato viejo (transición de despliegue):
        // se omite la pertenencia hasta el primer refresco del worker (evita rechazos erróneos).
        if (_options.ValidarPertenenciaVehiculo && vehiculo.Enriquecido)
        {
            var arrTok = track.Operador.Split('|');
            var rucToken = arrTok.Length > 1 ? arrTok[1].Trim() : string.Empty;

            bool tieneAsignacion = vehiculo.Rutas is { Length: > 0 };
            bool rutaOk = tieneAsignacion && vehiculo.Rutas.Contains(track.Route_id, StringComparer.OrdinalIgnoreCase);
            bool rucOk = tieneAsignacion
                         && (string.IsNullOrEmpty(vehiculo.Ruc)
                             || string.Equals(vehiculo.Ruc, rucToken, StringComparison.OrdinalIgnoreCase));

            // No autorizado: sin asignación vigente en el padrón (no en TM_* / TUC vencido) o ruta/empresa ajena.
            if (!tieneAsignacion || !rutaOk || !rucOk)
            {
                var motivo = !tieneAsignacion
                    ? "Vehículo no autorizado por la autoridad (no registrado en padrón o TUC no vigente)"
                    : "El vehículo no corresponde a la empresa/ruta de la autoridad";

                if (_options.PertenenciaSoloObservar)
                {
                    _logger.LogWarning(
                        "[PERTENENCIA-OBSERVAR] {Motivo} | IMEI={Imei} Placa={Placa} RutaTrama={RutaTrama} " +
                        "RutasAutorizadas={RutasAut} RucToken={RucToken} RucAutoridad={RucAut}",
                        motivo, track.Imei, placaRegistrada, track.Route_id,
                        string.Join(",", vehiculo.Rutas), rucToken, vehiculo.Ruc);
                }
                else
                {
                    return new(false, motivo, TrackErrorCode.LicensePlateMismatch);
                }
            }
        }

        //validación de area LIMA y Callao
        if (!IsInLimaCallaoAreaPrecise(track.Latitude, track.Longitude))
        {
            return new(false, "Ubicación fuera del área de Lima y Callao");
        }


        //if (ageSeconds > _options.MaxTrackAgeSeconds)//cuando la trama es muy antigua
        //{
        //    return new(false, "Tiempo de recepción desfasado");
        //}

        var lastValue = await _cache.GetLastAsync(track.Imei, ct);
        if (lastValue != null)
        {
            var last = JsonSerializer.Deserialize<Track>(lastValue);
            if (last != null)
            {
                var diff = (track.ts - last.ts).TotalSeconds;
                if (diff > _options.MinTrackIntervalSeconds) // aquí tu regla
                {
                    //return new(false, $"Trama rechazada, última trama hace {diff}s");
                    tramaIsDesfasada = 1;
                }
            }
        }

        var arrDatosOperador = track.Operador.Split('|');
        var rucOperador = arrDatosOperador[1]; //RUC OPERADOR EMPRESA TRANSPORTE
        var nombreProveedorGPS = arrDatosOperador[0];
        // CREAR TRACK FINAL CON PLACA LIMPIA usando 'with'
        var trackFinal = track with
        {
            License_plate = placaRegistrada.Trim(),  // ← Placa canónica del catálogo (IMEI registrado)
            isTramaDesfasada = tramaIsDesfasada,
            Operador = rucOperador,
            emptransporteprovgps = rucOperador + "|" + nombreProveedorGPS,
            Origin = "WebSocket 2.0"
        };

        await _cache.UpsertLastAsync(trackFinal, ct);
        await _channel.Writer.WriteAsync(trackFinal, ct);

        return new(true);
    }


    // Método alternativo con validación más precisa usando polígono
    private static bool IsInLimaCallaoAreaPrecise(decimal latitude, decimal longitude)
    {
        // Puntos que definen el perímetro aproximado de Lima-Callao
        //var limaCallaoPolygon = new List<(decimal lat, decimal lon)>
        //{
        //    (-11.70m, -77.25m), // Noroeste (Ventanilla)
        //    (-11.70m, -76.70m), // Noreste (Chaclacayo)
        //    (-11.85m, -76.70m), // Este (Cieneguilla)
        //    (-12.20m, -76.75m), // Sureste (Pachacamac)
        //    (-12.35m, -76.85m), // Sur (Lurín)
        //    (-12.35m, -77.20m), // Suroeste (Punta Hermosa)
        //    (-12.05m, -77.25m), // Oeste (Callao)
        //    (-11.70m, -77.25m)  // Cierre del polígono
        //};


        var limaCallaoPolygon = new List<(decimal lat, decimal lon)>
        {
            (-11.63408m, -77.25243m), // Noroeste (Ventanilla)
            (-11.62938m, -76.71410m), // Noreste (Chaclacayo)
            (-11.81830m, -76.37764m), // Este (Cieneguilla)
            (-12.29169m, -76.46416m), // Sureste (Pachacamac)
            (-12.61622m, -76.65985m), // Sur (Lurín)
            (-12.35000m, -77.20000m), // Suroeste (Punta Hermosa)
            (-12.05000m, -77.25000m), // Oeste (Callao)
            (-11.63408m, -77.25243m), // Cierre del polígono
        };

        return IsPointInPolygon(latitude, longitude, limaCallaoPolygon);
    }

    // Algoritmo para verificar si un punto está dentro de un polígono
    private static bool IsPointInPolygon(decimal lat, decimal lon, List<(decimal lat, decimal lon)> polygon)
    {
        int intersections = 0;
        int vertices = polygon.Count;

        for (int i = 0; i < vertices - 1; i++)
        {
            var p1 = polygon[i];
            var p2 = polygon[i + 1];

            if (((p1.lat > lat) != (p2.lat > lat)) &&
                (lon < (p2.lon - p1.lon) * (lat - p1.lat) / (p2.lat - p1.lat) + p1.lon))
            {
                intersections++;
            }
        }

        return (intersections % 2) == 1;
    }

    private static string CleanAndValidatePeruvianLicensePlate(string licensePlate)
    {
        // Si es null o vacío, retornar null
        if (string.IsNullOrWhiteSpace(licensePlate))
            return null;

        // Limpiar: quitar guiones, espacios y convertir a mayúsculas
        var cleaned = licensePlate.Replace("-", "")
                                 .Replace(" ", "")
                                 .Trim()
                                 .ToUpperInvariant();

        // Validar que no esté vacío después de limpiar
        if (string.IsNullOrEmpty(cleaned))
            return null;

        // Validar formato específico para Perú
        if (!IsValidPeruvianPlate(cleaned))
            return null;

        return cleaned;
    }

    private static bool IsValidPeruvianPlate(string plate)
    {
        // Formatos válidos para placas peruanas:

        // 1. Formato antiguo: ABC-123 (3 letras + 3 números)
        if (Regex.IsMatch(plate, @"^[A-Z]{3}\d{3}$"))
            return true;

        // 2. Formato nuevo: ABC-1234 (3 letras + 4 números)
        if (Regex.IsMatch(plate, @"^[A-Z]{3}\d{4}$"))
            return true;

        // 3. Placas de servicio público: A1B-234 (formato mixto)
        if (Regex.IsMatch(plate, @"^[A-Z]\d[A-Z]\d{3}$"))
            return true;

        // 4. Placas especiales: 1 o 2 letras seguidas de números
        if (Regex.IsMatch(plate, @"^[A-Z]{1,2}\d{4,5}$"))
            return true;

        // 5. Placas diplomáticas: CD seguido de números
        if (Regex.IsMatch(plate, @"^CD\d{3,4}$"))
            return true;

        // 6. Placas oficiales: OF seguido de números
        if (Regex.IsMatch(plate, @"^OF\d{3,4}$"))
            return true;

        return false;
    }


}
