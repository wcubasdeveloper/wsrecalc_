using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities
{
    public class PlacaNoCoincideDetail
    {
        public string Imei { get; set; } = string.Empty;
        public string PlacaEnviada { get; set; } = string.Empty;
        public string PlacaEsperada { get; set; } = string.Empty;
    }
}
