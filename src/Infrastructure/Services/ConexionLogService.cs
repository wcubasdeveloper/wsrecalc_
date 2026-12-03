using Application.Abstractions;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System.Data;
using System.Threading.Channels;

namespace Infrastructure.Services;

/// <summary>
/// Bitácora de conexiones WebSocket. No bloqueante y EN LOTES: encola el evento y un escritor
/// en background vuelca cada ~5 s todos los eventos acumulados en una sola transacción
/// (INSERT múltiple para conexiones, UPDATE múltiple para desconexiones, vía array binding).
/// Así no se golpea Oracle por cada conexión (importante con churn de reconexión).
/// </summary>
public sealed class ConexionLogService : IConexionLogService, IDisposable
{
    private enum Tipo { Conexion, Desconexion }
    private readonly record struct Evento(Tipo Tipo, string ClientId, string? Ip, string? Ruc,
        string? Operador, bool TokenValido, string? Motivo, string? Rutas, long Tramas, DateTimeOffset Ts);

    private const int MaxLote = 2000;
    private static readonly TimeSpan Intervalo = TimeSpan.FromSeconds(5);

    private readonly string _cs;
    private readonly ILogger<ConexionLogService> _logger;
    private readonly Channel<Evento> _ch;
    private readonly CancellationTokenSource _cts = new();
    private readonly Task _writer;

    public ConexionLogService(IOptions<OracleOptions> options, ILogger<ConexionLogService> logger)
    {
        _cs = options.Value.ConnectionString;
        _logger = logger;
        _ch = Channel.CreateBounded<Evento>(new BoundedChannelOptions(100_000)
        { FullMode = BoundedChannelFullMode.DropOldest, SingleReader = true, SingleWriter = false });
        _writer = Task.Run(() => ProcesarAsync(_cts.Token));
    }

    public void RegistrarConexion(string clientId, string ip, string? ruc, string? operador,
                                  bool tokenValido, string? motivoRechazo, string? rutasToken)
        => _ch.Writer.TryWrite(new Evento(Tipo.Conexion, clientId, ip, ruc, operador, tokenValido,
                                          motivoRechazo, rutasToken, 0, DateTimeOffset.Now));

    public void RegistrarDesconexion(string clientId, long tramasRecibidas)
        => _ch.Writer.TryWrite(new Evento(Tipo.Desconexion, clientId, null, null, null, false,
                                          null, null, tramasRecibidas, DateTimeOffset.Now));

    // ── Escritor en background (en lotes) ──
    private async Task ProcesarAsync(CancellationToken ct)
    {
        var lote = new List<Evento>(512);
        try
        {
            while (await _ch.Reader.WaitToReadAsync(ct))
            {
                lote.Clear();
                while (lote.Count < MaxLote && _ch.Reader.TryRead(out var e))
                    lote.Add(e);

                await FlushLoteAsync(lote, ct);
                await Task.Delay(Intervalo, ct); // agrupa eventos del intervalo
            }
        }
        catch (OperationCanceledException) { /* shutdown */ }

        // flush final al apagar
        lote.Clear();
        while (_ch.Reader.TryRead(out var e)) lote.Add(e);
        if (lote.Count > 0)
            try { await FlushLoteAsync(lote, CancellationToken.None); } catch { }
    }

    private async Task FlushLoteAsync(List<Evento> lote, CancellationToken ct)
    {
        if (lote.Count == 0) return;

        var conexiones = lote.Where(e => e.Tipo == Tipo.Conexion).ToList();
        var desconexiones = lote.Where(e => e.Tipo == Tipo.Desconexion).ToList();

        try
        {
            await using var con = new OracleConnection(_cs);
            await con.OpenAsync(ct);
            await using var tx = (OracleTransaction)await con.BeginTransactionAsync(ct);
            try
            {
                if (conexiones.Count > 0) await InsertConexionesAsync(con, tx, conexiones, ct);
                if (desconexiones.Count > 0) await UpdateDesconexionesAsync(con, tx, desconexiones, ct);
                await tx.CommitAsync(ct);
            }
            catch { await tx.RollbackAsync(ct); throw; }
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error escribiendo lote de bitácora de conexión ({n} eventos)", lote.Count);
        }
    }

    private static async Task InsertConexionesAsync(OracleConnection con, OracleTransaction tx, List<Evento> list, CancellationToken ct)
    {
        int n = list.Count;
        using var cmd = new OracleCommand(@"INSERT INTO SICM_BITACORA_CONEXION
            (CLIENT_ID, FECHA_HORA_CONEXION, IP, RUC, OPERADOR, TOKEN_VALIDO, MOTIVO_RECHAZO, RUTAS_TOKEN)
            VALUES (:cid, :fh, :ip, :ruc, :op, :tv, :mot, :rutas)", con)
        { BindByName = true, Transaction = tx, ArrayBindCount = n };

        cmd.Parameters.Add(":cid", OracleDbType.Varchar2, list.Select(e => (object)e.ClientId).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":fh", OracleDbType.TimeStamp, list.Select(e => (object)e.Ts.LocalDateTime).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":ip", OracleDbType.Varchar2, list.Select(e => (object?)e.Ip ?? DBNull.Value).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":ruc", OracleDbType.Varchar2, list.Select(e => (object?)e.Ruc ?? DBNull.Value).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":op", OracleDbType.Varchar2, list.Select(e => (object?)e.Operador ?? DBNull.Value).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":tv", OracleDbType.Int32, list.Select(e => (object)(e.TokenValido ? 1 : 0)).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":mot", OracleDbType.Varchar2, list.Select(e => (object?)e.Motivo ?? DBNull.Value).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":rutas", OracleDbType.Varchar2, list.Select(e => (object?)Trunc(e.Rutas, 1000) ?? DBNull.Value).ToArray(), ParameterDirection.Input);

        await cmd.ExecuteNonQueryAsync(ct);
    }

    private static async Task UpdateDesconexionesAsync(OracleConnection con, OracleTransaction tx, List<Evento> list, CancellationToken ct)
    {
        int n = list.Count;
        using var cmd = new OracleCommand(@"UPDATE SICM_BITACORA_CONEXION
            SET FECHA_HORA_DESCONEXION = :fh, TRAMAS_RECIBIDAS = :tr WHERE CLIENT_ID = :cid", con)
        { BindByName = true, Transaction = tx, ArrayBindCount = n };

        cmd.Parameters.Add(":fh", OracleDbType.TimeStamp, list.Select(e => (object)e.Ts.LocalDateTime).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":tr", OracleDbType.Int64, list.Select(e => (object)e.Tramas).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":cid", OracleDbType.Varchar2, list.Select(e => (object)e.ClientId).ToArray(), ParameterDirection.Input);

        await cmd.ExecuteNonQueryAsync(ct);
    }

    private static string? Trunc(string? s, int max) => s == null ? null : (s.Length > max ? s.Substring(0, max) : s);

    public void Dispose()
    {
        try { _ch.Writer.TryComplete(); _cts.Cancel(); _writer.Wait(TimeSpan.FromSeconds(5)); } catch { }
        _cts.Dispose();
    }
}
