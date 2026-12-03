namespace Domain.Entities;

public record ResultadoProyeccion(
    bool DentroBuffer,
    double Fraccion,
    double DistanciaMetros,
    double LargoRutaKm);