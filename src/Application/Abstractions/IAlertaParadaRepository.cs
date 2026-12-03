using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;

public interface IAlertaParadaRepository
{
    Task InsertAsync(AlertaParadaNoAutorizada alerta, CancellationToken ct = default);
    Task ResolveAsync(string alertId, DateTimeOffset resolvedAt, long totalSeconds, CancellationToken ct = default);
}