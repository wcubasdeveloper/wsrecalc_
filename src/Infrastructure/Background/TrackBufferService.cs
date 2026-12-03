using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Options;
using System.Diagnostics;
using System.Threading;
using System.Threading.Channels;    // si usas Channel<Track>

namespace Infrastructure.Background;

public sealed class TrackBufferService : BackgroundService
{
    private readonly Channel<Track> _channel;
    private readonly Channel<RouteValidationRequest> _validatedChannel; // ◀── NUEVO
    private readonly ITrackRepository _repo;
    private readonly BatchOptions _opts;
    private readonly TrackBufferMonitor _monitor;

    public TrackBufferService(
        Channel<Track> channel, 
        ITrackRepository repo, 
        IOptions<BatchOptions> opts, 
        TrackBufferMonitor monitor,
        Channel<RouteValidationRequest> validatedChannel)
    {
        _channel = channel; 
        _repo = repo;
        _validatedChannel = validatedChannel;
        _opts = opts.Value;
        _monitor = monitor;
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {

        var batch = new List<Track>(_opts.MaxBatchSize);
        var sw = Stopwatch.StartNew();
        var monitor = _monitor; // inyectado en constructor
        _monitor.setBatchOptions(_opts);

        while (!ct.IsCancellationRequested)
        {
            while (batch.Count < _opts.MaxBatchSize && _channel.Reader.TryRead(out var t))
            {
                batch.Add(t);
                monitor.setLastTrack(t); // Actualiza el último track procesado
                monitor.setCountTrackInBuffer(batch.Count); // Actualiza el conteo de tracks en buffer
            }

            if (batch.Count == 0)
            {
                var t = await _channel.Reader.ReadAsync(ct);
                monitor.setLastTrack(t);
                monitor.setCountTrackInBuffer(batch.Count + 1); // Actualiza el conteo de tracks en buffer
                batch.Add(t);
            }

            //if (batch.Count >= _opts.MaxBatchSize)
            if (batch.Count >= _opts.MaxBatchSize || sw.Elapsed >= _opts.MaxFlushInterval)
            {

                //try { await _repo.BulkInsertAsync(batch, ct); } //usando sp_insert_track_bulk en bd
                try 
                { 
                    //await _repo.PrevalidarYBulkInsertAsync(batch, ct);
                    var validos = await _repo.PrevalidarYBulkInsertAsync(batch, ct);

                    // ═══════════════════════════════════════════════════════════
                    // ENVIAR TRAMAS VÁLIDAS AL CHANNEL DE VALIDACIÓN DE RUTAS
                    // ═══════════════════════════════════════════════════════════
                    foreach (var track in validos)
                    {
                        // Solo enviar si tiene ruta asignada
                        if (!string.IsNullOrEmpty(track.Route_id))
                        {
                            await _validatedChannel.Writer.WriteAsync(new RouteValidationRequest(
                                Placa: track.License_plate ?? "",
                                Imei: track.Imei,
                                RutaCodigo: track.Route_id,
                                Sentido: track.Direction_id == 0 ? "I" : "V",
                                directionId : track.Direction_id,
                                RucEmpresa: track.Operador ?? "",
                                Latitude: track.Latitude,
                                Longitude: track.Longitude,
                                Velocidad: (decimal?)track.Speed,
                                Timestamp: track.ts,
                                Identifier: track.Identifier,
                                FechaHoraInicioViaje : track.tsinitialtrip,
                                Conductor : track.Driver_id
                            ), ct);
                        }
                    }
                } //usando sp_insert_track_bulk en bd
                catch (Exception ex) { 
                    Console.Error.WriteLine($"[BulkInsertError] {ex}"); 
                }
                batch.Clear();
                monitor.setCountTrackInBuffer(0);//resetea el contador de tracks en buffer
                sw.Restart();
            }
        }
    }
}
