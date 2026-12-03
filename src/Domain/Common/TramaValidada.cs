using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Common;

public class TramaValidada
{
    public string Placa { get; set; } = string.Empty;
    public string Imei { get; set; } = string.Empty;
    public string? CodigoRuta { get; set; }
    public string? Sentido { get; set; }
    public string? RucEmpresa { get; set; }
    public string? DniConductor { get; set; }

    public decimal Latitud { get; set; }
    public decimal Longitud { get; set; }
    public decimal? Velocidad { get; set; }
    public DateTimeOffset FechaHoraTrack { get; set; }

    public DateTimeOffset? FechaInicioServicio { get; set; }
}

