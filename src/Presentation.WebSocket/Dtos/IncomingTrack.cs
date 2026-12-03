namespace Presentation.WebSocket.Dtos
{
    /// <summary>
    /// Representa el contrato de entrada enviado por el cliente al WS.
    /// Este objeto refleja directamente el JSON recibido.
    /// </summary>
    public sealed class IncomingTrack
    {
        public string? imei { get; set; }
        public string? license_plate { get; set; }

        /// <summary>
        /// Timestamp en milisegundos (epoch)
        /// </summary>
        public long ts { get; set; }

        public double? latitude { get; set; }
        public double? longitude { get; set; }
        public double? speed { get; set; }
        public double? bearing { get; set; }
        public string? route_id { get; set; }
        public int? direction_id { get; set; }
        public string? driver_id { get; set; }
        public long tsinitialtrip { get; set; }
        public string? identifier { get; set; } // Completamente opcional
        public string? operador { get; set; }

    }
}
