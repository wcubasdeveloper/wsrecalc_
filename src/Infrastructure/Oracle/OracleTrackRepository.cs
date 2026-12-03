using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System.Data;

namespace Infrastructure.Oracle;

public sealed class OracleTrackRepository : ITrackRepository
{
    private readonly string _connString;
    private readonly ILogger<OracleTrackRepository> _logger;
    //private readonly IInvalidImeiLogService _invalidImeiLogService; // AGREGAR ESTE CAMPO
    private readonly ITramaLogService _tramaLogService;
    // Constructor con IOptions y ILogger
    public OracleTrackRepository(
        IOptions<OracleOptions> options, 
        ILogger<OracleTrackRepository> logger, 
        //IInvalidImeiLogService invalidImeiLogService, 
        ITramaLogService tramaLogService)
    {
        _connString = options.Value.ConnectionString;
        _logger = logger;
        //_invalidImeiLogService = invalidImeiLogService;
        _tramaLogService = tramaLogService;
    }

    public async Task<List<Track>> PrevalidarYBulkInsertAsync(IReadOnlyList<Track> batch, CancellationToken ct)
    {
        // La validación de IMEI registrado + placa coincide ya se realiza al INGRESAR la
        // trama (IngestTrackUseCase) usando la caché Redis del catálogo, así que aquí solo
        // llegan tramas válidas con su placa canónica. No se golpea Oracle para validar.
        var validos = batch
            .Where(t => !string.IsNullOrWhiteSpace(t.Imei) && !string.IsNullOrWhiteSpace(t.License_plate))
            .ToList();

        if (validos.Count == 0) return new List<Track>();

        // Mapa IMEI → PLACA (canónica, ya validada) para el bulk insert
        var placasPorImei = validos
            .GroupBy(t => t.Imei!, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => g.First().License_plate!, StringComparer.OrdinalIgnoreCase);

        _logger.LogInformation("[Bulk] Procesando bulk de {count} registros", validos.Count);
        await BulkInsertAsync(validos, ct, placasPorImei);

        return validos;
    }

    public async Task BulkInsertAsync(
    IReadOnlyList<Track> rows,
    CancellationToken ct,
    Dictionary<string, string> placasPorImei
    )
    {
        if (rows.Count == 0) return;

        using var con = new OracleConnection(_connString);
        await con.OpenAsync(ct).ConfigureAwait(false);

        using var cmd = con.CreateCommand();
        cmd.BindByName = true;
        cmd.CommandText = @"
        INSERT INTO SICM_VEHICULO_TRANSMISIONES
          (PLACA, LATITUD, LONGITUD, VELOCIDAD, IMEI_GPS,
           FECHA_HORA_TRACK, FECHA_REGISTRO, RUTA, SENTIDO,
           FECHORA_INI_VIAJE, DNI_CONDUCTOR, ORIGEN, IS_TRAMA_DESFASADA, IDENTIFICADOR)
        VALUES
          (:PLACA, :LAT, :LON, :SPD, :IMEI,
           :TS, SYSTIMESTAMP, :RUTA, :SENT,
           :INI, :DOC, :ORIG, :DESF, :IDENT)";

        var n = rows.Count;
        cmd.ArrayBindCount = n;

        // Usa la placa de la tabla base
        cmd.Parameters.Add(":PLACA", OracleDbType.Varchar2,
            rows.Select(r => (object)placasPorImei[r.Imei!]).ToArray(),
            ParameterDirection.Input);

        cmd.Parameters.Add(":LAT", OracleDbType.Decimal, rows.Select(r => (object)r.Latitude).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":LON", OracleDbType.Decimal, rows.Select(r => (object)r.Longitude).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":SPD", OracleDbType.Decimal, rows.Select(r => (object)r.Speed).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":IMEI", OracleDbType.Varchar2, rows.Select(r => (object)r.Imei!).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":TS", OracleDbType.TimeStamp, rows.Select(r => (object)r.ts.LocalDateTime).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":RUTA", OracleDbType.Varchar2, rows.Select(r => (object?)r.Route_id ?? DBNull.Value).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":SENT", OracleDbType.Varchar2, rows.Select(r => (object?)r.Direction_id ?? DBNull.Value).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":INI", OracleDbType.TimeStamp, rows.Select(r => (object)r.tsinitialtrip.LocalDateTime).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":DOC", OracleDbType.Varchar2, rows.Select(r => (object?)r.Driver_id ?? DBNull.Value).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":ORIG", OracleDbType.Varchar2, rows.Select(r => (object?)r.Origin ?? DBNull.Value).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":DESF", OracleDbType.Int32, rows.Select(r => (object?)r.isTramaDesfasada ?? DBNull.Value).ToArray(), ParameterDirection.Input);
        cmd.Parameters.Add(":IDENT", OracleDbType.Varchar2, rows.Select(r => (object?)r.Identifier ?? DBNull.Value).ToArray(), ParameterDirection.Input);

        await cmd.ExecuteNonQueryAsync(ct).ConfigureAwait(false);
    }

    //bulk backup
    //public async Task BulkInsertAsync(
    //    IReadOnlyList<Track> rows, 
    //    CancellationToken ct,
    //    Dictionary<string, string> placasImeiExistente)
    //{
    //    if (rows.Count == 0) return;
    //    using var con = new OracleConnection(_connString);
    //    await con.OpenAsync(ct).ConfigureAwait(false);
    //    using var cmd = con.CreateCommand();
    //    cmd.BindByName = true;
    //    cmd.CommandText = @"
    //        INSERT INTO SICM_VEHICULO_TRANSMISIONES
    //          ( PLACA,LATITUD,LONGITUD,VELOCIDAD,IMEI_GPS,
    //            FECHA_HORA_TRACK,FECHA_REGISTRO,RUTA,SENTIDO,
    //            FECHORA_INI_VIAJE,DNI_CONDUCTOR,ORIGEN,IS_TRAMA_DESFASADA,IDENTIFICADOR)
    //        VALUES
    //          ( :PLACA,:LAT,:LON,:SPD,:IMEI,
    //            :TS,SYSTIMESTAMP,:RUTA,:SENT,
    //            :INI,:DOC,:ORIG,:DESF, :IDENT )";
    //    var n = rows.Count;
    //    cmd.ArrayBindCount = n;

    //    //USA LA PLACA DE LA TABLA BASE, NO LA DE LA TRAMA
    //    cmd.Parameters.Add(":PLACA", OracleDbType.Varchar2,
    //        rows.Select(r => (object)placasImeiExistente[r.Imei]).ToArray(),
    //        ParameterDirection.Input);

    //    //cmd.Parameters.Add(":PLACA", OracleDbType.Varchar2, rows.Select(r => (object?)r.License_plate ?? DBNull.Value).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":LAT", OracleDbType.Decimal, rows.Select(r => (object)r.Latitude).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":LON", OracleDbType.Decimal, rows.Select(r => (object)r.Longitude).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":SPD", OracleDbType.Decimal, rows.Select(r => (object)r.Speed).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":IMEI", OracleDbType.Varchar2, rows.Select(r => (object)r.Imei).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":TS", OracleDbType.TimeStamp, rows.Select(r => (object)r.ts.LocalDateTime).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":RUTA", OracleDbType.Varchar2, rows.Select(r => (object?)r.Route_id ?? DBNull.Value).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":SENT", OracleDbType.Varchar2, rows.Select(r => (object?)r.Direction_id ?? DBNull.Value).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":INI", OracleDbType.TimeStamp, rows.Select(r => (object)r.tsinitialtrip.LocalDateTime).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":DOC", OracleDbType.Varchar2, rows.Select(r => (object?)r.Driver_id ?? DBNull.Value).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":ORIG", OracleDbType.Varchar2, rows.Select(r => (object?)r.Origin ?? DBNull.Value).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":DESF", OracleDbType.Int32, rows.Select(r => (object?)r.isTramaDesfasada ?? DBNull.Value).ToArray(), ParameterDirection.Input);
    //    cmd.Parameters.Add(":IDENT", OracleDbType.Varchar2, rows.Select(r => (object?)r.Identifier ?? DBNull.Value).ToArray(), ParameterDirection.Input);

    //    await cmd.ExecuteNonQueryAsync(ct).ConfigureAwait(false);
    //}

}
