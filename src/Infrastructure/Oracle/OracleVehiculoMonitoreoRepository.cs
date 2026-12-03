using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Options;
using Oracle.ManagedDataAccess.Client;
using System.Data;

namespace Infrastructure.Oracle;

public sealed class OracleVehiculoMonitoreoRepository : IVehiculoMonitoreoRepository
{
    private readonly string _connectionString;

    public OracleVehiculoMonitoreoRepository(IOptions<OracleOptions> options)
    {
        _connectionString = options.Value.ConnectionString;
    }

    public async Task<Dictionary<string, VehiculoMonitoreoInfo>> GetAllActivosAsync(CancellationToken ct)
    {
        var result = new Dictionary<string, VehiculoMonitoreoInfo>(StringComparer.OrdinalIgnoreCase);

        await using var con = new OracleConnection(_connectionString);
        await con.OpenAsync(ct);

        using var cmd = con.CreateCommand();
        // Base: SICM_VEHICULO_MONITOREO (mismo set de IMEI/PLACA que antes -> el chequeo IMEI/placa NO cambia).
        // Enriquecido (LEFT JOIN) con la ruta/empresa AUTORITATIVA del padron TM_*:
        //   TM_VEHICULO.ID_EMPRESA_RUTA -> TR_EMPRESA_RUTA (CODIGO_RUTA, RUC) ; IMEI via SICM_UNIDAD_GPS.
        // Esta RUTA NO se corrompe con las tramas (a diferencia de SICM_VEHICULO_MONITOREO.RUTA).
        cmd.CommandText = @"
            SELECT vm.IMEI, vm.PLACA, auth.RUC, auth.RUTAS
            FROM SISSUBSIDIO.SICM_VEHICULO_MONITOREO vm
            LEFT JOIN (
                SELECT GPS.IMEI,
                       MAX(TE.RUC) AS RUC,
                       LISTAGG(TER.CODIGO_RUTA, ',') WITHIN GROUP (ORDER BY TER.CODIGO_RUTA) AS RUTAS
                FROM TM_EMPRESA@DBL_ORCLATU TE
                JOIN TR_EMPRESA_RUTA@DBL_ORCLATU TER ON TER.RUC = TE.RUC AND TER.ID_ESTADO = 1
                JOIN TM_VEHICULO@DBL_ORCLATU TV ON TV.ID_EMPRESA_RUTA = TER.ID_EMPRESA_RUTA AND TV.ID_ESTADO = 1
                JOIN TM_TARJETA_CIRCULACION@DBL_ORCLATU TTC ON TTC.ID_VEHICULO = TV.ID_VEHICULO AND TTC.ID_ESTADO IN (1,4)
                JOIN SISSUBSIDIO.SICM_VEHICULO_MONITOREO TVM ON TVM.PLACA = TV.PLACA AND TVM.ID_ESTADO = 1
                JOIN SISSUBSIDIO.SICM_UNIDAD_GPS GPS ON GPS.ID_VEHICULO_MONITOREO = TVM.ID_VEHICULO_MONITOREO AND GPS.ID_ESTADO = 1
                WHERE TE.ID_ESTADO = 1 AND GPS.IMEI IS NOT NULL
                GROUP BY GPS.IMEI
            ) auth ON auth.IMEI = vm.IMEI
            WHERE vm.ID_ESTADO = 1
              AND vm.IMEI IS NOT NULL
              AND vm.PLACA IS NOT NULL";

        using var rdr = await cmd.ExecuteReaderAsync(CommandBehavior.SequentialAccess, ct);
        while (await rdr.ReadAsync(ct))
        {
            var imei = rdr.GetString(0)?.Trim();
            var placa = rdr.GetString(1)?.Trim();
            if (string.IsNullOrEmpty(imei) || string.IsNullOrEmpty(placa)) continue;

            var ruc = rdr.IsDBNull(2) ? null : rdr.GetString(2)?.Trim();
            var rutasRaw = rdr.IsDBNull(3) ? null : rdr.GetString(3);
            var rutas = string.IsNullOrWhiteSpace(rutasRaw)
                ? Array.Empty<string>()
                : rutasRaw.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);

            result[imei] = new VehiculoMonitoreoInfo(placa, ruc, rutas);
        }

        return result;
    }
}
