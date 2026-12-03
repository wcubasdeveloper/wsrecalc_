using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;

public record AuthorizedStop(
    int CodigoParadero,
    string NombreParadero,
    string InterseccionVial,
    string Sentido,
    decimal Latitud,
    decimal Longitud,
    string Distrito,
    string NomParaderoResolucion
);