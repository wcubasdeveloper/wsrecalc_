using Domain.Entities;

namespace Application.Abstractions;
public interface IKmComercialService
{
    Task ProcesarTramaAsync(RouteValidationRequest trama, CancellationToken ct);
    Task FlushAllTrazasAsync(CancellationToken ct);

    /// <summary>
    /// Actualiza en vivo la cabecera de los viajes ABIERTOS tocados en el batch
    /// (km y contadores), para que reflejen el avance sin esperar al cierre.
    /// </summary>
    Task FlushProgresoCabecerasAsync(CancellationToken ct);
}
