using Application.Abstractions;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Presentation.WebSocket.Managers;

namespace Presentation.WebSocket.Service;

/// <summary>
/// Latido de actividad: cada N minutos registra clientes conectados y tramas del intervalo,
/// para probar que el sistema estuvo activo (conciliación con proveedores).
/// </summary>
public sealed class HeartbeatWorker : BackgroundService
{
    private readonly IServiceProvider _sp;
    private readonly IRecepcionLedger _ledger;
    private readonly WebSocketConnectionManager _wsManager;
    private readonly ILogger<HeartbeatWorker> _logger;
    private readonly TimeSpan _intervalo = TimeSpan.FromMinutes(5);
    private long _ultimoTotal;

    public HeartbeatWorker(IServiceProvider sp, IRecepcionLedger ledger,
        WebSocketConnectionManager wsManager, ILogger<HeartbeatWorker> logger)
    {
        _sp = sp;
        _ledger = ledger;
        _wsManager = wsManager;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        _ultimoTotal = _ledger.TotalRegistradas;
        while (!ct.IsCancellationRequested)
        {
            try { await Task.Delay(_intervalo, ct); } catch (OperationCanceledException) { break; }
            try
            {
                long total = _ledger.TotalRegistradas;
                long delta = total - _ultimoTotal;
                _ultimoTotal = total;

                using var scope = _sp.CreateScope();
                var repo = scope.ServiceProvider.GetRequiredService<IHeartbeatRepository>();
                await repo.InsertAsync(DateTimeOffset.Now, _wsManager.Count, delta, ct);
            }
            catch (Exception ex) { _logger.LogError(ex, "Error en HeartbeatWorker"); }
        }
    }
}
