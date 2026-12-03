using Application.Abstractions;
using Infrastructure.Options;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Background;

public class ViajeTimeoutWorker : BackgroundService
{
    private readonly IServiceProvider _serviceProvider;
    private readonly ILogger<ViajeTimeoutWorker> _logger;
    private readonly int _horasTimeout;
    private readonly int _minCheckpointsTrunco;  
    private readonly TimeSpan _intervaloChequeo;

    public ViajeTimeoutWorker(
        IServiceProvider serviceProvider,
        ILogger<ViajeTimeoutWorker> logger,
        IOptions<DespachoOptions> options)
    {
        _serviceProvider = serviceProvider;
        _logger = logger;
        _horasTimeout = options.Value.HorasTimeoutViaje; //  4 horas
        _intervaloChequeo = TimeSpan.FromMinutes(options.Value.MinutosIntervaloCheckTimeout); //  15 minutos
        _minCheckpointsTrunco = options.Value.MinCheckpointsParaTrunco;
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        _logger.LogInformation("ViajeTimeoutWorker iniciado - Timeout: {horas}h, Intervalo: {min}min",
            _horasTimeout, _intervaloChequeo.TotalMinutes);

        while (!stoppingToken.IsCancellationRequested)
        {
            try
            {
                await ProcesarViajesTruncosAsync(stoppingToken);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error en ViajeTimeoutWorker");
            }

            await Task.Delay(_intervaloChequeo, stoppingToken);
        }
    }

    private async Task ProcesarViajesTruncosAsync(CancellationToken ct)
    {
        using var scope = _serviceProvider.CreateScope();
        var cache = scope.ServiceProvider.GetRequiredService<IDespachoCache>();
        var viajeRepo = scope.ServiceProvider.GetRequiredService<IViajeRepository>();

        // 1. Obtener viajes activos desde Redis
        var placasActivas = await cache.GetAllViajesEnCursoKeysAsync();
        var ahora = DateTime.UtcNow;
        var truncados = 0;

        foreach (var placa in placasActivas)
        {
            var estado = await cache.GetEstadoViajeAsync(placa);

            if (estado == null) continue;

            // Verificar timeout
            var horasSinActividad = (ahora - estado.HoraUltimoCheckpoint).TotalHours;

            if (horasSinActividad >= _horasTimeout)
            {

                if (estado.CheckpointActual >= _minCheckpointsTrunco)
                {
                    var motivo = $"Timeout: Sin actividad por {horasSinActividad:F1} horas. " +
                             $"Avance: {estado.CheckpointActual}/{estado.TotalCheckpoints} checkpoints";

                    await viajeRepo.TruncarViajeAsync(estado.IdViaje, motivo,estado.KmRecorridos, ct);
                    truncados++;

                    _logger.LogWarning("Viaje TRUNCO - Placa:{placa} ID:{id} Avance:{actual}/{total} Motivo:{motivo}",
                        placa, estado.IdViaje, estado.CheckpointActual, estado.TotalCheckpoints, motivo);
                }

                // Eliminar de Redis
                await cache.DeleteEstadoViajeAsync(placa);
            }
        }

        if (truncados > 0)
        {
            _logger.LogInformation("ViajeTimeoutWorker: {count} viajes marcados como truncos", truncados);
        }
    }
}