using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Npgsql;


namespace Infrastructure.Postgres;

public class PostgresCheckpointRepository : ICheckpointRepository
{
    private readonly string _connectionString;
    private readonly ILogger<PostgresCheckpointRepository> _logger;

    public PostgresCheckpointRepository(
        IConfiguration configuration,
        IOptions<PostgresOptions> options,
        ILogger<PostgresCheckpointRepository> logger)
    {
        _connectionString = options.Value.ConnectionString;
        _logger = logger;
    }

    public async Task<List<Checkpoint>> GetByRutaAsync(string rutaCodigo, string sentido, CancellationToken ct)
    {
        var checkpoints = new List<Checkpoint>();

        const string sql = @"
            SELECT id, orden, tipo, nombre, latitud, longitud, radio_metros
            FROM checkpoint_ruta
            WHERE ruta_codigo = @rutaCodigo 
              AND sentido = @sentido 
              AND activo = TRUE
            ORDER BY orden";

        await using var conn = new NpgsqlConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new NpgsqlCommand(sql, conn);
        cmd.Parameters.AddWithValue("rutaCodigo", rutaCodigo);
        cmd.Parameters.AddWithValue("sentido", sentido);

        await using var reader = await cmd.ExecuteReaderAsync(ct);

        while (await reader.ReadAsync(ct))
        {
            checkpoints.Add(new Checkpoint
            {
                Id = reader.GetInt32(0),
                Orden = reader.GetInt32(1),
                Tipo = reader.GetString(2),
                Nombre = reader.IsDBNull(3) ? null : reader.GetString(3),
                Latitud = reader.GetDouble(4),
                Longitud = reader.GetDouble(5),
                RadioMetros = reader.GetInt32(6)
            });
        }

        _logger.LogDebug("Obtenidos {count} checkpoints para ruta {ruta}:{sentido}",
            checkpoints.Count, rutaCodigo, sentido);

        return checkpoints;
    }
}
