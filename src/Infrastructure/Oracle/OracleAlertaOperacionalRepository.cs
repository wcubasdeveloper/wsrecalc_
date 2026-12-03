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

public class OracleAlertaOperacionalRepository : IAlertaOperacionalRepository
{
    private readonly string _connectionString;
    private readonly ILogger<OracleAlertaOperacionalRepository> _logger;

    public OracleAlertaOperacionalRepository(
        IOptions<OracleOptions> options,
        ILogger<OracleAlertaOperacionalRepository> logger)
    {
        _connectionString = options.Value.ConnectionString;
        _logger = logger;
    }

    public async Task<long> InsertAsync(AlertaOperacional alerta, CancellationToken ct)
    {
        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new OracleCommand("PKG_SICM_ALERTA_OPERACIONAL.SP_INSERT_ALERTA", conn)
        {
            CommandType = CommandType.StoredProcedure
        };

        // Parámetros de entrada
        cmd.Parameters.Add("p_placa", OracleDbType.Varchar2).Value = alerta.Placa;
        cmd.Parameters.Add("p_codigo_ruta", OracleDbType.Varchar2).Value = (object?)alerta.CodigoRuta ?? DBNull.Value;
        cmd.Parameters.Add("p_fecha_alerta", OracleDbType.Date).Value = alerta.FechaAlerta;
        cmd.Parameters.Add("p_ruc_empresa", OracleDbType.Varchar2).Value = alerta.RucEmpresa;
        cmd.Parameters.Add("p_hora_alerta", OracleDbType.Varchar2).Value = (object?)alerta.HoraAlerta ?? DBNull.Value;
        cmd.Parameters.Add("p_id_tipo_alerta", OracleDbType.Int32).Value = alerta.IdTipoAlerta;
        cmd.Parameters.Add("p_descripcion", OracleDbType.Varchar2).Value = (object?)alerta.DescripcionAlerta ?? DBNull.Value;
        cmd.Parameters.Add("p_fecha_hora_track", OracleDbType.TimeStamp).Value = (object?)alerta.FechaHoraTrack ?? DBNull.Value;
        cmd.Parameters.Add("p_latitud", OracleDbType.Decimal).Value = alerta.Latitud;
        cmd.Parameters.Add("p_longitud", OracleDbType.Decimal).Value = alerta.Longitud;
        cmd.Parameters.Add("p_velocidad", OracleDbType.Decimal).Value = (object?)alerta.Velocidad ?? DBNull.Value;
        cmd.Parameters.Add("p_id_estado", OracleDbType.Int32).Value = alerta.IdEstado;

        // Parámetro de salida
        var outParam = cmd.Parameters.Add("p_id_generado", OracleDbType.Int64);
        outParam.Direction = ParameterDirection.Output;

        await cmd.ExecuteNonQueryAsync(ct);

        var idGenerado = Convert.ToInt64(outParam.Value.ToString());
        _logger.LogDebug("Alerta insertada con ID: {id}", idGenerado);

        return idGenerado;
    }

    public async Task<int> InsertBatchAsync(List<AlertaOperacional> alertas, CancellationToken ct)
    {
        if (!alertas.Any()) return 0;

        await using var conn = new OracleConnection(_connectionString);
        await conn.OpenAsync(ct);

        await using var cmd = new OracleCommand("PKG_SICM_ALERTA_OPERACIONAL.SP_INSERT_ALERTA_BATCH", conn)
        {
            CommandType = CommandType.StoredProcedure,
            BindByName = true  // Importante para evitar errores de orden
        };

        var count = alertas.Count;

        // p_placas
        var pPlacas = new OracleParameter("p_placas", OracleDbType.Varchar2);
        pPlacas.Direction = ParameterDirection.Input;
        pPlacas.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pPlacas.Value = alertas.Select(a => a.Placa).ToArray();
        pPlacas.Size = count;
        pPlacas.ArrayBindSize = Enumerable.Repeat(10, count).ToArray();
        cmd.Parameters.Add(pPlacas);

        // p_codigos_ruta
        var pCodigosRuta = new OracleParameter("p_codigos_ruta", OracleDbType.Varchar2);
        pCodigosRuta.Direction = ParameterDirection.Input;
        pCodigosRuta.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pCodigosRuta.Value = alertas.Select(a => a.CodigoRuta ?? string.Empty).ToArray();
        pCodigosRuta.Size = count;
        pCodigosRuta.ArrayBindSize = Enumerable.Repeat(100, count).ToArray();
        cmd.Parameters.Add(pCodigosRuta);

        // p_fechas_alerta
        var pFechasAlerta = new OracleParameter("p_fechas_alerta", OracleDbType.Date);
        pFechasAlerta.Direction = ParameterDirection.Input;
        pFechasAlerta.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pFechasAlerta.Value = alertas.Select(a => a.FechaAlerta).ToArray();
        pFechasAlerta.Size = count;
        cmd.Parameters.Add(pFechasAlerta);

        // p_rucs_empresa
        var pRucsEmpresa = new OracleParameter("p_rucs_empresa", OracleDbType.Varchar2);
        pRucsEmpresa.Direction = ParameterDirection.Input;
        pRucsEmpresa.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pRucsEmpresa.Value = alertas.Select(a => a.RucEmpresa).ToArray();
        pRucsEmpresa.Size = count;
        pRucsEmpresa.ArrayBindSize = Enumerable.Repeat(11, count).ToArray();
        cmd.Parameters.Add(pRucsEmpresa);

        // p_horas_alerta
        var pHorasAlerta = new OracleParameter("p_horas_alerta", OracleDbType.Varchar2);
        pHorasAlerta.Direction = ParameterDirection.Input;
        pHorasAlerta.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pHorasAlerta.Value = alertas.Select(a => a.HoraAlerta ?? string.Empty).ToArray();
        pHorasAlerta.Size = count;
        pHorasAlerta.ArrayBindSize = Enumerable.Repeat(8, count).ToArray();
        cmd.Parameters.Add(pHorasAlerta);

        // p_tipos_alerta
        var pTiposAlerta = new OracleParameter("p_tipos_alerta", OracleDbType.Int32);
        pTiposAlerta.Direction = ParameterDirection.Input;
        pTiposAlerta.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pTiposAlerta.Value = alertas.Select(a => a.IdTipoAlerta).ToArray();
        pTiposAlerta.Size = count;
        cmd.Parameters.Add(pTiposAlerta);

        // p_descripciones
        var pDescripciones = new OracleParameter("p_descripciones", OracleDbType.Varchar2);
        pDescripciones.Direction = ParameterDirection.Input;
        pDescripciones.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pDescripciones.Value = alertas.Select(a => a.DescripcionAlerta ?? string.Empty).ToArray();
        pDescripciones.Size = count;
        pDescripciones.ArrayBindSize = Enumerable.Repeat(300, count).ToArray();
        cmd.Parameters.Add(pDescripciones);

        // p_fechas_track
        var pFechasTrack = new OracleParameter("p_fechas_track", OracleDbType.Date);
        pFechasTrack.Direction = ParameterDirection.Input;
        pFechasTrack.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pFechasTrack.Value = alertas.Select(a => a.FechaHoraTrack?.LocalDateTime ?? DateTime.MinValue).ToArray();
        pFechasTrack.Size = count;
        cmd.Parameters.Add(pFechasTrack);

        // p_latitudes
        var pLatitudes = new OracleParameter("p_latitudes", OracleDbType.Decimal);
        pLatitudes.Direction = ParameterDirection.Input;
        pLatitudes.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pLatitudes.Value = alertas.Select(a => a.Latitud).ToArray();
        pLatitudes.Size = count;
        cmd.Parameters.Add(pLatitudes);

        // p_longitudes
        var pLongitudes = new OracleParameter("p_longitudes", OracleDbType.Decimal);
        pLongitudes.Direction = ParameterDirection.Input;
        pLongitudes.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pLongitudes.Value = alertas.Select(a => a.Longitud).ToArray();
        pLongitudes.Size = count;
        cmd.Parameters.Add(pLongitudes);

        // p_velocidades
        var pVelocidades = new OracleParameter("p_velocidades", OracleDbType.Decimal);
        pVelocidades.Direction = ParameterDirection.Input;
        pVelocidades.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pVelocidades.Value = alertas.Select(a => a.Velocidad ?? 0m).ToArray();
        pVelocidades.Size = count;
        cmd.Parameters.Add(pVelocidades);

        // p_estados
        var pEstados = new OracleParameter("p_estados", OracleDbType.Int32);
        pEstados.Direction = ParameterDirection.Input;
        pEstados.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pEstados.Value = alertas.Select(a => a.IdEstado).ToArray();
        pEstados.Size = count;
        cmd.Parameters.Add(pEstados);

        // p_count (número de elementos)
        var pCount = new OracleParameter("p_count", OracleDbType.Int32);
        pCount.Direction = ParameterDirection.Input;
        pCount.Value = count;
        cmd.Parameters.Add(pCount);

        // p_sentido
        var pSentidoAlerta = new OracleParameter("p_sentido", OracleDbType.Varchar2);
        pSentidoAlerta.Direction = ParameterDirection.Input;
        pSentidoAlerta.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pSentidoAlerta.Value = alertas.Select(a => a.sentido ?? string.Empty).ToArray();
        pSentidoAlerta.Size = count;
        pSentidoAlerta.ArrayBindSize = Enumerable.Repeat(10, count).ToArray();
        cmd.Parameters.Add(pSentidoAlerta);

        // p_conductor
        var pConductorAlerta = new OracleParameter("p_conductor", OracleDbType.Varchar2);
        pConductorAlerta.Direction = ParameterDirection.Input;
        pConductorAlerta.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pConductorAlerta.Value = alertas.Select(a => a.conductor ?? string.Empty).ToArray();
        pConductorAlerta.Size = count;
        pConductorAlerta.ArrayBindSize = Enumerable.Repeat(100, count).ToArray();
        cmd.Parameters.Add(pConductorAlerta);

        // p_fecha_hora_ini
        var pFechaHoraIniViaje = new OracleParameter("p_fecha_hora_ini", OracleDbType.Date);
        pFechaHoraIniViaje.Direction = ParameterDirection.Input;
        pFechaHoraIniViaje.CollectionType = OracleCollectionType.PLSQLAssociativeArray;
        pFechaHoraIniViaje.Value = alertas.Select(a => a.FechaHoraInicioViaje?.LocalDateTime ?? DateTime.MinValue).ToArray();
        pFechaHoraIniViaje.Size = count;
        cmd.Parameters.Add(pFechaHoraIniViaje);

        // p_total_insertados (salida)
        var pTotalInsertados = new OracleParameter("p_total_insertados", OracleDbType.Int32);
        pTotalInsertados.Direction = ParameterDirection.Output;
        cmd.Parameters.Add(pTotalInsertados);

        await cmd.ExecuteNonQueryAsync(ct);

        var totalInsertados = Convert.ToInt32(pTotalInsertados.Value.ToString());
        _logger.LogInformation("Insertadas {count} alertas operacionales via SP", totalInsertados);

        return totalInsertados;
    }
}
