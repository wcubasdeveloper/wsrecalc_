using Domain.Entities;

namespace Infrastructure.Services;

public static class KmComercialCalculator
{
    /// <summary>
    /// Distancia perpendicular mínima (en metros) de un punto GPS a una polilínea de ruta.
    /// Se usa para decidir si el punto está dentro del corredor (buffer). No calcula fracción
    /// ni depende del sentido. Todo en memoria, sin tocar base de datos.
    /// </summary>
    public static double DistanciaMinimaAPolilinea(RutaGeometria ruta, double lat, double lon)
    {
        if (ruta.Puntos.Count < 2)
            return double.MaxValue;

        double menorDistancia = double.MaxValue;

        for (int i = 0; i < ruta.Puntos.Count - 1; i++)
        {
            var a = ruta.Puntos[i];
            var b = ruta.Puntos[i + 1];

            var (distancia, _) = DistanciaPuntoASegmento(lat, lon, a.Lat, a.Lon, b.Lat, b.Lon);

            if (distancia < menorDistancia)
                menorDistancia = distancia;
        }

        return menorDistancia;
    }

    /// <summary>
    /// Distancia mínima del punto a CUALQUIERA de las polilíneas del corredor (ida y vuelta).
    /// Robusto a sentido mal reportado: no importa cuál polilínea esté más cerca.
    /// </summary>
    public static double DistanciaMinimaACorredor(
        IEnumerable<RutaGeometria> corredor, double lat, double lon)
    {
        double menor = double.MaxValue;
        foreach (var poly in corredor)
        {
            var d = DistanciaMinimaAPolilinea(poly, lat, lon);
            if (d < menor) menor = d;
        }
        return menor;
    }

    /// <summary>
    /// Distancia perpendicular de un punto a un segmento de recta (en metros).
    /// Devuelve la distancia y el parámetro t (0-1) de la proyección.
    /// </summary>
    private static (double distancia, double t) DistanciaPuntoASegmento(
        double pLat, double pLon,
        double aLat, double aLon,
        double bLat, double bLon)
    {
        // Conversión aproximada a metros (válida para distancias cortas)
        var cosLat = Math.Cos(pLat * Math.PI / 180.0);
        double px = (pLon - aLon) * cosLat * 111320.0;
        double py = (pLat - aLat) * 110540.0;
        double bx = (bLon - aLon) * cosLat * 111320.0;
        double by = (bLat - aLat) * 110540.0;

        double segLenSq = bx * bx + by * by;

        double t;
        if (segLenSq < 0.0001)
        {
            t = 0; // Segmento degenerado
        }
        else
        {
            t = (px * bx + py * by) / segLenSq;
            t = Math.Clamp(t, 0.0, 1.0);
        }

        double projX = t * bx;
        double projY = t * by;
        double dx = px - projX;
        double dy = py - projY;

        return (Math.Sqrt(dx * dx + dy * dy), t);
    }
}
