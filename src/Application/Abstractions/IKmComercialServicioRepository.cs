using Domain.Entities;
namespace Application.Abstractions;

public interface IKmComercialServicioRepository
{
    Task<long> IniciarServicioAsync(EstadoKmComercialRedis estado, CancellationToken ct);
    Task CerrarServicioAsync(EstadoKmComercialRedis estado, string motivoCierre, string resultado, CancellationToken ct);
    Task InsertBatchTrazaAsync(List<KmTraza> trazas, CancellationToken ct);

    /// <summary>
    /// Actualiza en vivo la cabecera (km y contadores) de los viajes ABIERTOS.
    /// Se invoca al final de cada batch para reflejar el avance sin esperar al cierre.
    /// </summary>
    Task ActualizarProgresoBatchAsync(List<EstadoKmComercialRedis> estados, CancellationToken ct);
}