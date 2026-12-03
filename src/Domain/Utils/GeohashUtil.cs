using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Utils;
/// <summary>
/// Utilidad para convertir coordenadas GPS a Geohash.
/// Geohash agrupa puntos cercanos geográficamente en el mismo código.
/// Precisión 7 ≈ cuadrante de ~150m x 150m (ideal para detectar proximidad entre buses).
/// </summary>
public static class GeohashUtil
{
    private const string Base32 = "0123456789bcdefghjkmnpqrstuvwxyz";

    /// <summary>
    /// Convierte lat/lon a geohash string.
    /// Precisión 7 ≈ 150m x 150m
    /// </summary>
    public static string Encode(double latitude, double longitude, int precision = 7)
    {
        double latMin = -90, latMax = 90;
        double lonMin = -180, lonMax = 180;
        bool isLon = true;
        int bit = 0;
        int hashIndex = 0;
        var geohash = new char[precision];
        int charIndex = 0;

        while (charIndex < precision)
        {
            if (isLon)
            {
                double mid = (lonMin + lonMax) / 2;
                if (longitude >= mid)
                {
                    hashIndex = (hashIndex << 1) + 1;
                    lonMin = mid;
                }
                else
                {
                    hashIndex <<= 1;
                    lonMax = mid;
                }
            }
            else
            {
                double mid = (latMin + latMax) / 2;
                if (latitude >= mid)
                {
                    hashIndex = (hashIndex << 1) + 1;
                    latMin = mid;
                }
                else
                {
                    hashIndex <<= 1;
                    latMax = mid;
                }
            }

            isLon = !isLon;
            bit++;

            if (bit == 5)
            {
                geohash[charIndex++] = Base32[hashIndex];
                bit = 0;
                hashIndex = 0;
            }
        }

        return new string(geohash);
    }

    /// <summary>
    /// Retorna el geohash del punto + los 8 vecinos adyacentes.
    /// Esto evita el "efecto borde" donde dos buses están cerca
    /// pero caen en geohashes diferentes por estar en el límite del cuadrante.
    /// </summary>
    public static string[] GetNeighbors(double latitude, double longitude, int precision = 7)
    {
        // Offset aproximado para precisión 7 (~150m)
        double latOffset = 0.0014;
        double lonOffset = 0.0014;

        var center = Encode(latitude, longitude, precision);
        var hashes = new HashSet<string> { center };

        double[] latOffsets = { -latOffset, 0, latOffset };
        double[] lonOffsets = { -lonOffset, 0, lonOffset };

        foreach (var dLat in latOffsets)
            foreach (var dLon in lonOffsets)
            {
                hashes.Add(Encode(latitude + dLat, longitude + dLon, precision));
            }

        return hashes.ToArray();
    }
}

