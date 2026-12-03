using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;

public class HeadwayEvento
{
    public long IdEvento { get; set; }
    public string TipoAlerta { get; set; } = "";
    public int TotalBusesZona { get; set; }
    public decimal LatitudCentro { get; set; }
    public decimal LongitudCentro { get; set; }
    public string? NombreTramo { get; set; }
    public string? RutasInvolucradas { get; set; }
    public DateTime FechaHoraEvento { get; set; }
    public List<HeadwayEventoDetalle> Detalles { get; set; } = new();
}
