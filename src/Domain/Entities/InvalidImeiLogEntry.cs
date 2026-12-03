using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities
{
    public class InvalidImeiLogEntry
    {
        public DateTime Timestamp { get; set; }
        public string Message { get; set; } = string.Empty;
        public string InvalidImeis { get; set; } = string.Empty;
        public Dictionary<string, List<string>> InvalidImeisByOperator { get; set; }
    }
}
 
