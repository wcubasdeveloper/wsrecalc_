using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;

public class HeadwayEventoDetalle
{
    public long IdDetalle { get; set; }
    public long IdEvento { get; set; }
    public string Placa { get; set; } = "";
    public string? Imei { get; set; }
    public string? Ruta { get; set; }
    public string? Sentido { get; set; }
    public decimal Latitud { get; set; }
    public decimal Longitud { get; set; }
    public decimal? Velocidad { get; set; }
    public string? DniConductor { get; set; }
    public DateTime? FechaHoraTrack { get; set; }
}