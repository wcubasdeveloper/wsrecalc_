using Infrastructure.Options;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;

namespace Infrastructure.Background;

/// <summary>
/// Purga periódica de archivos de log antiguos en FailureLogPath.
/// Conserva los últimos LoggingOptions.daysLogs días (por fecha de última modificación).
/// Corre al iniciar y cada 12 horas.
/// </summary>
public class LogRetentionWorker : BackgroundService
{
    private readonly LoggingOptions _opts;
    private readonly ILogger<LogRetentionWorker> _logger;
    private readonly TimeSpan _intervalo = TimeSpan.FromHours(12);

    public LogRetentionWorker(IOptions<LoggingOptions> opts, ILogger<LogRetentionWorker> logger)
    {
        _opts = opts.Value;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            try { Purgar(); }
            catch (Exception ex) { _logger.LogError(ex, "Error purgando archivos de log"); }

            await Task.Delay(_intervalo, ct);
        }
    }

    private void Purgar()
    {
        var dir = _opts.FailureLogPath;
        if (string.IsNullOrWhiteSpace(dir) || !Directory.Exists(dir)) return;

        var dias = _opts.daysLogs > 0 ? _opts.daysLogs : 7;
        var cutoff = DateTime.Now.AddDays(-dias);
        int eliminados = 0;

        foreach (var archivo in Directory.EnumerateFiles(dir, "*.json"))
        {
            try
            {
                var fi = new FileInfo(archivo);
                if (fi.LastWriteTime < cutoff)
                {
                    fi.Delete();
                    eliminados++;
                }
            }
            catch (Exception ex)
            {
                _logger.LogWarning(ex, "No se pudo eliminar el log {archivo}", archivo);
            }
        }

        if (eliminados > 0)
            _logger.LogInformation("Purga de logs: {n} archivos con más de {d} días eliminados", eliminados, dias);
    }
}
