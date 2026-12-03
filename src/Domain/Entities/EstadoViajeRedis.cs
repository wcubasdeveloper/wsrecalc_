using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;
public class EstadoViajeRedis
{
    public long IdViaje { get; set; }
    public string Placa { get; set; } = string.Empty;
    public string Imei { get; set; } = string.Empty;
    public string RutaCodigo { get; set; } = string.Empty;
    public string Sentido { get; set; } = string.Empty;
    public string RucEmpresa { get; set; } = string.Empty;
    public string Estado { get; set; } = "EN_CURSO";
    public int TotalCheckpoints { get; set; }
    public int CheckpointActual { get; set; }
    public List<int> CheckpointsPasados { get; set; } = new();
    public DateTimeOffset HoraInicio { get; set; }
    public DateTimeOffset HoraUltimoCheckpoint { get; set; }
    public double UltimaLat { get; set; }
    public double UltimaLon { get; set; }

    //NUEVOS CAMPOS PARA KM
    public double KmRecorridos { get; set; }          // Acumulador de distancia
    public double UltimaLatCalculoKm { get; set; }    // Última posición usada para cálculo
    public double UltimaLonCalculoKm { get; set; }
}

