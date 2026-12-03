using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;

public interface IAuthorizedStopCacheService
{
    Task<IReadOnlyList<AuthorizedStop>> GetStopsAsync(CancellationToken ct = default);
    Task RefreshAsync(CancellationToken ct = default);
}