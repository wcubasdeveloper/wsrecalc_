using Application.Abstractions;
using Domain.Entities;
using Domain.Utils;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using StackExchange.Redis;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;

namespace Infrastructure.Redis;

/// <summary>
/// Cache Redis para posiciones de buses agrupadas por zona geográfica (Geohash).
/// 
/// Estructura en Redis:
///   zone:{geohash}         → Hash { placa: JSON(BusPosicion) }   (TTL: 15 min)
///   bus:zone:{placa}        → String "zone:{geohash}"             (TTL: 15 min, referencia para limpieza)
///   headway:cooldown:{placaA}:{placaB} → String "1"              (TTL: 5 min, evita alertas repetidas)
///
/// Ejemplo:
///   zone:6mk6b2x → { "ABC-123": "{...}", "XYZ-789": "{...}" }
///   bus:zone:ABC-123 → "zone:6mk6b2x"
/// </summary>
public class RedisHeadwayCache : IHeadwayCache
{
    private readonly IConnectionMultiplexer _redis;
    private readonly IDatabase _db;
    private readonly ILogger<RedisHeadwayCache> _logger;

    private const string ZONE_PREFIX = "zone:";
    private const string BUS_ZONE_PREFIX = "bus:zone:";
    private const string COOLDOWN_PREFIX = "headway:cooldown:";

    private static readonly TimeSpan TTL_ZONE = TimeSpan.FromMinutes(15);
    private static readonly TimeSpan TTL_COOLDOWN = TimeSpan.FromMinutes(5);

    /// <summary>Máxima antigüedad de un track para considerarlo válido (5 minutos)</summary>
    private const long MAX_EDAD_MS = 300_000;

    public RedisHeadwayCache(IOptions<RedisOptions> options, ILogger<RedisHeadwayCache> logger)
    {
        _redis = ConnectionMultiplexer.Connect(options.Value.ConnectionString);
        _db = _redis.GetDatabase();
        _logger = logger;
    }

    public async Task ActualizarPosicionBusAsync(string placa, BusPosicion posicion)
    {
        try
        {
            var geohash = GeohashUtil.Encode(posicion.Latitud, posicion.Longitud);
            var newZoneKey = $"{ZONE_PREFIX}{geohash}";
            var busZoneKey = $"{BUS_ZONE_PREFIX}{placa}";

            // 1. Obtener zona anterior del bus
            var prevZoneKey = await _db.StringGetAsync(busZoneKey);

            // 2. Si cambió de zona, borrar de la anterior
            if (!prevZoneKey.IsNullOrEmpty && prevZoneKey.ToString() != newZoneKey)
            {
                await _db.HashDeleteAsync(prevZoneKey.ToString(), placa);
            }

            // 3. Serializar y guardar en la nueva zona
            var json = JsonSerializer.Serialize(posicion);

            // Usar pipeline para enviar todos los comandos juntos (más eficiente)
            var batch = _db.CreateBatch();

            var t1 = batch.HashSetAsync(newZoneKey, placa, json);
            var t2 = batch.KeyExpireAsync(newZoneKey, TTL_ZONE);
            var t3 = batch.StringSetAsync(busZoneKey, newZoneKey, TTL_ZONE);

            batch.Execute();
            await Task.WhenAll(t1, t2, t3);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error actualizando posición de bus {Placa} en Redis", placa);
        }
    }

    public async Task<List<BusPosicion>> GetBusesCercanosAsync(
        double lat, double lon, string placaExcluir)
    {
        var buses = new List<BusPosicion>();

        try
        {
            // Buscar en el geohash actual + 8 vecinos (evita efecto borde)
            var geohashes = GeohashUtil.GetNeighbors(lat, lon);
            var ahora = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();

            foreach (var gh in geohashes)
            {
                var key = $"{ZONE_PREFIX}{gh}";
                var entries = await _db.HashGetAllAsync(key);

                foreach (var entry in entries)
                {
                    // Excluir el bus actual
                    if (entry.Name == placaExcluir) continue;

                    try
                    {
                        var posicion = JsonSerializer.Deserialize<BusPosicion>(entry.Value!);
                        if (posicion == null) continue;

                        // Ignorar posiciones antiguas (más de 5 minutos sin transmitir)
                        if (ahora - posicion.TsUnixMs > MAX_EDAD_MS) continue;

                        buses.Add(posicion);
                    }
                    catch (JsonException)
                    {
                        // Dato corrupto en Redis, ignorar
                    }
                }
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error obteniendo buses cercanos en Redis");
        }

        return buses;
    }

    public async Task RemoverBusAsync(string placa)
    {
        try
        {
            var busZoneKey = $"{BUS_ZONE_PREFIX}{placa}";
            var zoneKey = await _db.StringGetAsync(busZoneKey);

            if (!zoneKey.IsNullOrEmpty)
            {
                await _db.HashDeleteAsync(zoneKey.ToString(), placa);
            }

            await _db.KeyDeleteAsync(busZoneKey);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error removiendo bus {Placa} de Redis", placa);
        }
    }

    /// <summary>
    /// Verifica si ya se generó una alerta para esta pareja de buses recientemente (cooldown 5 min).
    /// Evita generar alertas repetidas cada 20 segundos para los mismos 2 buses.
    /// </summary>
    public async Task<bool> ExisteCooldownAsync(string placaA, string placaB)
    {
        // Ordenar placas para que A-B y B-A usen la misma key
        var pair = string.CompareOrdinal(placaA, placaB) < 0
            ? $"{placaA}:{placaB}"
            : $"{placaB}:{placaA}";

        return await _db.KeyExistsAsync($"{COOLDOWN_PREFIX}{pair}");
    }

    /// <summary>
    /// Establece cooldown de 5 minutos para esta pareja de buses.
    /// </summary>
    public async Task SetCooldownAsync(string placaA, string placaB)
    {
        var pair = string.CompareOrdinal(placaA, placaB) < 0
            ? $"{placaA}:{placaB}"
            : $"{placaB}:{placaA}";

        await _db.StringSetAsync($"{COOLDOWN_PREFIX}{pair}", "1", TTL_COOLDOWN);
    }
}
