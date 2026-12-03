using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities
{
    public class TramaLog
    {
        public string Id { get; set; } = Guid.NewGuid().ToString();
        public string ClientId { get; set; } = "";
        public string ClientIP { get; set; } = "";
        public DateTime Timestamp { get; set; } = DateTime.Now;
        public string IncomingMessage { get; set; } = ""; // JSON como string
        public string OutgoingResponse { get; set; } = "";
        public string Status { get; set; } = "";
        public bool Success { get; set; }
        public double? ProcessingTimeMs { get; set; }
        public string? Imei { get; set; }
        public string? Identifier { get; set; }
    }
}
