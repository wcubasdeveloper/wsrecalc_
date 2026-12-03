using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Entities
{
    public class Token
    {
        public string Value { get; private set; }
        public bool IsActive { get; private set; }
        public string Operador { get; private set; }
        public string RUC { get; private set; }

        public string[] Rutas { get; private set; }

        public Token(string value, bool isActive, string operador, string[] rutas, string ruc)
        {
            Value = value;
            IsActive = isActive;
            Operador = operador;
            Rutas = rutas ?? Array.Empty<string>();
            RUC = ruc;
        }
    }
}
