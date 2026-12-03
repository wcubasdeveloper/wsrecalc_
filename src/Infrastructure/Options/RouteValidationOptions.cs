namespace Infrastructure.Options;

public sealed class RouteValidationOptions
{
    public int BatchSize { get; set; } = 0;
    public int IntervalSeconds { get; set; } = 0;
    public double DistanciaMinimaCorreteoMetros { get; set; } = 0;

    public decimal VelocidadMinimaCorreteo { get; set; } = 0;
    public int UmbralAmontonamiento { get; set; } = 0;  
}
