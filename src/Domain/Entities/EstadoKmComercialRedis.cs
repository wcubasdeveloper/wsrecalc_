namespace Domain.Entities;

/// <summary>
/// Estado vivo del cálculo de KM comercial por placa (persistido en Redis).
/// Modelo nuevo: el viaje se identifica SOLO por TsInitialTrip (fechahora inicio viaje).
/// El KM se acumula como distancia real (Haversine) recorrida DENTRO del corredor de 1 km.
/// NO se usa el sentido (I/V) para contabilizar (los dispositivos lo reportan mal).
/// </summary>
public class EstadoKmComercialRedis
{
    public long? IdServicio { get; set; }
    public string Placa { get; set; } = "";
    public string Imei { get; set; } = "";
    public string RutaCodigo { get; set; } = "";

    /// <summary>Sentido declarado por el dispositivo. SOLO informativo, no se usa para contar.</summary>
    public string Sentido { get; set; } = "";

    public string? RucEmpresa { get; set; }
    public string? DniConductor { get; set; }

    /// <summary>Identidad del viaje. Un TsInitialTrip distinto y mayor = viaje nuevo.</summary>
    public long TsInitialTrip { get; set; }

    // ── Acumulados ──
    /// <summary>KM comercial = suma de distancias Haversine contabilizadas dentro del corredor.</summary>
    public double KmComerciales { get; set; }
    /// <summary>KM total recorrido (Haversine) sin filtrar por corredor. Informativo.</summary>
    public double KmTotalesHaversine { get; set; }

    // ── Ancla para el cálculo Haversine (posición de la trama anterior) ──
    public double UltimaLat { get; set; }
    public double UltimaLon { get; set; }
    public bool UltimoDentroBuffer { get; set; }

    // ── Contadores (deben cuadrar con el detalle SICM_KM_TRAZA) ──
    public int TramasTotal { get; set; }
    public int TramasEnRuta { get; set; }
    public int TramasFueraRuta { get; set; }
    public int TramasDescartadas { get; set; }

    // ── Tiempos / origen ──
    public DateTimeOffset HoraInicio { get; set; }
    public DateTimeOffset HoraUltimaTrama { get; set; }
    public double LatInicio { get; set; }
    public double LonInicio { get; set; }
}
