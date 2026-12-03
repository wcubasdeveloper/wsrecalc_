using Domain.Entities;

namespace Application.Abstractions;

public interface ISessionCache
{
    Task<bool> ValidateTokenAsync(string token, CancellationToken ct = default);
    Task UpsertLastAsync(Track track, CancellationToken ct = default);

    Task<string?> GetLastAsync(string imei, CancellationToken ct = default);

    //Task<(bool IsValid, double DiffSeconds)> ValidateAndUpsertAsync(Track track, CancellationToken ct = default);
}
