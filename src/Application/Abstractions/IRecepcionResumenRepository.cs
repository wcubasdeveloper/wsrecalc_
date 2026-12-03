using Domain.Entities;

namespace Application.Abstractions;

public interface IRecepcionResumenRepository
{
    /// <summary>MERGE (suma) de filas agregadas de recepción en SICM_RECEPCION_RESUMEN.</summary>
    Task UpsertBatchAsync(IReadOnlyList<RecepcionResumenItem> items, CancellationToken ct);
}
