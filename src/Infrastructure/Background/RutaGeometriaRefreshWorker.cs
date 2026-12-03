using Application.Abstractions;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Background;

public class RutaGeometriaRefreshWorker : BackgroundService
{
    private readonly IRutaGeometriaCache _cache;
    private readonly ILogger<RutaGeometriaRefreshWorker> _logger;
    private readonly TimeSpan _intervaloRefresco = TimeSpan.FromHours(1);

    public RutaGeometriaRefreshWorker(
        IRutaGeometriaCache cache,
        ILogger<RutaGeometriaRefreshWorker> logger)
    {
        _cache = cache;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        _logger.LogInformation("RutaGeometriaRefreshWorker: Carga inicial...");

        // Carga inicial obligatoria
        await _cache.CargarTodasAsync(ct);

        _logger.LogInformation(
            "RutaGeometriaRefreshWorker: {count} rutas cargadas. Refresco cada {h}h",
            _cache.TotalRutasCargadas, _intervaloRefresco.TotalHours);

        while (!ct.IsCancellationRequested)
        {
            await Task.Delay(_intervaloRefresco, ct);
            await _cache.CargarTodasAsync(ct);
        }
    }
}