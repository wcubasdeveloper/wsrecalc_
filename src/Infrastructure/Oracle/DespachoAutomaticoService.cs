using Application.Abstractions;
using Domain.Common;
using Domain.Entities;
using Microsoft.Extensions.Logging;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Oracle;


public class DespachoAutomaticoService : IDespachoAutomaticoService
{
    private readonly IDespachoCache _cache;
    private readonly ICheckpointRepository _checkpointRepo;
    private readonly IViajeRepository _viajeRepo;
    private readonly ILogger<DespachoAutomaticoService> _logger;

    public DespachoAutomaticoService(
        IDespachoCache cache,
        ICheckpointRepository checkpointRepo,
        IViajeRepository viajeRepo,
        ILogger<DespachoAutomaticoService> logger)
    {
        _cache = cache;
        _checkpointRepo = checkpointRepo;
        _viajeRepo = viajeRepo;
        _logger = logger;
    }

    public async Task<ResultadoDespacho> ProcesarTramaAsync(TramaDespacho trama, CancellationToken ct)
    {
        // 1. Obtener checkpoints (cache → PostgreSQL)
        var checkpoints = await GetCheckpointsConCacheAsync(trama.RutaCodigo, trama.Sentido, ct);

        if (!checkpoints.Any())
        {
            return ResultadoVacio();
        }

        // 2. Obtener estado actual del viaje desde Redis
        var estadoViaje = await _cache.GetEstadoViajeAsync(trama.Placa);

        // 3. Verificar si está en algún checkpoint
        var checkpointAlcanzado = EncontrarCheckpointAlcanzado(
            double.Parse(trama.Latitud.ToString()),
            double.Parse(trama.Longitud.ToString()),
            checkpoints,
            estadoViaje?.CheckpointsPasados ?? new List<int>());

        if (checkpointAlcanzado == null)
        {
            // Actualizar última posición si hay viaje en curso
            if (estadoViaje != null)
            {
                estadoViaje.UltimaLat = double.Parse(trama.Latitud.ToString());
                estadoViaje.UltimaLon = double.Parse(trama.Longitud.ToString());
                await _cache.SetEstadoViajeAsync(trama.Placa, estadoViaje);
            }
            return ResultadoVacio(estadoViaje?.IdViaje);
        }

        // 4. Procesar checkpoint
        return await ProcesarCheckpointAsync(trama, estadoViaje, checkpointAlcanzado, checkpoints.Count, ct);
    }

    private async Task<List<CheckpointRedis>> GetCheckpointsConCacheAsync(
        string rutaCodigo, string sentido, CancellationToken ct)
    {
        var checkpoints = await _cache.GetCheckpointsAsync(rutaCodigo, sentido);

        if (!checkpoints.Any())
        {
            // Cargar desde PostgreSQL
            var dbCheckpoints = await _checkpointRepo.GetByRutaAsync(rutaCodigo, sentido, ct);

            if (dbCheckpoints.Any())
            {
                checkpoints = dbCheckpoints.Select(cp => new CheckpointRedis
                {
                    Id = cp.Id,
                    Orden = cp.Orden,
                    Tipo = cp.Tipo,
                    Nombre = cp.Nombre,
                    Latitud = cp.Latitud,
                    Longitud = cp.Longitud,
                    RadioMetros = cp.RadioMetros
                }).ToList();

                await _cache.SetCheckpointsAsync(rutaCodigo, sentido, checkpoints);
                _logger.LogDebug("Checkpoints cargados en cache para {ruta}:{sentido}", rutaCodigo, sentido);
            }
        }
        return checkpoints;
    }

    private CheckpointRedis? EncontrarCheckpointAlcanzado(
        double lat, double lon,
        List<CheckpointRedis> checkpoints,
        List<int> checkpointsPasados)
    {
        foreach (var cp in checkpoints.OrderBy(c => c.Orden))
        {
            // Saltar checkpoints ya pasados
            if (checkpointsPasados.Contains(cp.Orden))
                continue;

            var distancia = CalcularDistanciaMetros(lat, lon, cp.Latitud, cp.Longitud);

            if (distancia <= cp.RadioMetros)
            {
                return cp;
            }
        }

        return null;
    }

    private async Task<ResultadoDespacho> ProcesarCheckpointAsync(
        TramaDespacho trama,
        EstadoViajeRedis? estadoViaje,
        CheckpointRedis checkpoint,
        int totalCheckpoints,
        CancellationToken ct)
    {
        bool viajeIniciado = false;
        bool viajeCompletado = false;
        double porcentajeAvance = 0;

        // INICIO: Crear nuevo viaje
        if (checkpoint.Tipo == "INICIO")
        {
            // Si ya hay viaje en curso, ignorar
            if (estadoViaje?.Estado == "EN_CURSO")
            {
                _logger.LogWarning("Vehículo {placa} ya tiene viaje en curso ID:{id}",
                    trama.Placa, estadoViaje.IdViaje);
                return ResultadoVacio(estadoViaje.IdViaje);
            }

            // Crear viaje en Oracle
            var idViaje = await _viajeRepo.IniciarViajeAsync(
                trama.Placa,
                trama.Imei,
                trama.RutaCodigo,
                trama.Sentido,
                trama.RucEmpresa,
                totalCheckpoints,
                double.Parse(trama.Latitud.ToString()),
                double.Parse(trama.Longitud.ToString()),
                trama.Timestamp,
                trama.Conductor,
                ct);

            // Crear estado en Redis
            estadoViaje = new EstadoViajeRedis
            {
                IdViaje = idViaje,
                Placa = trama.Placa,
                Imei = trama.Imei,
                RutaCodigo = trama.RutaCodigo,
                Sentido = trama.Sentido,
                RucEmpresa = trama.RucEmpresa,
                Estado = "EN_CURSO",
                TotalCheckpoints = totalCheckpoints,
                CheckpointActual = 1,
                CheckpointsPasados = new List<int> { 1 },
                HoraInicio = trama.Timestamp,
                HoraUltimoCheckpoint = trama.Timestamp,
                UltimaLat = double.Parse(trama.Latitud.ToString()),
                UltimaLon = double.Parse(trama.Longitud.ToString())
            };

            await _cache.SetEstadoViajeAsync(trama.Placa, estadoViaje);

            viajeIniciado = true;
            porcentajeAvance = Math.Round(1.0 / totalCheckpoints * 100, 2);

            _logger.LogInformation("Viaje INICIADO - Placa:{placa} ID:{id} Ruta:{ruta}",
                trama.Placa, idViaje, trama.RutaCodigo);
        }
        // INTERMEDIO o FIN: Actualizar viaje existente
        else if (estadoViaje?.Estado == "EN_CURSO")
        {
            // Validar secuencia
            var siguienteEsperado = estadoViaje.CheckpointActual + 1;

            if (checkpoint.Orden != siguienteEsperado)
            {
                _logger.LogWarning(
                    "Checkpoint fuera de secuencia - Placa:{placa} Esperado:{esperado} Recibido:{recibido}",
                    trama.Placa, siguienteEsperado, checkpoint.Orden);
                // Permitir saltos (el vehículo pudo pasar rápido por uno)
            }

            // Registrar checkpoint en Oracle
            await _viajeRepo.RegistrarCheckpointAsync(
                estadoViaje.IdViaje,
                checkpoint.Orden,
                checkpoint.Tipo,
                checkpoint.Nombre,
                double.Parse(trama.Latitud.ToString()),
                double.Parse(trama.Longitud.ToString()),
                trama.Timestamp,
                estadoViaje.KmRecorridos,
                ct);

            // Actualizar estado en Redis
            estadoViaje.CheckpointActual = checkpoint.Orden;
            estadoViaje.CheckpointsPasados.Add(checkpoint.Orden);
            estadoViaje.HoraUltimoCheckpoint = trama.Timestamp;
            estadoViaje.UltimaLat = double.Parse(trama.Latitud.ToString());
            estadoViaje.UltimaLon = double.Parse(trama.Longitud.ToString());

            porcentajeAvance = Math.Round((double)checkpoint.Orden / estadoViaje.TotalCheckpoints * 100, 2);

            // FIN: Completar viaje
            if (checkpoint.Tipo == "FIN")
            {
                estadoViaje.Estado = "COMPLETADO";

                await _viajeRepo.CompletarViajeAsync(
                    estadoViaje.IdViaje,
                    double.Parse(trama.Latitud.ToString()),
                    double.Parse(trama.Longitud.ToString()),
                    trama.Timestamp,
                    estadoViaje.KmRecorridos,
                    ct);

                // Eliminar de Redis
                await _cache.DeleteEstadoViajeAsync(trama.Placa);

                viajeCompletado = true;
                porcentajeAvance = 100;

                _logger.LogInformation("Viaje COMPLETADO - Placa:{placa} ID:{id}",
                    trama.Placa, estadoViaje.IdViaje);

                return new ResultadoDespacho(
                    true, checkpoint.Orden, checkpoint.Tipo, checkpoint.Nombre,
                    false, true, estadoViaje.IdViaje, 100);
            }

            await _cache.SetEstadoViajeAsync(trama.Placa, estadoViaje);

            _logger.LogInformation(
                "Checkpoint alcanzado - Placa:{placa} CP:{orden}/{total} ({porcentaje}%)",
                trama.Placa, checkpoint.Orden, estadoViaje.TotalCheckpoints, porcentajeAvance);
        }
        else
        {
            // Checkpoint sin viaje activo
            _logger.LogWarning("Checkpoint {tipo} sin viaje activo - Placa:{placa}",
                checkpoint.Tipo, trama.Placa);
            return ResultadoVacio();
        }

        return new ResultadoDespacho(
            true, checkpoint.Orden, checkpoint.Tipo, checkpoint.Nombre,
            viajeIniciado, viajeCompletado, estadoViaje?.IdViaje, porcentajeAvance);
    }

    private static ResultadoDespacho ResultadoVacio(long? idViaje = null) =>
        new(false, null, null, null, false, false, idViaje, null);

    private static double CalcularDistanciaMetros(double lat1, double lon1, double lat2, double lon2)
    {
        const double R = 6371000;
        var dLat = ToRad(lat2 - lat1);
        var dLon = ToRad(lon2 - lon1);
        var a = Math.Sin(dLat / 2) * Math.Sin(dLat / 2) +
                Math.Cos(ToRad(lat1)) * Math.Cos(ToRad(lat2)) *
                Math.Sin(dLon / 2) * Math.Sin(dLon / 2);
        return R * 2 * Math.Atan2(Math.Sqrt(a), Math.Sqrt(1 - a));
    }

    private static double ToRad(double deg) => deg * Math.PI / 180;
}
