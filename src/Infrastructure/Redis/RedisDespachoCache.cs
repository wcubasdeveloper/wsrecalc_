using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Options;
using StackExchange.Redis;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;

namespace Infrastructure.Redis;
public class RedisDespachoCache : IDespachoCache, IAsyncDisposable
{
    private readonly IConnectionMultiplexer _redis;
    private readonly IDatabase _db;
    private const string VIAJE_PREFIX = "viaje:";
    private const string CHECKPOINT_PREFIX = "checkpoints:";

    public RedisDespachoCache(IOptions<RedisOptions> options)
    {
        _redis = ConnectionMultiplexer.Connect(options.Value.ConnectionString);
        _db = _redis.GetDatabase();
    }

    #region Checkpoints

    public async Task<List<CheckpointRedis>> GetCheckpointsAsync(string rutaCodigo, string sentido)
    {
        var key = $"{CHECKPOINT_PREFIX}{rutaCodigo}:{sentido}";
        var json = await _db.StringGetAsync(key);

        if (json.IsNullOrEmpty)
            return new List<CheckpointRedis>();

        return JsonSerializer.Deserialize<List<CheckpointRedis>>(json!) ?? new List<CheckpointRedis>();
    }

    public async Task SetCheckpointsAsync(string rutaCodigo, string sentido, List<CheckpointRedis> checkpoints, TimeSpan? expiry = null)
    {
        var key = $"{CHECKPOINT_PREFIX}{rutaCodigo}:{sentido}";
        var json = JsonSerializer.Serialize(checkpoints);
        await _db.StringSetAsync(key, json, expiry ?? TimeSpan.FromHours(6));
    }

    #endregion

    #region Estado Viaje

    public async Task<EstadoViajeRedis?> GetEstadoViajeAsync(string placa)
    {
        var key = $"{VIAJE_PREFIX}{placa}";
        var json = await _db.StringGetAsync(key);

        if (json.IsNullOrEmpty)
            return null;

        return JsonSerializer.Deserialize<EstadoViajeRedis>(json!);
    }

    public async Task SetEstadoViajeAsync(string placa, EstadoViajeRedis estado, TimeSpan? expiry = null)
    {
        var key = $"{VIAJE_PREFIX}{placa}";
        var json = JsonSerializer.Serialize(estado);

        // Expira en 8 horas por defecto (tiempo máximo de un viaje)
        await _db.StringSetAsync(key, json, expiry ?? TimeSpan.FromHours(8));

        // Agregar a set de viajes activos
        await _db.SetAddAsync("viajes_activos", placa);
    }

    public async Task DeleteEstadoViajeAsync(string placa)
    {
        var key = $"{VIAJE_PREFIX}{placa}";
        await _db.KeyDeleteAsync(key);
        await _db.SetRemoveAsync("viajes_activos", placa);
    }

    public async Task<List<string>> GetAllViajesEnCursoKeysAsync()
    {
        var members = await _db.SetMembersAsync("viajes_activos");
        return members.Select(m => m.ToString()).ToList();
    }

    #endregion

    public async ValueTask DisposeAsync() => await _redis.DisposeAsync();

}

