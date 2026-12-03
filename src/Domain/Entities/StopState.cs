using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities;

public record StopState(
    DateTimeOffset StopStartedAt,
    decimal Latitude,
    decimal Longitude,
    decimal LastSpeed,
    bool AlertFired,
    string? AlertId
);