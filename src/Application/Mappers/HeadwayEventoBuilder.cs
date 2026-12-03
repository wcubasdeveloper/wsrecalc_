using Domain.Entities;

namespace Application.Mappers;

public static class HeadwayEventoBuilder
{
    public static HeadwayEvento FromHeadwayResult(HeadwayResult result)
    {
        var zonaPeru = TimeZoneInfo.FindSystemTimeZoneById("America/Lima");

        var evento = new HeadwayEvento
        {
            TipoAlerta = result.TipoAlerta,
            TotalBusesZona = result.TotalBusesEnZona,
            LatitudCentro = (decimal)result.LatActual,
            LongitudCentro = (decimal)result.LonActual,
            NombreTramo = result.NombreTramo,
            RutasInvolucradas = result.RutasInvolucradas,
            FechaHoraEvento = TimeZoneInfo.ConvertTimeFromUtc(
                DateTime.SpecifyKind(result.FechaHoraTrack.DateTime, DateTimeKind.Utc), zonaPeru)
        };

        // Agregar cada bus como detalle
        foreach (var bus in result.BusesInvolucrados)
        {
            evento.Detalles.Add(new HeadwayEventoDetalle
            {
                Placa = bus.Placa,
                Imei = bus.Imei,
                Ruta = bus.RouteId,
                Latitud = (decimal)bus.Latitud,
                Longitud = (decimal)bus.Longitud,
                Velocidad = bus.Velocidad,
                Sentido = bus.DirectionId == "1" ? "V" : "I",
                DniConductor = bus.DniConductor,
                FechaHoraTrack = TimeZoneInfo.ConvertTimeFromUtc(
                    DateTime.SpecifyKind(
                        DateTimeOffset.FromUnixTimeMilliseconds(bus.TsUnixMs).DateTime,
                        DateTimeKind.Utc), zonaPeru)
            });
        }

        return evento;
    }
}