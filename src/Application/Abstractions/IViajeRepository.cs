using Domain.Common;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;

public interface IViajeRepository
{
    Task RegistrarCheckpointAsync(
         long idViaje,
         int ordenCheckpoint,
         string tipoCheckpoint,
         string? nombreCheckpoint,
         double latitud,
         double longitud,
         DateTimeOffset horaLlegada,
         double kmAcumulados,
         CancellationToken ct);


    Task CompletarViajeAsync(
       long idViaje,
       double latitud,
       double longitud,
       DateTimeOffset horaFin,
       double kmRecorridos,
       CancellationToken ct);

    Task<long> IniciarViajeAsync(
    string placa,
    string imei,
    string rutaCodigo,
    string sentido,
    string rucEmpresa,
    int totalCheckpoints,
    double latitud,
    double longitud,
    DateTimeOffset horaInicio,
    string conductor,
    CancellationToken ct);

    Task TruncarViajeAsync(  
    long idViaje,
    string motivo,
    double kmRecorridos,
    CancellationToken ct);
}