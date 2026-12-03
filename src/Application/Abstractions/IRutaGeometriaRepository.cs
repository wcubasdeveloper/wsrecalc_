namespace Application.Abstractions;
public record PuntoRutaDto(string RutaCodigo, string Sentido, int Orden, double Lat, double Lon);

public interface IRutaGeometriaRepository
{
    Task<List<PuntoRutaDto>> ObtenerPuntosRutasAsync(CancellationToken ct);
}
