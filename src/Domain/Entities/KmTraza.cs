namespace Domain.Entities;

public class KmTraza
{
    public long IdServicio { get; set; }
    public string Placa { get; set; } = "";
    public string Imei { get; set; } = "";
    public string? CodigoRuta { get; set; }
    public string? Sentido { get; set; }
    public DateTimeOffset FechaHora { get; set; }
    public double Latitud { get; set; }
    public double Longitud { get; set; }
    public double? Velocidad { get; set; }
    public bool DentroBuffer { get; set; }
    public double DistanciaRuta { get; set; }
    public double FraccionRuta { get; set; }
    public double KmTramo { get; set; }
    public double KmAcumulado { get; set; }
    public bool Contabilizado { get; set; }
    public string? MotivoDescarte { get; set; }
    public long TsInitialTrip { get; set; }
}