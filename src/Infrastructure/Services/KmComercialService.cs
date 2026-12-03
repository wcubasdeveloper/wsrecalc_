using Application.Abstractions;
using Domain.Entities;
using Domain.Utils;
using Microsoft.Extensions.Logging;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;

namespace Infrastructure.Services;

/// <summary>
/// Cálculo de KM comercial (subsidio).
///
/// Modelo:
///  - El viaje se identifica SOLO por TsInitialTrip (fechahora inicio viaje).
///    Un TsInitialTrip mayor = viaje nuevo; uno menor o igual al activo NO abre viaje
///    (se ignoran tramas viejas/desordenadas; esto evita la fragmentación / data basura).
///  - El KM comercial es la distancia REAL recorrida (Haversine) entre tramas consecutivas
///    del mismo viaje, contabilizada SOLO cuando el punto está dentro del corredor de 1 km.
///  - El corredor se evalúa contra AMBAS polilíneas (ida y vuelta); NO se usa el sentido
///    reportado por el dispositivo (lo mandan mal).
///  - El ancla es la PRIMERA trama del viaje (no se espera ninguna ventana de calibración).
///  - Saltos de GPS (&gt; MAX_KM_TRAMO) se descartan.
///
/// Invariantes (data contrarrestable):
///   TRAMAS_TOTAL (cabecera) == nº de trazas (detalle)
///   KM_COMERCIALES (cabecera) == Σ KM_TRAMO (detalle)
/// </summary>
public class KmComercialService : IKmComercialService
{
    private readonly IKmComercialCache _cache;
    private readonly IRutaGeometriaCache _rutaCache;
    private readonly IKmComercialServicioRepository _servicioRepo;
    private readonly ILogger<KmComercialService> _logger;

    private const double BUFFER_METROS = 1000.0;        // corredor: 1 km a cada lado
    private const double MAX_KM_TRAMO = 2.0;            // filtro anti-salto GPS
    private const double MIN_DISTANCIA_KM = 10.0 / 1000.0; // micro-movimiento (10 m)

    // Buffer de trazas para insertar en batch
    private static readonly Dictionary<string, List<KmTraza>> _bufferTrazas = new();
    private static readonly object _lockTrazas = new();

    // Snapshot del último estado de cada viaje ABIERTO tocado en el batch (Opción A:
    // refleja km/contadores en vivo en la cabecera al final de cada batch)
    private static readonly Dictionary<string, EstadoKmComercialRedis> _progresoPendiente = new();
    private static readonly object _lockProgreso = new();

    public KmComercialService(
        IKmComercialCache cache,
        IRutaGeometriaCache rutaCache,
        IKmComercialServicioRepository servicioRepo,
        ILogger<KmComercialService> logger)
    {
        _cache = cache;
        _rutaCache = rutaCache;
        _servicioRepo = servicioRepo;
        _logger = logger;
    }

    public async Task ProcesarTramaAsync(RouteValidationRequest trama, CancellationToken ct)
    {
        if (string.IsNullOrEmpty(trama.RutaCodigo)) return;

        var tsInitialTrip = trama.FechaHoraInicioViaje.ToUnixTimeMilliseconds();
        if (tsInitialTrip <= 0) return;

        var estado = await _cache.GetEstadoAsync(trama.Placa);

        // ══════════════════════════════════════════════════
        // CONTROL DE VIAJE POR TsInitialTrip (monótono)
        // ══════════════════════════════════════════════════
        if (estado != null)
        {
            if (tsInitialTrip < estado.TsInitialTrip)
            {
                // Trama vieja / desordenada / re-transmisión de un viaje anterior → ignorar
                return;
            }
            if (tsInitialTrip > estado.TsInitialTrip)
            {
                // Empieza un viaje nuevo → cerrar el anterior
                await CerrarServicioAsync(estado, "NUEVO_SERVICIO", ct);
                estado = null;
            }
            // tsInitialTrip == activo → continuar con el mismo viaje
        }

        var corredor = _rutaCache.GetCorredor(trama.RutaCodigo);
        if (corredor.Count == 0)
        {
            // Sin geometría no podemos validar el corredor: no se crea servicio
            return;
        }

        double lat = (double)trama.Latitude;
        double lon = (double)trama.Longitude;
        double dist = KmComercialCalculator.DistanciaMinimaACorredor(corredor, lat, lon);
        bool dentro = dist <= BUFFER_METROS;

        // ══════════════════════════════════════════════════
        // PRIMERA TRAMA DEL VIAJE → crear servicio + ancla
        // ══════════════════════════════════════════════════
        if (estado == null)
        {
            estado = new EstadoKmComercialRedis
            {
                Placa = trama.Placa,
                Imei = trama.Imei,
                RutaCodigo = trama.RutaCodigo,
                Sentido = trama.Sentido ?? "",   // informativo
                RucEmpresa = trama.RucEmpresa,
                DniConductor = trama.Conductor,
                TsInitialTrip = tsInitialTrip,
                HoraInicio = trama.FechaHoraInicioViaje,
                HoraUltimaTrama = trama.Timestamp,
                LatInicio = lat,
                LonInicio = lon,
                UltimaLat = lat,
                UltimaLon = lon,
                UltimoDentroBuffer = dentro,
                TramasTotal = 1,
                TramasEnRuta = dentro ? 1 : 0,
                TramasFueraRuta = dentro ? 0 : 1
            };

            estado.IdServicio = await _servicioRepo.IniciarServicioAsync(estado, ct);

            // Traza ancla (cuenta como trama #1, no aporta km)
            AgregarTrazaAlBuffer(trama.Placa, NuevaTraza(
                estado, trama, dentro, dist,
                kmTramo: 0, contabilizado: false,
                motivo: dentro ? "INICIO_VIAJE" : "INICIO_FUERA_BUFFER"));

            RegistrarProgreso(estado);
            await _cache.SetEstadoAsync(trama.Placa, estado);
            return;
        }

        // ══════════════════════════════════════════════════
        // TRAMA SIGUIENTE DEL MISMO VIAJE
        // ══════════════════════════════════════════════════
        estado.TramasTotal++;
        estado.HoraUltimaTrama = trama.Timestamp;

        double haversineKm = GeoUtils.HaversineDistance(
            estado.UltimaLat, estado.UltimaLon, lat, lon) / 1000.0;

        // KM total recorrido (informativo, filtrando saltos)
        if (haversineKm <= MAX_KM_TRAMO)
            estado.KmTotalesHaversine += haversineKm;

        double kmTramo = 0;
        bool contabilizado = false;
        string? motivo;

        if (!dentro)
        {
            estado.TramasFueraRuta++;
            motivo = "FUERA_BUFFER";
        }
        else
        {
            estado.TramasEnRuta++;

            if (!estado.UltimoDentroBuffer)
            {
                // Reentrada al corredor: el tramo cruzó fuera, no se contabiliza
                motivo = "REENTRADA";
            }
            else if (haversineKm > MAX_KM_TRAMO)
            {
                estado.TramasDescartadas++;
                motivo = "GPS_SALTO";
            }
            else if (haversineKm < MIN_DISTANCIA_KM && (trama.Velocidad ?? 0) == 0)
            {
                // Detenido / ruido GPS: no suma
                motivo = "VELOCIDAD_CERO";
            }
            else
            {
                kmTramo = haversineKm;
                estado.KmComerciales += kmTramo;
                contabilizado = true;
                motivo = null;
            }
        }

        // Avanzar el ancla SIEMPRE (incluido tras salto/fuera) para medir desde el punto actual
        estado.UltimaLat = lat;
        estado.UltimaLon = lon;
        estado.UltimoDentroBuffer = dentro;

        if (estado.IdServicio.HasValue)
        {
            AgregarTrazaAlBuffer(trama.Placa, NuevaTraza(
                estado, trama, dentro, dist, kmTramo, contabilizado, motivo));
        }

        RegistrarProgreso(estado);
        await _cache.SetEstadoAsync(trama.Placa, estado);
    }

    // ══════════════════════════════════════════════════
    // CIERRE DE SERVICIO
    // ══════════════════════════════════════════════════
    public async Task CerrarServicioAsync(
        EstadoKmComercialRedis estado, string motivo, CancellationToken ct)
    {
        try
        {
            // El cierre escribe la cabecera final: quitar de progreso en vivo
            lock (_lockProgreso) { _progresoPendiente.Remove(estado.Placa); }

            // Flush de trazas SIEMPRE antes de cerrar
            await FlushTrazasAsync(estado.Placa, ct);

            if (estado.IdServicio.HasValue)
            {
                await _servicioRepo.CerrarServicioAsync(estado, motivo, "CERRADO", ct);

                _logger.LogInformation(
                    "KM Comercial CERRADO - Placa:{placa} Ruta:{ruta} KmCom:{km:F3} " +
                    "Tramas:{tt} EnRuta:{ter} Fuera:{tfr} Desc:{td} Motivo:{mot}",
                    estado.Placa, estado.RutaCodigo, estado.KmComerciales,
                    estado.TramasTotal, estado.TramasEnRuta, estado.TramasFueraRuta,
                    estado.TramasDescartadas, motivo);
            }

            await _cache.DeleteEstadoAsync(estado.Placa);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error cerrando servicio KM comercial para {placa}", estado.Placa);
        }
    }

    // ══════════════════════════════════════════════════
    // HELPERS
    // ══════════════════════════════════════════════════
    private static KmTraza NuevaTraza(
        EstadoKmComercialRedis estado, RouteValidationRequest trama,
        bool dentro, double dist, double kmTramo, bool contabilizado, string? motivo)
    {
        return new KmTraza
        {
            IdServicio = estado.IdServicio ?? 0,
            Placa = trama.Placa,
            Imei = trama.Imei,
            CodigoRuta = trama.RutaCodigo,
            Sentido = estado.Sentido,            // informativo
            FechaHora = trama.Timestamp,
            Latitud = (double)trama.Latitude,
            Longitud = (double)trama.Longitude,
            Velocidad = (double?)trama.Velocidad,
            DentroBuffer = dentro,
            DistanciaRuta = dist,
            FraccionRuta = 0,                    // ya no se usa fracción
            KmTramo = kmTramo,
            KmAcumulado = estado.KmComerciales,
            Contabilizado = contabilizado,
            MotivoDescarte = motivo,
            TsInitialTrip = estado.TsInitialTrip
        };
    }

    // ══════════════════════════════════════════════════
    // PROGRESO EN VIVO DE CABECERA (Opción A)
    // ══════════════════════════════════════════════════
    private static void RegistrarProgreso(EstadoKmComercialRedis estado)
    {
        lock (_lockProgreso)
        {
            _progresoPendiente[estado.Placa] = estado;
        }
    }

    public async Task FlushProgresoCabecerasAsync(CancellationToken ct)
    {
        List<EstadoKmComercialRedis> estados;
        lock (_lockProgreso)
        {
            if (_progresoPendiente.Count == 0) return;
            estados = _progresoPendiente.Values.ToList();
            _progresoPendiente.Clear();
        }

        try
        {
            await _servicioRepo.ActualizarProgresoBatchAsync(estados, ct);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error actualizando progreso en vivo de {Count} cabeceras", estados.Count);
        }
    }

    // ══════════════════════════════════════════════════
    // BUFFER DE TRAZAS (insert en batch)
    // ══════════════════════════════════════════════════
    private void AgregarTrazaAlBuffer(string placa, KmTraza traza)
    {
        lock (_lockTrazas)
        {
            if (!_bufferTrazas.TryGetValue(placa, out var lista))
            {
                lista = new List<KmTraza>();
                _bufferTrazas[placa] = lista;
            }
            lista.Add(traza);
        }
    }

    private async Task FlushTrazasAsync(string placa, CancellationToken ct)
    {
        List<KmTraza>? trazas;
        lock (_lockTrazas)
        {
            _bufferTrazas.TryGetValue(placa, out trazas);
            _bufferTrazas.Remove(placa);
        }

        if (trazas != null && trazas.Count > 0)
            await _servicioRepo.InsertBatchTrazaAsync(trazas, ct);
    }

    public async Task FlushAllTrazasAsync(CancellationToken ct)
    {
        Dictionary<string, List<KmTraza>> copia;

        lock (_lockTrazas)
        {
            if (_bufferTrazas.Count == 0) return;
            copia = new Dictionary<string, List<KmTraza>>(_bufferTrazas);
            _bufferTrazas.Clear();
        }

        var todas = copia.SelectMany(kv => kv.Value).ToList();
        if (todas.Count == 0) return;

        try
        {
            await _servicioRepo.InsertBatchTrazaAsync(todas, ct);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error en flush batch de {Count} trazas KM comercial", todas.Count);
        }
    }
}
