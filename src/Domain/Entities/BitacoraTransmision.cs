using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;
public class BitacoraTransmision
{
    public long Id { get; set; }
    public string Placa { get; set; } = string.Empty;
    public string Imei { get; set; } = string.Empty;
    public string? DniConductor { get; set; }
    public string? CodigoRuta { get; set; }
    public string? RucOperador { get; set; }
    public DateTimeOffset? FechaInicioServicio { get; set; }
    public DateTimeOffset? FechaInicioServicioRestabl { get; set; }

    public DateTimeOffset FechaUltimaTransmision { get; set; }
    public decimal? LatitudUltimaTransmision { get; set; }
    public decimal? LongitudUltimaTransmision { get; set; }
    public decimal? VelocidadUltimaTransmision { get; set; }
    public string? OrientacionUltimaTransmision { get; set; }
    public DateTimeOffset? FechaRestablecimiento { get; set; }
    public decimal? LatitudRestablecimiento { get; set; }
    public decimal? LongitudRestablecimiento { get; set; }
    public decimal? TiempoPerdidaTransmision { get; set; }
}

