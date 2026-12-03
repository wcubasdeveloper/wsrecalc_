using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;

public class AlertaParadaNoAutorizada
{
    public string AlertId { get; init; } = Guid.NewGuid().ToString("N");
    public string Placa { get; init; } = "";
    public string Imei { get; init; } = "";
    public string? RucEmpresa { get; init; }
    public string? CodigoRuta { get; init; }
    public string? Sentido { get; init; }
    public string? Conductor { get; init; }
    public decimal Latitude { get; init; }
    public decimal Longitude { get; init; }
    public string? DistritoAproximado { get; init; }
    public DateTimeOffset StopStartedAt { get; init; }
    public DateTimeOffset DetectedAt { get; init; }
    public DateTimeOffset? ResolvedAt { get; init; }
    public long StoppedDurationSeconds { get; init; }
    public long? TotalDurationSeconds { get; init; }
    public int? ParaderoMasCercanoId { get; init; }
    public string? ParaderoMasCercanoNombre { get; init; }
    public string? ParaderoInterseccion { get; init; }
    public double? DistanciaParaderoMetros { get; init; }
    public string NormaInfringida { get; init; } =
        "Embarcar/desembarcar en paradero no habilitado - Art. 5a Reglamento ATU";
    public string Estado { get; init; } = "ACTIVA";
    public DateTimeOffset? FechaHoraInicioViaje { get; init; }
}