using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Options;
using StackExchange.Redis;
using System.Text.Json;

namespace Infrastructure.Redis;

public class RedisKmComercialCache : IKmComercialCache
{
    private readonly IConnectionMultiplexer _redis;
    private readonly IDatabase _db;
    private const string PREFIX = "km_comercial:";

    public RedisKmComercialCache(IOptions<RedisOptions> options)
    {
        
        _redis = ConnectionMultiplexer.Connect(options.Value.ConnectionString);
        _db = _redis.GetDatabase();
    }

    public async Task<EstadoKmComercialRedis?> GetEstadoAsync(string placa)
    {
        var json = await _db.StringGetAsync($"{PREFIX}{placa}");
        if (json.IsNullOrEmpty) return null;
        return JsonSerializer.Deserialize<EstadoKmComercialRedis>(json!);
    }

    public async Task SetEstadoAsync(string placa, EstadoKmComercialRedis estado)
    {
        var json = JsonSerializer.Serialize(estado);
        await _db.StringSetAsync($"{PREFIX}{placa}", json, TimeSpan.FromHours(12));
    }

    public async Task DeleteEstadoAsync(string placa)
    {
        await _db.KeyDeleteAsync($"{PREFIX}{placa}");
    }

    public async Task<List<string>> GetAllPlacasActivasAsync()
    {
        var server = _redis.GetServer(_redis.GetEndPoints().First());
        var keys = server.Keys(pattern: $"{PREFIX}*").ToList();
        return keys.Select(k => k.ToString().Replace(PREFIX, "")).ToList();
    }
}