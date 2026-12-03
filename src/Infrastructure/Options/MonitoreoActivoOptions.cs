namespace Infrastructure.Options;

/// <summary>
/// Credenciales Basic Auth y parámetros del endpoint de vehículos activos (monitoreo en vivo).
/// </summary>
public sealed class MonitoreoActivoOptions
{
    public string Username { get; set; } = string.Empty;
    public string Password { get; set; } = string.Empty;

    /// <summary>Ventana por defecto (minutos) si el request no especifica una.</summary>
    public int VentanaMinutosDefault { get; set; } = 10;

    /// <summary>Tope máximo permitido para la ventana, para evitar consultas descontroladas.</summary>
    public int VentanaMinutosMax { get; set; } = 60;
}
