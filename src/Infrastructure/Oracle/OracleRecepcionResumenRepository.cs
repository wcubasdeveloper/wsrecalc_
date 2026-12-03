using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System.Data;

namespace Infrastructure.Oracle;

public sealed class OracleRecepcionResumenRepository : IRecepcionResumenRepository
{
    private readonly string _connectionString;
    private readonly ILogger<OracleRecepcionResumenRepository> _logger;

    public OracleRecepcionResumenRepository(IOptions<OracleOptions> options, ILogger<OracleRecepcionResumenRepository> logger)
    {
        _connectionString = options.Value.ConnectionString;
        _logger = logger;
    }

    private const string MergeSql = @"
MERGE INTO SICM_RECEPCION_RESUMEN t
USING (SELECT :f AS FECHA, :ruc AS RUC, :imei AS IMEI, :placa AS PLACA, :ruta AS RUTA, :cod AS COD FROM dual) s
ON (t.FECHA = s.FECHA AND t.RUC_PROVEEDOR = s.RUC AND t.IMEI = s.IMEI
    AND t.PLACA_RECIBIDA = s.PLACA AND t.RUTA = s.RUTA AND t.CODIGO_RESULTADO = s.COD)
WHEN MATCHED THEN UPDATE SET
    t.CANTIDAD = t.CANTIDAD + :cant,
    t.PRIMERA_HORA = LEAST(t.PRIMERA_HORA, :pri),
    t.ULTIMA_HORA = GREATEST(t.ULTIMA_HORA, :ult),
    t.OPERADOR = NVL(:op, t.OPERADOR)
WHEN NOT MATCHED THEN INSERT
    (FECHA, RUC_PROVEEDOR, OPERADOR, IMEI, PLACA_RECIBIDA, RUTA, CODIGO_RESULTADO, CANTIDAD, PRIMERA_HORA, ULTIMA_HORA)
    VALUES (:f, :ruc, :op, :imei, :placa, :ruta, :cod, :cant, :pri, :ult)";

    public async Task UpsertBatchAsync(IReadOnlyList<RecepcionResumenItem> items, CancellationToken ct)
    {
        if (items.Count == 0) return;

        await using var con = new OracleConnection(_connectionString);
        await con.OpenAsync(ct);
        await using var tx = (OracleTransaction)await con.BeginTransactionAsync(ct);
        try
        {
            foreach (var it in items)
            {
                await using var cmd = new OracleCommand(MergeSql, con) { BindByName = true, Transaction = tx };
                cmd.Parameters.Add("f", OracleDbType.Date).Value = it.Fecha.Date;
                cmd.Parameters.Add("ruc", OracleDbType.Varchar2).Value = it.RucProveedor;
                cmd.Parameters.Add("imei", OracleDbType.Varchar2).Value = it.Imei;
                cmd.Parameters.Add("placa", OracleDbType.Varchar2).Value = it.PlacaRecibida;
                cmd.Parameters.Add("ruta", OracleDbType.Varchar2).Value = it.Ruta;
                cmd.Parameters.Add("cod", OracleDbType.Int32).Value = it.CodigoResultado;
                cmd.Parameters.Add("cant", OracleDbType.Int64).Value = it.Cantidad;
                cmd.Parameters.Add("pri", OracleDbType.TimeStamp).Value = it.PrimeraHora.LocalDateTime;
                cmd.Parameters.Add("ult", OracleDbType.TimeStamp).Value = it.UltimaHora.LocalDateTime;
                cmd.Parameters.Add("op", OracleDbType.Varchar2).Value = (object?)it.Operador ?? DBNull.Value;
                await cmd.ExecuteNonQueryAsync(ct);
            }
            await tx.CommitAsync(ct);
        }
        catch
        {
            await tx.RollbackAsync(ct);
            throw;
        }
    }
}
