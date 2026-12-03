using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Threading.Channels;

namespace Infrastructure.Background
{
    /// <summary>
    /// Servicio de logs a archivo (JSONL) optimizado para alto volumen (miles de dispositivos):
    ///  - Escritura asíncrona en background mediante una cola NO bloqueante (nunca frena el
    ///    ingreso de tramas; si se satura, descarta los más antiguos).
    ///  - Formato JSONL: una línea compacta por registro (sin indentar).
    ///  - El JSON de entrada se minifica (se quitan saltos de línea/espacios del dispositivo).
    ///  - La purga de archivos antiguos la hace LogRetentionWorker (según LoggingOptions.daysLogs).
    /// </summary>
    public class TramaLogService : ITramaLogService, IDisposable
    {
        private enum LogKind { Trama, InvalidImei, PlacaNoCoincide }
        private readonly record struct LogItem(LogKind Kind, string Line);

        private static readonly JsonSerializerOptions _json = new()
        {
            WriteIndented = false,
            Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping
        };

        private readonly string _logDirectory;
        private readonly ILogger<TramaLogService> _logger;
        private readonly Channel<LogItem> _channel;
        private readonly CancellationTokenSource _cts = new();
        private readonly Task _writer;

        public TramaLogService(ILogger<TramaLogService> logger, IOptions<LoggingOptions> loggingOptions)
        {
            _logger = logger;
            _logDirectory = loggingOptions.Value.FailureLogPath;
            Directory.CreateDirectory(_logDirectory);

            _channel = Channel.CreateBounded<LogItem>(new BoundedChannelOptions(100_000)
            {
                FullMode = BoundedChannelFullMode.DropOldest, // el logging nunca bloquea el ingreso
                SingleReader = true,
                SingleWriter = false
            });

            _writer = Task.Run(() => ProcessAsync(_cts.Token));
            _logger.LogWarning("TramaLogService iniciado. Directorio de logs: {dir}", _logDirectory);
        }

        public Task LogTramaAsync(string clientId, string clientIP, string incomingMessage,
                                  string outgoingResponse, string status, bool success)
        {
            var entry = new TramaLogEntry
            {
                ClientId = clientId,
                ClientIP = clientIP,
                IncomingMessage = Minify(incomingMessage),   // compacta el payload del dispositivo
                OutgoingResponse = outgoingResponse,
                Status = status,
                Success = success
            };
            Enqueue(LogKind.Trama, entry);
            return Task.CompletedTask;
        }

        public Task LogInvalidImeiAsync(string message, string invalidImeisList)
        {
            Enqueue(LogKind.InvalidImei, new InvalidImeiLogEntry
            {
                Timestamp = DateTime.Now,
                Message = message,
                InvalidImeis = invalidImeisList
            });
            return Task.CompletedTask;
        }

        public Task LogInvalidImeiAsync(string message, Dictionary<string, List<string>> invalidImeisByOperator)
        {
            Enqueue(LogKind.InvalidImei, new InvalidImeiLogEntry
            {
                Timestamp = DateTime.Now,
                Message = message,
                InvalidImeisByOperator = invalidImeisByOperator
            });
            return Task.CompletedTask;
        }

        public Task LogPlacaNoCoincideAsync(string message, Dictionary<string, List<string>> placaNoCoincideByOperator)
        {
            Enqueue(LogKind.PlacaNoCoincide, new PlacaNoCoincideLogEntry
            {
                Timestamp = DateTime.Now,
                Message = message,
                PlacaNoCoincideByOperator = placaNoCoincideByOperator
            });
            return Task.CompletedTask;
        }

        // ── Cola no bloqueante ──
        private void Enqueue(LogKind kind, object entry)
        {
            try
            {
                var line = JsonSerializer.Serialize(entry, entry.GetType(), _json);
                _channel.Writer.TryWrite(new LogItem(kind, line)); // no bloquea; descarta si está lleno
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error serializando entrada de log");
            }
        }

        // ── Escritor en background (1 solo lector, escrituras agrupadas) ──
        private async Task ProcessAsync(CancellationToken ct)
        {
            var buffer = new List<LogItem>(2048);
            try
            {
                while (await _channel.Reader.WaitToReadAsync(ct))
                {
                    buffer.Clear();
                    while (buffer.Count < 5000 && _channel.Reader.TryRead(out var item))
                        buffer.Add(item);

                    await FlushBufferAsync(buffer, ct);

                    // Agrupa escrituras: con alta carga acumula ~0.5s y escribe en bloque
                    await Task.Delay(500, ct);
                }
            }
            catch (OperationCanceledException) { /* shutdown */ }

            // Drenar lo que quede al apagar
            buffer.Clear();
            while (_channel.Reader.TryRead(out var item)) buffer.Add(item);
            if (buffer.Count > 0)
                try { await FlushBufferAsync(buffer, CancellationToken.None); } catch { }
        }

        private async Task FlushBufferAsync(List<LogItem> buffer, CancellationToken ct)
        {
            if (buffer.Count == 0) return;
            foreach (var g in buffer.GroupBy(i => i.Kind))
            {
                var path = PathFor(g.Key);
                var text = string.Join(Environment.NewLine, g.Select(i => i.Line)) + Environment.NewLine;
                try
                {
                    await File.AppendAllTextAsync(path, text, ct);
                }
                catch (Exception ex)
                {
                    _logger.LogError(ex, "Error escribiendo log {kind}", g.Key);
                }
            }
        }

        private string PathFor(LogKind kind)
        {
            var date = DateTime.Now.ToString("dd-MM-yyyy");
            var name = kind switch
            {
                LogKind.Trama => $"tramas_{date}.json",
                LogKind.InvalidImei => $"invalid_imei_{date}.json",
                LogKind.PlacaNoCoincide => $"placa_no_coincide_{date}.json",
                _ => $"log_{date}.json"
            };
            return Path.Combine(_logDirectory, name);
        }

        private static string Minify(string? json)
        {
            if (string.IsNullOrWhiteSpace(json)) return "";
            try
            {
                using var doc = JsonDocument.Parse(json);
                return JsonSerializer.Serialize(doc.RootElement, _json);
            }
            catch
            {
                return json.Trim(); // si no es JSON válido, al menos sin espacios sobrantes
            }
        }

        public void Dispose()
        {
            try
            {
                _channel.Writer.TryComplete();
                _cts.Cancel();
                _writer.Wait(TimeSpan.FromSeconds(5));
            }
            catch { /* best effort */ }
            finally
            {
                _cts.Dispose();
            }
        }
    }
}
