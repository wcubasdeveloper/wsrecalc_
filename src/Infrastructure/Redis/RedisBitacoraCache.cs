using Application.Abstractions;
using Domain.Common;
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

public class RedisBitacoraCache : IBitacoraCache
{
    private readonly IConnectionMultiplexer _redis;
    private readonly IDatabase _db;
    private const string VALIDATED_PREFIX = "track:validated:";

    public RedisBitacoraCache(IOptions<RedisOptions> options)
    {
        _redis = ConnectionMultiplexer.Connect(options.Value.ConnectionString);
        _db = _redis.GetDatabase();
    }

    public async Task SetUltimaTramaValidadaAsync(string imei, TramaValidada trama)
    {
        var key = $"{VALIDATED_PREFIX}{imei}";
        var json = JsonSerializer.Serialize(trama);
        await _db.StringSetAsync(key, json, TimeSpan.FromHours(24));
    }

    public async Task<TramaValidada?> GetUltimaTramaValidadaAsync(string imei)
    {
        var key = $"{VALIDATED_PREFIX}{imei}";
        var json = await _db.StringGetAsync(key);
        if (json.IsNullOrEmpty) return null;
        return JsonSerializer.Deserialize<TramaValidada>(json!);
    }
}
