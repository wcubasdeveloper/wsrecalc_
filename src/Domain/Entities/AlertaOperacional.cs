using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;
public class AlertaOperacional
{
    public long IdAlertaOperacional { get; set; }
    public string Placa { get; set; } = string.Empty;
    public string? CodigoRuta { get; set; }
    public DateTime FechaAlerta { get; set; }
    public string RucEmpresa { get; set; } = string.Empty;
    public string? HoraAlerta { get; set; }
    public int IdTipoAlerta { get; set; }
    public string? DescripcionAlerta { get; set; }
    public DateTimeOffset? FechaHoraTrack { get; set; }
    public DateTimeOffset? FechaHoraInicioViaje { get; set; }
    public string? conductor { get; set; }
    public string? sentido { get; set; }

    public decimal Latitud { get; set; }
    public decimal Longitud { get; set; }
    public decimal? Velocidad { get; set; }
    public DateTime FechaCrea { get; set; }
    public int IdEstado { get; set; }
}

