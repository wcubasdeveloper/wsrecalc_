using Domain.Entities;

namespace Application.Abstractions;

/// <summary>
/// Vehículos que están transmitiendo GPS en este momento (SICM_VEHICULO_MONITOREO).
/// </summary>
public interface IVehiculoActivoRepository
{
    /// <summary>Devuelve los vehículos con FECHA_HORA_TRACK dentro de los últimos <paramref name="minutosVentana"/> minutos.</summary>
    Task<IReadOnlyList<VehiculoActivoInfo>> GetActivosAsync(int minutosVentana, CancellationToken ct);
}
