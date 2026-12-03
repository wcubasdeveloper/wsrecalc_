using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;

public interface IDespachoCache
{
    // Checkpoints
    Task<List<CheckpointRedis>> GetCheckpointsAsync(string rutaCodigo, string sentido);
    Task SetCheckpointsAsync(string rutaCodigo, string sentido, List<CheckpointRedis> checkpoints, TimeSpan? expiry = null);

    // Estado de viaje
    Task<EstadoViajeRedis?> GetEstadoViajeAsync(string placa);
    Task SetEstadoViajeAsync(string placa, EstadoViajeRedis estado, TimeSpan? expiry = null);
    Task DeleteEstadoViajeAsync(string placa);

    // Obtener todos los viajes en curso (para timeout check)
    Task<List<string>> GetAllViajesEnCursoKeysAsync();
}
