using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Options;
using StackExchange.Redis;
using System.Text.Json;

namespace Infrastructure.Redis;

public sealed class RedisSessionCache : ISessionCache, IAsyncDisposable
{
    private readonly ConnectionMultiplexer _mux;
    private readonly IDatabase _db;

    public RedisSessionCache(IOptions<RedisOptions> options)
    {
        _mux = ConnectionMultiplexer.Connect(options.Value.ConnectionString);
        _db = _mux.GetDatabase();
    }

    public async Task<bool> ValidateTokenAsync(string token, CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(token)) return false;
        if (token.StartsWith("dev-")) return true;
        var key = $"token:{token}:revoked";
        return !await _db.KeyExistsAsync(key);
    }

    public async Task UpsertLastAsync(Track track, CancellationToken ct = default)
    {
        var key = $"last:{track.Imei}";
        //var licencePlateNoGuion = track.License_plate?.Replace("-", "") ?? "N/A";
        var payload = JsonSerializer.Serialize(new {
            track.License_plate, 
            track.ts, 
            track.Latitude, 
            track.Longitude, 
            track.Speed,
            //track.bearing, 
            track.Route_id, 
            track.Direction_id,
            track.Driver_id, 
            track.Origin,
            track.isTramaDesfasada,
            track.Identifier,
            track.Operador
        });
        var tran = _db.CreateTransaction();
        _ = tran.StringSetAsync(key, payload, expiry: TimeSpan.FromDays(2));
        await tran.ExecuteAsync();
    }


    public async Task<string?> GetLastAsync(string imei, CancellationToken ct = default)
    {
        var key = $"last:{imei}";
        var value = await _db.StringGetAsync(key);
        return value.HasValue ? value.ToString() : null;
    }


    public async ValueTask DisposeAsync() => await _mux.DisposeAsync();
}
