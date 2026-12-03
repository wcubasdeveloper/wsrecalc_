using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using StackExchange.Redis;

namespace Infrastructure.Redis;

/// <summary>
/// Caché Redis del catálogo IMEI → {PLACA, RUC, RUTAS} (vehículos de monitoreo activos).
/// Almacena un HASH "cat:vehiculos_monitoreo" (MISMA clave que antes; solo el valor se enriquece).
/// Valor por campo (IMEI): "PLACA|RUC|RUTA1,RUTA2" (RUC y RUTAS pueden venir vacíos).
/// El refresco lo realiza un worker; si la clave aún no existe, hace carga perezosa la primera vez.
/// </summary>
public class RedisVehiculoMonitoreoCache : IVehiculoMonitoreoCache
{
    private const string Key = "cat:vehiculos_monitoreo";

    private readonly IConnectionMultiplexer _redis;
    private readonly IDatabase _db;
    private readonly IVehiculoMonitoreoRepository _repository;
    private readonly ILogger<RedisVehiculoMonitoreoCache> _logger;
    private readonly SemaphoreSlim _gate = new(1, 1);

    public RedisVehiculoMonitoreoCache(
        IOptions<RedisOptions> options,
        IVehiculoMonitoreoRepository repository,
        ILogger<RedisVehiculoMonitoreoCache> logger)
    {
        _redis = ConnectionMultiplexer.Connect(options.Value.ConnectionString);
        _db = _redis.GetDatabase();
        _repository = repository;
        _logger = logger;
    }

    public async Task<string?> GetPlacaByImeiAsync(string imei, CancellationToken ct = default)
    {
        var v = await GetVehiculoByImeiAsync(imei, ct);
        return v?.Placa;
    }

    public async Task<VehiculoMonitoreoInfo?> GetVehiculoByImeiAsync(string imei, CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(imei)) return null;

        // Carga perezosa si el catálogo aún no está en Redis.
        // Si la carga falla (p.ej. Oracle caído con caché fría), no se propaga:
        // HashGet devolverá null y la trama se rechaza de forma controlada (fail-closed).
        if (!await _db.KeyExistsAsync(Key))
        {
            try { await EnsureLoadedAsync(ct); }
            catch (Exception ex) { _logger.LogError(ex, "No se pudo cargar el catálogo de vehículos (caché fría)"); }
        }

        var raw = await _db.HashGetAsync(Key, imei.Trim());
        if (raw.IsNullOrEmpty) return null;

        return Parse(raw.ToString());
    }

    private static VehiculoMonitoreoInfo Parse(string raw)
    {
        // Formato NUEVO (enriquecido): "PLACA|RUC|RUTA1,RUTA2" (siempre lleva '|').
        // Formato VIEJO (transición de despliegue): "PLACA" (sin '|') -> Enriquecido=false.
        bool enriquecido = raw.Contains('|');
        if (!enriquecido)
            return new VehiculoMonitoreoInfo(raw, null, Array.Empty<string>(), Enriquecido: false);

        var parts = raw.Split('|');
        var placa = parts.Length > 0 ? parts[0] : string.Empty;
        var ruc = parts.Length > 1 && !string.IsNullOrWhiteSpace(parts[1]) ? parts[1] : null;
        var rutas = parts.Length > 2 && !string.IsNullOrWhiteSpace(parts[2])
            ? parts[2].Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            : Array.Empty<string>();
        return new VehiculoMonitoreoInfo(placa, ruc, rutas, Enriquecido: true);
    }

    private async Task EnsureLoadedAsync(CancellationToken ct)
    {
        await _gate.WaitAsync(ct);
        try
        {
            if (await _db.KeyExistsAsync(Key)) return; // otro hilo ya cargó
            await RefreshAsync(ct);
        }
        finally
        {
            _gate.Release();
        }
    }

    public async Task RefreshAsync(CancellationToken ct = default)
    {
        var map = await _repository.GetAllActivosAsync(ct);

        if (map.Count == 0)
        {
            // No pisar la caché existente con un catálogo vacío (posible error/transitorio)
            _logger.LogWarning("Catálogo de vehículos vacío; se mantiene la caché actual.");
            return;
        }

        // Reconstrucción atómica: cargar a una clave temporal y renombrar
        var tmp = Key + ":tmp";
        await _db.KeyDeleteAsync(tmp);

        var entries = map.Select(kv =>
        {
            var v = kv.Value;
            var value = $"{v.Placa}|{v.Ruc}|{string.Join(',', v.Rutas)}";
            return new HashEntry(kv.Key, value);
        }).ToArray();

        await _db.HashSetAsync(tmp, entries);
        await _db.KeyRenameAsync(tmp, Key); // swap atómico

        _logger.LogInformation("Caché vehículos monitoreo actualizada: {n} IMEIs", map.Count);
    }
}
