using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Common;

public record ResultadoDespacho(
    bool CheckpointAlcanzado,
    int? OrdenCheckpoint,
    string? TipoCheckpoint,
    string? NombreCheckpoint,
    bool ViajeIniciado,
    bool ViajeCompletado,
    long? IdViaje,
    double? PorcentajeAvance
);
