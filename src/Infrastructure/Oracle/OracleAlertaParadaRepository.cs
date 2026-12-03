using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Oracle;

public class OracleAlertaParadaRepository : IAlertaParadaRepository
{
    private readonly string _connectionString;

    public OracleAlertaParadaRepository(IOptions<OracleOptions> options)
        => _connectionString = options.Value.ConnectionString;

    public async Task InsertAsync(AlertaParadaNoAutorizada a, CancellationToken ct = default)
    {
        const string sql = """
            INSERT INTO GPS_ALERTA_PARADA (
                ALERT_ID, PLACA, IMEI, RUC_EMPRESA, CODIGO_RUTA,
                SENTIDO, CONDUCTOR, LATITUDE, LONGITUDE,
                DISTRITO_APROXIMADO, STOP_STARTED_AT, DETECTED_AT,
                STOPPED_DURATION_SECONDS, PARADERO_MAS_CERCANO_ID,
                PARADERO_MAS_CERCANO_NOMBRE, PARADERO_INTERSECCION,
                DISTANCIA_PARADERO_METROS, NORMA_INFRINGIDA,
                ESTADO, FECHA_HORA_INICIO_VIAJE
            ) VALUES (
                :alertId, :placa, :imei, :rucEmpresa, :codigoRuta,
                :sentido, :conductor, :latitude, :longitude,
                :distrito, :stopStartedAt, :detectedAt,
                :duracionSeg, :paraderoId,
                :paraderoNombre, :paraderoInterseccion,
                :distancia, :norma,
                'ACTIVA', :fechaInicioViaje
            )
        """;

        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);
        await using var cmd = new OracleCommand(sql, conn) { BindByName = true };

        cmd.Parameters.Add(new OracleParameter("alertId", a.AlertId));
        cmd.Parameters.Add(new OracleParameter("placa", a.Placa));
        cmd.Parameters.Add(new OracleParameter("imei", a.Imei));
        cmd.Parameters.Add(new OracleParameter("rucEmpresa", ToDb(a.RucEmpresa)));
        cmd.Parameters.Add(new OracleParameter("codigoRuta", ToDb(a.CodigoRuta)));
        cmd.Parameters.Add(new OracleParameter("sentido", ToDb(a.Sentido)));
        cmd.Parameters.Add(new OracleParameter("conductor", ToDb(a.Conductor)));
        cmd.Parameters.Add(new OracleParameter("latitude", a.Latitude));
        cmd.Parameters.Add(new OracleParameter("longitude", a.Longitude));
        cmd.Parameters.Add(new OracleParameter("distrito", ToDb(a.DistritoAproximado)));
        cmd.Parameters.Add(new OracleParameter("stopStartedAt", a.StopStartedAt.LocalDateTime));
        cmd.Parameters.Add(new OracleParameter("detectedAt", a.DetectedAt.LocalDateTime));
        cmd.Parameters.Add(new OracleParameter("duracionSeg", a.StoppedDurationSeconds));
        cmd.Parameters.Add(new OracleParameter("paraderoId", ToDb(a.ParaderoMasCercanoId)));
        cmd.Parameters.Add(new OracleParameter("paraderoNombre", ToDb(a.ParaderoMasCercanoNombre)));
        cmd.Parameters.Add(new OracleParameter("paraderoInterseccion", ToDb(a.ParaderoInterseccion)));
        cmd.Parameters.Add(new OracleParameter("distancia", ToDb(a.DistanciaParaderoMetros)));
        cmd.Parameters.Add(new OracleParameter("norma", a.NormaInfringida));
        cmd.Parameters.Add(new OracleParameter("fechaInicioViaje",
            a.FechaHoraInicioViaje.HasValue ? a.FechaHoraInicioViaje.Value.ToLocalTime() : DBNull.Value));

        await cmd.ExecuteNonQueryAsync(ct);
    }

    public async Task ResolveAsync(string alertId, DateTimeOffset resolvedAt,
                                   long totalSeconds, CancellationToken ct = default)
    {
        const string sql = """
            UPDATE GPS_ALERTA_PARADA
            SET    RESOLVED_AT            = :resolvedAt,
                   TOTAL_DURATION_SECONDS = :totalSeg,
                   ESTADO                 = 'RESUELTA'
            WHERE  ALERT_ID = :alertId
        """;

        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);
        await using var cmd = new OracleCommand(sql, conn) { BindByName = true };

        cmd.Parameters.Add(new OracleParameter("resolvedAt", resolvedAt.UtcDateTime));
        cmd.Parameters.Add(new OracleParameter("totalSeg", totalSeconds));
        cmd.Parameters.Add(new OracleParameter("alertId", alertId));

        await cmd.ExecuteNonQueryAsync(ct);
    }

    private static object ToDb(object? val) => val ?? DBNull.Value;
}