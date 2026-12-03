namespace Domain.Entities;

/// <summary>
/// Snapshot de la última posición conocida de un vehículo (SICM_VEHICULO_MONITOREO),
/// solo para vehículos que transmitieron dentro de la ventana consultada.
/// </summary>
public sealed record VehiculoActivoInfo(
    string? Ruc,
    string Placa,
    string? CodigoRuta,
    DateTime FechaHoraTrack,
    decimal Latitud,
    decimal Longitud,
    decimal? Velocidad,
    DateTime? FechoraIniViaje,
    string? Sentido);
