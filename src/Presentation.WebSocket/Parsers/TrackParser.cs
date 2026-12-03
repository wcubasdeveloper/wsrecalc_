using Domain.Entities;
using Domain.Enums;
using Presentation.WebSocket.Dtos;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace Presentation.WebSocket.Parsers
{
    public static class TrackParser
    {
        // ============ LÍMITES SEGÚN BASE DE DATOS ============
        private const int MAX_PLACA_LENGTH = 6;
        private const int MAX_IMEI_GPS_LENGTH = 20;
        private const int MAX_RUTA_LENGTH = 10;
        private const int MAX_SENTIDO_LENGTH = 20;
        private const int MAX_DNI_CONDUCTOR_LENGTH = 20;
        private const int MAX_ORIGEN_LENGTH = 20;
        private const int MAX_IDENTIFICADOR_LENGTH = 50; // Solo letras y números
        private const int MAX_JSON_SIZE = 10_000; // 10KB

        // ============ MÉTODO PRINCIPAL DE PARSEO ============
        public static bool TryParse(
            string json,
            out Track track,
            out TrackErrorCode? errorCode,
            string operador, string[] routesIntoken
            )
        {
            try
            {
                // 1. Validar tamaño del JSON
                if (json.Length > MAX_JSON_SIZE)
                {
                    track = default!;
                    errorCode = TrackErrorCode.MessageTooLarge;
                    return false;
                }

                var options = new JsonSerializerOptions
                {
                    PropertyNameCaseInsensitive = false,  // Case sensitive
                    UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow  // Rechazar campos extras
                };

                // 2. Deserializar JSON
                var doc = JsonSerializer.Deserialize<IncomingTrack>(json, options);
                if (doc is null)
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidFormat;
                    return false;
                }

                // ============ VALIDACIÓN ESTRICTA ============

                // 3. IMEI_GPS: Solo números, 15-20 caracteres
                var sanitizedImei = SanitizeImei(doc.imei);
                if (string.IsNullOrEmpty(sanitizedImei))
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidImei;
                    return false;
                }

                // 4. PLACA: Alfanumérico y guiones, máx 6 caracteres (sin guiones)
                var sanitizedPlaca = SanitizePlaca(doc.license_plate);
                if (string.IsNullOrEmpty(sanitizedPlaca))
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidLicensePlate;
                    return false;
                }

                // 5. LATITUD: NUMERIC(9,6) - rango válido
                if (!IsValidLatitude(doc.latitude))
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidCoordinates;
                    return false;
                }

                // 6. LONGITUD: NUMERIC(9,6) - rango válido
                if (!IsValidLongitude(doc.longitude))
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidCoordinates;
                    return false;
                }

                // 7. VELOCIDAD: NUMERIC(5,2) - máx 999.99 km/h
                var speed = doc.speed ?? 0;
                if (speed < 0 || speed > 999.99)
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidSpeed;
                    return false;
                }

                // 8. Validación de Timestamps
                if (doc.ts <= 0 || doc.tsinitialtrip <= 0)
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidTimestamp;
                    return false;
                }

                var trackAt = DateTimeOffset.FromUnixTimeMilliseconds(doc.ts);
                var trackAtInitialTrip = DateTimeOffset.FromUnixTimeMilliseconds(doc.tsinitialtrip);

                // Validar rango de años (2000-2100)
                if ((trackAt.Year < 2000 || trackAt.Year > 2100) ||
                    (trackAtInitialTrip.Year < 2000 || trackAtInitialTrip.Year > 2100))
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidTimestamp;
                    return false;
                }


                // 8.1 Validar que ts >= tsinitialtrip (el track no puede ser antes del inicio del viaje)
                if (trackAt < trackAtInitialTrip)
                {
                    track = default!;
                    errorCode = TrackErrorCode.TimestampBeforeTrip; // nuevo código
                    return false;
                }

                // 8.2 Validar que ts no difiera más de 1 hora respecto a la hora actual
                var now = DateTimeOffset.UtcNow.LocalDateTime;
                var diffWithNow = trackAt.LocalDateTime - now;

                if (diffWithNow.TotalHours > 1 || diffWithNow.TotalHours < -1)
                {
                    track = default!;
                    errorCode = TrackErrorCode.TimestampOutOfRange; // nuevo código
                    return false;
                }

                // 9. IDENTIFICADOR: VARCHAR(200) limitado a 50, SOLO letras y números
                // OPCIONAL: Si no viene, se permite null
                // Si viene, debe ser válido (alfanumérico)
                string? sanitizedIdentificador = null;

                if (doc.identifier != null) // Solo valida si viene en el JSON
                {
                    sanitizedIdentificador = SanitizeIdentificador(doc.identifier);

                    if (sanitizedIdentificador == null) // Si viene pero es inválido
                    {
                        track = default!;
                        errorCode = TrackErrorCode.InvalidIdentifier;
                        return false;
                    }
                }

                // 10. RUTA: VARCHAR(50) - Alfanumérico + _ -
                var sanitizedRuta = SanitizeAlphanumericWithDash(doc.route_id, MAX_RUTA_LENGTH, "RUTA");
                if (doc.route_id != null && sanitizedRuta == null)
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidRouteId;
                    return false;
                }

                // 11. SENTIDO (direction_id): Debe ser 0 (ida) o 1 (regreso)
                var sanitizedSentido = SanitizeDirectionId(doc.direction_id);
                if (doc.direction_id != null && sanitizedSentido == null)
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidDirectionId;
                    return false;
                }

                // 12. DNI_CONDUCTOR: VARCHAR(20) - Alfanumérico + _ -
                var sanitizedDniConductor = SanitizeAlphanumericWithDash(doc.driver_id, MAX_DNI_CONDUCTOR_LENGTH, "DNI_CONDUCTOR");
                if (doc.driver_id != null && sanitizedDniConductor == null)
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidDriverId;
                    return false;
                }

                // 13. RUTA EXISTE EN TOKEN DEL CLIENTE AUTENTICADO
                bool routeExistsInToken = routesIntoken.Contains(sanitizedRuta);

                if (!routeExistsInToken) //si no existe entonces retorna token no corresponde con la trama
                {
                    track = default!;
                    errorCode = TrackErrorCode.InvalidToken;
                    return false;
                }

                //Construcción del Track de dominio (TU CÓDIGO ORIGINAL)
                track = new Track(
                    Imei: sanitizedImei ?? "",
                    License_plate: sanitizedPlaca ?? "",
                    ts: trackAt,
                    Latitude: (decimal)(doc.latitude ?? 0),
                    Longitude: (decimal)(doc.longitude ?? 0),
                    Speed: (decimal)(doc.speed ?? 0),
                    tsinitialtrip: trackAtInitialTrip,
                    Route_id: sanitizedRuta,
                    Direction_id: sanitizedSentido,
                    Driver_id: sanitizedDniConductor,
                    isTramaDesfasada: 0,
                    Identifier: sanitizedIdentificador,
                    Operador: operador,
                    emptransporteprovgps : operador
                );

                errorCode = null;
                return true;
            }
            catch (JsonException ex)
            {
                track = default!;
                errorCode = TrackErrorCode.InvalidFormat;
                return false;
            }
            catch (Exception ex)
            {
                track = default!;
                errorCode = TrackErrorCode.InvalidFormat;
                return false;
            }
        }


        // ============ MÉTODOS DE VALIDACIÓN/SANITIZACIÓN ============

        /// <summary>
        /// IMEI_GPS: Alfanumérico (letras y números), 15-20 caracteres
        /// RECHAZA si tiene caracteres especiales
        /// </summary>
        private static string? SanitizeImei(string? imei)
        {
            if (string.IsNullOrWhiteSpace(imei))
                return null;

            var cleaned = imei.Trim();

            // VALIDACIÓN ESTRICTA: Solo letras y números (alfanumérico)
            if (!Regex.IsMatch(cleaned, @"^[a-zA-Z0-9]+$"))
            {
                return null; // ❌ RECHAZA: Contiene caracteres especiales
            }

            // Validar longitud (15-20 caracteres)
            if (cleaned.Length < 4 || cleaned.Length > MAX_IMEI_GPS_LENGTH)
            {
                return null; // ❌ RECHAZA: Longitud fuera de rango
            }

            return cleaned; // ✅ ACEPTA
        }

        /// <summary>
        /// PLACA: VARCHAR(6), alfanumérico, permite guiones SOLO en entrada
        /// RECHAZA si tiene caracteres especiales (excepto guión)
        /// Si es válido → Remueve guiones y guarda sin ellos
        /// </summary>
        private static string? SanitizePlaca(string? placa)
        {
            if (string.IsNullOrWhiteSpace(placa))
                return null;

            var original = placa.Trim();
            var cleaned = original.ToUpperInvariant();

            // VALIDACIÓN ESTRICTA: Solo permitir [A-Z0-9-]
            if (!Regex.IsMatch(cleaned, @"^[A-Z0-9\-]+$"))
            {
                return null;  
            }

            // Remover guiones (solo permitidos para formato de entrada)
            var withoutDashes = cleaned.Replace("-", "");

            // Verificar que no quedó vacío
            if (string.IsNullOrEmpty(withoutDashes))
            {
                return null;  
            }

            // Validar longitud DESPUÉS de quitar guiones
            if (withoutDashes.Length > MAX_PLACA_LENGTH)
            {
                return null;  
            }

            // Validación final: solo alfanumérico
            if (!Regex.IsMatch(withoutDashes, @"^[A-Z0-9]+$"))
            {
                return null; 
            }

            return withoutDashes;  
        }

        /// <summary>
        /// IDENTIFICADOR: VARCHAR(200) limitado a 50, SOLO letras y números
        /// NO permite guiones, underscores ni ningún otro caracter especial
        /// RECHAZA si NO es alfanumérico puro
        /// </summary>
        private static string? SanitizeIdentificador(string? identifier)
        {
            if (identifier is null)
                return null;

            if (string.IsNullOrWhiteSpace(identifier))
                return null;

            var cleaned = identifier.Trim();

            // Validar longitud
            if (cleaned.Length > MAX_IDENTIFICADOR_LENGTH)
            {
                return null;  
            }

            // VALIDACIÓN ESTRICTA: Solo letras y números
            if (!Regex.IsMatch(cleaned, @"^[a-zA-Z0-9]+$"))
            {
                return null;   
            }

            return cleaned;  
        }

        /// <summary>
        /// Para campos: RUTA, SENTIDO, DNI_CONDUCTOR, ORIGEN
        /// Permite: letras, números, guiones y underscore
        /// RECHAZA si tiene cualquier otro caracter especial
        /// </summary>
        private static string? SanitizeAlphanumericWithDash(string? value, int maxLength, string fieldName)
        {
            if (string.IsNullOrWhiteSpace(value))
                return null;

            var cleaned = value.Trim();

            // Validar longitud
            if (cleaned.Length > maxLength)
            {
                return null; // 
            }

            // VALIDACIÓN ESTRICTA: Solo [a-zA-Z0-9_-]
            if (!Regex.IsMatch(cleaned, @"^[a-zA-Z0-9_\-]+$"))
            {
                return null;
            }

            return cleaned;
        }

        /// <summary>
        /// LATITUD: NUMERIC(9,6) - Rango -90 a 90
        /// </summary>
        private static bool IsValidLatitude(double? lat)
        {
            if (!lat.HasValue)
                return false;

            // Rango válido de latitud
            if (lat < -90 || lat > 90)
                return false;

            // Validar precisión NUMERIC(9,6)
            var rounded = Math.Round(lat.Value, 6);
            if (Math.Abs(rounded) > 999.999999)
                return false;

            return true;
        }

        /// <summary>
        /// LONGITUD: NUMERIC(9,6) - Rango -180 a 180
        /// </summary>
        private static bool IsValidLongitude(double? lng)
        {
            if (!lng.HasValue)
                return false;

            // Rango válido de longitud
            if (lng < -180 || lng > 180)
                return false;

            // Validar precisión NUMERIC(9,6)
            var rounded = Math.Round(lng.Value, 6);
            if (Math.Abs(rounded) > 999.999999)
                return false;

            return true;
        }


        // ============ NUEVO MÉTODO DE VALIDACIÓN PARA SENTIDO ============

        /// <summary>
        /// SENTIDO (direction_id): Debe ser 0 (ida) o 1 (regreso)
        /// Retorna int? (0 o 1)
        /// RECHAZA cualquier otro valor
        /// </summary>
        private static int? SanitizeDirectionId(int? directionId)
        {
            if (!directionId.HasValue)
                return null;

            int direction = directionId.Value;

            if (direction != 0 && direction != 1)
            {
                return null; 
            }

            return direction; 
        }


    }

}
