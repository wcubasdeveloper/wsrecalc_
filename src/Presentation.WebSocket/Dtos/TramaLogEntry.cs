namespace Presentation.WebSocket.Dtos
{
    public class TramaLogEntry
    {
        public string Id { get; set; } = Guid.NewGuid().ToString();
        public DateTime Timestamp { get; set; } = DateTime.Now;
        public string ClientId { get; set; } = "";
        public string ClientIP { get; set; } = "";
        public string IncomingMessage { get; set; } = "";
        public string OutgoingResponse { get; set; } = "";
        public string Status { get; set; } = "";
        public bool Success { get; set; }
    }
}
