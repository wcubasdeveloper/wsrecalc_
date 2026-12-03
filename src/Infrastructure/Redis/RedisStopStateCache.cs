using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Options;
using StackExchange.Redis;
using System.Text.Json;

namespace Infrastructure.Redis;

public class RedisStopStateCache : IStopStateCache
{
    private static readonly TimeSpan Ttl = TimeSpan.FromHours(12);
    private readonly IConnectionMultiplexer _redis;
    private readonly IDatabase _db;

    public RedisStopStateCache(IOptions<RedisOptions> options)
    {
        _redis = ConnectionMultiplexer.Connect(options.Value.ConnectionString);
        _db = _redis.GetDatabase();
    } 

    private static string Key(string imei) => $"stopstate:{imei}";

    public async Task<StopState?> GetAsync(string imei, CancellationToken ct = default)
    {
        var val = await _db.StringGetAsync(Key(imei));
        return val.IsNull ? null : JsonSerializer.Deserialize<StopState>(val!);
    }

    public async Task SetAsync(string imei, StopState state, CancellationToken ct = default)
        => await _db.StringSetAsync(Key(imei), JsonSerializer.Serialize(state), Ttl);

    public async Task RemoveAsync(string imei, CancellationToken ct = default)
        => await _db.KeyDeleteAsync(Key(imei));
}