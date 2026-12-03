using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Infrastructure.Options;

public sealed class ParaderoNoAutorizadoOptions
{
    public int UmbralParadaMinutos { get; set; } = 0;
    public double RadioParaderoAutorizado { get; set; } = 0;
    public decimal VelocidadMinimaUmbral { get; set; } = 0;

 }