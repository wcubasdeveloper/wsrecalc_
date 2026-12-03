using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Domain.Enums;

public enum TipoAlerta
{
    Exceso_Velocidad = 1,
    Parada_No_Autorizada = 2,
    Desvio_Ruta = 3,
    Fuera_Ruta = 4,
    Sin_Señal = 5
}

public enum EstadoAlerta
{
    Pendiente = 1,
    Revisada = 2,
    Atendida = 3,
    Descartada = 4
}