using Domain.Entities;

namespace Application.Abstractions;

/// <summary>
/// Caché (Redis) del catálogo IMEI → {PLACA, RUC, RUTAS} de vehículos de monitoreo activos.
/// Evita golpear Oracle en cada trama para validar el IMEI/placa/pertenencia.
/// </summary>
public interface IVehiculoMonitoreoCache
{
    /// <summary>
    /// Devuelve la PLACA registrada para el IMEI, o null si el IMEI no está
    /// registrado/activo en el catálogo.
    /// </summary>
    Task<string?> GetPlacaByImeiAsync(string imei, CancellationToken ct = default);

    /// <summary>
    /// Devuelve la entrada completa {PLACA, RUC, RUTAS} del IMEI, o null si no está registrado.
    /// </summary>
    Task<VehiculoMonitoreoInfo?> GetVehiculoByImeiAsync(string imei, CancellationToken ct = default);

    /// <summary>Recarga el catálogo completo desde Oracle hacia Redis.</summary>
    Task RefreshAsync(CancellationToken ct = default);
}
