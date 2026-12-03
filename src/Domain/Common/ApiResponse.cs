using Domain.Enums;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Common
{
        public class ApiResponse
    {
        public string codigo { get; set; } = "";
        public string descripcion { get; set; } = "";
        public string? Identifier { get; set; } // Nuevo campo
        public string Timestamp { get; set; } // Cambiar a string para formato personalizado

        public static ApiResponse FromErrorCode(Enums.TrackErrorCode code)
        {
            return new ApiResponse
            {
                codigo = code.GetCode(),
                descripcion = code.GetDescription(),
                Identifier = null, // Por defecto null
                Timestamp = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") // Fecha local con milisegundos
            };
        }

        // Nuevo método sobrecargado con identifier
        public static ApiResponse FromErrorCode(TrackErrorCode code, string? identifier)
        {
            return new ApiResponse
            {
                codigo = code.GetCode(),
                descripcion = code.GetDescription(),
                Identifier = identifier,
                Timestamp = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") // Fecha local con milisegundos
            };
        }
    }
}
