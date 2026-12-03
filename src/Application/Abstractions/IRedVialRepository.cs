using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;

/// <summary>
/// Repositorio para consultar la red vial de PostGIS.
/// Dado un punto GPS, retorna el nombre de la vía más cercana.
/// </summary>
public interface IRedVialRepository
{
    /// <summary>
    /// Obtiene el nombre de la vía más cercana a las coordenadas dadas.
    /// Busca dentro de un radio de 50 metros.
    /// Usa cache Redis por geohash para evitar consultas repetidas.
    /// </summary>
    Task<string?> GetNombreViaCercanaAsync(double lat, double lon);
}