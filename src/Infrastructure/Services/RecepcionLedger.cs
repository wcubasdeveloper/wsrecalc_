using Application.Abstractions;
using Domain.Entities;
using Microsoft.Extensions.Logging;
using System.Collections.Concurrent;
using System.Threading;

namespace Infrastructure.Services;

/// <summary>
/// Acumulador en memoria del resumen de recepción. Registrar() solo incrementa un contador
/// (no bloquea la ingesta); FlushAsync() vuelca lo acumulado a Oracle con MERGE (suma).
/// </summary>
public sealed class RecepcionLedger : IRecepcionLedger
{
    private sealed class Agg
    {
        public long Cantidad;
        public DateTimeOffset Primera;
        public DateTimeOffset Ultima;
        public string? Operador;
    }

    private readonly IRecepcionResumenRepository _repo;
    private readonly ILogger<RecepcionLedger> _logger;
    private ConcurrentDictionary<string, Agg> _map = new();
    private long _total;

    public long TotalRegistradas => Interlocked.Read(ref _total);

    public RecepcionLedger(IRecepcionResumenRepository repo, ILogger<RecepcionLedger> logger)
    {
        _repo = repo;
        _logger = logger;
    }

    private static string N(string? s) => string.IsNullOrWhiteSpace(s) ? "-" : s.Trim();

    public void Registrar(string? ruc, string? operador, string? imei, string? placa, string? ruta,
                          int codigoResultado, DateTimeOffset ts)
    {
        Interlocked.Increment(ref _total);

        var fecha = ts.Date;
        var key = $"{fecha:yyyyMMdd}|{N(ruc)}|{N(imei)}|{N(placa)}|{N(ruta)}|{codigoResultado}";

        var agg = _map.GetOrAdd(key, _ => new Agg { Primera = ts, Ultima = ts, Operador = operador });
        lock (agg)
        {
            agg.Cantidad++;
            if (ts < agg.Primera) agg.Primera = ts;
            if (ts > agg.Ultima) agg.Ultima = ts;
            if (!string.IsNullOrEmpty(operador)) agg.Operador = operador;
        }
    }

    public async Task FlushAsync(CancellationToken ct)
    {
        // swap atómico del mapa para no bloquear los registros entrantes
        var snapshot = Interlocked.Exchange(ref _map, new ConcurrentDictionary<string, Agg>());
        if (snapshot.IsEmpty) return;

        var items = new List<RecepcionResumenItem>(snapshot.Count);
        foreach (var kv in snapshot)
        {
            var p = kv.Key.Split('|');
            items.Add(new RecepcionResumenItem
            {
                Fecha = DateTime.ParseExact(p[0], "yyyyMMdd", null),
                RucProveedor = p[1],
                Imei = p[2],
                PlacaRecibida = p[3],
                Ruta = p[4],
                CodigoResultado = int.Parse(p[5]),
                Operador = kv.Value.Operador,
                Cantidad = kv.Value.Cantidad,
                PrimeraHora = kv.Value.Primera,
                UltimaHora = kv.Value.Ultima
            });
        }

        try
        {
            await _repo.UpsertBatchAsync(items, ct);
            _logger.LogInformation("RecepcionLedger flush: {n} claves volcadas", items.Count);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error en flush de RecepcionLedger ({n} claves) — se pierden esos conteos", items.Count);
        }
    }
}
