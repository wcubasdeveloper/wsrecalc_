using Domain.Common;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Abstractions
{
    public interface  IBitacoraCache
    {
        Task SetUltimaTramaValidadaAsync(string imei, TramaValidada trama);
        Task<TramaValidada?> GetUltimaTramaValidadaAsync(string imei);
    }
}
