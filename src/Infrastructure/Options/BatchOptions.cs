namespace Infrastructure.Options;

public sealed class BatchOptions
{
    public int MaxBatchSize { get; set; } = 800;
    public TimeSpan MaxFlushInterval { get; set; } = TimeSpan.FromMilliseconds(250);
}
