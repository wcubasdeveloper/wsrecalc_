namespace Application.Abstractions;

public interface IHeartbeatRepository
{
    Task InsertAsync(DateTimeOffset fechaHora, int clientesConectados, long tramasIntervalo, CancellationToken ct);
}
