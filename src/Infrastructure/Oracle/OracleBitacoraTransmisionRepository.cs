using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System;
using System.Collections.Generic;
using System.Data;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Oracle;
public class OracleBitacoraTransmisionRepository : IBitacoraTransmisionRepository
{
    private readonly string _connectionString;
    private readonly ILogger<OracleBitacoraTransmisionRepository> _logger;

    public OracleBitacoraTransmisionRepository(
        IOptions<OracleOptions> options,
        ILogger<OracleBitacoraTransmisionRepository> logger)
    {
        _connectionString = options.Value.ConnectionString;
        _logger = logger;
    }

    public async Task<long> InsertAsync(BitacoraTransmision bitacora, CancellationToken ct)
    {
        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new OracleCommand(
            "PKG_SICM_BITACORA_TRANSMISION.SP_INSERT_BITACORA", conn)
        {
            CommandType = CommandType.StoredProcedure,
            BindByName = true
        };

        cmd.Parameters.Add("p_placa", OracleDbType.Varchar2).Value = bitacora.Placa;

        cmd.Parameters.Add("p_imei", OracleDbType.Varchar2).Value = bitacora.Imei;

        cmd.Parameters.Add("p_dni_conductor", OracleDbType.Varchar2).Value =
            bitacora.DniConductor ?? (object)DBNull.Value;

        cmd.Parameters.Add("p_codigo_ruta", OracleDbType.Varchar2).Value =
            bitacora.CodigoRuta ?? (object)DBNull.Value;

        cmd.Parameters.Add("p_fecha_inicio_servicio", OracleDbType.TimeStamp).Value =
            bitacora.FechaInicioServicio.HasValue
                ? (object)bitacora.FechaInicioServicio.Value.LocalDateTime
                : DBNull.Value;

        cmd.Parameters.Add("p_fecha_ultima_transmision", OracleDbType.TimeStamp).Value =
            bitacora.FechaUltimaTransmision.LocalDateTime;

        cmd.Parameters.Add("p_lat_ultima", OracleDbType.Decimal).Value =
            bitacora.LatitudUltimaTransmision.HasValue
                ? (object)bitacora.LatitudUltimaTransmision.Value
                : DBNull.Value;

        cmd.Parameters.Add("p_lon_ultima", OracleDbType.Decimal).Value =
            bitacora.LongitudUltimaTransmision.HasValue
                ? (object)bitacora.LongitudUltimaTransmision.Value
                : DBNull.Value;

        cmd.Parameters.Add("p_vel_ultima", OracleDbType.Decimal).Value =
            bitacora.VelocidadUltimaTransmision.HasValue
                ? (object)bitacora.VelocidadUltimaTransmision.Value
                : DBNull.Value;

        cmd.Parameters.Add("p_orientacion_ultima", OracleDbType.Varchar2).Value =
            bitacora.OrientacionUltimaTransmision ?? (object)DBNull.Value;

        cmd.Parameters.Add("p_fecha_restablecimiento", OracleDbType.TimeStamp).Value =
            bitacora.FechaRestablecimiento.HasValue
                ? (object)bitacora.FechaRestablecimiento.Value.LocalDateTime
                : DBNull.Value;

        cmd.Parameters.Add("p_lat_restablecimiento", OracleDbType.Decimal).Value =
            bitacora.LatitudRestablecimiento.HasValue
                ? (object)bitacora.LatitudRestablecimiento.Value
                : DBNull.Value;

        cmd.Parameters.Add("p_lon_restablecimiento", OracleDbType.Decimal).Value =
            bitacora.LongitudRestablecimiento.HasValue
                ? (object)bitacora.LongitudRestablecimiento.Value
                : DBNull.Value;

        cmd.Parameters.Add("p_tiempo_perdida", OracleDbType.Decimal).Value =
            bitacora.TiempoPerdidaTransmision.HasValue
                ? (object)bitacora.TiempoPerdidaTransmision.Value
                : DBNull.Value;

        cmd.Parameters.Add("p_ruc_empresa", OracleDbType.Varchar2).Value =
            bitacora.RucOperador ?? (object)DBNull.Value;

        cmd.Parameters.Add("p_fecha_servicio_restabl", OracleDbType.TimeStamp).Value =
            bitacora.FechaInicioServicioRestabl.HasValue ? (object)bitacora.FechaInicioServicioRestabl.Value.LocalDateTime: DBNull.Value;


        var pIdBitacora = new OracleParameter("p_id_bitacora", OracleDbType.Int64)
        {
            Direction = ParameterDirection.Output
        };
        cmd.Parameters.Add(pIdBitacora);

        await cmd.ExecuteNonQueryAsync(ct);

        var idBitacora = Convert.ToInt64(pIdBitacora.Value.ToString());
         
        return idBitacora;
    }
 
}
