using Domain.Entities;

namespace Application.Abstractions;
public interface IRouteValidationRepository
{
    Task<List<AlertaFueraRuta>> ValidateBatchAsync(List<RouteValidationRequest> requests, CancellationToken ct);
}

