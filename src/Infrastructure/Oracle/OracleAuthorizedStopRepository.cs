using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System.Data;
using System.Diagnostics;

namespace Infrastructure.Oracle
{
    public class OracleAuthorizedStopRepository : IAuthorizedStopRepository
    {
        private readonly string _connString;
        private readonly ILogger<OracleAuthorizedStopRepository> _logger;
        private readonly bool _debugEnabled;

        public OracleAuthorizedStopRepository(
            IOptions<OracleOptions> options,
            IOptions<DebugOptions> debugOptions,
            ILogger<OracleAuthorizedStopRepository> logger)
        {
            _connString = options.Value.ConnectionString;
            _debugEnabled = debugOptions.Value.enable;
            _logger = logger;
        }

        public async Task<IReadOnlyList<AuthorizedStop>> GetAllAsync(CancellationToken ct = default)
        {
            var stopwatch = Stopwatch.StartNew();

            try
            {
                var result = await GetAllInternalAsync(ct);

                stopwatch.Stop();
                if (_debugEnabled) _logger.LogInformation(
                    "[ORACLE OK] GetAllAsync paraderos completado en {ElapsedMs}ms. Total:{Count}",
                    stopwatch.ElapsedMilliseconds, result.Count);

                return result;
            }
            catch (Exception ex)
            {
                stopwatch.Stop();
                _logger.LogError(
                    "[ORACLE FAILED] GetAllAsync paraderos falló después de {ElapsedMs}ms. Error:{Error}",
                    stopwatch.ElapsedMilliseconds, ex.Message);
                throw;
            }
        }

        private async Task<IReadOnlyList<AuthorizedStop>> GetAllInternalAsync(CancellationToken ct)
        {
            var stopwatch = Stopwatch.StartNew();
            OracleConnection? con = null;

            try
            {
                con = new OracleConnection(_connString);

                // ══════════════════════════════════════════════════════════════════
                // LOG: Intentando abrir conexión
                // ══════════════════════════════════════════════════════════════════
                if (_debugEnabled) _logger.LogInformation("[ORACLE] Abriendo conexión (GetParaderos)...");

                var openStopwatch = Stopwatch.StartNew();
                await con.OpenAsync(ct);
                openStopwatch.Stop();

                if (_debugEnabled) _logger.LogInformation(
                    "[ORACLE] Conexión abierta en {ElapsedMs}ms. Estado: {State}, ServerVersion: {Version}",
                    openStopwatch.ElapsedMilliseconds, con.State, con.ServerVersion);

                await using var cmd = con.CreateCommand();
                cmd.BindByName = true;
                cmd.CommandTimeout = 15;
                cmd.CommandText = @"
                    SELECT ID_PARADERO,
                           NOMBRE_PARADERO,
                           INTERSECCION_VIAL,
                           SENTIDO,
                           LATITUD,
                           LONGITUD,
                           DISTRITO,
                           NOM_PARADERO_RESOLUCION
                    FROM   sicm_paradero
                    WHERE  id_modalidad_servicio = 1
                      AND  id_paradero_tipo      = 2";

                // ══════════════════════════════════════════════════════════════════
                // LOG: Ejecutando query
                // ══════════════════════════════════════════════════════════════════
                var queryStopwatch = Stopwatch.StartNew();
                using var reader = await cmd.ExecuteReaderAsync(ct);
                queryStopwatch.Stop();

                if (_debugEnabled) _logger.LogInformation(
                    "[ORACLE] Query ejecutado en {ElapsedMs}ms",
                    queryStopwatch.ElapsedMilliseconds);

                var result = new List<AuthorizedStop>();

                while (await reader.ReadAsync(ct))
                {
                    result.Add(new AuthorizedStop(
                        CodigoParadero: reader.GetInt32(0),
                        NombreParadero: reader.GetString(1),
                        InterseccionVial: reader.GetString(2),
                        Sentido: reader.GetString(3),
                        Latitud: reader.GetDecimal(4),
                        Longitud: reader.GetDecimal(5),
                        Distrito: reader.GetString(6),
                        NomParaderoResolucion: reader.IsDBNull(7) ? string.Empty : reader.GetString(7)

                        //CodigoParadero:1,
                        //NombreParadero: "nom paradero",
                        //InterseccionVial: "interseccion",
                        //Sentido: "1",
                        //Latitud: 0,
                        //Longitud: 0,
                        //Distrito: "distr",
                        //NomParaderoResolucion: "resoluc"
                    ));
                }

                return result.AsReadOnly();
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
                    "Tiempo transcurrido: {ElapsedMs}ms",
                    ex.Number,
                    ex.Message,
                    ex.Source,
                    ex.Procedure,
                    stopwatch.ElapsedMilliseconds);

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
                        await con.CloseAsync();
                    await con.DisposeAsync();
                }
            }
        }

        // ═══════════════════════════════════════════════════════════════════
        // HELPERS
        // ═══════════════════════════════════════════════════════════════════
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
    }
}