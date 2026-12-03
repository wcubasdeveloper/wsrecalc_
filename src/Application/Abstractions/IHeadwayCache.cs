using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;
public interface IHeadwayCache
{
    /// <summary>
    /// Actualiza la posición de un bus en Redis.
    /// Automáticamente lo mueve de zona si cambió de geohash.
    /// </summary>
    Task ActualizarPosicionBusAsync(string placa, BusPosicion posicion);

    /// <summary>
    /// Obtiene todos los buses cercanos al punto dado (misma zona geográfica + vecinos).
    /// Excluye el bus con la placa especificada.
    /// </summary>
    Task<List<BusPosicion>> GetBusesCercanosAsync(double lat, double lon, string placaExcluir);

    /// <summary>
    /// Remueve un bus de la zona (cuando se desconecta o deja de transmitir)
    /// </summary>
    Task RemoverBusAsync(string placa);

    Task<bool> ExisteCooldownAsync(string placaA, string placaB);
}

