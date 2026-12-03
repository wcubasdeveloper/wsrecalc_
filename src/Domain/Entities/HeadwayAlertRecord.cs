using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;

/// <summary>
/// Registro de alerta de headway/correteo para persistir en Oracle (SICM_HEADWAY_LOG).
/// Se construye a partir de un HeadwayResult.
/// </summary>
public class HeadwayAlertRecord
{
    public string Placa { get; set; } = "";
    public string PlacaCercana { get; set; } = "";
    public string RutaActual { get; set; } = "";
    public string RutaCercana { get; set; } = "";
    public string? Sentido { get; set; }
    public double DistanciaMetros { get; set; }
    public decimal VelocidadActual { get; set; }
    public decimal VelocidadOtroBus { get; set; }
    public decimal Latitud { get; set; }
    public decimal Longitud { get; set; }
    public decimal? LatitudOtro { get; set; }
    public decimal? LongitudOtro { get; set; }
    public int EsInterRuta { get; set; }            // 0=misma ruta, 1=diferente ruta
    public string? TipoAlerta { get; set; }          // CORRETEO_INTER_RUTA / PROXIMIDAD_MISMA_RUTA
    public string? NombreTramo { get; set; }         // Nombre de la vía (PostGIS)
    public DateTime FechaHoraTrack { get; set; }

    /// <summary>
    /// Construye un HeadwayAlertRecord a partir de un HeadwayResult
    /// </summary>
    public static HeadwayAlertRecord FromHeadwayResult(HeadwayResult result)
    {
        return new HeadwayAlertRecord
        {
            Placa = result.PlacaActual,
            PlacaCercana = result.PlacaCercana,
            RutaActual = result.RouteIdActual,
            RutaCercana = result.RouteIdCercano,
            Sentido = result.DirectionIdActual,
            DistanciaMetros = result.DistanciaMetros,
            VelocidadActual = result.VelocidadActual,
            VelocidadOtroBus = result.VelocidadOtroBus,
            Latitud = (decimal)result.LatActual,
            Longitud = (decimal)result.LonActual,
            LatitudOtro = (decimal)result.LatCercano,
            LongitudOtro = (decimal)result.LonCercano,
            EsInterRuta = result.EsInterRuta ? 1 : 0,
            TipoAlerta = result.TipoAlerta,
            NombreTramo = result.NombreTramo,
            FechaHoraTrack = result.FechaHoraTrack.DateTime
        };
    }
}
