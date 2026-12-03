using Application.Abstractions;
using Domain.Entities;
using Domain.Utils;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Redis;

public class RutaGeometriaCache : IRutaGeometriaCache
{
    private readonly IServiceProvider _serviceProvider;
    private readonly ILogger<RutaGeometriaCache> _logger;
    private volatile Dictionary<string, RutaGeometria> _rutas = new();
    // Índice por código de ruta -> polilíneas de todos los sentidos (corredor)
    private volatile Dictionary<string, List<RutaGeometria>> _corredores = new();

    public int TotalRutasCargadas => _rutas.Count;

    public RutaGeometriaCache(IServiceProvider sp, ILogger<RutaGeometriaCache> logger)
    {
        _serviceProvider = sp;
        _logger = logger;
    }

    public async Task CargarTodasAsync(CancellationToken ct)
    {
        try
        {
            using var scope = _serviceProvider.CreateScope();
            var repo = scope.ServiceProvider.GetRequiredService<IRutaGeometriaRepository>();

            var puntosBd = await repo.ObtenerPuntosRutasAsync(ct);
            var nuevasRutas = new Dictionary<string, RutaGeometria>();

            foreach (var grupo in puntosBd.GroupBy(p => $"{p.RutaCodigo}|{p.Sentido}"))
            {
                var puntos = grupo.OrderBy(p => p.Orden).ToList();
                var partes = grupo.Key.Split('|');

                var rutaGeo = new RutaGeometria
                {
                    RutaCodigo = partes[0],
                    Sentido = partes[1],
                    Puntos = new List<PuntoRuta>()
                };

                double acumulado = 0;

                for (int i = 0; i < puntos.Count; i++)
                {
                    if (i > 0)
                    {
                        acumulado += GeoUtils.HaversineDistance(
                            puntos[i - 1].Lat, puntos[i - 1].Lon,
                            puntos[i].Lat, puntos[i].Lon
                        ) / 1000.0; // metros a km
                    }

                    rutaGeo.Puntos.Add(new PuntoRuta
                    {
                        Lat = puntos[i].Lat,
                        Lon = puntos[i].Lon,
                        DistanciaAcumuladaKm = acumulado
                    });
                }

                rutaGeo.LargoTotalKm = acumulado;

                // Fracción de cada punto (se conserva como dato informativo)
                if (acumulado > 0)
                {
                    foreach (var p in rutaGeo.Puntos)
                    {
                        p.Fraccion = p.DistanciaAcumuladaKm / acumulado;
                    }
                }

                nuevasRutas[grupo.Key] = rutaGeo;
            }

            // Construir índice de corredores (todas las polilíneas por código de ruta)
            var nuevosCorredores = nuevasRutas.Values
                .GroupBy(r => r.RutaCodigo)
                .ToDictionary(g => g.Key, g => g.ToList());

            _rutas = nuevasRutas;
            _corredores = nuevosCorredores;

            _logger.LogInformation(
                "RutaGeometriaCache: Cargadas {count} polilíneas en {corr} corredores",
                _rutas.Count, _corredores.Count);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error cargando geometrías de rutas en memoria");
        }
    }

    public RutaGeometria? GetRuta(string rutaCodigo, string sentido)
    {
        // Normalizar sentido: direction_id 1="I", 2="V"
        var sentidoNorm = sentido switch
        {
            "1" or "IDA" or "I" => "I",
            "2" or "RET" or "VUELTA" or "V" => "V",
            _ => sentido
        };

        _rutas.TryGetValue($"{rutaCodigo}|{sentidoNorm}", out var ruta);
        return ruta;
    }

    public IReadOnlyList<RutaGeometria> GetCorredor(string rutaCodigo)
    {
        if (_corredores.TryGetValue(rutaCodigo, out var lista))
            return lista;
        return Array.Empty<RutaGeometria>();
    }
}
