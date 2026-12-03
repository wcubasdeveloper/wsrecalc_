using Application.Abstractions;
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

public class OracleViajeRepository : IViajeRepository
{
    private readonly string _connectionString;
    private readonly ILogger<OracleViajeRepository> _logger;

    public OracleViajeRepository(
        IOptions<OracleOptions> options,
        ILogger<OracleViajeRepository> logger)
    {
        _connectionString = options.Value.ConnectionString;
        _logger = logger;
    }

    public async Task<long> IniciarViajeAsync(
        string placa,
        string imei,
        string rutaCodigo,
        string sentido,
        string rucEmpresa,
        int totalCheckpoints,
        double latitud,
        double longitud,
        DateTimeOffset horaInicio,
        string conductor,
        CancellationToken ct)
    {
        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new OracleCommand("PKG_SICM_VIAJE.SP_INICIAR_VIAJE", conn)
        {
            CommandType = CommandType.StoredProcedure,
            BindByName = true
        };

        cmd.Parameters.Add("p_placa", OracleDbType.Varchar2).Value = placa;
        cmd.Parameters.Add("p_imei", OracleDbType.Varchar2).Value = imei ?? (object)DBNull.Value;
        cmd.Parameters.Add("p_codigo_ruta", OracleDbType.Varchar2).Value = rutaCodigo;
        cmd.Parameters.Add("p_sentido", OracleDbType.Varchar2).Value = sentido;
        cmd.Parameters.Add("p_ruc_empresa", OracleDbType.Varchar2).Value = rucEmpresa;
        cmd.Parameters.Add("p_total_checkpoints", OracleDbType.Int32).Value = totalCheckpoints;
        cmd.Parameters.Add("p_latitud", OracleDbType.Decimal).Value = latitud;
        cmd.Parameters.Add("p_longitud", OracleDbType.Decimal).Value = longitud;
        cmd.Parameters.Add("p_hora_inicio", OracleDbType.TimeStamp).Value = horaInicio.LocalDateTime;
        cmd.Parameters.Add("p_conductor", OracleDbType.Varchar2).Value = conductor;

        var pIdViaje = new OracleParameter("p_id_viaje", OracleDbType.Int64)
        {
            Direction = ParameterDirection.Output
        };
        cmd.Parameters.Add(pIdViaje);

        await cmd.ExecuteNonQueryAsync(ct);

        var idViaje = Convert.ToInt64(pIdViaje.Value.ToString());

        _logger.LogInformation("Viaje iniciado - ID:{id} Placa:{placa} Ruta:{ruta}, Condcutor:{conductor}",
            idViaje, placa, rutaCodigo, conductor);

        return idViaje;
    }

    public async Task RegistrarCheckpointAsync(
        long idViaje,
        int ordenCheckpoint,
        string tipoCheckpoint,
        string? nombreCheckpoint,
        double latitud,
        double longitud,
        DateTimeOffset horaLlegada,
        double kmAcumulados,
        CancellationToken ct)
    {
        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new OracleCommand("PKG_SICM_VIAJE.SP_REGISTRAR_CHECKPOINT", conn)
        {
            CommandType = CommandType.StoredProcedure,
            BindByName = true
        };

        cmd.Parameters.Add("p_id_viaje", OracleDbType.Int64).Value = idViaje;
        cmd.Parameters.Add("p_orden_checkpoint", OracleDbType.Int32).Value = ordenCheckpoint;
        cmd.Parameters.Add("p_tipo_checkpoint", OracleDbType.Varchar2).Value = tipoCheckpoint;
        cmd.Parameters.Add("p_nombre_checkpoint", OracleDbType.Varchar2).Value = nombreCheckpoint ?? (object)DBNull.Value;
        cmd.Parameters.Add("p_latitud", OracleDbType.Decimal).Value = latitud;
        cmd.Parameters.Add("p_longitud", OracleDbType.Decimal).Value = longitud;
        cmd.Parameters.Add("p_hora_llegada", OracleDbType.TimeStamp).Value = horaLlegada.LocalDateTime;
        cmd.Parameters.Add("p_kmrecorridos", OracleDbType.Decimal).Value = kmAcumulados;

        await cmd.ExecuteNonQueryAsync(ct);

        _logger.LogDebug("Checkpoint registrado - Viaje:{id} Orden:{orden} Tipo:{tipo}",
            idViaje, ordenCheckpoint, tipoCheckpoint);
    }

    public async Task CompletarViajeAsync(
        long idViaje,
        double latitud,
        double longitud,
        DateTimeOffset horaFin,
        double kmRecorridos,
        CancellationToken ct)
    {
        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new OracleCommand("PKG_SICM_VIAJE.SP_COMPLETAR_VIAJE", conn)
        {
            CommandType = CommandType.StoredProcedure,
            BindByName = true
        };

        cmd.Parameters.Add("p_id_viaje", OracleDbType.Int64).Value = idViaje;
        cmd.Parameters.Add("p_latitud", OracleDbType.Decimal).Value = latitud;
        cmd.Parameters.Add("p_longitud", OracleDbType.Decimal).Value = longitud;
        cmd.Parameters.Add("p_hora_fin", OracleDbType.TimeStamp).Value = horaFin.LocalDateTime;
        cmd.Parameters.Add("p_kmrecorridos", OracleDbType.Decimal).Value = kmRecorridos;

        await cmd.ExecuteNonQueryAsync(ct);

        _logger.LogInformation("Viaje completado - ID:{id}", idViaje);
    }

    public async Task TruncarViajeAsync(
        long idViaje,
        string motivo,
        double kmRecorridos,
        CancellationToken ct)
    {
        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new OracleCommand("PKG_SICM_VIAJE.SP_TRUNCAR_VIAJE", conn)
        {
            CommandType = CommandType.StoredProcedure,
            BindByName = true
        };

        cmd.Parameters.Add("p_id_viaje", OracleDbType.Int64).Value = idViaje;
        cmd.Parameters.Add("p_motivo", OracleDbType.Varchar2).Value = motivo;
        cmd.Parameters.Add("p_kmrecorridos", OracleDbType.Decimal).Value = kmRecorridos;

        await cmd.ExecuteNonQueryAsync(ct);

        _logger.LogWarning("Viaje truncado - ID:{id} Motivo:{motivo}", idViaje, motivo);
    }

}