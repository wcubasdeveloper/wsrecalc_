using Application.Abstractions;
using Domain.Utils;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Npgsql;
using StackExchange.Redis;


namespace Infrastructure.Postgres;

/// <summary>
/// Repositorio para consultar la red vial de PostGIS (base_sig.red_vial).
/// Dado un punto GPS, retorna el nombre de la vía más cercana.
/// 
/// Incluye cache Redis por geohash para evitar consultas repetidas a PostGIS.
/// La primera vez que se consulta un punto en una zona, va a PostGIS.
/// Las siguientes 24 horas lo resuelve desde Redis en < 1ms.
/// 
/// Tu tabla en PostGIS:
///   base_sig.red_vial (the_geom MULTILINESTRING EPSG:32718, osm_nombre VARCHAR)
/// </summary>
public class RedVialRepository : IRedVialRepository
{
    private readonly IConnectionMultiplexer _cxredis;

    private readonly IDatabase _redis;
    private readonly ILogger<RedVialRepository> _logger;
    private readonly string _connectionString;

    private const string CACHE_PREFIX = "via:nombre:";
    private static readonly TimeSpan CACHE_TTL = TimeSpan.FromHours(24);

    public RedVialRepository(
        ILogger<RedVialRepository> logger,
        IOptions<PostgresOptions> options,
        IOptions<RedisOptions> optionsRedis)
    {
        _cxredis = ConnectionMultiplexer.Connect(optionsRedis.Value.ConnectionString);
        _redis = _cxredis.GetDatabase();
      
        _logger = logger;
        _connectionString = options.Value.ConnectionString;
    }

    public async Task<string?> GetNombreViaCercanaAsync(double lat, double lon)
    {
        // ═══════════════════════════════════════
        // 1. BUSCAR EN CACHE REDIS (por geohash)
        // ═══════════════════════════════════════
        var geohash = GeohashUtil.Encode(lat, lon, 7);
        var cacheKey = $"{CACHE_PREFIX}{geohash}";

        try
        {
            var cached = await _redis.StringGetAsync(cacheKey);
            if (!cached.IsNullOrEmpty)
            {
                return cached.ToString();
            }
        }
        catch (Exception ex)
        {
            _logger.LogWarning(ex, "Error leyendo cache Redis para vía, continuando con PostGIS");
        }

        // ═══════════════════════════════════════
        // 2. CONSULTAR POSTGIS
        // ═══════════════════════════════════════
        // Transforma el punto GPS (WGS84/4326) a UTM zona 18S (32718)
        // que es la proyección de tus geometrías en base_sig.red_vial
        const string sql = @"
            SELECT osm_nombre 
            FROM  red_vial
            WHERE osm_nombre IS NOT NULL
              AND osm_nombre <> ''
              AND ST_DWithin(
                  the_geom,
                  ST_Transform(ST_SetSRID(ST_MakePoint(@lon, @lat), 4326), 32718),
                  50
              )
            ORDER BY ST_Distance(
                the_geom,
                ST_Transform(ST_SetSRID(ST_MakePoint(@lon, @lat), 4326), 32718)
            )
            LIMIT 1;";

        string? nombre = null;

        try
        {
            await using var conn = new NpgsqlConnection(_connectionString);
            await conn.OpenAsync();
            await using var cmd = new NpgsqlCommand(sql, conn);
            cmd.Parameters.AddWithValue("@lat", lat);
            cmd.Parameters.AddWithValue("@lon", lon);
            var result = await cmd.ExecuteScalarAsync();
            nombre = result?.ToString();
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error consultando PostGIS para vía cercana en {Lat},{Lon}", lat, lon);
            return null;
        }

        // ═══════════════════════════════════════
        // 3. GUARDAR EN CACHE REDIS
        // ═══════════════════════════════════════
        if (!string.IsNullOrEmpty(nombre))
        {
            try
            {
                await _redis.StringSetAsync(cacheKey, nombre, CACHE_TTL);
            }
            catch (Exception ex)
            {
                _logger.LogWarning(ex, "Error guardando en cache Redis para vía");
            }
        }

        return nombre;
    }
}