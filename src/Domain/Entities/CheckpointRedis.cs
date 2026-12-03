using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;

public class CheckpointRedis
{
    public int Id { get; set; }
    public int Orden { get; set; }
    public string Tipo { get; set; } = string.Empty;
    public string? Nombre { get; set; }
    public double Latitud { get; set; }
    public double Longitud { get; set; }
    public int RadioMetros { get; set; }
}