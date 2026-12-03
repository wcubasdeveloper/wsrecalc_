using Application.Abstractions;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;

namespace Infrastructure.Background;

/// <summary>
/// Carga inicial y refresco periódico del catálogo IMEI → PLACA en Redis,
/// para que la validación de IMEI en el ingreso no golpee Oracle por cada trama.
/// </summary>
public class VehiculoMonitoreoRefreshWorker : BackgroundService
{
    private readonly IVehiculoMonitoreoCache _cache;
    private readonly ILogger<VehiculoMonitoreoRefreshWorker> _logger;
    private readonly TimeSpan _intervalo = TimeSpan.FromMinutes(30);

    public VehiculoMonitoreoRefreshWorker(
        IVehiculoMonitoreoCache cache,
        ILogger<VehiculoMonitoreoRefreshWorker> logger)
    {
        _cache = cache;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        _logger.LogInformation("VehiculoMonitoreoRefreshWorker: carga inicial...");

        try { await _cache.RefreshAsync(ct); }
        catch (Exception ex) { _logger.LogError(ex, "Error en carga inicial del catálogo de vehículos"); }

        while (!ct.IsCancellationRequested)
        {
            await Task.Delay(_intervalo, ct);
            try { await _cache.RefreshAsync(ct); }
            catch (Exception ex) { _logger.LogError(ex, "Error refrescando el catálogo de vehículos"); }
        }
    }
}
