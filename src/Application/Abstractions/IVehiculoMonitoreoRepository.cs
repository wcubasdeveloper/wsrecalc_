using Domain.Entities;

namespace Application.Abstractions;

/// <summary>
/// Catálogo de vehículos de monitoreo (Oracle SICM_VEHICULO_MONITOREO, ID_ESTADO=1),
/// enriquecido con la ruta/empresa autoritativa del padrón TM_* (LEFT JOIN).
/// </summary>
public interface IVehiculoMonitoreoRepository
{
    /// <summary>Devuelve el mapa IMEI → {PLACA, RUC, RUTAS} de todos los vehículos activos.</summary>
    Task<Dictionary<string, VehiculoMonitoreoInfo>> GetAllActivosAsync(CancellationToken ct);
}
