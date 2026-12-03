using Application.Abstractions;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;

namespace Infrastructure.Background;

/// <summary>
/// Vuelca periódicamente el acumulador de recepción (IRecepcionLedger) a la base.
/// </summary>
public sealed class RecepcionFlushWorker : BackgroundService
{
    private readonly IRecepcionLedger _ledger;
    private readonly ILogger<RecepcionFlushWorker> _logger;
    private readonly TimeSpan _intervalo = TimeSpan.FromSeconds(60);

    public RecepcionFlushWorker(IRecepcionLedger ledger, ILogger<RecepcionFlushWorker> logger)
    {
        _ledger = ledger;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            try { await Task.Delay(_intervalo, ct); } catch (OperationCanceledException) { break; }
            try { await _ledger.FlushAsync(ct); }
            catch (Exception ex) { _logger.LogError(ex, "Error en RecepcionFlushWorker"); }
        }
        // flush final al apagar
        try { await _ledger.FlushAsync(CancellationToken.None); } catch { }
    }
}
