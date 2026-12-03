using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Options
{
    public class LoggingOptions
    {
        public string FailureLogPath { get; set; } = "/logs/oracle-failures";
        public int daysLogs { get; set; } = 2;
}
}
