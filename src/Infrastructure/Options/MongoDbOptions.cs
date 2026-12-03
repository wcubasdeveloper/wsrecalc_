using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Options
{
    public class MongoDbSettings
    {
        public string ConnectionString { get; set; } = "mongodb://localhost:27017";
        public string DatabaseName { get; set; } = "TramaLogs";
        public string CollectionName { get; set; } = "Tramas";
        public int BatchSize { get; set; } = 100;
        public int FlushIntervalSeconds { get; set; } = 2;
        public int ChannelCapacity { get; set; } = 5000;
        public int TtlDays { get; set; } = 30;
    }
}
