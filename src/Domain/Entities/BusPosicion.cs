using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;
public  class BusPosicion
{
    public string Placa { get; set; } = "";
    public string Imei { get; set; } = "";
    public string? RouteId { get; set; }
    public string? DirectionId { get; set; }
    public string? RucEmpresa { get; set; }
    public double Latitud { get; set; }
    public double Longitud { get; set; }
    public decimal Velocidad { get; set; }
    public string? DniConductor { get; set; }
    public long TsUnixMs { get; set; }          // Timestamp del track en milisegundos
}

