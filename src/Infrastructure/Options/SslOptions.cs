using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Options
{
    public class SslOptions
    {
        public bool Enabled { get; set; }
        public string? CertificatePath { get; set; }
        public string? CertificatePassword { get; set; }
        public DevelopmentSslOptions? Development { get; set; }
        public int HttpPort { get; set; } = 5000;  // Puerto HTTP por defecto
        public int HttpsPort { get; set; } = 5001; // Puerto HTTPS por defecto
    }

    public class DevelopmentSslOptions
    {
        public bool UseDevelopmentCertificate { get; set; }
    }
}
