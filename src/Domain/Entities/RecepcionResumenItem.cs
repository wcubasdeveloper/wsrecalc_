namespace Domain.Entities;

/// <summary>
/// Fila agregada del resumen de recepción de tramas (conciliación con proveedores GPS).
/// Una fila = (día, proveedor, imei, placa, ruta, código de resultado) con su conteo.
/// </summary>
public sealed class RecepcionResumenItem
{
    public DateTime Fecha { get; set; }            // día (sin hora)
    public string RucProveedor { get; set; } = "-";
    public string? Operador { get; set; }
    public string Imei { get; set; } = "-";
    public string PlacaRecibida { get; set; } = "-";
    public string Ruta { get; set; } = "-";
    public int CodigoResultado { get; set; }       // 0=aceptada; resto = TrackErrorCode
    public long Cantidad { get; set; }
    public DateTimeOffset PrimeraHora { get; set; }
    public DateTimeOffset UltimaHora { get; set; }
}
