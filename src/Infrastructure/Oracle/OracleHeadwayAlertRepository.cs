using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using Oracle.ManagedDataAccess.Types;
using System.Data;

namespace Infrastructure.Oracle;

/// <summary>
/// Repositorio Oracle para insertar alertas de headway/correteo en batch.
/// Usa SP_INSERT_HEADWAY_BATCH con arrays asociativos PL/SQL.
/// Similar a como ya tienes OracleAlertaRepository para fuera de ruta.
/// </summary>
public class OracleHeadwayAlertRepository : IHeadwayAlertRepository
{
    private readonly string _connectionString;
    private readonly ILogger<OracleHeadwayAlertRepository> _logger;

    public OracleHeadwayAlertRepository(
        IOptions<OracleOptions> options,
        ILogger<OracleHeadwayAlertRepository> logger)
    {
        _connectionString = options.Value.ConnectionString;
        _logger = logger;
    }

    public async Task<int> InsertBatchAsync(List<HeadwayAlertRecord> alertas, CancellationToken ct)
    {
        if (!alertas.Any()) return 0;

        try
        {
            await using var conn = new OracleConnection(_connectionString);
            await conn.OpenAsync(ct);

            await using var cmd = new OracleCommand(
                "PKG_SICM_HEADWAY.SP_INSERT_HEADWAY_BATCH", conn)
            {
                CommandType = CommandType.StoredProcedure,
                BindByName = true
            };

            var count = alertas.Count;

            // p_placas
            AddVarchar2Array(cmd, "p_placas", alertas.Select(a => a.Placa).ToArray(), count, 20);

            // p_placas_cercanas
            AddVarchar2Array(cmd, "p_placas_cercanas", alertas.Select(a => a.PlacaCercana).ToArray(), count, 20);

            // p_rutas_actual
            AddVarchar2Array(cmd, "p_rutas_actual", alertas.Select(a => a.RutaActual).ToArray(), count, 50);

            // p_rutas_cercana
            AddVarchar2Array(cmd, "p_rutas_cercana", alertas.Select(a => a.RutaCercana).ToArray(), count, 50);

            // p_sentidos
            AddVarchar2Array(cmd, "p_sentidos", alertas.Select(a => a.Sentido ?? "").ToArray(), count, 5);

            // p_distancias
            AddNumberArray(cmd, "p_distancias", alertas.Select(a => (decimal)a.DistanciaMetros).ToArray(), count);

            // p_vel_actual
            AddNumberArray(cmd, "p_vel_actual", alertas.Select(a => a.VelocidadActual).ToArray(), count);

            // p_vel_otro
            AddNumberArray(cmd, "p_vel_otro", alertas.Select(a => a.VelocidadOtroBus).ToArray(), count);

            // p_latitudes
            AddNumberArray(cmd, "p_latitudes", alertas.Select(a => a.Latitud).ToArray(), count);

            // p_longitudes
            AddNumberArray(cmd, "p_longitudes", alertas.Select(a => a.Longitud).ToArray(), count);

            // p_lat_otros
            AddNumberArray(cmd, "p_lat_otros", alertas.Select(a => a.LatitudOtro ?? 0).ToArray(), count);

            // p_lon_otros
            AddNumberArray(cmd, "p_lon_otros", alertas.Select(a => a.LongitudOtro ?? 0).ToArray(), count);

            // p_es_inter_ruta
            AddNumberArray(cmd, "p_es_inter_ruta", alertas.Select(a => (decimal)a.EsInterRuta).ToArray(), count);

            // p_tipo_alerta
            AddVarchar2Array(cmd, "p_tipo_alerta", alertas.Select(a => a.TipoAlerta ?? "").ToArray(), count, 50);

            // p_nombre_tramo
            AddVarchar2Array(cmd, "p_nombre_tramo", alertas.Select(a => a.NombreTramo ?? "").ToArray(), count, 200);

            var zonaPeru = TimeZoneInfo.FindSystemTimeZoneById("America/Lima");

            // p_fechas_track
            var pFechasTrack = new OracleParameter("p_fechas_track", OracleDbType.Date)
            {
                Direction = ParameterDirection.Input,
                CollectionType = OracleCollectionType.PLSQLAssociativeArray,
                Value = alertas.Select(a =>
                {
                    var utc = DateTime.SpecifyKind(a.FechaHoraTrack, DateTimeKind.Utc);
                    return TimeZoneInfo.ConvertTimeFromUtc(utc, zonaPeru);
                }).ToArray(),
                Size = count
            };
            cmd.Parameters.Add(pFechasTrack);

            // p_count
            cmd.Parameters.Add(new OracleParameter("p_count", OracleDbType.Int32)
            {
                Direction = ParameterDirection.Input,
                Value = count
            });

            // p_total_insertados (OUT)
            var pTotal = new OracleParameter("p_total_insertados", OracleDbType.Int32)
            {
                Direction = ParameterDirection.Output
            };
            cmd.Parameters.Add(pTotal);

            await cmd.ExecuteNonQueryAsync(ct);

            var totalInsertados = Convert.ToInt32(((OracleDecimal)pTotal.Value).Value);

            _logger.LogInformation(
                "Headway batch: {Insertados}/{Total} alertas insertadas en Oracle",
                totalInsertados, count);

            return totalInsertados;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error insertando batch de headway en Oracle ({Count} alertas)", alertas.Count);
            throw;
        }
    }

    public async Task<long> InsertEventoAsync(HeadwayEvento evento, CancellationToken ct)
    {
        if (!evento.Detalles.Any()) return 0;

        try
        {
            await using var conn = new OracleConnection(_connectionString);
            await conn.OpenAsync(ct);

            await using var cmd = new OracleCommand(
                "PKG_SICM_HEADWAY.SP_INSERT_HEADWAY_EVENTO", conn)
            {
                CommandType = CommandType.StoredProcedure,
                BindByName = true
            };

            var count = evento.Detalles.Count;
            // ── Parámetros del EVENTO PADRE ──
            cmd.Parameters.Add(new OracleParameter("p_tipo_alerta", OracleDbType.Varchar2)
            { Value = evento.TipoAlerta, Size = 50 });

            cmd.Parameters.Add(new OracleParameter("p_total_buses", OracleDbType.Int32)
            { Value = evento.TotalBusesZona });

            cmd.Parameters.Add(new OracleParameter("p_lat_centro", OracleDbType.Decimal)
            { Value = evento.LatitudCentro });

            cmd.Parameters.Add(new OracleParameter("p_lon_centro", OracleDbType.Decimal)
            { Value = evento.LongitudCentro });

            cmd.Parameters.Add(new OracleParameter("p_nombre_tramo", OracleDbType.Varchar2)
            { Value = evento.NombreTramo ?? "", Size = 200 });

            cmd.Parameters.Add(new OracleParameter("p_rutas_involucradas", OracleDbType.Varchar2)
            { Value = evento.RutasInvolucradas ?? "", Size = 500 });

            cmd.Parameters.Add(new OracleParameter("p_fecha_evento", OracleDbType.Date)
            { Value = evento.FechaHoraEvento });

            // ── Parámetros ARRAYS del DETALLE ──
            AddVarchar2Array(cmd, "p_placas",
                evento.Detalles.Select(d => d.Placa).ToArray(), count, 20);

            AddVarchar2Array(cmd, "p_imeis",
                evento.Detalles.Select(d => d.Imei ?? "").ToArray(), count, 50);

            AddVarchar2Array(cmd, "p_rutas",
                evento.Detalles.Select(d => d.Ruta ?? "").ToArray(), count, 50);

            AddVarchar2Array(cmd, "p_sentidos",
                evento.Detalles.Select(d => d.Sentido ?? "").ToArray(), count, 50);

            AddNumberArray(cmd, "p_latitudes",
                evento.Detalles.Select(d => d.Latitud).ToArray(), count);

            AddNumberArray(cmd, "p_longitudes",
                evento.Detalles.Select(d => d.Longitud).ToArray(), count);

            AddNumberArray(cmd, "p_velocidades",
                evento.Detalles.Select(d => d.Velocidad ?? 0).ToArray(), count);

            AddVarchar2Array(cmd, "p_conductores",
                evento.Detalles.Select(d => d.DniConductor ?? "").ToArray(), count, 20);

            var pFechasTrack = new OracleParameter("p_fechas_track", OracleDbType.Date)
            {
                Direction = ParameterDirection.Input,
                CollectionType = OracleCollectionType.PLSQLAssociativeArray,
                Value = evento.Detalles.Select(d => d.FechaHoraTrack ?? DateTime.MinValue).ToArray(),
                Size = count
            };
            cmd.Parameters.Add(pFechasTrack);

            cmd.Parameters.Add(new OracleParameter("p_count_detalle", OracleDbType.Int32)
            { Value = count });

            // OUT
            var pIdEvento = new OracleParameter("p_id_evento_out", OracleDbType.Int64)
            { Direction = ParameterDirection.Output };
            cmd.Parameters.Add(pIdEvento);

            await cmd.ExecuteNonQueryAsync(ct);

            var idEvento = Convert.ToInt64(((OracleDecimal)pIdEvento.Value).Value);

            _logger.LogInformation(
                "Headway evento #{Id} [{Tipo}] - {Total} buses en {Via}",
                idEvento, evento.TipoAlerta, evento.TotalBusesZona,
                evento.NombreTramo ?? "vía desconocida");

            return idEvento;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex,
                "Error insertando evento headway [{Tipo}] con {Count} buses",
                evento.TipoAlerta, evento.Detalles.Count);
            throw;
        }
    }

    // ═══════════════════════════════════════
    // HELPERS para arrays PL/SQL
    // ═══════════════════════════════════════
    private static void AddVarchar2Array(
        OracleCommand cmd, string name, string[] values, int count, int maxSize)
    {
        var param = new OracleParameter(name, OracleDbType.Varchar2)
        {
            Direction = ParameterDirection.Input,
            CollectionType = OracleCollectionType.PLSQLAssociativeArray,
            Value = values,
            Size = count,
            ArrayBindSize = Enumerable.Repeat(maxSize, count).ToArray()
        };
        cmd.Parameters.Add(param);
    }

    private static void AddNumberArray(
        OracleCommand cmd, string name, decimal[] values, int count)
    {
        var param = new OracleParameter(name, OracleDbType.Decimal)
        {
            Direction = ParameterDirection.Input,
            CollectionType = OracleCollectionType.PLSQLAssociativeArray,
            Value = values,
            Size = count
        };
        cmd.Parameters.Add(param);
    }
}
