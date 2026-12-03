namespace Domain.Entities;

public class RutaGeometria
{
    public string RutaCodigo { get; set; } = "";
    public string Sentido { get; set; } = "";
    public double LargoTotalKm { get; set; }
    public List<PuntoRuta> Puntos { get; set; } = new();
}

public class PuntoRuta
{
    public double Lat { get; set; }
    public double Lon { get; set; }
    public double DistanciaAcumuladaKm { get; set; }
    public double Fraccion { get; set; }  // 0.0 a 1.0
}