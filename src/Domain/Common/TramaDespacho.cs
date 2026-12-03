using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Common;

public record TramaDespacho(
    string Placa,
    string Imei,
    string RutaCodigo,
    string Sentido,
    string RucEmpresa,
    decimal Latitud,
    decimal Longitud,
    DateTimeOffset Timestamp,
    string Conductor
);