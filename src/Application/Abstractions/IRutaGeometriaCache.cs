using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;
public interface IRutaGeometriaCache
{
    Task CargarTodasAsync(CancellationToken ct);
    RutaGeometria? GetRuta(string rutaCodigo, string sentido);

    /// <summary>
    /// Devuelve TODAS las polilíneas (ida y vuelta) de un código de ruta.
    /// Permite validar el corredor sin depender del sentido reportado por el dispositivo.
    /// </summary>
    IReadOnlyList<RutaGeometria> GetCorredor(string rutaCodigo);

    int TotalRutasCargadas { get; }
}
