using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;
/// <summary>
/// Resultado de evaluación de proximidad/correteo entre buses
/// </summary>
public class HeadwayResult
{
    public List<BusPosicion> BusesInvolucrados { get; set; } = new();

    public string PlacaActual { get; set; } = "";
    public string PlacaCercana { get; set; } = "";
    public string ImeiActual { get; set; } = "";
    public string ImeiCercano { get; set; } = "";
    public string RouteIdActual { get; set; } = "";
    public string RouteIdCercano { get; set; } = "";
    public string? DirectionIdActual { get; set; }
    public string? DirectionIdCercano { get; set; }
    public double DistanciaMetros { get; set; }
    public decimal VelocidadActual { get; set; }
    public decimal VelocidadOtroBus { get; set; }
    public double LatActual { get; set; }
    public double LonActual { get; set; }
    public double LatCercano { get; set; }
    public double LonCercano { get; set; }
    public bool EsInterRuta { get; set; }
    public string TipoAlerta { get; set; } = "";    
    public string? NombreTramo { get; set; }          // Nombre de la vía (de PostGIS)
    public string? DniConductorActual { get; set; }
    public string? DniConductorCercano { get; set; }
    public string? RucEmpresaActual { get; set; }
    public DateTimeOffset FechaHoraTrack { get; set; }
    public int TotalBusesEnZona { get; set; }
    public string? RutasInvolucradas { get; set; }
}