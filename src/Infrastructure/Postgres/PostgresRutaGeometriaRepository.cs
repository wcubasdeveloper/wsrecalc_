using Application.Abstractions;
using Infrastructure.Options;
using Microsoft.Extensions.Options;
using Npgsql;

namespace Infrastructure.Postgres;

public class PostgresRutaGeometriaRepository : IRutaGeometriaRepository
{
    private readonly string _connectionString;

    public PostgresRutaGeometriaRepository(IOptions<PostgresOptions> options)
    {
        _connectionString = options.Value.ConnectionString;
    }

    public async Task<List<PuntoRutaDto>> ObtenerPuntosRutasAsync(CancellationToken ct)
    {
        var puntos = new List<PuntoRutaDto>();

        await using var conn = new NpgsqlConnection(_connectionString);
        await conn.OpenAsync(ct);

        // Extraer puntos de cada polilínea
        var sql = @"
            SELECT 
                t.ruta_codigo,
                CASE t.ssentido 
                    WHEN 'I' THEN 'I' 
                    WHEN 'V' THEN 'V' 
                    ELSE t.ssentido 
                END AS sentido,
                (dp).path[1] AS orden,
                ST_Y((dp).geom) AS lat,
                ST_X((dp).geom) AS lon
            FROM tbrutarecorridotregular t,
                 LATERAL ST_DumpPoints(t.polylinea_recorrido) AS dp
            WHERE t.id_estado = 1
            ORDER BY t.ruta_codigo, t.ssentido, (dp).path[1]";

        await using var cmd = new NpgsqlCommand(sql, conn);
        await using var reader = await cmd.ExecuteReaderAsync(ct);

        while (await reader.ReadAsync(ct))
        {
            puntos.Add(new PuntoRutaDto(
                RutaCodigo: reader.GetString(0),
                Sentido: reader.GetString(1),
                Orden: reader.GetInt32(2),
                Lat: reader.GetDouble(3),
                Lon: reader.GetDouble(4)
            ));
        }

        return puntos;
    }
}