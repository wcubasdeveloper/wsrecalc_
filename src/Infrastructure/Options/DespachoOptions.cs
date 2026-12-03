using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Options
{
    public class DespachoOptions
    {
        public int HorasTimeoutViaje { get; set; } = 1;
        public int MinutosIntervaloCheckTimeout { get; set; } = 15;
        public bool Habilitado { get; set; } = true;
        public int MinCheckpointsParaTrunco { get; set; }
    }
}
