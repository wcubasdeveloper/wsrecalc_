using Application.Abstractions;
using Infrastructure.Services;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;

namespace Infrastructure.Background;

public class KmComercialTimeoutWorker : BackgroundService
{
    private readonly IServiceProvider _serviceProvider;
    private readonly ILogger<KmComercialTimeoutWorker> _logger;
    private readonly TimeSpan _intervalo = TimeSpan.FromMinutes(15);
    private readonly int _horasTimeout = 4;

    public KmComercialTimeoutWorker(
        IServiceProvider serviceProvider,
        ILogger<KmComercialTimeoutWorker> logger)
    {
        _serviceProvider = serviceProvider;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        _logger.LogInformation("KmComercialTimeoutWorker iniciado. Intervalo: {min} min, Timeout: {h}h",
            _intervalo.TotalMinutes, _horasTimeout);

        while (!ct.IsCancellationRequested)
        {
            await Task.Delay(_intervalo, ct);

            try
            {
                using var scope = _serviceProvider.CreateScope();
                var cache = scope.ServiceProvider.GetRequiredService<IKmComercialCache>();
                var kmService = scope.ServiceProvider.GetRequiredService<IKmComercialService>();

                var placas = await cache.GetAllPlacasActivasAsync();
                var ahora = DateTime.UtcNow;
                int cerrados = 0;

                foreach (var placa in placas)
                {
                    var estado = await cache.GetEstadoAsync(placa);
                    if (estado == null) continue;

                    var horas = (ahora - estado.HoraUltimaTrama).TotalHours;
                    if (horas >= _horasTimeout)
                    {
                        // Usar el servicio para cerrar (incluye flush de trazas)
                        if (kmService is KmComercialService svc)
                        {
                            await svc.CerrarServicioAsync(estado, "TIMEOUT", ct);
                            cerrados++;
                        }
                    }
                }

                if (cerrados > 0)
                {
                    _logger.LogInformation(
                        "KmComercialTimeoutWorker: {count} servicios cerrados por timeout", cerrados);
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error en KmComercialTimeoutWorker");
            }
        }
    }
}
