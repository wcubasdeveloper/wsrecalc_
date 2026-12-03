using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;
public interface ICheckpointRepository
{
    Task<List<Checkpoint>> GetByRutaAsync(string rutaCodigo, string sentido, CancellationToken ct);
    //Task<int> GenerarCheckpointsAsync(string rutaCodigo, string sentido, int numCheckpoints, int radioMetros, CancellationToken ct);
    //Task<CheckpointAlcanzado?> VerificarPosicionAsync(string rutaCodigo, string sentido, double lon, double lat, CancellationToken ct);
}
