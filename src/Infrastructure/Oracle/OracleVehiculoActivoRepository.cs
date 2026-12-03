using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System.Data;

namespace Infrastructure.Oracle;

public sealed class OracleVehiculoActivoRepository : IVehiculoActivoRepository
{
    private readonly string _connectionString;

    public OracleVehiculoActivoRepository(IOptions<OracleOptions> options)
    {
        _connectionString = options.Value.ConnectionString;
    }

    public async Task<IReadOnlyList<VehiculoActivoInfo>> GetActivosAsync(int minutosVentana, CancellationToken ct)
    {
        var result = new List<VehiculoActivoInfo>();
        var desde = DateTime.Now.AddMinutes(-minutosVentana);

        await using var con = new OracleConnection(_connectionString);
        await con.OpenAsync(ct);

        using var cmd = con.CreateCommand();
        cmd.BindByName = true;
        cmd.CommandTimeout = 30;
        cmd.CommandText = @"
            SELECT RUC, PLACA, RUTA, FECHA_HORA_TRACK, LATITUD, LONGITUD, VELOCIDAD, FECHORA_INI_VIAJE, SENTIDO
            FROM SISSUBSIDIO.SICM_VEHICULO_MONITOREO
            WHERE ID_ESTADO = 1
              AND FECHA_HORA_TRACK >= :desde";
        cmd.Parameters.Add(":desde", OracleDbType.TimeStamp, desde, ParameterDirection.Input);

        using var rdr = await cmd.ExecuteReaderAsync(CommandBehavior.SequentialAccess, ct);
        while (await rdr.ReadAsync(ct))
        {
            var ruc = rdr.IsDBNull(0) ? null : rdr.GetString(0)?.Trim();
            var placa = rdr.IsDBNull(1) ? null : rdr.GetString(1)?.Trim();
            if (string.IsNullOrEmpty(placa)) continue;

            var codigoRuta = rdr.IsDBNull(2) ? null : rdr.GetString(2)?.Trim();
            var fechaHoraTrack = rdr.GetDateTime(3);
            var latitud = rdr.IsDBNull(4) ? 0m : rdr.GetDecimal(4);
            var longitud = rdr.IsDBNull(5) ? 0m : rdr.GetDecimal(5);
            var velocidad = rdr.IsDBNull(6) ? (decimal?)null : rdr.GetDecimal(6);
            var fechoraIniViaje = rdr.IsDBNull(7) ? (DateTime?)null : rdr.GetDateTime(7);
            var sentido = rdr.IsDBNull(8) ? null : rdr.GetString(8)?.Trim();

            result.Add(new VehiculoActivoInfo(ruc, placa, codigoRuta, fechaHoraTrack, latitud, longitud, velocidad, fechoraIniViaje, sentido));
        }

        return result;
    }
}
