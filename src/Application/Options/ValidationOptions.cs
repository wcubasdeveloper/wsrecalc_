using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.Options
{

    public sealed class ValidationOptions
    {
        public int MinTrackIntervalSeconds { get; set; } = 20;
        public int MaxTrackAgeSeconds { get; set; } = 60;

        /// <summary>
        /// Activa la validación de pertenencia vehículo↔empresa↔ruta (RUC/ruta autoritativa
        /// del padrón TM_*). Por defecto TRUE (se controla por código, no por appsettings).
        /// </summary>
        public bool ValidarPertenenciaVehiculo { get; set; } = true;

        /// <summary>
        /// Si está activa la validación de pertenencia: TRUE = solo registra (observar) sin
        /// rechazar; FALSE = rechaza la trama (código 19). Por defecto FALSE (Fase 2 = rechazo):
        /// no se permite registrar tramas cuyo vehículo no corresponde a la empresa/ruta.
        /// </summary>
        public bool PertenenciaSoloObservar { get; set; } = false;
    }


}
