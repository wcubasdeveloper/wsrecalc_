using Application.Abstractions;
using Infrastructure.Options;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System.Data;

namespace Infrastructure.Oracle;

public sealed class OracleHeartbeatRepository : IHeartbeatRepository
{
    private readonly string _connectionString;

    public OracleHeartbeatRepository(IOptions<OracleOptions> options)
        => _connectionString = options.Value.ConnectionString;

    public async Task InsertAsync(DateTimeOffset fechaHora, int clientesConectados, long tramasIntervalo, CancellationToken ct)
    {
        await using var con = new OracleConnection(_connectionString);
        await con.OpenAsync(ct);
        const string sql = @"INSERT INTO SICM_HEARTBEAT (FECHA_HORA, CLIENTES_CONECTADOS, TRAMAS_INTERVALO)
                             VALUES (:fh, :cc, :ti)";
        await using var cmd = new OracleCommand(sql, con) { BindByName = true };
        cmd.Parameters.Add("fh", OracleDbType.TimeStamp).Value = fechaHora.LocalDateTime;
        cmd.Parameters.Add("cc", OracleDbType.Int32).Value = clientesConectados;
        cmd.Parameters.Add("ti", OracleDbType.Int64).Value = tramasIntervalo;
        await cmd.ExecuteNonQueryAsync(ct);
    }
}
