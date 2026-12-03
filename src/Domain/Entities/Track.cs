namespace Domain.Entities;

public sealed record Track(
    string Imei, //listo
    string License_plate, //liso
    DateTimeOffset ts, //listo 
    decimal Latitude, //listo
    decimal Longitude,//listo
    decimal Speed,//listo
    DateTimeOffset tsinitialtrip,
    //decimal? Altitude,
    //decimal? bearing,//listo
    string? Identifier,
    string? Route_id,//listo
    int? Direction_id, //listo
    string? Driver_id, //listo
    int? isTramaDesfasada,
    string Operador,
    string emptransporteprovgps,
    string? Origin = "WebSocket 2.0"
    );
