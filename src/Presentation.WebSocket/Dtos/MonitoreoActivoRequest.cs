namespace Presentation.WebSocket.Dtos;

/// <summary>Body opcional del POST /monitoreo/activos.</summary>
public sealed record MonitoreoActivoRequest(int? MinutosVentana);
