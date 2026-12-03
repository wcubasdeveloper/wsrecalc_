namespace Application.Abstractions;

/// <summary>
/// Acumulador en memoria del resumen de recepción de tramas (para conciliación).
/// Registrar() es no bloqueante (incrementa un contador); un worker hace flush periódico.
/// </summary>
public interface IRecepcionLedger
{
    /// <summary>Registra el resultado de una trama recibida (aceptada o rechazada).</summary>
    void Registrar(string? ruc, string? operador, string? imei, string? placa, string? ruta,
                   int codigoResultado, DateTimeOffset ts);

    /// <summary>Vuelca los contadores acumulados a la base (MERGE/suma). Lo llama el worker.</summary>
    Task FlushAsync(CancellationToken ct);

    /// <summary>Total de tramas registradas desde el inicio (para el heartbeat).</summary>
    long TotalRegistradas { get; }
}
