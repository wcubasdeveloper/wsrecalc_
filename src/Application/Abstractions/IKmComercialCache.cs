using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;
public interface IKmComercialCache
{
    Task<EstadoKmComercialRedis?> GetEstadoAsync(string placa);
    Task SetEstadoAsync(string placa, EstadoKmComercialRedis estado);
    Task DeleteEstadoAsync(string placa);
    Task<List<string>> GetAllPlacasActivasAsync();
}