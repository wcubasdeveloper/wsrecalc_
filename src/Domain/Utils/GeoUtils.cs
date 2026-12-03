using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Utils;

/// <summary>
/// Utilidades geográficas para cálculo de distancias GPS
/// </summary>
public static class GeoUtils
{
    private const double EARTH_RADIUS_METERS = 6371000;

    /// <summary>
    /// Calcula la distancia en metros entre dos puntos GPS usando la fórmula de Haversine.
    /// </summary>
    public static double HaversineDistance(double lat1, double lon1, double lat2, double lon2)
    {
        var dLat = ToRad(lat2 - lat1);
        var dLon = ToRad(lon2 - lon1);

        var a = Math.Sin(dLat / 2) * Math.Sin(dLat / 2) +
                Math.Cos(ToRad(lat1)) * Math.Cos(ToRad(lat2)) *
                Math.Sin(dLon / 2) * Math.Sin(dLon / 2);

        var c = 2 * Math.Atan2(Math.Sqrt(a), Math.Sqrt(1 - a));

        return EARTH_RADIUS_METERS * c;
    }
     
    private static double ToRad(double deg) => deg * Math.PI / 180;
}
