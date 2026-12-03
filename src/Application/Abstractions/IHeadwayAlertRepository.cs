using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;

/// <summary>
/// Repositorio Oracle para persistir alertas de headway/correteo.
/// </summary>
public interface IHeadwayAlertRepository
{
    /// <summary>
    /// Inserta un batch de alertas de headway en Oracle.
    /// Usa SP_INSERT_HEADWAY_BATCH.
    /// </summary>
    Task<int> InsertBatchAsync(List<HeadwayAlertRecord> alertas, CancellationToken ct);
    Task<long> InsertEventoAsync(HeadwayEvento evento, CancellationToken ct);
}
