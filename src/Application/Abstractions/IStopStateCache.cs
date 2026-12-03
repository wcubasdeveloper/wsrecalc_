using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Net.NetworkInformation;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions;

public interface IStopStateCache
{
    Task<StopState?> GetAsync(string imei, CancellationToken ct = default);
    Task SetAsync(string imei, StopState state, CancellationToken ct = default);
    Task RemoveAsync(string imei, CancellationToken ct = default);
}