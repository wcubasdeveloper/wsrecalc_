using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using Polly;
using Polly.Retry;
using System.Data;
using System.Diagnostics;

namespace Infrastructure.Oracle
{
    public class OracleTokenRepository : ITokenRepository
    {
        private readonly string _connString;
        private readonly ILogger<OracleTokenRepository> _logger;
        private readonly AsyncRetryPolicy _retryPolicy;
        private readonly bool _debugEnabled;
        public OracleTokenRepository(
            IOptions<OracleOptions> options,
            IOptions<DebugOptions> debugOptions,
            ILogger<OracleTokenRepository> logger)
        {
            _logger = logger;
            _connString = options.Value.ConnectionString;
            _debugEnabled = debugOptions.Value.enable;
            // Política de reintentos con Polly
            _retryPolicy = Policy
                .Handle<OracleException>(ex => IsTransientError(ex))
                .Or<TimeoutException>()
                .Or<InvalidOperationException>(ex => ex.Message.Contains("pool"))
                .WaitAndRetryAsync(
                    retryCount: 3,
                    sleepDurationProvider: attempt => TimeSpan.FromSeconds(Math.Pow(2, attempt)), // 2, 4, 8 segundos
                    onRetry: (exception, timeSpan, retryCount, context) =>
                    {
                        var oracleEx = exception as OracleException;
                        _logger.LogWarning(
                            "[ORACLE RETRY] Reintento {RetryCount}/3 después de {Delay}s. " +
                            "Código: {ErrorCode}, Error: {Error}",
                            retryCount,
                            timeSpan.TotalSeconds,
                            oracleEx?.Number ?? 0,
                            exception.Message);
                    });
        }

        public async Task<Token?> GetByValueAsync(string token, CancellationToken ct)
        {
            var stopwatch = Stopwatch.StartNew();

            try
            {
                var result = await _retryPolicy.ExecuteAsync(async () =>
                {
                    return await GetByValueInternalAsync(token, ct);
                });

                stopwatch.Stop();
                if (_debugEnabled) _logger.LogInformation(
                    "[ORACLE OK] Validación completada en {ElapsedMs}ms",
                    stopwatch.ElapsedMilliseconds);

                return result;
            }
            catch (Exception ex)
            {
                stopwatch.Stop();
                _logger.LogError(
                    "[ORACLE FAILED] Validación falló después de {ElapsedMs}ms y 3 reintentos. Error: {Error}",
                    stopwatch.ElapsedMilliseconds,
                    ex.Message);
                throw;
            }
        }

        private async Task<Token?> GetByValueInternalAsync(string token, CancellationToken ct)
        {
            var stopwatch = Stopwatch.StartNew();
            OracleConnection? con = null;
            //
            try
            {
                con = new OracleConnection(_connString);

                // ══════════════════════════════════════════════════════════════════
                // LOG: Intentando abrir conexión
                // ══════════════════════════════════════════════════════════════════
                if (_debugEnabled) _logger.LogInformation("[ORACLE] Abriendo conexión...");

                var openStopwatch = Stopwatch.StartNew();
                await con.OpenAsync(ct);
                openStopwatch.Stop();

                if (_debugEnabled) _logger.LogInformation(
                    "[ORACLE] Conexión abierta en {ElapsedMs}ms. Estado: {State}, ServerVersion: {Version}",
                    openStopwatch.ElapsedMilliseconds,
                    con.State,
                    con.ServerVersion);

                await using var cmd = con.CreateCommand();
                cmd.BindByName = true;
                cmd.CommandTimeout = 15;

                cmd.CommandText = @"
                    SELECT
                        TKN.TOKEN,
                        TKN.ID_ESTADO,
                        OPERADOR_TECNOLOGICO || '|' || '' || TKN.RUC_EMPRESA as OPERADOR,
                        LISTAGG(EMPRUTA.CODIGO_RUTA, ',') WITHIN GROUP(ORDER BY EMPRUTA.CODIGO_RUTA) AS RUTA
                    FROM SISSUBSIDIO.GPS_EMP_TRANSPORTE_TOKEN TKN
                    JOIN TR_EMPRESA_RUTA@DBL_ORCLATU EMPRUTA ON TKN.RUC_EMPRESA = EMPRUTA.RUC
                    WHERE TOKEN = :token
                      AND TKN.ID_ESTADO = 1
                      AND EMPRUTA.ID_ESTADO = 1
                    GROUP BY TKN.TOKEN, TKN.ID_ESTADO, OPERADOR_TECNOLOGICO, TKN.RUC_EMPRESA";

                cmd.Parameters.Add(":token", OracleDbType.Varchar2, token, ParameterDirection.Input);

                // ══════════════════════════════════════════════════════════════════
                // LOG: Ejecutando query
                // ══════════════════════════════════════════════════════════════════
                var queryStopwatch = Stopwatch.StartNew();
                using var reader = await cmd.ExecuteReaderAsync(ct);
                queryStopwatch.Stop();

                if (_debugEnabled) _logger.LogInformation("[ORACLE] Query ejecutado en {ElapsedMs}ms",queryStopwatch.ElapsedMilliseconds);

                if (await reader.ReadAsync(ct))
                {
                    var value = reader.GetString(0);
                    var estado = reader.GetInt32(1);
                    var operador = reader.GetString(2);
                    var arrOperador = operador.Split('|');
                    var ruc = arrOperador[1].ToString();

                    var rutasString = reader.IsDBNull(3) ? string.Empty : reader.GetString(3);
                    var rutasArray = string.IsNullOrWhiteSpace(rutasString)
                        ? Array.Empty<string>()
                        : rutasString.Split(',', StringSplitOptions.RemoveEmptyEntries)
                                     .Select(r => r.Trim())
                                     .ToArray();

                    return new Token(value, estado == 1, operador, rutasArray, ruc);
                }

                return null;
            }
            catch (OracleException ex)
            {
                stopwatch.Stop();

                // ══════════════════════════════════════════════════════════════════
                // LOG CRÍTICO: Error de Oracle con detalles completos
                // ══════════════════════════════════════════════════════════════════
                _logger.LogError(
                    "[ORACLE ERROR] " +
                    "Código: {ErrorCode}, " +
                    "Mensaje: {Message}, " +
                    "Origen: {Source}, " +
                    "Procedimiento: {Procedure}, " +
                    "Tiempo transcurrido: {ElapsedMs}ms, " +
                    "¿Es transitorio?: {IsTransient}",
                    ex.Number,
                    ex.Message,
                    ex.Source,
                    ex.Procedure,
                    stopwatch.ElapsedMilliseconds,
                    IsTransientError(ex) ? "SÍ (se reintentará)" : "NO");

                // Log adicional para errores de conexión específicos
                if (IsConnectionError(ex.Number))
                {
                    _logger.LogError(
                        "[ORACLE CONNECTION LOST] " +
                        "SE PERDIÓ LA CONEXIÓN A ORACLE. " +
                        "Código: {ErrorCode}, " +
                        "Verificar: 1) Estado del servidor Oracle, 2) Red, 3) Listener, 4) Firewall",
                        ex.Number);
                }

                throw;
            }
            catch (OperationCanceledException)
            {
                stopwatch.Stop();
                _logger.LogWarning(
                    "[ORACLE TIMEOUT] Operación cancelada después de {ElapsedMs}ms. " +
                    "Posible timeout o cancelación externa.",
                    stopwatch.ElapsedMilliseconds);
                throw;
            }
            catch (Exception ex)
            {
                stopwatch.Stop();
                _logger.LogError(ex,
                    "[ORACLE UNEXPECTED] Error inesperado después de {ElapsedMs}ms: {Message}",
                    stopwatch.ElapsedMilliseconds,
                    ex.Message);
                throw;
            }
            finally
            {
                if (con != null)
                {
                    if (con.State != ConnectionState.Closed)
                    {
                        await con.CloseAsync();
                    }
                    await con.DisposeAsync();
                }
            }
        }

        /// <summary>
        /// Identifica errores transitorios que se pueden reintentar
        /// </summary>
        private static bool IsTransientError(OracleException ex)
        {
            return IsConnectionError(ex.Number) || IsTimeoutError(ex.Number);
        }

        /// <summary>
        /// Errores de conexión perdida - LO QUE QUIERES DETECTAR
        /// </summary>
        private static bool IsConnectionError(int errorCode)
        {
            var connectionErrorCodes = new[]
            {
                3113,   // ORA-03113: end-of-file on communication channel
                3114,   // ORA-03114: not connected to ORACLE
                3135,   // ORA-03135: connection lost contact
                1012,   // ORA-01012: not logged on
                1033,   // ORA-01033: ORACLE initialization or shutdown in progress
                1034,   // ORA-01034: ORACLE not available
                1089,   // ORA-01089: immediate shutdown in progress
                12170,  // ORA-12170: TNS: Connect timeout
                12537,  // ORA-12537: TNS: connection closed
                12541,  // ORA-12541: TNS: no listener
                12543,  // ORA-12543: TNS: destination host unreachable
                12560,  // ORA-12560: TNS: protocol adapter error
                12571,  // ORA-12571: TNS: packet writer failure
            };

            return connectionErrorCodes.Contains(errorCode);
        }

        /// <summary>
        /// Errores de timeout
        /// </summary>
        private static bool IsTimeoutError(int errorCode)
        {
            var timeoutErrorCodes = new[]
            {
                12170,  // ORA-12170: TNS: Connect timeout
                12514,  // ORA-12514: TNS: listener does not currently know of service
                12520,  // ORA-12520: TNS: listener could not find available handler
                12521,  // ORA-12521: TNS: listener does not currently know of instance
                25408,  // ORA-25408: can not safely replay call
            };

            return timeoutErrorCodes.Contains(errorCode);
        }
    }
}