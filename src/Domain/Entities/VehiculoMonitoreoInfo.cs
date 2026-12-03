namespace Domain.Entities;

/// <summary>
/// Entrada del catálogo de vehículos de monitoreo.
/// PLACA proviene de SICM_VEHICULO_MONITOREO (igual que antes).
/// RUC y RUTAS provienen del padrón autoritativo (TM_VEHICULO → TR_EMPRESA_RUTA),
/// pueden venir vacíos si el vehículo no está en el maestro TM_*.
/// Enriquecido = la entrada viene del formato nuevo (con RUC/RUTAS). Si es false,
/// es una entrada en formato viejo (transición de despliegue) → no aplicar pertenencia.
/// </summary>
public sealed record VehiculoMonitoreoInfo(string Placa, string? Ruc, string[] Rutas, bool Enriquecido = true);
