using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System.Data;

namespace Infrastructure.Oracle;

public class OracleKmComercialServicioRepository : IKmComercialServicioRepository
{
    private readonly string _connectionString;
    private readonly ILogger<OracleKmComercialServicioRepository> _logger;

    public OracleKmComercialServicioRepository(
        IOptions<OracleOptions> options,
        ILogger<OracleKmComercialServicioRepository> logger)
    {
        _connectionString = options.Value.ConnectionString;
        _logger = logger;
    }

    public async Task<long> IniciarServicioAsync(EstadoKmComercialRedis estado, CancellationToken ct)
    {
        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new OracleCommand("PKG_SICM_KM_COMERCIAL.SP_INICIAR_SERVICIO", conn)
        {
            CommandType = CommandType.StoredProcedure,
            BindByName = true
        };

        cmd.Parameters.Add("p_placa", OracleDbType.Varchar2).Value = estado.Placa;
        cmd.Parameters.Add("p_imei", OracleDbType.Varchar2).Value = estado.Imei;
        cmd.Parameters.Add("p_codigo_ruta", OracleDbType.Varchar2).Value = estado.RutaCodigo;
        cmd.Parameters.Add("p_sentido", OracleDbType.Varchar2).Value = estado.Sentido ?? (object)DBNull.Value;
        cmd.Parameters.Add("p_sentido_original", OracleDbType.Varchar2).Value = estado.Sentido ?? (object)DBNull.Value;
        cmd.Parameters.Add("p_ruc_empresa", OracleDbType.Varchar2).Value = estado.RucEmpresa ?? (object)DBNull.Value;
        cmd.Parameters.Add("p_dni_conductor", OracleDbType.Varchar2).Value = estado.DniConductor ?? (object)DBNull.Value;
        cmd.Parameters.Add("p_tsinitialtrip", OracleDbType.Int64).Value = estado.TsInitialTrip;
        cmd.Parameters.Add("p_hora_inicio", OracleDbType.TimeStamp).Value = estado.HoraInicio.LocalDateTime;

        var pIdServicio = new OracleParameter("p_id_servicio", OracleDbType.Int64)
        {
            Direction = ParameterDirection.Output
        };
        cmd.Parameters.Add(pIdServicio);

        await cmd.ExecuteNonQueryAsync(ct);

        var idServicio = Convert.ToInt64(pIdServicio.Value.ToString());

        _logger.LogInformation(
            "KM Servicio iniciado - ID:{id} Placa:{placa} Ruta:{ruta} Ts:{ts}",
            idServicio, estado.Placa, estado.RutaCodigo, estado.TsInitialTrip);

        return idServicio;
    }

    public async Task CerrarServicioAsync(
        EstadoKmComercialRedis estado, string motivoCierre, string resultado, CancellationToken ct)
    {
        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new OracleCommand("PKG_SICM_KM_COMERCIAL.SP_CERRAR_SERVICIO", conn)
        {
            CommandType = CommandType.StoredProcedure,
            BindByName = true
        };

        // % de tramas dentro del corredor (informativo)
        var porcentaje = estado.TramasTotal > 0
            ? Math.Round((double)estado.TramasEnRuta / estado.TramasTotal * 100, 2)
            : 0;

        cmd.Parameters.Add("p_id_servicio", OracleDbType.Int64).Value = estado.IdServicio;
        cmd.Parameters.Add("p_hora_fin", OracleDbType.TimeStamp).Value = estado.HoraUltimaTrama.LocalDateTime;
        cmd.Parameters.Add("p_sentido", OracleDbType.Varchar2).Value = estado.Sentido ?? (object)DBNull.Value;
        // Columnas obsoletas (se conservan en el esquema pero ya no se calculan)
        cmd.Parameters.Add("p_sentido_corregido", OracleDbType.Int32).Value = 0;
        cmd.Parameters.Add("p_largo_ruta_km", OracleDbType.Decimal).Value = DBNull.Value;
        cmd.Parameters.Add("p_km_comerciales", OracleDbType.Decimal).Value = Math.Round(estado.KmComerciales, 3);
        cmd.Parameters.Add("p_km_totales_haversine", OracleDbType.Decimal).Value = Math.Round(estado.KmTotalesHaversine, 3);
        cmd.Parameters.Add("p_fraccion_inicio", OracleDbType.Decimal).Value = DBNull.Value;
        cmd.Parameters.Add("p_fraccion_fin", OracleDbType.Decimal).Value = DBNull.Value;
        cmd.Parameters.Add("p_resultado_servicio", OracleDbType.Varchar2).Value = resultado;
        cmd.Parameters.Add("p_tramas_total", OracleDbType.Int32).Value = estado.TramasTotal;
        cmd.Parameters.Add("p_tramas_en_ruta", OracleDbType.Int32).Value = estado.TramasEnRuta;
        cmd.Parameters.Add("p_tramas_fuera_ruta", OracleDbType.Int32).Value = estado.TramasFueraRuta;
        cmd.Parameters.Add("p_tramas_descartadas", OracleDbType.Int32).Value = estado.TramasDescartadas;
        cmd.Parameters.Add("p_porcentaje_en_ruta", OracleDbType.Decimal).Value = porcentaje;
        cmd.Parameters.Add("p_motivo_cierre", OracleDbType.Varchar2).Value = motivoCierre;

        await cmd.ExecuteNonQueryAsync(ct);
    }

    public async Task ActualizarProgresoBatchAsync(List<EstadoKmComercialRedis> estados, CancellationToken ct)
    {
        if (estados.Count == 0) return;

        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var transaction = (OracleTransaction)await conn.BeginTransactionAsync(ct);

        try
        {
            foreach (var estado in estados)
            {
                if (!estado.IdServicio.HasValue) continue;

                await using var cmd = new OracleCommand("PKG_SICM_KM_COMERCIAL.SP_ACTUALIZAR_PROGRESO", conn)
                {
                    CommandType = CommandType.StoredProcedure,
                    BindByName = true
                };
                cmd.Transaction = transaction;

                cmd.Parameters.Add("p_id_servicio", OracleDbType.Int64).Value = estado.IdServicio.Value;
                cmd.Parameters.Add("p_hora_ultima_trama", OracleDbType.TimeStamp).Value = estado.HoraUltimaTrama.LocalDateTime;
                cmd.Parameters.Add("p_km_comerciales", OracleDbType.Decimal).Value = Math.Round(estado.KmComerciales, 3);
                cmd.Parameters.Add("p_km_totales_haversine", OracleDbType.Decimal).Value = Math.Round(estado.KmTotalesHaversine, 3);
                cmd.Parameters.Add("p_tramas_total", OracleDbType.Int32).Value = estado.TramasTotal;
                cmd.Parameters.Add("p_tramas_en_ruta", OracleDbType.Int32).Value = estado.TramasEnRuta;
                cmd.Parameters.Add("p_tramas_fuera_ruta", OracleDbType.Int32).Value = estado.TramasFueraRuta;
                cmd.Parameters.Add("p_tramas_descartadas", OracleDbType.Int32).Value = estado.TramasDescartadas;

                await cmd.ExecuteNonQueryAsync(ct);
            }

            await transaction.CommitAsync(ct);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error en ActualizarProgresoBatchAsync ({count} servicios)", estados.Count);
            await transaction.RollbackAsync(ct);
            throw;
        }
    }

    public async Task InsertBatchTrazaAsync(List<KmTraza> trazas, CancellationToken ct)
    {
        if (trazas.Count == 0) return;

        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var transaction = (OracleTransaction)await conn.BeginTransactionAsync(ct);

        try
        {
            foreach (var traza in trazas)
            {
                await using var cmd = new OracleCommand("PKG_SICM_KM_COMERCIAL.SP_INSERT_TRAZA", conn)
                {
                    CommandType = CommandType.StoredProcedure,
                    BindByName = true
                };
                cmd.Transaction = transaction;

                cmd.Parameters.Add("p_id_servicio", OracleDbType.Int64).Value = traza.IdServicio;
                cmd.Parameters.Add("p_placa", OracleDbType.Varchar2).Value = traza.Placa;
                cmd.Parameters.Add("p_imei", OracleDbType.Varchar2).Value = traza.Imei;
                cmd.Parameters.Add("p_codigo_ruta", OracleDbType.Varchar2).Value = traza.CodigoRuta ?? (object)DBNull.Value;
                cmd.Parameters.Add("p_sentido", OracleDbType.Varchar2).Value = traza.Sentido ?? (object)DBNull.Value;
                cmd.Parameters.Add("p_fecha_hora", OracleDbType.TimeStamp).Value = traza.FechaHora.LocalDateTime;
                cmd.Parameters.Add("p_latitud", OracleDbType.Decimal).Value = Math.Round(traza.Latitud, 7);
                cmd.Parameters.Add("p_longitud", OracleDbType.Decimal).Value = Math.Round(traza.Longitud, 7);
                cmd.Parameters.Add("p_velocidad", OracleDbType.Decimal).Value = traza.Velocidad.HasValue
                    ? Math.Round(traza.Velocidad.Value, 1) : (object)DBNull.Value;
                cmd.Parameters.Add("p_dentro_buffer", OracleDbType.Int32).Value = traza.DentroBuffer ? 1 : 0;
                cmd.Parameters.Add("p_distancia_ruta", OracleDbType.Decimal).Value = Math.Round(traza.DistanciaRuta, 2);
                cmd.Parameters.Add("p_fraccion_ruta", OracleDbType.Decimal).Value = Math.Round(traza.FraccionRuta, 8);
                cmd.Parameters.Add("p_km_tramo", OracleDbType.Decimal).Value = Math.Round(traza.KmTramo, 5);
                cmd.Parameters.Add("p_km_acumulado", OracleDbType.Decimal).Value = Math.Round(traza.KmAcumulado, 3);
                cmd.Parameters.Add("p_contabilizado", OracleDbType.Int32).Value = traza.Contabilizado ? 1 : 0;
                cmd.Parameters.Add("p_motivo_descarte", OracleDbType.Varchar2).Value = traza.MotivoDescarte ?? (object)DBNull.Value;
                cmd.Parameters.Add("p_tsinitialtrip", OracleDbType.Int64).Value = traza.TsInitialTrip;

                await cmd.ExecuteNonQueryAsync(ct);
            }

            await transaction.CommitAsync(ct);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error en InsertBatchTrazaAsync ({count} trazas)", trazas.Count);
            await transaction.RollbackAsync(ct);
            throw;
        }
    }
}
