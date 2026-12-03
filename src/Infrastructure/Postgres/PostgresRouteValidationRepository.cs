using Application.Abstractions;
using Domain.Entities;
using Infrastructure.Options;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Npgsql;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;

namespace Infrastructure.Postgres
{
    public class PostgresRouteValidationRepository : IRouteValidationRepository
    {
        private readonly string _connectionString;
        private readonly ILogger<PostgresRouteValidationRepository> _logger;

        public PostgresRouteValidationRepository(
            IOptions<PostgresOptions> options,
            IConfiguration configuration,
            ILogger<PostgresRouteValidationRepository> logger)
        {
            _connectionString = options.Value.ConnectionString;
            _logger = logger;
        }

        public async Task<List<AlertaFueraRuta>> ValidateBatchAsync(
            List<RouteValidationRequest> requests,
            CancellationToken ct)
        {
            var alertas = new List<AlertaFueraRuta>();

            if (!requests.Any()) return alertas;

            await using var conn = new NpgsqlConnection(_connectionString);
            await conn.OpenAsync(ct);

            // Convertir a JSON para enviar a la función
            var jsonData = JsonSerializer.Serialize(requests.Select(r => new
            {
                placa = r.Placa,
                ruc = r.RucEmpresa,
                imei = r.Imei,
                ruta_codigo = r.RutaCodigo,
                sentido = r.Sentido,
                lon = r.Longitude,
                lat = r.Latitude,
            }));

            var sql = @"
            SELECT placa,ruc,imei, ruta_codigo, sentido, lon, lat, dentro_ruta
            FROM fn_validar_posiciones_batch(@json::jsonb)
            WHERE dentro_ruta = FALSE";

            await using var cmd = new NpgsqlCommand(sql, conn);
            cmd.Parameters.AddWithValue("json", jsonData);

            await using var reader = await cmd.ExecuteReaderAsync(ct);

            while (await reader.ReadAsync(ct))
            {
                var imei = reader.GetString(2);
                var request = requests.First(r => r.Imei == imei);

                alertas.Add(new AlertaFueraRuta
                {
                    Placa = reader.GetString(0),
                    RucEmpresa = reader.GetString(1),
                    Imei = imei,
                    RutaCodigo = reader.GetString(3),
                    Sentido = reader.GetString(4),
                    Longitud = reader.GetDouble(5),
                    Latitud = reader.GetDouble(6),
                    FechaTrama = request.Timestamp,
                    Conductor= request.Conductor,
                    FechaHoraSalida = request.FechaHoraInicioViaje,
                    FechaDeteccion = DateTime.UtcNow                   
                });
            }
            return alertas;
        }
    }
}
