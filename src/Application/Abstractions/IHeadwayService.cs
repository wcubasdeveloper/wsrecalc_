using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;
/// <summary>
/// Servicio que evalúa proximidad/correteo entre buses.
/// Se invoca por cada trama GPS recibida.
/// </summary>
public interface IHeadwayService
{
    /// <summary>
    /// Evalúa si el bus que envió la trama está demasiado cerca de otro bus.
    /// Retorna HeadwayResult si hay alerta, null si todo está bien.
    /// </summary>
    Task<HeadwayResult?> EvaluarProximidadAsync(Track track);
}
