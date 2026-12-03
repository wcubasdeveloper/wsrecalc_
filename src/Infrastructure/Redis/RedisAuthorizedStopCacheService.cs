using Application.Abstractions;
using Domain.Entities;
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

public class RedisAuthorizedStopCacheService : IAuthorizedStopCacheService
{
    private const string CacheKey = "cat:paraderos_autorizados";
    private static readonly TimeSpan Ttl = TimeSpan.FromHours(6);

    private readonly IConnectionMultiplexer _redis;
    private readonly IAuthorizedStopRepository _repository;
    private readonly ILogger<RedisAuthorizedStopCacheService> _logger;
    private readonly IDatabase _db;


    public RedisAuthorizedStopCacheService(IOptions<RedisOptions> options,
        IAuthorizedStopRepository repository,
        ILogger<RedisAuthorizedStopCacheService> logger)
    {
        _redis = ConnectionMultiplexer.Connect(options.Value.ConnectionString);
        _repository = repository;
        _logger = logger;
        _db = _redis.GetDatabase();

    }

    public async Task<IReadOnlyList<AuthorizedStop>> GetStopsAsync(CancellationToken ct = default)
    {
       
        var cached = await _db.StringGetAsync(CacheKey);

        if (!cached.IsNull)
            return JsonSerializer.Deserialize<List<AuthorizedStop>>(cached!)!
                                 .AsReadOnly();

        _logger.LogInformation("Cache miss paraderos → consultando Oracle...");
        var stops = await _repository.GetAllAsync(ct);

        await _db.StringSetAsync(CacheKey, JsonSerializer.Serialize(stops), Ttl);

        _logger.LogInformation("{Count} paraderos cacheados por {H}h", stops.Count, Ttl.TotalHours);
        return stops;
    }

    public async Task RefreshAsync(CancellationToken ct = default)
    {
        await _db.KeyDeleteAsync(CacheKey);
        await GetStopsAsync(ct);
        _logger.LogInformation("Cache de paraderos refrescado");
    }
}