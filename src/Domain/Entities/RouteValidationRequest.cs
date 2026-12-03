using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;

public record RouteValidationRequest(
    string Imei,
    string Placa,
    string RutaCodigo,
    string Sentido,
    int? directionId,
    decimal Longitude,
    decimal Latitude,
    decimal? Velocidad,
    //DateTime Timestamp,
    DateTimeOffset Timestamp,
    DateTimeOffset FechaHoraInicioViaje,
    string RucEmpresa,
    string? Identifier = null,
    string? Conductor = ""
);

public class AlertaFueraRuta
{
    public string? Imei { get; set; }
    public string? Placa { get; set; }
    public string? RucEmpresa { get; set; }
    public decimal Velocidad { get; set; }


    public string? RutaCodigo { get; set; }
    public string? Sentido { get; set; }
    public double Latitud { get; set; }
    public double Longitud { get; set; }
    public DateTimeOffset FechaTrama { get; set; }
    public DateTimeOffset FechaHoraSalida { get; set; }
    public string? Conductor { get; set; }

    public DateTime FechaDeteccion { get; set; }
}