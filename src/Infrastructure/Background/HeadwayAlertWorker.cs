using Application.Abstractions;
using Application.Mappers;
using Domain.Common;
using Domain.Entities;
using Domain.Enums;
using Infrastructure.Options;
using Infrastructure.Redis;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Channels;
using System.Threading.Tasks;

namespace Infrastructure.Background;

/// <summary>
/// Worker en background que acumula alertas de headway/correteo en un Channel
/// y las flushea a Oracle en batch cada cierto intervalo o cuando se acumulan suficientes.
/// 
/// Similar a tu TrackBufferService existente, pero para alertas de headway.
/// 
/// Flujo:
///   HeadwayService detecta correteo → Encola en Channel → HeadwayAlertWorker → Oracle batch
/// </summary>
public class HeadwayAlertWorker : BackgroundService
{
    private readonly Channel<HeadwayResult> _channel;
    private readonly IServiceProvider _serviceProvider;
    private readonly ILogger<HeadwayAlertWorker> _logger;
    /// <summary>Máximo de alertas antes de forzar flush</summary>
    private const int MAX_BUFFER_SIZE = 100;

    /// <summary>Intervalo máximo entre flushes</summary>
    private static readonly TimeSpan FLUSH_INTERVAL = TimeSpan.FromMinutes(2);

    private readonly List<HeadwayResult> _buffer = new();
    private DateTime _lastFlush = DateTime.UtcNow;

    public HeadwayAlertWorker(
        Channel<HeadwayResult> channel,
        IServiceProvider serviceProvider,
        ILogger<HeadwayAlertWorker> logger)
    {
        _channel = channel;
        _serviceProvider = serviceProvider;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        _logger.LogInformation("HeadwayAlertWorker iniciado");

        // Timer para flush periódico
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(30));

        _ = Task.Run(async () =>
        {
            while (await timer.WaitForNextTickAsync(stoppingToken))
            {
                if (_buffer.Count > 0 && DateTime.UtcNow - _lastFlush > FLUSH_INTERVAL)
                {
                    await FlushAsync(stoppingToken);
                }
            }
        }, stoppingToken);

        // Leer del channel
        await foreach (var alerta in _channel.Reader.ReadAllAsync(stoppingToken))
        {
            _buffer.Add(alerta);

            if (_buffer.Count >= MAX_BUFFER_SIZE)
            {
                await FlushAsync(stoppingToken);
            }
        }

        // Flush final al cerrar
        if (_buffer.Count > 0)
        {
            await FlushAsync(stoppingToken);
        }
        _logger.LogInformation("HeadwayAlertWorker detenido");
    }

    private async Task FlushAsync(CancellationToken ct)
    {
        if (_buffer.Count == 0) return;

        var resultadosToFlush = new List<HeadwayResult>(_buffer);
        _buffer.Clear();

        using var scope = _serviceProvider.CreateScope();
        var repo = scope.ServiceProvider.GetRequiredService<IHeadwayAlertRepository>();

        foreach (var resultado in resultadosToFlush)
        {
            try
            {
                var evento = HeadwayEventoBuilder.FromHeadwayResult(resultado);
                await repo.InsertEventoAsync(evento, ct);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error insertando evento headway");
            }
        }
    }
}
