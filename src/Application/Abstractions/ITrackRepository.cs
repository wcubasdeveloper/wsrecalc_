using Domain.Entities;

namespace Application.Abstractions;

public interface ITrackRepository
{
    Task BulkInsertAsync(IReadOnlyList<Track> rows, CancellationToken ct, Dictionary<string, string> placasImeiExistente);

    

    Task<List<Track>> PrevalidarYBulkInsertAsync(IReadOnlyList<Track> batch, CancellationToken ct);

}
